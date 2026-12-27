"""Where a run stands and what comes next."""
from __future__ import annotations


from .core import claim_status, get_run
from .lens import lens_done, lens_on
from .integrity import _needs_rehearsal, run_checks

def cmd_status(args):
    run = get_run(args)
    st = run.state
    print("Burhan run: %s   type=%s mode=%s lens=%s" % (run.root, st["type"], st["mode"], st["lens"]))
    for g in ("g1", "g2", "g3"):
        r = st["gates"].get(g)
        extra = ""
        if r and g == "g1":
            extra = " (%s%s, %d searches)" % (r["verdict"], ", provisional" if r.get("provisional") else "", r["rows"])
        if r and g == "g2":
            extra = " (score %d)" % r["total"]
        print("  gate %s: %s%s" % (g.upper(), r["result"] if r else "not run", extra))
    print("  returns to problem choice: %d of 5" % st.get("loops", 0))
    fz = st.get("freeze")
    print("  card: %s" % ("frozen %s, tests %s" % (fz["time"], ", ".join(fz["tests"])) if fz else "not frozen"))
    print("  sealed files: %s" % (", ".join(st["sealed"]) or "none"))
    print("  evaluations run: %d" % len(st.get("evals", [])))
    for tid, v in sorted(st.get("verdicts", {}).items()):
        print("  verdict %s: %s" % (tid, v["result"].upper()))
    opens = [a for a in st.get("assumptions", []) if a["status"] == "open"]
    print("  open assumptions: %s" % (", ".join(a["id"] for a in opens) or "none"))
    print("  deviations: %s" % (", ".join(d["id"] for d in st.get("deviations", [])) or "none"))
    if lens_on(run):
        print("  lens lines: %s" % (", ".join(sorted(lens_done(run))) or "none"))
    print("  step shifts: %s" % (", ".join("%s %s at %s" % (a["id"], a["step"], a["at"])
                                          for a in st.get("attempts", [])) or "none"))
    ver = st.get("verification")
    print("  verification: %s" % ("%s by %s (independent: %s)" % (ver["result"], ver["by"], ver["independent"]) if ver else "none"))
    cp = run.root / "claim.md"
    print("  claim status: %s" % (claim_status(cp.read_text()) if cp.is_file() else "no claim.md"))
    print("Next: " + next_step(run))


def next_step(run):
    st = run.state
    if run.gated and st["gates"].get("g1", {}).get("result") != "pass":
        return "log at least the required searches in novelty.md, then burhan gate g1 --verdict new|open|variant|known"
    if run.gated and st["gates"].get("g2", {}).get("result") != "pass":
        return "have a critic score the question, then burhan gate g2 --scores N,S,G,M,F --by NAME"
    if not st.get("freeze"):
        if _needs_rehearsal(run) and not any(d["exit"] == 0 for d in st.get("dry", [])):
            return ("finish card.md, seal held-out data (burhan seal FILE), rehearse the evaluation on "
                    "development data (burhan dry -- <command>), then burhan freeze")
        return "finish card.md, seal held-out data (burhan seal FILE), then burhan freeze"
    if not st.get("evals") and not st.get("verdicts"):
        return "run the frozen evaluation once: burhan eval -- <command>"
    missing = [t for t in st["freeze"]["tests"] if t not in st.get("verdicts", {})]
    if missing:
        return "record a verdict for: " + ", ".join(missing)
    errors, _ = run_checks(run)
    if errors:
        return "write claim.md from the ledger, then burhan check (%d problems now)" % len(errors)
    if not st.get("verification"):
        return "burhan verify pack, hand it to a separate verifier, then burhan verify record"
    if st["gates"].get("g3", {}).get("result") != "pass" and not run.pilot:
        return "burhan gate g3"
    return "hand off: the run passes every machine check"


def register(sub):
    p = sub.add_parser("status", help="where the run stands and what comes next")
    p.set_defaults(fn=cmd_status)
