"""Entry points for agent hooks: session start, before a tool runs, and stop."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from . import guard
from .core import STATE_DIR, WRITE_TOOLS, Run, claim_status, find_root, sha256
from .sealed import _held_dir
from .lens import lens_done, lens_on
from .integrity import run_checks
from .status import next_step

def _mentions(cmd, rel):
    name = Path(rel).name
    return rel in cmd or re.search(r"(?<![\w.-])%s(?![\w-])" % re.escape(name), cmd) is not None


def _runs_in_play(data):
    """Every run a tool call can touch: the one it works in, those its paths point into, and those
    below a folder it searches. An agent working in a parent folder is held to the same rules."""
    cwd = Path(data.get("cwd") or os.getcwd())
    tool, ti = data.get("tool_name", ""), data.get("tool_input") or {}
    if tool == "Bash":
        places = guard.named_paths(ti.get("command", ""), cwd)
        tops = [p for p in places if p.is_dir()]
    else:
        given = ti.get("file_path") or ti.get("notebook_path") or ti.get("path")
        places = {cwd, cwd / os.path.expanduser(given)} if given else {cwd}
        tops = [cwd / os.path.expanduser(ti.get("path") or ".")] if tool == "Grep" else []
    roots = {find_root(p) for p in places} - {None}
    for top in tops:
        if top not in roots:
            roots.update(d.resolve() for d in guard.runs_below(top, STATE_DIR))
    return cwd, sorted(roots)


def _deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": "Burhan: " + reason}}))
    return 0


def _pre_tool(data):
    cwd, roots = _runs_in_play(data)
    for root in roots:
        try:
            reason = _refusal(Run(root), cwd, data.get("tool_name", ""), data.get("tool_input") or {})
        except (OSError, ValueError):
            continue
        if reason:
            return _deny(reason)
    return 0


def _refusal(run, cwd, tool, ti):
    """Why this tool call may not go ahead in this run, or None."""
    st = run.state
    sealed, fz, opened = st.get("sealed", {}), st.get("freeze"), bool(st.get("evals"))
    sealed_msg = ("%s is sealed held-out data. It opens once, through `burhan eval -- <frozen evaluation>` "
                  "after `burhan freeze`. Looking at it earlier would let the result shape the test.")
    broad_msg = " This command or search would read it along with other files: name the files or folder you need."
    own_msg = "the run state is written only by the burhan CLI."
    frozen_msg = ("%s is frozen. If it must change, log the deviation first: "
                  "burhan amend %s --reason '...'. The claim will have to report it.")
    frozen = [f for f, m in (fz["files"] if fz else {}).items() if not m.get("unlocked")]
    record = run.root / STATE_DIR
    if tool == "Bash":
        cmd = ti.get("command", "")
        if guard.plain_kit_command(cmd):
            return None
        for rel in sealed:
            if not opened and _mentions(cmd, rel):
                return sealed_msg % rel
            if not opened and guard.reads(cmd, cwd, run.root / rel):
                return sealed_msg % rel + broad_msg
            if guard.writes(cmd, cwd, run.root / rel):
                return "%s is sealed data and must stay as it was sealed." % rel
        if guard.reads(cmd, cwd, record / "held" / "x") and _held_dir(run).is_dir():
            return "sealed data is set aside while a rehearsal runs."
        if guard.writes(cmd, cwd, record, tree=True) \
                or (STATE_DIR + "/" in cmd and re.search(r"\bpython[\d.]*\b.*(write|unlink|remove|rename|['\"][wa]b?\+?['\"])", cmd, re.S)):
            return own_msg
        for f in frozen:
            if guard.writes(cmd, cwd, run.root / f):
                return frozen_msg % (f, f)
        return None
    if tool == "Grep":
        for rel in sealed:
            if not opened and guard.search_reads(ti, cwd, run.root / rel):
                return sealed_msg % rel + broad_msg
        return None
    path = ti.get("file_path") or ti.get("notebook_path") or ""
    rel = run.rel(cwd / os.path.expanduser(path)) if path else None
    if not rel:
        return None
    if rel in sealed and (not opened or tool in WRITE_TOOLS):
        return sealed_msg % rel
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
        data = json.load(sys.stdin)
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
        print("This folder holds a Burhan research run. Its rules are in AGENTS.md. Run state: type=%s, mode=%s, "
              "card %s, %d evaluation(s), verdicts: %s. Next step: %s"
              % (st["type"], st["mode"], "frozen" if st.get("freeze") else "not frozen", len(st.get("evals", [])),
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
        if not cp.is_file() or claim_status(cp.read_text()) in (None, "draft"):
            return 0
        errors, _ = run_checks(run)
        if not errors:
            return 0
        marker = root / STATE_DIR / "stop_marker"
        sig = sha256(cp) + ":%d" % len(errors)
        if marker.is_file() and marker.read_text() == sig:
            return 0
        marker.write_text(sig)
        print("burhan: claim.md is marked above draft but fails %d check(s):\n- %s\n"
              "Fix them, or set 'Status: draft' and say plainly what is not yet shown."
              % (len(errors), "\n- ".join(errors[:10])), file=sys.stderr)
        return 2
    return 0


def register(sub):
    p = sub.add_parser("hook", help="entry point for agent hooks (reads JSON on stdin)")
    p.add_argument("kind", choices=["pre-tool", "stop", "session-start"])
    p.set_defaults(fn=None)
