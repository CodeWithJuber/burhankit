"""Burhan command line. Standard library only. Tested on Python 3.11 and 3.13.

A run lives in one folder:

  card.md        the problem card, frozen before any test data is opened
  novelty.md     the search log behind gate G1
  evidence.json  the ledger every claimed number is read from
  claim.md       the claim, with {{E1}} placeholders instead of typed numbers
  .burhan/       machine state and logs, written only by this tool

Each module below holds one part of the work and registers its own commands.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, contract, gates, hooks, integrity, ledger, lens, review, sealed, stats, status
from .core import STATE_DIR, TEMPLATES, TYPES, Run, die, now

MODULES = (status, gates, lens, sealed, integrity, ledger, stats, hooks,
           review,
           contract)
TYPE_HINTS = {
    "empirical": "Empirical: S compares against the strongest baseline AND the control that differs only in the claimed factor. K is measured where the mechanism acts. M names a number the change should leave alone.",
    "analysis": "Data analysis: the analysis plan is a frozen file. S and K are stated on held-out data. M names a quantity your method should not change (a placebo outcome, an untouched subgroup).",
    "build": "Engineering: S is a benchmark target against the best existing tool. K is the failure you would accept as proof the design is wrong. M is a behaviour that must not regress.",
    "math": "Mathematics: S is the statement proved, with how the proof is checked (formal checker, or an independent re-derivation). K is a counterexample search over small cases, run by code.",
    "review": "Literature review: the search protocol and inclusion rules are frozen files. S is the question answered with the evidence grade. K is the finding that would overturn your conclusion.",
}


def cmd_init(args):
    root = Path(args.dir or ".").resolve()
    root.mkdir(parents=True, exist_ok=True)
    sd = root / STATE_DIR
    if (sd / "state.json").exists():
        die("a run already exists in %s" % root)
    sd.mkdir(exist_ok=True)
    state = {"version": __version__, "created": now(), "type": args.type, "mode": args.mode,
             "lens": args.lens, "gates": {}, "loops": 0, "sealed": {}, "assumptions": [],
             "deviations": [], "sources": [], "evals": [], "verdicts": {}}
    (sd / "state.json").write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
    made = []
    card = (TEMPLATES / "card.md").read_text()
    card = card.replace("@TYPE@", args.type).replace("@MODE@", args.mode).replace("@HINT@", TYPE_HINTS[args.type])
    files = {"card.md": card, "novelty.md": (TEMPLATES / "novelty.md").read_text(),
             "claim.md": (TEMPLATES / "claim.md").read_text(), "evidence.json": "{}\n"}
    if args.lens != "none":
        files["lens.md"] = (TEMPLATES / ("lens_%s.md" % args.lens)).read_text()
    rules = (TEMPLATES / "AGENTS.md").read_text()
    files["AGENTS.burhan.md" if (root / "AGENTS.md").exists() else "AGENTS.md"] = rules
    for name, content in files.items():
        if not (root / name).exists():
            (root / name).write_text(content)
            made.append(name)
    run = Run(root)
    run.log("init", type=args.type, mode=args.mode, lens=args.lens)
    print("Run started in %s" % root)
    print("Created: " + ", ".join(made))
    print("Next: fill card.md, log searches in novelty.md, then: burhan gate g1 --verdict ...")


def register(sub):
    p = sub.add_parser("init", help="start a run in this folder")
    p.add_argument("dir", nargs="?")
    p.add_argument("--type", choices=sorted(TYPES), default="empirical")
    p.add_argument("--mode", choices=["full", "light", "pilot", "validation"], default="full")
    p.add_argument("--lens", choices=["none"] + sorted(f.stem[5:] for f in TEMPLATES.glob("lens_*.md")), default="quranic",
                   help="the lens is on by default; --lens none turns it off")
    p.set_defaults(fn=cmd_init)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="burhan", description="A research kit that will not claim what it has not proved.")
    ap.add_argument("--version", action="version", version="burhan " + __version__)
    sub = ap.add_subparsers(dest="command")
    register(sub)
    for module in MODULES:
        module.register(sub)

    for sp in sub.choices.values():
        sp.add_argument("--dir", help=argparse.SUPPRESS) if sp.prog.split()[-1] != "init" else None

    argv = list(sys.argv[1:] if argv is None else argv)
    # an expression may start with a minus sign; argparse would read it as a flag
    for i, a in enumerate(argv[:-1]):
        if a == "--":
            break
        if a == "--expr" and argv[i + 1].startswith("-"):
            argv[i:i + 2] = ["--expr=" + argv[i + 1]]
            break
    args = ap.parse_args(argv)
    if not args.command:
        ap.print_help()
        return 0
    if args.command == "hook":
        return hooks.hook(args.kind)
    try:
        args.fn(args)
    except BrokenPipeError:  # output was piped into something that stopped reading
        try:
            sys.stdout.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
