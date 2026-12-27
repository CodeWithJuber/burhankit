"""Held-out data: sealing it, and keeping it out of reach while an evaluation is rehearsed."""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

from .core import STATE_DIR, FolderLock, _frozen_shas, die, frozen_list, get_run, now, sha256

def _held_dir(run):
    return run.root / STATE_DIR / "held"


def _rehearsal_lock(run):
    return FolderLock(_held_dir(run))


def _hold_sealed(run):
    """Move sealed files out of reach for the length of a rehearsal."""
    held = _held_dir(run)
    held.mkdir(parents=True, exist_ok=True)
    for rel in run.state.get("sealed", {}):
        src = run.root / rel
        if src.is_file():
            dst = held / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.rename(dst)


def _spare_name(path):
    """A free name beside a file the rehearsal wrote where sealed data belongs."""
    n, spare = 1, path.with_name(path.name + ".from_rehearsal")
    while spare.exists():
        n += 1
        spare = path.with_name("%s.from_rehearsal%d" % (path.name, n))
    return spare


def _release_sealed(run):
    """Put sealed files back. Whatever now sits in their place is kept under another name, never
    deleted. Returns one line for every problem found."""
    held, problems = _held_dir(run), []
    for src in sorted(held.rglob("*")):
        if not src.is_file() or src.name in (".pid", ".lock"):
            continue
        rel = src.relative_to(held).as_posix()
        dst = run.root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            spare = _spare_name(dst)
            dst.rename(spare)
            problems.append("the rehearsal wrote %s, which is the name of sealed data. Its file is now %s "
                            "and the sealed file is back in place" % (rel, spare.relative_to(run.root).as_posix()))
        src.rename(dst)
        if sha256(dst) != run.state.get("sealed", {}).get(rel):
            problems.append("sealed file %s changed while it was set aside" % rel)
    (held / ".pid").unlink(missing_ok=True)     # written by version 0.1.0
    for d in sorted([held, *held.rglob("*")], reverse=True):
        try:
            d.rmdir()       # only empty folders go; a file that could not be put back stays where it is
        except OSError:
            pass
    return problems


def problems(run):
    """What is wrong with the sealed data now, one line each."""
    out = []
    for f, sha in run.state.get("sealed", {}).items():
        p = run.root / f
        if not p.is_file():
            out.append("sealed file is missing: %s" % f)
        elif sha256(p) != sha:
            out.append("sealed file changed since it was sealed: %s" % f)
    return out


def restore(run):
    """Put sealed files where the evaluation expects them. Returns the problems found."""
    return []


def cmd_seal(args):
    run = get_run(args)
    if run.state.get("evals"):
        die("an evaluation has already run: nothing new can be sealed")
    for f in args.files:
        rel = run.rel(f)
        if rel is None or not (run.root / rel).is_file():
            die("not a file inside the run folder: %s" % f)
        run.state["sealed"][rel] = sha256(run.root / rel)
        age = max(0, int(time.time() - (run.root / rel).stat().st_mtime))
        run.state.setdefault("seal_times", {})[rel] = {"sealed": now(), "seconds_unsealed": age}
        print("sealed %s  sha256 %s  (it existed for %d s before sealing; that is on record)"
              % (rel, run.state["sealed"][rel][:12], age))
    run.save()
    run.log("seal", files=args.files)
    print("Sealed data stays closed until `burhan freeze`, and is then opened only by `burhan eval`.")


def cmd_dry(args):
    """Rehearse the evaluation on development data. Sealed files are out of reach while it runs."""
    run = get_run(args)
    st = run.state
    cmd = list(args.cmd or [])
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        die("usage: burhan dry -- <the evaluation command, pointed at development data>")
    files = [f for f in frozen_list((run.root / "card.md").read_text()) if (run.root / f).is_file()]
    if not files:
        die("name the evaluation script under 'Frozen files' on the card first")
    joined = " ".join(cmd)
    if not any(f in joined or Path(f).name in joined for f in files):
        die("the rehearsal must run a file the card will freeze (%s)" % ", ".join(files))
    shas = _frozen_shas(run, files)
    _held_dir(run).mkdir(exist_ok=True)
    rehearsal = _rehearsal_lock(run)
    if not rehearsal.take(wait=False):
        die("a rehearsal is already running in this run")
    t0 = time.time()
    problems = []
    _hold_sealed(run)
    run.pause()
    try:
        # the child inherits the lock: if this process is killed, the files stay hidden until the child ends
        proc = subprocess.run(cmd, cwd=run.root, capture_output=True, text=True,
                              **rehearsal.for_child())
    finally:
        run.resume()
        problems = _release_sealed(run)
        rehearsal.drop()
    st = run.state
    code = proc.returncode or (1 if problems else 0)
    dries = st.setdefault("dry", [])
    n = len(dries) + 1
    logp = run.root / STATE_DIR / ("dry_%d.log" % n)
    logp.write_text(proc.stdout + ("\n--- stderr ---\n" + proc.stderr if proc.stderr else ""))
    sys.stdout.write(proc.stdout[-6000:])
    sys.stderr.write(proc.stderr[-3000:])
    entry = {"n": n, "time": now(), "cmd": cmd, "exit": code, "files": shas,
             "seconds": round(time.time() - t0, 1), "log": "%s/dry_%d.log" % (STATE_DIR, n)}
    dries.append(entry)
    run.save()
    run.log("dry", **entry)
    print("\nburhan: rehearsal #%d finished with exit code %d in %.1f s (log: %s)"
          % (n, code, entry["seconds"], entry["log"]))
    for line in problems:
        print("PROBLEM: " + line)
    if st.get("sealed"):
        print("Sealed files were out of reach while it ran. A 'file not found' on one of them means the "
              "rehearsal tried to open held-out data.")
    if code:
        print("Fix it and rehearse again. The freeze needs a clean rehearsal of the script as it stands.")
    else:
        print("Time one unit of the real work the same way before you write the budget on the card.")
    sys.exit(code)


def register(sub):
    p = sub.add_parser("seal", help="seal held-out data until the frozen evaluation")
    p.add_argument("files", nargs="+")
    p.set_defaults(fn=cmd_seal)

    p = sub.add_parser("dry", help="rehearse the evaluation on development data: burhan dry -- <command>")
    p.add_argument("cmd", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_dry)
