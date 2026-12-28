"""Entry points for agent hooks: session start, before a tool runs, and stop."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from . import guard
from .core import CHILD_DIR, LOCK, STATE_DIR, WRITE_TOOLS, Run, claim_status, find_root, holds_run, rules_file, sha256
from .sealed import _held_dir, _vault
from .lens import lens_done, lens_on
from .integrity import run_checks
from .status import next_step


def _lost(run, cmd, cwd):
    """(what a clean-up command would take of the run, how to leave it out), or None. That is the only copy of sealed
    data, or a record that git does not hold."""
    if not re.search(r"\b(git|find)\b", cmd):
        return None
    places = [run.root / rel for rel in run.state.get("sealed", {})]
    kept = [run.root / STATE_DIR, *(p for p in places if p.is_file())]
    spare = _vault(run) if len(kept) > len(places) else None        # every sealed file is in its place: the vault is a second copy
    for marks, paths, instead in guard.sweeps(cmd, cwd, kept):
        gone = [p for p in paths if spare not in p.parents and p.name != LOCK and (marks is None or _marked(p, marks, spare))]
        if gone:
            top = next(k for k in kept if k == gone[0] or k in gone[0].parents)
            return gone[0].relative_to(run.root).as_posix(), instead % (STATE_DIR if top == kept[0] else top.relative_to(run.root).as_posix())
    return None


def _marked(path, marks, spare):
    """True when a file of this path has one of these marks in `git status`, or when git cannot tell."""
    if not marks:
        return False
    try:
        r = subprocess.run(["git", "--no-optional-locks", "--literal-pathspecs", "status", "--porcelain", "-z", "--untracked-files=all",
                            "--ignored", "--", str(path)], cwd=path.parent, capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return True
    lines = [x for x in r.stdout.decode("utf-8", "replace").split("\0") if x and not x.endswith("/" + LOCK)
             and not (spare and "%s/%s/" % (STATE_DIR, spare.name) in x)]
    return r.returncode != 0 or any({"??": "?", "!!": "!"}.get(x[:2], "M") in marks for x in lines)


def _runs_in_play(data):
    """Every run a tool call can touch: the one it works in, those its paths point into, and those
    below a folder it searches. An agent working in a parent folder is held to the same rules."""
    cwd = Path(data.get("cwd") or os.getcwd())
    tool, ti = data.get("tool_name", ""), data.get("tool_input") or {}
    if tool == "Bash":
        places = guard.named_paths(ti.get("command", ""), cwd)
        tops = [p for p in places if p.is_dir()]
        if re.search(r"\bgit\b[^;&|]*\b(stash|clean)\b", ti.get("command", ""), re.S):      # it may reach the whole repository
            tops += filter(None, [guard.repository(cwd)])
    else:
        given = ti.get("file_path") or ti.get("notebook_path") or ti.get("path")
        if tool == "Glob":
            given = guard.fixed_part(os.path.join(given or ".", ti.get("pattern") or ""))
        places = {cwd, cwd / os.path.expanduser(given)} if given else {cwd}
        tops = [cwd / os.path.expanduser(ti.get("path") or ".")] if tool == "Grep" else []
    roots = {find_root(p) for p in places} - {None}
    for top in tops:
        if top not in roots:
            roots.update(d.resolve() for d in guard.runs_below(top))
    return cwd, sorted(roots)


def _deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": "Burhan: " + reason}}))
    return 0


def _pre_tool(data):
    tool, ti = data.get("tool_name", ""), dict(data.get("tool_input") or {})
    if tool == "Bash" and guard.records_approval(ti.get("command", ""), data.get("cwd") or os.getcwd()):
        return _deny("only a person can record this decision. Show the person what to look at and ask them to run "
                     "`burhan review approve ...` or `burhan review reject ...` in their own terminal.")
    cwd, roots = _runs_in_play(data)
    if tool == "Bash":
        ti["command"] = guard.without_text(ti.get("command", ""))
    # the parents and the children of these runs: code can name their vault, and a copy can take it along
    near = {p for r in roots for p in [*filter(holds_run, r.parents), *guard.runs_below(r / CHILD_DIR, depth=12)]} - set(roots)
    for root in [*roots, *sorted(near)]:
        try:
            reason = _refusal(Run(root), cwd, tool, ti, root in near)
        except (OSError, ValueError) as e:
            # the state cannot tell what is sealed, so what lies in .burhan stays shut; other work goes on
            reason = STATE_DIR in json.dumps(data.get("tool_input") or {}) and (
                "the state of the run in %s cannot be read (%s), so nothing in %s may be opened or changed. "
                "A person has to repair it or bring back a copy." % (root, e, STATE_DIR))
        if reason:
            return _deny(reason)
    return 0


def _refusal(run, cwd, tool, ti, near=False):
    """Why this tool call may not go ahead in this run, or None. No path of a call leads to a `near` run, so only
    its closed data is guarded: its files may have the same names as those of the run at work."""
    st = run.state
    sealed, fz, opened = st.get("sealed", {}), st.get("freeze"), bool(st.get("evals"))
    sealed_msg = ("%s is sealed held-out data. It opens once, through `burhan eval` "
                  "after `burhan freeze`. Looking at it earlier would let the result shape the test.")
    vault_msg = ("sealed data lies in .burhan/vault, and in .burhan/held during a rehearsal. Nobody lists, reads or copies it "
                 "before `burhan eval` opens it. To copy the run, name the files you need or leave .burhan out "
                 "(rsync --exclude .burhan).")
    broad_msg = " This command or search would read it along with other files: name the files or folder you need."
    text_msg = (" If the name is only part of a text here, write that text in a command of its own: echo, git commit -m, burhan, or "
                "a here-document that goes into a file.")
    clean_msg = ("this clean-up would take %s along. Before the evaluation the only copy of the sealed data lies in .burhan/vault, which "
                 "is never in git, and git holds no more of the run's record than was committed. Leave it out: %s.")
    own_msg = "the run state is written only by the burhan CLI."
    frozen_msg = ("%s is frozen. If it must change, log the deviation first: "
                  "burhan amend %s --reason '...'. The claim will have to report it.")
    frozen = [f for f, m in (fz["files"] if fz else {}).items() if not m.get("unlocked")]
    record = run.root / STATE_DIR
    closed = [_vault(run), _held_dir(run)] if st.get("vault") and not opened else []
    if tool == "Bash":
        cmd = ti.get("command", "")
        if guard.plain_kit_command(cmd):
            return None
        for rel in () if near else sealed:
            if not opened and guard.names(cmd, cwd, run.root / rel):
                return sealed_msg % rel + text_msg
            if not opened and os.path.lexists(run.root / rel) and guard.reads(cmd, cwd, run.root / rel):
                return sealed_msg % rel + broad_msg
            if guard.writes(cmd, cwd, run.root / rel):
                return "%s is sealed data and must stay as it was sealed." % rel
        if any(guard.opens_folder(cmd, cwd, folder) for folder in closed):
            return vault_msg
        lost = _lost(run, cmd, cwd)
        if lost:
            return clean_msg % lost
        if near:
            return None
        if guard.reads(cmd, cwd, record / "held" / "x") and _held_dir(run).is_dir():
            return "sealed data is set aside while a rehearsal runs."
        if guard.writes(cmd, cwd, record, tree=True) \
                or (STATE_DIR + "/" in cmd and re.search(r"\bpython[\d.]*\b.*(write|unlink|remove|rename|['\"][wa]b?\+?['\"])", cmd, re.S)):
            return own_msg
        for f in frozen:
            if guard.writes(cmd, cwd, run.root / f):
                return frozen_msg % (f, f)
        return None
    if tool == "Glob":
        pattern = os.path.join(ti.get("path") or ".", ti.get("pattern") or "")
        return vault_msg if any(guard.names_in(pattern, cwd, folder) for folder in closed) else None
    if tool == "Grep":
        if any(guard.names_in(ti.get("path") or ".", cwd, folder) for folder in closed):
            return vault_msg
        for rel in sealed:
            if not opened and os.path.lexists(run.root / rel) and guard.search_reads(ti, cwd, run.root / rel):
                return sealed_msg % rel + broad_msg
        return None
    path = ti.get("file_path") or ti.get("notebook_path") or ti.get("path") or ""
    rel = run.rel(cwd / os.path.expanduser(path)) if path else None
    if not rel:
        return None
    if rel in sealed and (not opened or tool in WRITE_TOOLS):
        return sealed_msg % rel
    if any((run.root / rel).is_relative_to(folder) for folder in closed) and tool not in WRITE_TOOLS:
        return vault_msg
    if rel.startswith(STATE_DIR + "/held/"):
        return "sealed data is set aside while a rehearsal runs."
    if tool in WRITE_TOOLS:
        if rel.startswith(STATE_DIR + "/"):
            return own_msg
        if rel in frozen:
            return frozen_msg % (rel, rel)
    return None


def hook(kind):
    try:
        data = json.loads(sys.stdin.buffer.read())      # bytes: hosts send UTF-8, whatever this console uses
    except Exception:
        return 0
    if kind == "pre-tool":
        return _pre_tool(data)
    root = find_root(data.get("cwd"))
    if not root:
        return 0
    try:
        run = Run(root)
    except Exception:
        return 0
    st = run.state

    if kind == "session-start":
        rules = rules_file(run)
        print("This folder holds a Burhan research run. Its rules are in %s. Run state: type=%s, mode=%s, "
              "card %s, %d evaluation(s), verdicts: %s. Next step: %s"
              % (rules, st["type"], st["mode"], "frozen" if st.get("freeze") else "not frozen", len(st.get("evals", [])),
                 ", ".join("%s=%s" % kv for kv in sorted((t, v["result"]) for t, v in st.get("verdicts", {}).items())) or "none",
                 next_step(run)))
        if lens_on(run):
            when = ("Open every state with its question in lens.md and record it with burhan lens STATE" if run.legacy else
                    "It opens the root question (S0 or S1) and each gate, with the questions in lens.md: burhan lens STATE. "
                    "Child questions do not repeat it")
            print("Lens: %s. %s; when stuck at any state, burhan lens stuck --at STATE before recursing. Fetch the "
                  "text with a source tool, never from memory. burhan check asks for these lines before a claim. "
                  "Lines so far: %s" % (st["lens"], when, ", ".join(sorted(lens_done(run))) or "none"))
        return 0

    if kind == "stop":
        if data.get("stop_hook_active"):
            return 0
        cp = root / "claim.md"
        status = claim_status(cp.read_text(encoding="utf-8", errors="replace")) if cp.is_file() else "draft"
        if status == "draft":
            return 0
        errors, _ = run_checks(run)
        if not errors:
            return 0
        marker = root / STATE_DIR / "stop_marker"
        sig = sha256(cp) + ":%d" % len(errors)
        if marker.is_file() and marker.read_text(encoding="utf-8") == sig:
            return 0
        marker.write_text(sig, encoding="utf-8")
        print("burhan: claim.md %s fails %d check(s):\n- %s\n"
              "Fix them, or set 'Status: draft' and say plainly what is not yet shown."
              % ("is marked above draft but" if status else "has no Status line that can be read, and it", len(errors), "\n- ".join(errors[:10])), file=sys.stderr)
        return 2
    return 0


def register(sub):
    p = sub.add_parser("hook", help="entry point for agent hooks (reads JSON on stdin)")
    p.add_argument("kind", choices=["pre-tool", "stop", "session-start"])
    p.set_defaults(fn=None)
