"""The lens lines and the recorded step shifts."""
from __future__ import annotations

import re

from .core import STATUS_LADDER, TEMPLATES, die, get_run, now

# every state can be opened with the lens; "stuck" is a stuck point at any state
LENS_STATES = ["S0", "S1", "G1", "G2", "S2", "S3", "S4", "S5", "S6", "D", "A", "R", "Decide",
               "S7", "S8", "G3", "S9", "S10", "stuck"]
# the author's words give +10, +20 and so on, and -10 when wrong; half and jump come from the URA document
STEP_RE = re.compile(r"^([+-][1-9]\d*0)%?$|^(half|jump)$")


def lens_on(run):
    return run.state.get("lens", "none") != "none"


def lens_done(run):
    """States that have a lens line or a written skip."""
    return {r["state"] for r in run.state.get("lens_log", [])}


def lens_required(run, status_idx):
    """States whose lens line must exist before a claim at this status. Others stay available."""
    need = ["S0", "S1"] + (["G1", "G2"] if run.gated else []) + ["S2", "S3", "S4", "S5", "S6", "S7", "S9"]
    if any(v["result"] == "fail" for v in run.state.get("verdicts", {}).values()):
        need += ["D", "A", "stuck"]
    elif any(a["step"] == "jump" for a in run.state.get("attempts", [])):
        need.append("stuck")    # a planned jump means the small steps were used up
    if status_idx >= STATUS_LADDER.index("independently_checked"):
        need.append("S8")
    return need


def lens_errors(run, status_idx):
    if not lens_on(run):
        return []
    done = lens_done(run)
    return ["no lens line for %s (burhan lens %s --passage ... --source ... --action ..., or --skip REASON%s)"
            % (s, s, "" if s != "stuck" else "; a stuck point cannot be skipped")
            for s in lens_required(run, status_idx) if s not in done]


def cmd_lens(args):
    run = get_run(args)
    if args.state == "stuck" and args.skip:
        die("a stuck point cannot be skipped: write its lens line before the stuck part becomes its own run")
    if not args.skip and not (args.passage and args.source and args.action):
        die("a lens line needs --passage, --source (translation and tafsir, fetched with a source tool) "
            "and --action (the one action it led to), or --skip REASON")
    if args.state == "stuck" and not args.at:
        die("say where the work is stuck: --at STATE")
    if not lens_on(run):    # the lens can be turned on at any state, e.g. the first time the work is stuck
        run.state["lens"] = "quranic"
        lp = run.root / "lens.md"
        if not lp.exists():
            lp.write_text((TEMPLATES / "lens_quranic.md").read_text())
        run.log("lens_enabled", lens="quranic")
        print("Quranic lens turned on for this run; from now on burhan check asks for its lines.")
    row = {"state": args.state, "at": args.at or "", "passage": args.passage or "", "source": args.source or "",
           "action": args.action or "", "skip": args.skip or "", "time": now()}
    run.state.setdefault("lens_log", []).append(row)
    run.save()
    run.log("lens", **row)
    label = "stuck at %s" % args.at if args.state == "stuck" else args.state
    with open(run.root / "lens.md", "a") as f:
        f.write("| %s | %s | %s | %s | %s |\n" % (label, "skipped" if args.skip else "recorded", row["passage"],
                                                 row["source"], row["action"] or "skip: " + row["skip"]))
    print("lens line recorded for %s" % label)


def cmd_adjust(args):
    run = get_run(args)
    if not STEP_RE.match(args.step):
        die("--step is a signed multiple of ten (+10, +20, -10, ...), or half, or jump. A step of 10 turns "
            "the thinking 36 degrees of a full 360; say in --change what shifted")
    row = {"id": "T%d" % (len(run.state.get("attempts", [])) + 1), "at": args.at, "change": args.change,
           "step": args.step, "gap_before": args.before or "", "gap_after": args.after or "",
           "why": args.why or "", "time": now()}
    run.state.setdefault("attempts", []).append(row)
    run.save()
    run.log("adjust", **row)
    print("%s recorded: %s at %s, step %s" % (row["id"], args.change, args.at, args.step))
    if args.step == "jump" and "stuck" not in lens_done(run):
        print("A jump means the small steps are used up: record the stuck point, burhan lens stuck --at %s ..."
              % args.at)


def register(sub):
    p = sub.add_parser("lens", help="record the lens line for a state, or for a stuck point (state 'stuck')")
    p.add_argument("state", choices=LENS_STATES)
    p.add_argument("--at", help="for stuck: the state where the work is stuck")
    p.add_argument("--passage")
    p.add_argument("--source", help="translation and tafsir, as fetched")
    p.add_argument("--action", help="the one action the lens led to")
    p.add_argument("--skip", help="why this state has no lens line")
    p.set_defaults(fn=cmd_lens)

    p = sub.add_parser("adjust", help="record a step shift in an approach, at any state")
    p.add_argument("--at", required=True, choices=LENS_STATES[:-1], help="the state where the shift is made")
    p.add_argument("--change", required=True, help="the one thing changed")
    p.add_argument("--step", required=True, help="+10, +20, -10, ... (10 = a 36-degree turn of your thinking), half or jump")
    p.add_argument("--before", help="gap before")
    p.add_argument("--after", help="gap after")
    p.add_argument("--why")
    p.set_defaults(fn=cmd_adjust)
