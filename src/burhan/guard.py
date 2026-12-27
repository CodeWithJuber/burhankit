"""What a shell command or a search would touch. Used by the pre-tool hook.

This is a guard against accidents and shortcuts, not a sandbox: a program can open any file
without naming it on the command line. What a command does name is read the way a shell reads it:
separators, redirections, `cd`, globs, braces, `bash -c`, and folders read recursively.
"""
from __future__ import annotations

import fnmatch
import os
import re
import shlex
from pathlib import Path

GLOB_CHARS = re.compile(r"[*?\[]")
KIT_RE = re.compile(r"^\s*(?:cd\s+[^;&|<>`$()\n]+&&\s*)?(?:\S*python[\d.]*\s+)?(?:\S*/)?burhan(?:\.py)?\s+"
                    r"(?:seal|freeze|eval|dry|status|check|verify)\b[^;&|<>`$()\n]*$")
WRAPPERS = {"sudo", "env", "time", "nohup", "command", "exec", "builtin", "nice", "xargs", "timeout", "stdbuf"}
NAMES_ONLY = {"ls", "find", "echo", "printf", "stat", "du", "test", "[", "basename", "dirname", "realpath", "tree",
              "mkdir", "burhan"}
SEARCHERS = {"grep", "egrep", "fgrep", "rgrep", "rg", "ag", "ack"}
COPIERS = {"tar", "zip", "rsync", "scp", "7z", "cp"}
DELETERS = {"rm", "rmdir", "unlink", "shred"}
CHANGERS = {"truncate", "touch", "tee", "chmod", "chown", "ln", "mkdir"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}


def plain_kit_command(cmd):
    """True for one plain `burhan ...` command. With a second command beside it, it is no longer plain."""
    return KIT_RE.match(re.sub(r"\s+2>&1\s*$", "", cmd)) is not None


def _tokens(cmd):
    text = cmd.replace("\\\n", " ").replace("\n", " ; ").replace("`", " ; ")
    lex = shlex.shlex(text, posix=True, punctuation_chars=True)
    lex.whitespace_split, lex.commenters = True, ""
    try:
        return list(lex)
    except ValueError:      # an unclosed quote: fall back to a rough split
        return [t for t in re.split(r"[\s\"']+|([;&|<>()]+)", text) if t]


def segments(cmd, cwd):
    """Split a command line into (program, arguments, redirect targets, folder it runs in)."""
    out, cwd = [], Path(cwd)
    words, writes, reads, pending = [], [], [], None

    def close():
        nonlocal words, writes, reads, cwd
        while words and (re.match(r"^\w+=", words[0]) or os.path.basename(words[0]) in WRAPPERS):
            if os.path.basename(words[0]) == "xargs":
                break
            words = words[1:]
            while words and re.match(r"^(-\S*|\d+[smh]?)$", words[0]):   # the wrapper's own options
                words = words[1:]
        prog, args = (os.path.basename(words[0]), words[1:]) if words else ("", [])
        if prog == "cd":
            target = next((a for a in args if not a.startswith("-")), "~")
            cwd = Path(os.path.normpath(cwd / os.path.expanduser(target)))
        elif prog or writes or reads:
            out.append((prog, args + reads, list(writes), cwd))
            if prog in SHELLS and "-c" in args and args.index("-c") + 1 < len(args):
                out.extend(segments(args[args.index("-c") + 1], cwd))
        words, writes, reads = [], [], []

    for tok in _tokens(cmd):
        if tok and not set(tok) - set(";&|<>()"):
            if set(tok) & set("<>") and not set(tok) & set(";()"):
                pending = writes if ">" in tok else reads
                if words and words[-1].isdigit() and ">" in tok:
                    words.pop()     # the 2 of 2>file
                continue
            close()
            pending = None
        elif pending is not None:
            pending.append(tok)
            pending = None
        else:
            words.append(tok)
    close()
    return out


def _braces(tok):
    m = re.search(r"\{([^{}]*,[^{}]*)\}", tok)
    if not m:
        return [tok]
    return [x for part in m.group(1).split(",") for x in _braces(tok[:m.start()] + part + tok[m.end():])]


def _paths(tok, cwd):
    """Absolute paths (possibly with globs) that a word may stand for."""
    words = [tok]
    if "=" in tok:
        words.append(tok.split("=", 1)[1])
    return [os.path.normpath(os.path.join(str(cwd), os.path.expanduser(w)))
            for word in words if word for w in _braces(word)]


def _match_parts(pat, parts):
    if not pat:
        return not parts
    if pat[0] == "**":
        return any(_match_parts(pat[1:], parts[i:]) for i in range(len(parts) + 1))
    return bool(parts) and fnmatch.fnmatchcase(parts[0], pat[0]) and _match_parts(pat[1:], parts[1:])


def _hit(tok, cwd, target, tree=False):
    """How a word reaches the target: 'name', 'glob' (by pattern), 'dir' (a folder above it) or None.
    With tree, the target is a folder and anything inside it counts as the target."""
    best = None
    for p in _paths(tok, cwd):
        if GLOB_CHARS.search(p):
            pat = Path(p).parts
            parts = Path(target).parts
            if any(_match_parts(pat, parts[:n]) for n in range(len(parts), 0, -1)):
                best = best or "glob"
            continue
        for q in {p, os.path.realpath(p)}:
            if q == str(target) or (tree and Path(target) in Path(q).parents):
                return "name"
            if Path(q) in Path(target).parents:
                best = best or "dir"
    return best


def _positionals(args):
    return [a for a in args if not a.startswith("-") or a == "-"]


def _filtered_out(args, target):
    """A search limited by --include, --glob or --type to files that do not include the target."""
    name, keep, drop, types = Path(target).name, [], [], []
    it = iter(args)
    for a in it:
        key, eq, val = a.partition("=")
        if key in ("--include", "--glob", "-g", "--iglob", "--exclude", "-t", "--type", "--exclude-dir"):
            val = val if eq else next(it, "")
            if key == "--exclude" or val.startswith("!"):
                drop.append(val.lstrip("!"))
            elif key in ("-t", "--type"):
                types.append(val)
            elif key != "--exclude-dir":
                keep.append(val)
    if any(fnmatch.fnmatch(name, g.split("/")[-1]) for g in drop):
        return True
    if keep:
        return not any(fnmatch.fnmatch(name, g.split("/")[-1]) for k in keep for g in _braces(k))
    return bool(types) and not any(Path(name).suffix.lstrip(".").startswith(t[:2]) for t in types)


def reads(cmd, cwd, target):
    """True when the command names the target file, matches it with a glob, or reads a folder that holds it."""
    target = Path(target)
    segs = segments(cmd, cwd)
    fan_out = any(p == "xargs" for p, *_ in segs) or any(a in ("-exec", "-execdir", "-ok") for _, args, *_ in segs for a in args)
    for prog, args, _, here in segs:
        if prog in SEARCHERS:
            recursive = prog in ("rgrep", "rg", "ag", "ack") or any(
                a in ("--recursive", "--dereference-recursive") or re.match(r"^-[a-zA-Z]*[rR]", a) for a in args)
            if _filtered_out(args, target):
                continue
            pos = _positionals(args)
            if not any(re.match(r"^-[a-zA-Z]*[ef]$|^--(regexp|file)", a) for a in args):
                pos = pos[1:]           # the first word is the pattern
            hits = {_hit(a, here, target) for a in (pos or (["."] if recursive else []))}
            if hits & {"name", "glob"} or (recursive and "dir" in hits):
                return True
            continue
        hits = {_hit(a, here, target) for a in args}
        if "name" in hits:
            return True
        if "glob" in hits and (prog not in NAMES_ONLY or fan_out):
            return True
        if "dir" in hits and (prog in COPIERS or (fan_out and prog in NAMES_ONLY)):
            if prog != "cp" or any(re.match(r"^-[a-zA-Z]*[rRa]|^--(recursive|archive)", a) for a in args):
                sources = _positionals(args)[:-1] if prog in ("cp", "rsync", "scp") else args
                if any(_hit(a, here, target) == "dir" for a in sources):
                    return True
        if fan_out and prog in NAMES_ONLY and not _positionals(args) and here in target.parents:
            return True                 # ls | xargs cat
    return False


def writes(cmd, cwd, target, tree=False):
    """True when the command would change, move or delete the target file, or a folder that holds it.
    With tree, the target is a folder and everything inside it is protected."""
    target = Path(target)

    def lands_on(dest, sources, here):
        """Does a copy or move put something at the target?"""
        hit = _hit(dest, here, target, tree)
        return hit in ("name", "glob") or (hit == "dir" and any(Path(a).name == target.name for a in sources))

    for prog, args, redirects, here in segments(cmd, cwd):
        pos = _positionals(args)
        hits = [_hit(a, here, target, tree) for a in pos]
        direct = "name" in hits or "glob" in hits
        if any(_hit(t, here, target, tree) in ("name", "glob") for t in redirects):
            return True
        if prog in DELETERS and any(hits):
            return True
        if prog in CHANGERS and direct:
            return True
        if prog == "mv" and (any(hits[:-1]) or (pos and lands_on(pos[-1], pos[:-1], here))):
            return True
        if prog in ("cp", "install", "rsync", "scp") and len(pos) > 1 and lands_on(pos[-1], pos[:-1], here):
            return True
        if prog in ("sed", "perl") and direct and any(re.match(r"^-[a-zA-Z]*i|^--in-place", a) for a in args):
            return True
        if prog == "dd" and any(a.startswith("of=") and _hit(a, here, target, tree) == "name" for a in args):
            return True
    return False


def search_reads(tool_input, cwd, target):
    """The Grep tool: is the target inside what it searches?"""
    target = Path(target)
    where = Path(os.path.normpath(Path(cwd) / os.path.expanduser(tool_input.get("path") or ".")))
    if target != where and where not in target.parents and Path(os.path.realpath(where)) not in (target, *target.parents):
        return False
    args = []
    if tool_input.get("glob"):
        for g in re.split(r"\s+", tool_input["glob"].strip()):
            args += ["--glob", g]
    if tool_input.get("type"):
        args += ["--type", tool_input["type"]]
    return target == where or not _filtered_out(args, target)


def named_paths(cmd, cwd):
    """Every folder a command names, so a run can be found when the agent works outside its folder."""
    out = {Path(cwd)}
    for _, args, redirects, here in segments(cmd, cwd):
        out.add(here)
        for tok in args + redirects:
            for p in _paths(tok, here):
                while GLOB_CHARS.search(p):
                    p = os.path.dirname(p)
                out.add(Path(p))
    return out


def runs_below(top, state_dir, depth=3, limit=2000):
    """Run folders under a folder, for a search or copy that starts above them."""
    found, todo, seen = [], [(Path(top), 0)], 0
    while todo and seen < limit:
        d, n = todo.pop()
        seen += 1
        if (d / state_dir / "state.json").is_file():
            found.append(d)
        if n < depth:
            try:
                todo += [(Path(e.path), n + 1) for e in os.scandir(d) if e.is_dir(follow_symlinks=False)
                         and not e.name.startswith(".") and e.name not in ("node_modules", "__pycache__", "venv")]
            except OSError:
                pass
    return found
