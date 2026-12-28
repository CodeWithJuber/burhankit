"""Where a run stands, what comes next, and raising a claim's status."""
from __future__ import annotations

from . import contract, recurse, review
from .core import STATUS_LADDER, _status_lines, claim_status, die, get_run, now, rules_file, with_status
from .ledger import render_claim
from .lens import lens_done, lens_first, lens_on
from .integrity import (HUMAN_LEVELS, _needs_rehearsal, eval_problem, human_review, last_eval, run_checks,
                        stale_verdicts, stale_verification, subject_sha, verification_lines, verification_problems)


def cmd_status(args):
    run = get_run(args)
    st = run.state
    print("Burhan run: %s   type=%s mode=%s lens=%s" % (run.root, st["type"], st["mode"], st["lens"]))
    print("  rules: %s" % rules_file(run))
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
    print("  evaluations run: %d%s" % (len(st.get("evals", [])), " (%s)" % eval_problem(run)
                                       if st.get("evals") and eval_problem(run) else ""))
    stale = stale_verdicts(run)
    for tid, v in sorted(st.get("verdicts", {}).items()):
        print("  verdict %s: %s%s%s" % (tid, v["result"].upper(), " (by hand)" if v.get("manual") else "",
                                        "  STALE: %s changed" % ", ".join(stale[tid]) if tid in stale else ""))
    opens = [a for a in st.get("assumptions", []) if a["status"] == "open"]
    print("  open assumptions: %s" % (", ".join(a["id"] for a in opens) or "none"))
    print("  deviations: %s" % (", ".join(d["id"] for d in st.get("deviations", [])) or "none"))
    if lens_on(run):
        print("  lens lines: %s" % (", ".join(sorted(lens_done(run))) or "none"))
    print("  step shifts: %s" % (", ".join("%s %s at %s" % (a["id"], a["step"], a["at"])
                                          for a in st.get("attempts", [])) or "none"))
    ver, moved = st.get("verification"), stale_verification(run)
    print("  verification: %s%s" % ("%s by %s (independent: %s)" % (ver["result"], ver["by"], ver["independent"]) if ver else "none",
                                    "  STALE: %s changed" % ", ".join(moved) if moved else ""))
    for line in verification_lines(run)[:-1]:
        print("  earlier verification: " + line)
    cp = run.root / "claim.md"
    print("  claim status: %s" % ((claim_status(cp.read_text(encoding="utf-8")) or "not readable") if cp.is_file() else "no claim.md"))
    for line in review.status_lines(run) + contract.status_lines(run):
        print("  " + line)
    print("Next: " + next_step(run))


def next_step(run):
    return lens_first(run, _next_step(run))


def _next_step(run):
    st = run.state
    decide = "a person decides, in their own terminal: burhan review approve|reject %s"
    if review.stopped(run) and run.gated and not run.legacy:
        return decide % "returns"
    told = recurse.next_step(run)       # a parent that waits for a child, or a child at its end
    if told:
        return told
    if run.gated and st["gates"].get("g1", {}).get("result") != "pass":
        return "log at least the required searches in novelty.md, then burhan gate g1 --verdict new|open|variant|known"
    if run.gated and st["gates"].get("g2", {}).get("result") != "pass":
        return "have a critic score the question, then burhan gate g2 --scores N,S,G,M,F --by NAME"
    fz = st.get("freeze")
    if not fz:
        if _needs_rehearsal(run) and not any(d["exit"] == 0 for d in st.get("dry", [])):
            return ("finish card.md, seal held-out data (burhan seal FILE), rehearse the evaluation on "
                    "development data (burhan dry -- <command>), then burhan freeze")
        return "finish card.md, seal held-out data (burhan seal FILE), then burhan freeze"
    amended = [f for f, m in fz["files"].items() if m.get("unlocked")]
    by_eval = fz.get("command") or run.legacy
    if by_eval and (amended or eval_problem(run)):
        last = last_eval(run)
        if last and last.get("status") == "started":
            return "wait: " + eval_problem(run)
        why = "%s was amended" % ", ".join(amended) if amended else eval_problem(run)
        return "run the frozen evaluation: burhan eval%s   (%s)" % (" --reason '...'" if last else "", why)
    stale = stale_verdicts(run)
    missing = [t for t in fz["tests"] if t not in st.get("verdicts", {}) or t in stale]
    if missing:
        return "record a verdict for: " + ", ".join(missing)
    errors, _ = run_checks(run)
    if errors and set(errors) <= set(review.problems(run)) and review.pending(run):
        return decide % " / ".join(review.pending(run))
    if errors and all(e.startswith("no lens line for ") for e in errors):
        return "write what the lens led to: " + errors[0]
    if errors:
        return "write claim.md from the ledger, then burhan check (%d problems now)" % len(errors)
    cp = run.root / "claim.md"
    if claim_status(cp.read_text(encoding="utf-8")) == "draft":
        return "burhan promote claimed"
    if not st.get("verification"):
        return "burhan verify pack, hand it to a separate verifier, then burhan verify record"
    if verification_problems(run) and not run.pilot:
        return verification_problems(run)[0]
    if st["gates"].get("g3", {}).get("result") != "pass" and not run.pilot:
        return "search for prior work again, log it in novelty.md, then burhan gate g3"
    if claim_status(cp.read_text(encoding="utf-8")) == "claimed" and not run.pilot:
        return "burhan promote machine_checked"
    return "hand off: the run passes every machine check"


def cmd_promote(args):
    """Raise (or lower) the status, but only as far as the recorded proof reaches."""
    run = get_run(args)
    st, level, p = run.state, args.level, run.root / "claim.md"
    if not p.is_file():
        die("claim.md is missing")
    text = p.read_text(encoding="utf-8")
    if len(_status_lines(text)) > 1:
        die("claim.md states a status on more than one line. Keep one")
    if level != "draft":
        errors, warnings = run_checks(run, status=level)
        for w in warnings:
            print("warn  " + w)
        for e in errors:
            print("FAIL  " + e)
        if errors:
            die("the claim cannot be '%s' yet (%d problems)" % (level, len(errors)))
    record = {"level": level, "time": now(), "subject_sha": subject_sha(run) if st.get("freeze") else None}
    if level != "draft" and last_eval(run):
        record["evaluation"] = {k: last_eval(run).get(k) for k in ("n", "manifest_sha")}
    if STATUS_LADDER.index(level) >= STATUS_LADDER.index("machine_checked"):
        record["verification"] = {k: st["verification"][k] for k in ("by", "result", "report", "report_sha", "time")}
    if level in HUMAN_LEVELS:
        record["review"] = human_review(run, level)
    p.write_text(with_status(text, level), encoding="utf-8")
    page = run.root / "claim.rendered.md"
    if page.is_file():      # it carries the status too
        page.write_text(render_claim(run), encoding="utf-8")
    st.setdefault("promotions", []).append(record)
    run.save()
    run.log("promote", **record)
    print("claim.md now says: Status: %s" % level)


def register(sub):
    p = sub.add_parser("status", help="where the run stands and what comes next")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("promote", help="set the claim's status, after checking the proof it needs")
    p.add_argument("level", choices=STATUS_LADDER)
    p.set_defaults(fn=cmd_promote)
