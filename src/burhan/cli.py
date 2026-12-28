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
import difflib
import json
import re
import sys
from pathlib import Path

from . import __version__, checkpoint, contract, gates, graph, hooks, integrity, ledger, lens, recurse, review, sealed, stats, status
from .core import (RULES_HEADING, STATE_DIR, TEMPLATES, TYPES, FolderLock, Run, counted_evaluations, die, lost_evaluations,
                   now)

MODULES = (status, gates, lens, sealed, integrity, ledger, graph, stats, review, contract, recurse, checkpoint, hooks)
TYPE_HINTS = {
    "empirical": "Empirical: S compares against the strongest baseline AND the control that differs only in the claimed factor. K is measured where the mechanism acts. M names a number the change should leave alone.",
    "analysis": "Data analysis: the analysis plan is a frozen file. S and K are stated on held-out data. M names a quantity your method should not change (a placebo outcome, an untouched subgroup).",
    "build": "Engineering: S is a benchmark target against the best existing tool. K is the failure you would accept as proof the design is wrong. M is a behaviour that must not regress.",
    "math": "Mathematics: S is the statement proved, with how the proof is checked (formal checker, or an independent re-derivation). K is a counterexample search over small cases, run by code.",
    "review": "Literature review: the search protocol and inclusion rules are frozen files. S is the question answered with the evidence grade. K is the finding that would overturn your conclusion.",
}


def cmd_init(args):
    given = contract.read(args.source) if args.source else None     # before anything is written
    root = Path(args.dir or ".").resolve()
    root.mkdir(parents=True, exist_ok=True)
    sd = root / STATE_DIR
    if (sd / "state.json").exists():
        die("a run already exists in %s" % root)
    lost = lost_evaluations(counted_evaluations(root), 0)
    if lost:
        die(lost)
    sd.mkdir(exist_ok=True)
    state = {"version": __version__, "schema": 3, "created": now(), "type": args.type, "mode": args.mode,
             "lens": args.lens, "gates": {}, "loops": 0, "sealed": {}, "assumptions": [],
             "deviations": [], "sources": [], "evals": [], "verdicts": {}}
    if args.review:
        state["settings"] = {"review": args.review}
    (sd / "state.json").write_text(json.dumps(state, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    made = []
    card = (TEMPLATES / "card.md").read_text(encoding="utf-8")
    card = card.replace("@TYPE@", args.type).replace("@MODE@", args.mode).replace("@HINT@", TYPE_HINTS[args.type])
    if given:
        card = contract.prefill(card, given[1])
    files = {"card.md": card, "novelty.md": (TEMPLATES / "novelty.md").read_text(encoding="utf-8"),
             "claim.md": (TEMPLATES / "claim.md").read_text(encoding="utf-8"), "evidence.json": "{}\n"}
    if args.lens != "none":
        files["lens.md"] = (TEMPLATES / ("lens_%s.md" % args.lens)).read_text(encoding="utf-8")
    project = root / "AGENTS.md"
    has_own = project.exists() and RULES_HEADING not in project.read_text(encoding="utf-8", errors="replace")
    files["AGENTS.burhan.md" if has_own else "AGENTS.md"] = (TEMPLATES / "AGENTS.md").read_text(encoding="utf-8")
    for name, content in files.items():
        if not (root / name).exists():
            (root / name).write_text(content, encoding="utf-8")
            made.append(name)
    if has_own and "AGENTS.burhan.md" not in project.read_text(encoding="utf-8", errors="replace"):
        with open(project, "a", encoding="utf-8") as f:
            f.write("\nThis folder holds a Burhan research run. Its rules are in AGENTS.burhan.md: read them first.\n")
        made.append("a line in AGENTS.md that points to AGENTS.burhan.md")
    run = Run(root)
    run.log("init", type=args.type, mode=args.mode, lens=args.lens)
    print("Run started in %s" % root)
    print("Created: " + ", ".join(made))
    if given:
        run.resume()
        entry, _ = contract.keep(run, *given, args.source)
        print("%s is stored as reported material, %s." % (entry["id"], "and its question is on the card" if "card.md" in made
                                                          else "but card.md was already here and was not changed"))
    if args.lens == "quranic":
        print("The Quranic lens is on: the root question, each gate and every stuck point open with a question and a passage. To run without it, start with: "
              "burhan init --lens none")
    print("Next: fill card.md, log searches in novelty.md, then: burhan gate g1 --verdict ...")


def register(sub):
    p = sub.add_parser("init", help="start a run in this folder")
    p.add_argument("dir", nargs="?")
    p.add_argument("--type", choices=sorted(TYPES), default="empirical")
    p.add_argument("--mode", choices=["full", "light", "pilot", "validation"], default="full")
    p.add_argument("--lens", choices=["none"] + sorted(f.stem[5:] for f in TEMPLATES.glob("lens_*.md")), default="quranic",
                   help="the lens is on by default; --lens none turns it off")
    p.add_argument("--from", dest="source", metavar="FILE", help="start with the question of a handoff (docs/evidence-v1.md)")
    p.add_argument("--review", choices=["gates"], help="a person must approve g1, g2, g3 and the claim")
    p.set_defaults(fn=cmd_init)


def closest(word, known):
    near = difflib.get_close_matches(word, known, n=1, cutoff=0.5)
    return ". Did you mean '%s'?" % near[0] if near else ""


class Parser(argparse.ArgumentParser):
    """Errors in one line, with the closest thing that does exist."""

    def error(self, message):
        m = re.match(r"argument (.*?): invalid choice: '(.*?)' \(choose from (.*)\)$", message)
        if m:
            known = [w.strip(" '") for w in m.group(3).split(",")]
            message = "'%s' is not a known %s%s (one of: %s)" % (m.group(2), m.group(1), closest(m.group(2), known), ", ".join(known))
        die("%s\n        see: %s --help" % (message, self.prog), 2)


def join_negative_values(argv, parser):
    """argparse reads `--a -1,2` as two options. Join a value that starts with a minus sign to its option."""
    out, takes_value = [], {o for a in parser._actions if a.option_strings and a.nargs is None for o in a.option_strings}
    for i, word in enumerate(argv):
        if word == "--":
            return out + argv[i:]
        if out and out[-1] in takes_value and re.match(r"-[^-]", word) and word not in parser._option_string_actions:
            out[-1] += "=" + word
        else:
            out.append(word)
    return out


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):      # a Windows console may not have every character of a question or a verse
            stream.reconfigure(errors="backslashreplace")
    ap = Parser(prog="burhan", description="A research kit that will not claim what it has not proved.")
    ap.add_argument("--version", action="version", version="burhan " + __version__)
    sub = ap.add_subparsers(dest="command")
    register(sub)
    for module in MODULES:
        module.register(sub)

    for sp in sub.choices.values():
        sp.add_argument("--dir", help=argparse.SUPPRESS) if sp.prog.split()[-1] != "init" else None

    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and not argv[0].startswith("-"):
        if argv[0] not in sub.choices:
            die("'%s' is not a command%s (see: burhan --help)" % (argv[0], closest(argv[0], sub.choices)), 2)
        argv = argv[:1] + join_negative_values(argv[1:], sub.choices[argv[0]])
    args, extra = ap.parse_known_args(argv)
    if extra:
        cmd = sub.choices.get(args.command, ap)
        known = [o for o in cmd._option_string_actions if o.startswith("--")]
        die("%s does not take '%s'%s\n        see: %s --help"
            % (cmd.prog, extra[0], closest(extra[0].split("=")[0], known) if extra[0].startswith("-") else "", cmd.prog), 2)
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
    except KeyboardInterrupt:
        die("stopped", 130)
    except UnicodeDecodeError as e:
        die("a text file of this run is not saved as UTF-8 (byte %d cannot be read). Save it as UTF-8 in your editor" % e.start)
    except OSError as e:
        die("%s%s" % (e.strerror or e, ": %s" % e.filename if e.filename else ""))
    finally:
        FolderLock.drop_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
