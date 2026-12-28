"""What a shell command or a search would touch. Used by the pre-tool hook.

This is a guard against accidents and shortcuts, not a sandbox: a program can open any file
without naming it on the command line. What a command does name is read the way a shell reads it:
separators, redirections, `cd`, globs, braces, `bash -c`, `$(...)`, and folders read recursively.

Text that is only shown or stored, such as a commit message, is taken out first (`without_text`). It counts
as text only when every program on the line is known to do nothing else with it. In doubt it stays in.
"""
from __future__ import annotations

import fnmatch
import functools
import os
import re
import shlex
from pathlib import Path

from .core import holds_run

GLOB_CHARS = re.compile(r"[*?\[]")
KIT_RE = re.compile(r"^\s*(?:cd\s+[^;&|<>`$()\n]+&&\s*)?(?:\S*python[\d.]*\s+)?(?:\S*/)?burhan(?:\.py)?\s+"
                    r"(?:seal|unseal|freeze|eval|dry|status|check|verify)\b[^;&|<>`$()\n]*$")
QUOTED = re.compile(r"'[^'\n]*'|\"[^\"$`\\\n]*\"")
MAX_BRACES = 256
WRAPPERS = {"sudo", "env", "time", "nohup", "command", "exec", "builtin", "nice", "xargs", "timeout", "stdbuf",
            "if", "then", "elif", "else", "while", "until", "do", "!", "{"}
NAMES_ONLY = {"ls", "find", "echo", "printf", "stat", "du", "test", "[", "basename", "dirname", "realpath", "tree",
              "mkdir", "burhan"}
SEARCHERS = {"grep", "egrep", "fgrep", "rgrep", "rg", "ag", "ack"}
TALKERS = {"echo", "printf", "git", "gh", "cat", "sed", "less", "head", "tail"}
UNPACKERS = {"zcat", "gzcat", "gunzip", "gzip", "pigz", "zgrep", "zless", "zmore", "7z"}
COPIERS = {"tar", "zip", "rsync", "scp", "7z", "cp"}
DELETERS = {"rm", "rmdir", "unlink", "shred"}
CHANGERS = {"truncate", "touch", "tee", "chmod", "chown", "ln", "mkdir"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
RUNNERS = SHELLS | {"eval", "source", ".", "xargs", "parallel", "busybox", "ssh"}     # they run the text they are given
INTERPRETER = re.compile(r"(python|py|pypy|perl|ruby|node|php)[\d.]*(\.exe)?")
SHELL_CODE = re.compile(r"-[a-zA-Z]*c")
CODE = re.compile(r"[\s'\"`\\$();|&<>{}]")      # a word with one of these is more than a path
STOPS, GLUE = " \t\n'\"`=@:,;|&<>(+#", "%{})$*?[]~"        # what ends a path inside code, and what joins it to an unknown part
# after these, a name can stand for a file that lies somewhere else
LATER = {"popd", "-", "xargs", "parallel", "while", "until", "for", "read", "fd", "fdfind", "locate", "-exec", "-execdir", "-x", "-X"}
LINKS = re.compile(r"\b(ln|link|symlink|symlink_to|mount|mklink|CDPATH)\b|/proc/")
MOVES = re.compile(r"\b(mv|rename|replace|move|copytree)\b")
OPENED, CLOSED = "\ue000", "\ue001"     # stand for \( and \), which do not end a command


def plain_kit_command(cmd):
    """True for one plain `burhan ...` command. With a second command beside it, it is no longer plain."""
    if "\\" in cmd and ("'" in cmd or '"' in cmd):
        return False        # an escaped quote could hide where a quoted part ends
    return KIT_RE.match(QUOTED.sub("Q", re.sub(r"\s+2>&1\s*$", "", cmd))) is not None


def records_approval(cmd, cwd):
    """True when the command would record a person's decision. Text that only mentions it does not count."""
    segs = segments(cmd, cwd)
    shell = any(prog in SHELLS for prog, *_ in segs)
    for prog, args, *_ in segs:
        if prog in TALKERS | SEARCHERS and not shell:
            continue
        words = iter(re.split(r"[\s'\"();]+", " ".join([prog, *args])))     # one iterator: the words in this order
        if any(os.path.basename(w) in ("burhan", "burhan.py") for w in words) and "review" in words \
                and any(w in ("approve", "reject") for w in words):
            return True
    return False


@functools.lru_cache(maxsize=256)        # every guard reads the same command, and a hook that is slow lets it through
def _tokens(cmd):
    text = cmd.replace("\\\n", "").replace("\n", " ; ").replace("`", " $( ").replace("\\(", OPENED).replace("\\)", CLOSED)
    lex = shlex.shlex(text, posix=True, punctuation_chars=True)
    lex.whitespace_split, lex.commenters = True, ""
    try:
        found = list(lex)
    except ValueError:      # an unclosed quote: fall back to a rough split
        found = [t for t in re.split(r"[\s\"']+|([;&|<>()]+)", text) if t]
    return [t if t in (OPENED, CLOSED) else t.replace(OPENED, "(").replace(CLOSED, ")") for t in found if t != "$"]


def _is_operator(tok):
    return bool(tok) and not set(tok) - set(";&|<>()")


def _redirects(tok):
    return bool(set(tok) & set("<>")) and not set(tok) & set(";()")


def _groups(cmd):
    """The words between separators, just as they stand: with assignments, wrappers and the files of redirections."""
    out = [[]]
    for tok in _tokens(cmd):
        if not _is_operator(tok):
            out[-1].append(tok)
        elif not _redirects(tok):
            out.append([])
    return [words for words in out if words]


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
            code = next((n for n, a in enumerate(args) if SHELL_CODE.fullmatch(a)), None) if prog in SHELLS else None
            if code is not None:
                out.extend(segments(" ".join(args[code + 1:code + 2]), cwd))
            elif prog == "eval":
                out.extend(segments(" ".join(args), cwd))
        words, writes, reads = [], [], []

    for tok in _tokens(cmd):
        if _is_operator(tok):
            if _redirects(tok):
                pending = writes if ">" in tok else reads
                if words and words[-1].isdigit() and ">" in tok:
                    words.pop()     # the 2 of 2>file
                continue
            close()
            pending = None
            continue
        (words if pending is None else pending).append(tok)
        pending = None
        for part in tok.split("$(")[1:]:        # a command inside a quoted word, as in "$(cat x)"
            out.extend(segments(part, cwd))
    close()
    if any(prog in SHELLS for prog, *_ in out):         # echo "cat x" | sh
        out += [seg for prog, args, *_ in out if prog in ("echo", "printf") for a in args if " " in a for seg in segments(a, cwd)]
    return out


# ---- what is only text ----

VARIABLE = re.compile(r"\$(\{\w+\}|(?![{('\"]))")
BARE = re.compile(r"""[^ \t\n'"\\$`;&|<>()]+""")
REDIRECT = re.compile(r"[0-9]*(&>>|&>|<<-|<<|>>|>\||>&|>|<)(?![<>&(])")
KIT = {"seal", "unseal", "freeze", "eval", "dry", "status", "check", "verify"}
KIT_TEXT = r"--(reason|note|why|covers|evidence|change|action|standard|skip|manual|keep-both|no-sealed|no-dry)"
SHOWS = {"cat", "tee", "head", "tail", "wc", "ls", "mkdir", "pwd", "cd", "true"}
WORKS = re.compile(r"(python|py|pytest|node|pip)[\d.]*(\.exe)?|make|npm|npx|uv|uvx|ruff")     # nothing here gets hold of a text by itself
GIT = {"add", "commit", "tag", "status", "log", "diff", "show", "branch", "push", "rev-parse"}
GIT_RUNS = re.compile(r"--(ex|re|up|te|ou|op)|-O")      # such as --receive-pack=COMMAND and --output=FILE


def without_text(cmd):
    """The command without what is only text: comments, and the words and here-documents that are only shown, written
    to a file, or stored by git or burhan. When anything on the line could run that text, or open a file it names,
    or cannot be read here, it all stays in."""
    commands, places = [], []
    try:
        _read(cmd + "\n", 0, commands, places)
        places += _text_places(commands)
    except (ValueError, IndexError, RecursionError):
        return cmd
    out, at = [], 0
    for start, end, instead in sorted(places):
        out += [cmd[at:start], instead]
        at = end
    return "".join(out) + cmd[at:]


def _read(text, i, commands, comments, inner=False):
    """Read a command line from i as a shell does. `commands` gets each simple command: its words, the files of its
    redirections, whether something is fed to it, and the places of its here-documents. Returns where it stopped:
    at the end, or behind the bracket that closes $(...). ValueError for what this short reader does not follow,
    such as functions, groups, backticks, ${x:-y}, <(...) and here-strings."""
    def expansion():
        nonlocal i
        known = VARIABLE.match(text, i)
        if known:
            i = known.end()
        elif text.startswith("$(", i) and text[i + 2] != "(":
            i = _read(text, i + 2, commands, comments, True)
        else:
            raise ValueError

    def word():
        """(value, the places of its literal parts, whether a part of it is only known when it runs)"""
        nonlocal i
        value, parts, live, begin = "", [], False, i
        while i < len(text) and text[i] not in " \t\n;&|<>()":
            c, start = text[i], i
            if c == "'":
                i = text.index("'", i + 1) + 1
                parts.append((start + 1, i - 1))
            elif c == '"':
                i = start = i + 1
                while text[i] != '"':
                    if text[i] in "$`":
                        parts.append((start, i))
                        value, live = value + text[start:i], True
                        expansion()
                        start = i
                    else:
                        i += 2 if text[i] == "\\" else 1
                parts.append((start, i))
                i += 1
            elif c in "$`":
                live = True
                expansion()
                continue
            else:
                i = i + 2 if c == "\\" else BARE.match(text, i).end()
                parts.append((start, i))
                value += text[start:i].replace("\\\n", "").removeprefix("\\")
                continue
            value += text[parts[-1][0]:parts[-1][1]]
        if i == begin:
            raise ValueError
        return value, [(a, b, "T") for a, b in parts if b > a], live

    def fresh(fed=False):
        return {"words": [], "files": [], "fed": fed, "docs": []}

    cmd, waiting = fresh(), []
    while i < len(text):
        c, begin, redirect = text[i], i, REDIRECT.match(text, i)
        if c in " \t" or text.startswith("\\\n", i):
            i += 1 if c in " \t" else 2
        elif c == "\n":
            i += 1
            for owner, sign, stop, quoted in waiting:       # the here-documents begin on the line below
                start = i
                while (line := text[i:text.index("\n", i)]) != stop and (sign != "<<-" or line.lstrip("\t") != stop):
                    i += len(line) + 1
                if not quoted and re.search(r"\\\n|`|\$[({]", text[start:i]):
                    raise ValueError        # the shell changes this text, or runs a part of it
                i += len(line)
                owner["docs"].append((start, i, ""))
            waiting = []
            if cmd["words"] or cmd["files"]:        # the line after a | belongs to it
                commands.append(cmd)
                cmd = fresh()
        elif c == "#":
            i = text.index("\n", i)
            comments.append((begin, i, ""))
        elif c == ")" and inner and not waiting:
            commands.append(cmd)
            return i + 1
        elif redirect:
            i = redirect.end()
            while text[i] in " \t":
                i += 1
            start, sign = i, redirect.group(1)
            found = word()
            if sign in ("<<", "<<-"):
                if found[2] or "\n" in text[start:i]:
                    raise ValueError
                waiting.append((cmd, sign, found[0], found[0] != text[start:i]))
                cmd["docs"].append((begin, i, ""))
            elif sign != ">&" or not re.fullmatch(r"[0-9]+|-", found[0]):
                cmd["files"].append(found)
            cmd["fed"] |= "<" in sign
        elif c in ";&|":
            sign = re.compile(r"&&|\|\||\|&|[;&|]").match(text, i).group()
            i += len(sign)
            commands.append(cmd)
            cmd = fresh(sign in ("|", "|&"))
        else:
            cmd["words"].append(word())
            if waiting and "\n" in text[begin:i]:
                raise ValueError
    if inner or waiting:
        raise ValueError
    commands.append(cmd)
    return i


def _text_places(commands):
    """The places of the words and here-documents that are only text, or none when one program could do more with them."""
    places, written, works, local = [], [], False, False
    for cmd in commands:
        if not (cmd["words"] or cmd["files"] or cmd["docs"]):
            continue
        words, live = [w[0] for w in cmd["words"]], {n for n, w in enumerate(cmd["words"]) if w[2]}
        told, kit = _told(words), _kit(words)
        if told is None:
            if not words or not WORKS.fullmatch(os.path.basename(words[0])) or cmd["fed"] or live \
                    or any(re.search(r"\.(git|burhan)\b", w) for w in words):
                return []
            works = True
            continue
        if kit and words[kit - 1] == "/scripts/burhan":
            live.discard(kit - 1)       # "${CLAUDE_PLUGIN_ROOT}/scripts/burhan"
        if live - told or any(w[2] for w in cmd["files"]):
            return []
        local |= bool(kit) and words[kit - 1] != "burhan" and not os.path.isabs(words[kit - 1])
        written += [w[0] for w in cmd["files"] if w[0] != "/dev/null"] + (words[1:] if words[0] == "tee" else [])
        places += [place for n in told for place in cmd["words"][n][1]] + cmd["docs"]
    if works + local + bool(written) > 1 or (written and any(re.search(r"\.git|hook|husky", w[0]) for cmd in commands for w in cmd["words"] + cmd["files"])):
        return []       # what is written here could be run here
    return places


def _kit(words):
    """How many words start the burhan CLI: `burhan`, `path/burhan` or `python3 path/burhan`. 0 for another program."""
    n = 1 if words and re.fullmatch(r"(python|py)[\d.]*(\.exe)?", os.path.basename(words[0])) else 0
    return n + 1 if os.path.basename((words[n:] or [""])[0]) in ("burhan", "burhan.py") else 0


def _values(words, start, option):
    """The numbers of the words that are the value of such an option, after it or joined to it."""
    out, n = set(), start
    while n < len(words):
        if re.fullmatch(option, words[n]):
            n += 1
            out.add(n)
        elif re.match("(%s)=" % option, words[n]):
            out.add(n)
        n += 1
    return out & set(range(len(words)))


def _told(words):
    """The numbers of the words that this program only shows or stores. None when it may do anything with them."""
    n, prog = _kit(words), (words or [""])[0]
    if n:
        sub, after = (words[n:] or [""])[0], words[n + 1:n + 2]
        if sub in KIT:
            return set(range(n + 1, len(words)))
        said = _values(words, n + 1, KIT_TEXT)
        if sub in ("assume", "hypothesis", "child") and after in (["add"], ["start"]) and len(words) > n + 2:
            said.add(n + 2)
        return None if sub == "receipt" else said       # `receipt add --forge` runs a command
    if prog in ("echo", "printf"):
        if words[1:2] and words[1].startswith("-v"):
            return None
        return {n for n in range(1, len(words)) if re.search(r"[\s\\]", words[n])}
    if prog in SHOWS:
        return None if any(w.startswith("--") for w in words) else set()
    if prog == "git":
        n = 1
        while words[n:n + 1] == ["-C"]:
            n += 2
        if words[n] not in GIT or any(GIT_RUNS.match(w) for w in words):
            return None
        if words[n] not in ("commit", "tag"):
            return set()
        return _values(words, n + 1, "-[asvqn]*m|--message") | {k for k, w in enumerate(words) if re.match("-[asvqn]*m.", w)}
    if prog == "gh" and words[1] in ("pr", "issue") and words[2] in ("create", "edit", "comment", "review", "close", "merge"):
        return _values(words, 3, r"-[bt]|--body|--title")
    if prog in ("grep", "egrep", "fgrep", "rg"):
        flags = "-[nilcowvxsqHFPa]+" if prog == "rg" else r"-[nilcowvxsqHFPahrREIG]+|--(include|exclude|exclude-dir|color)=\S+"
        plain = [n for n, w in enumerate(words) if n and not w.startswith("-")]
        if all(re.fullmatch(flags, w) for w in words[1:] if w.startswith("-")):
            return set(plain[:1])
        return None if prog == "rg" else set()          # rg --pre runs a command
    return None


def _braces(tok):
    """The words that {a,b} stands for. Past a limit the rest is read as a glob, which matches more, not less."""
    todo, out = [tok], []
    while todo:
        word = todo.pop()
        m = re.search(r"\{([^{}]*,[^{}]*)\}", word)
        if not m:
            out.append(word)
            continue
        parts = m.group(1).split(",") if len(todo) + len(out) < MAX_BRACES else ["*"]
        todo += [word[:m.start()] + part + word[m.end():] for part in parts]
    return out


def _paths(tok, cwd):
    """Absolute paths (possibly with globs) that a word may stand for."""
    words = [tok]
    if "=" in tok:
        words.append(tok.split("=", 1)[1])
    if os.name == "nt":     # Git Bash writes C:/x as /c/x
        words = [re.sub(r"^/([A-Za-z])(?=/)", r"\1:", w) for w in words]
    return [os.path.normpath(os.path.join(str(cwd), os.path.expanduser(w)))
            for word in words if word for w in _braces(word)]


def _match_parts(pat, parts):
    if not pat:
        return not parts
    if pat[0] == "**":
        return any(_match_parts(pat[1:], parts[i:]) for i in range(len(parts) + 1)
                   if not any(p.startswith(".") for p in parts[:i]))
    if parts and parts[0].startswith(".") and not pat[0].startswith("."):
        return False        # a shell pattern does not match a hidden name unless it begins with a dot
    return bool(parts) and fnmatch.fnmatchcase(parts[0], pat[0]) and _match_parts(pat[1:], parts[1:])


def _hit(tok, cwd, target, tree=False):
    """How a word reaches the target: 'name', 'glob' (by pattern), 'dir' (a folder above it) or None.
    With tree, the target is a folder and anything inside it counts as the target."""
    best, goal = None, os.path.normcase(str(target))
    for p in _paths(tok, cwd):
        if GLOB_CHARS.search(p):
            pat = [a for a, b in zip(Path(p).parts, [None, *Path(p).parts]) if not a == b == "**"]
            parts = Path(target).parts
            if any(_match_parts(pat, parts[:n]) for n in range(len(parts), 0, -1)) \
                    or (tree and any(_match_parts(pat[:n], parts) for n in range(1, len(pat)))):
                best = best or "glob"
            continue
        for q in map(os.path.normcase, {p, os.path.realpath(p)}):       # as text: a long script has thousands of words
            if q == goal or (tree and _inside(q, goal)):
                return "name"
            if _inside(goal, q):
                best = best or "dir"
    return best


def _inside(path, folder):
    return path.startswith(folder if folder.endswith(os.sep) else folder + os.sep)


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


def _copies(prog, args, here, target):
    """True when the command copies or packs a folder that holds the target."""
    if prog not in COPIERS or (prog == "cp" and not any(re.match(r"^-[a-zA-Z]*[rRa]|^--(recursive|archive)", a) for a in args)):
        return False
    sources = _positionals(args)[:-1] if prog in ("cp", "rsync", "scp") else args
    return any(_hit(a, here, target) == "dir" for a in sources)


def _fans_out(segs):
    return any(p == "xargs" for p, *_ in segs) or any(a in ("-exec", "-execdir", "-ok") for _, args, *_ in segs for a in args)


def _runs_text(segs):
    """True when a program on the line runs code that it is given as words or through a pipe."""
    return any(prog in RUNNERS or (INTERPRETER.fullmatch(prog) and (not _positionals(args) or {"-", "-c", "-e"} & set(args)))
               for prog, args, *_ in segs)


def opens_folder(cmd, cwd, folder):
    """True when the command names the folder or something in it, works inside it, copies a folder that
    holds it, or unpacks whatever it finds below one."""
    folder = Path(folder)
    named = "/".join(folder.parts[-2:])     # as in python3 -c "open('.burhan/vault/...')"
    segs = segments(cmd, cwd)
    told = set() if _runs_text(segs) else TALKERS | SEARCHERS
    if any(named in re.sub(r"[\\/]+", "/", w) for words in _groups(cmd) if os.path.basename(words[0]) not in told for w in words):
        return True
    unpacks = any(w in UNPACKERS for prog, args, *_ in segs for w in (prog, *map(os.path.basename, args)))
    for prog, args, redirects, here in segs:
        if folder in (here, *here.parents):
            return True
        hits = {_hit(a, here, folder, tree=True) for a in args + redirects}
        if hits & {"name", "glob"} or (prog not in told and any(named in re.sub(r"[\\/]+", "/", a) for a in args)):
            return True
        left_out = any(a.startswith("--exclude") for a in args) and any(
            a.split("=")[-1].strip("./") == folder.parent.name.strip(".") for a in args)
        searches = prog == "rg" and any(a == "--search-zip" or re.match(r"^-[a-zA-Z]*z", a) for a in args)
        if not left_out and (_copies(prog, args, here, folder) or ("dir" in hits and (searches or (unpacks and _fans_out(segs))))):
            return True
    return False


def names(cmd, cwd, target):
    """True when a word of the command is the target, whole or after an option (--in=FILE, HEAD:FILE), or when code
    names it. The same file name in another folder is another file. In code, and where the folder or the words are
    only known when the command runs, the file name alone is enough."""
    target, cmd = Path(target), cmd.replace("\\\n", "")
    name = re.compile(re.escape(target.name) + r"(?![\w-])(?!\.sealed\b)", re.I)
    groups = [[b for w in words for b in _braces(w)] for words in _groups(cmd)]
    words = {w for group in groups for w in group}
    if not any(name.search(w) for w in (cmd, *words)):
        return False
    folders = [Path(cwd)]       # every folder the command may be in: a `cd` can fail, or hold for a part only
    for group in groups:
        if {"cd", "pushd"} & set(group) and len(folders) < 99:
            to = [w for w in group if w not in ("cd", "pushd") and not w.startswith("-")] or ["~"]
            folders += [Path(q) for d in folders for w in to for q in _paths(w, d)]
    code = [w for w in words if CODE.search(w)]
    joins = any(re.search(r"[\\/]|chdir|\b%s\b" % re.escape(target.parent.name), w) for w in code) and any(
        INTERPRETER.fullmatch(p) or p in RUNNERS or p.endswith("awk") for p in map(os.path.basename, words))
    unknown = joins or "<<" in cmd or "\\" in cmd or len(folders) > 99 or not _closed(cmd) or LATER & words or re.search(r"\$[\w({@*]|~[+-]", cmd)

    def holds(group):
        """The command is given a folder that holds the target, as in tar -C data/test -cf - labels.csv"""
        return group[0] == "find" or any(_hit(q, d, target) == "dir" for w in group for q in {w, re.sub(r"^-\w", "", w) or "-"} for d in folders)

    if LINKS.search(cmd) or (MOVES.search(cmd) and (unknown or code or any(map(holds, groups)))):
        return True             # the file may be reached under the name of another folder
    for group in groups:
        for w in group:
            if unknown or CODE.search(w):
                if _in_code(w, name, folders, target):
                    return True
                continue
            for m in name.finditer(w):
                if re.match(r"\.\w", w[m.end():]):
                    continue        # another file: test.csv.bak
                before = re.split(r"([=@:,#])", w[:m.start()])
                path = before[-1] + m.group()
                if any(_same(q, d, target) for q in {path, w[:m.end()], re.sub(r"^-\w", "", path)} for d in folders) \
                        or (_in_code(path, name, folders, target) and holds(group)):
                    return True
                if before[-2:-1] == [":"] and any(_same(path.lstrip("/"), d, target) for f in folders for d in (f, *f.parents)):
                    return True     # git reads HEAD:FILE and :/FILE from the top of the repository
    return bool(unknown) and _in_code(cmd, name, folders, target)


def _closed(cmd):
    """True when every quote in the command is closed."""
    try:
        shlex.split(cmd)
    except ValueError:
        return False
    return True


def _same(path, cwd, target):
    """True when the path is the target or a glob that matches it, also where the file system ignores case, and
    also where a * stands for folders too, as in a path given to git."""
    return _hit(path, cwd, target) in ("name", "glob") or fnmatch.fnmatchcase(str(target), os.path.normpath(os.path.join(cwd, path))) \
        or _hit(path.lower(), Path(str(cwd).lower()), Path(str(target).lower())) in ("name", "glob")


def _in_code(text, name, folders, target):
    """True when a piece of code names the target. Its path may be put together from parts, so the end of it is enough."""
    full = "/" + target.as_posix().replace(":", "").lstrip("/").lower()
    for n, m in enumerate(name.finditer(text)):
        if n > 500:
            return True         # too much to look at in time
        i = m.start()
        while i and m.start() - i < 4096 and text[i - 1] not in STOPS + GLUE:
            i -= 1
        path = text[i:m.end()]
        if i and text[i - 1] == "%":
            path = path[1:]             # the s of %s
        if i and text[i - 1] in GLUE and re.search(r"[\\/]", path):
            path = re.split(r"[\\/]+", path, maxsplit=1)[1]      # what comes before is only known when it runs
        if any(_same(path, d, target) for d in folders):
            return True
        end = os.path.normpath(re.sub(r"[\\/]+", "/", path)).replace("\\", "/").lower()
        if full.endswith(re.sub(r"^(\.{0,2}/)+", "", end)):
            return True
    return False


def reads(cmd, cwd, target):
    """True when the command names the target file, matches it with a glob, or reads a folder that holds it."""
    target = Path(target)
    segs = segments(cmd, cwd)
    fan_out = _fans_out(segs)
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
        if _copies(prog, args, here, target) or ("dir" in hits and fan_out and prog in NAMES_ONLY):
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


def fixed_part(path):
    """The part of a path above its first glob."""
    while GLOB_CHARS.search(path):
        path = os.path.dirname(path)
    return path


def names_in(pattern, cwd, folder):
    """The Glob tool: does its pattern point into the folder?"""
    return _hit(pattern, Path(cwd), Path(folder), tree=True) in ("name", "glob")


def named_paths(cmd, cwd):
    """Every folder a command names, so a run can be found when the agent works outside its folder."""
    out = {Path(cwd)}
    for _, args, redirects, here in segments(cmd, cwd):
        out.add(here)
        for tok in args + redirects:
            out.update(Path(fixed_part(p)) for p in _paths(tok, here))
    return out


def runs_below(top, depth=3, limit=2000):
    """Run folders under a folder, for a search or copy that starts above them."""
    found, todo, seen = [], [(Path(top), 0)], 0
    while todo and seen < limit:
        d, n = todo.pop()
        seen += 1
        if holds_run(d):
            found.append(d)
        if n < depth:
            try:
                todo += [(Path(e.path), n + 1) for e in os.scandir(d) if e.is_dir(follow_symlinks=False)
                         and not e.name.startswith(".") and e.name not in ("node_modules", "__pycache__", "venv")]
            except OSError:
                pass
    return found


# ---- clean-up commands ----

GONE = re.compile(r"(^|[\s/;])(rm|unlink|shred|mv|truncate)\b")


def sweeps(cmd, cwd, kept):
    """What clean-up commands reach of these paths, which are absolute. Yields (marks, paths, how to leave them out).
    The marks say which of their files go, as `git status` marks them: '?' git does not know them, '!' they are
    ignored, 'M' they are changed. None when they all go."""
    for text in dict.fromkeys((cmd, re.sub(r"\$\([^()]*\)|`[^`]*`", "$_", cmd))):      # git -C $(...) clean
        segs = segments(text, cwd)
        for prog, args, _, here in segs:
            sub, rest, here = _git(args, here) if prog == "git" else ("", args, here)
            if "$" in str(here):        # only known when it runs, such as $(git rev-parse --show-toplevel)
                here = repository(cwd) or Path(cwd)
            if sub == "clean":
                yield _git_clean(rest, here, kept)
            elif sub == "stash":
                yield _git_stash(rest, here, kept)
            elif sub in ("ls-files", "status") and _deletes([], segs):
                yield "M?!", _within(_positionals(rest), here, kept), "name the files to delete, without %s"
            elif prog == "find" and _deletes(args, segs):
                yield None, _found(args, here, kept), "add: -not -path '*/%s/*'"


def _deletes(args, segs):
    """True when what this `find` comes upon is deleted, by itself or by the command it hands the names to."""
    code = next((n for n, a in enumerate(args) if a.startswith(("-exec", "-ok"))), len(args))
    return "-delete" in args or any(GONE.search(a) for a in args[code:]) or any(
        (prog in ("xargs", "parallel") and any(GONE.search(a) for a in rest))
        or (prog in DELETERS and (not _positionals(rest) or any("$" in a for a in rest)))
        for prog, rest, *_ in segs)


def _git(args, here):
    """(subcommand, its arguments, the folder it works in), past the options of git itself."""
    rest = list(args)
    while rest and rest[0].startswith("-"):
        key, eq, value = rest.pop(0).partition("=")
        if not eq and rest and key in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
            value = rest.pop(0)
        if key in ("-C", "--work-tree"):
            here = Path(os.path.normpath(here / os.path.expanduser(value)))
    return (rest or [""])[0], rest[1:], here


def _is_option(word, name, least=3):
    """True when git takes this word for the long option: it accepts any beginning of one."""
    return len(word) > least and name.startswith(word)


def _git_clean(args, here, kept):
    marks, paths, spared, words = "?", [], [], iter(args)
    for a in words:
        key, eq, value = a.partition("=")
        if a == "--":
            paths += words
        elif _is_option(key, "--exclude"):
            spared.append(value if eq else next(words, ""))
        elif _is_option(a, "--dry-run"):
            return "", [], ""
        elif re.match(r"-\w", a):
            flags, e, value = a[1:].partition("e")
            if e:
                spared.append(value or next(words, ""))
            if "n" in flags:
                return "", [], ""
            marks = "?!" if "x" in flags else "!" if "X" in flags else marks
        elif not a.startswith("-"):
            paths.append(a)
    if marks == "!" or any(p.startswith("!") for p in spared):
        spared = []         # with -X, what -e names is deleted too
    top, names = repository(here) or here, {p.strip("/") for p in spared}

    def stays(path):
        parts = path.relative_to(top).parts if top in path.parents else path.parts[-1:]
        return any(fnmatch.fnmatchcase(p, n) for n in names for p in (*parts, *("/".join(parts[:k]) for k in range(2, len(parts) + 1))))
    kept = [k for k in _within(paths or ["."], here, kept) if not stays(k)]
    return marks, kept, "use git clean -fdx -e %s, or name the folder to clean"


def _git_stash(args, here, kept):
    if args and args[0] not in ("push", "save") and not args[0].startswith("-"):
        return "", [], ""       # pop, list, show ...
    marks, paths, words = "M", [], iter(args)
    for a in words:
        if a == "--":
            paths += words
        elif _is_option(a, "--message") or re.fullmatch(r"-[a-zA-Z]*m", a):
            next(words, "")
        elif _is_option(a, "--all", 2) or re.match(r"-[a-zA-Z]*a", a):
            marks = "M?!"
        elif _is_option(a, "--include-untracked") or re.match(r"-[a-zA-Z]*u", a):
            marks += "?"
        elif not a.startswith("-") and args[0] == "push" and a != "push":
            paths.append(a)
    kept = [k for k in kept if repository(k.parent) == repository(here)]
    return marks, _within(paths, here, kept) if paths else kept, "use git stash push -u -- . ':!%s'"


def repository(folder):
    """The top of the git repository that a folder lies in, or None."""
    folder = Path(os.path.realpath(folder))
    return next((d for d in (folder, *folder.parents) if (d / ".git").exists()), None)


def _within(paths, here, kept):
    """Which of the kept paths git reaches when it is given these paths. ':!x' and ':(exclude)x' leave x out."""
    out = [p for p in paths if re.match(r":[!^]|:\([a-z,]*exclude", p)]
    into = [p for p in paths if p not in out] or ["."]

    def reached(p, k):
        """A * of git stands for folders too."""
        return p[0] == ":" or "$" in p or _hit(p, here, k, tree=True) or (
            GLOB_CHARS.search(p) and any(fnmatch.fnmatchcase(str(f), os.path.normpath(os.path.join(here, p))) for f in (k, *k.rglob("*"))))
    return [k for k in kept if any(reached(p, k) for p in into)
            and not any(_hit(re.sub(r"^:([!^]|\([^)]*\))", "", p), here, k) for p in out)]


def _found(args, here, kept):
    """The files of these paths that a `find` comes upon, going by its names and its depth. Every other test is taken to be true."""
    at = next((n for n, a in enumerate(args) if a[:1] in ("-", "!", OPENED) and not re.fullmatch(r"-[HLP]|-O\d", a)), len(args))
    tops, tests = [a for a in args[:at] if not a.startswith("-")] or ["."], [*args[at:], "", ""]
    branches, spared, depth = [[]], [], 99
    for n, a in enumerate(tests):
        if a in ("-o", "-or", ","):
            branches.append([])
        elif a == "-maxdepth" and tests[n + 1].isdecimal():
            depth = int(tests[n + 1])
        elif re.fullmatch(r"-i?(name|path|wholename)", a):
            left_out = tests[n + 2] == "-prune" or tests[n - 1] in ("!", "-not")
            (spared if left_out else branches[-1]).append((a, tests[n + 1]))
            if tests[n + 2] == "-prune":
                branches[-1] = None
    wanted = [b for b in branches if b is not None]

    def fits(test, path):
        key, pattern = test
        if key.startswith("-i"):
            path, pattern = path.lower(), pattern.lower()
        return fnmatch.fnmatchcase(path.rsplit("/", 1)[-1] if key.endswith("e") and "whole" not in key else path, pattern)

    out = []
    for path in (f for k in kept for f in ([k] if k.is_file() else k.rglob("*")) if f.is_file()):
        for top in tops:
            base = here if "$" in top else Path(os.path.realpath(here / os.path.expanduser(fixed_part(top))))
            if base != path and base not in path.parents:
                continue
            parts = path.relative_to(base).parts
            steps = ["/".join([top, *parts[:n]]) for n in range(len(parts) + 1)]       # a folder takes its files along
            if not any(fits(t, s) for t in spared for s in steps) \
                    and any(not b or any(fits(t, s) for t in b for s in steps[:depth + 1]) for b in wanted):
                out.append(path)
    return out
