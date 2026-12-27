"""Freeze, evaluate, judge, check, verify: what ties a claim to its evidence."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from .core import (STATE_DIR, STATUS_LADDER, TYPES, _frozen_shas, _manifest, card_tests, claim_status,
                   die, frozen_list, get_run, now, sections, sha256, strip_comments)
from .ledger import PH_RE, fmt, load_ledger, resolve, typed_numbers
from .lens import lens_errors

CARD_REQUIRED = ["Question", "In plain words", "Gap measure", "Strongest baseline", "Hypothesis",
                 "Tests", "Data and seeds", "Frozen files", "Given, not learned"]
CLAIM_REQUIRED = ["What failed", "Claim", "Scope", "Established", "Measured", "Inference",
                  "Conjecture", "Open", "Given, not learned"]


def run_checks(run, strict_numbers=False):
    """Every rule the kit can check by machine. Returns (errors, warnings)."""
    E, W = [], []
    st, root = run.state, run.root
    if run.gated:
        for g in ("g1", "g2"):
            if st.get("gates", {}).get(g, {}).get("result") != "pass":
                E.append("gate %s has not passed (burhan gate %s ...)" % (g.upper(), g))
    fz = st.get("freeze")
    verdicts = st.get("verdicts", {})
    if not fz:
        E.append("the problem card is not frozen (burhan freeze)")
    else:
        for f, meta in fz["files"].items():
            p = root / f
            if not p.is_file():
                E.append("frozen file is missing: %s" % f)
            elif sha256(p) != meta["sha"]:
                if meta.get("unlocked"):
                    W.append("%s was amended; it is re-hashed at the next eval" % f)
                else:
                    E.append("frozen file changed after freeze with no amend: %s" % f)
        for tid in fz["tests"]:
            if tid not in verdicts:
                E.append("no verdict recorded for test %s (burhan verdict %s pass|fail)" % (tid, tid))
    for f, sha in st.get("sealed", {}).items():
        p = root / f
        if not p.is_file():
            E.append("sealed file is missing: %s" % f)
        elif sha256(p) != sha:
            E.append("sealed file changed since it was sealed: %s" % f)

    cp = root / "claim.md"
    if not cp.is_file():
        E.append("claim.md is missing")
        return E, W
    text = strip_comments(cp.read_text())
    secs = sections(text)
    status = claim_status(text)
    if status not in STATUS_LADDER:
        E.append("claim.md needs a line 'Status: <level>' with one of: " + ", ".join(STATUS_LADDER))
        status = "draft"
    for s in CLAIM_REQUIRED:
        if not secs.get(s, "").strip():
            E.append("claim section '%s' is missing or empty (write 'none' when there is nothing)" % s)

    failed = sorted(t for t, v in verdicts.items() if v["result"] == "fail")
    wf = secs.get("What failed", "")
    for t in failed:
        if not re.search(r"\b%s\b" % re.escape(t), wf):
            E.append("failed test %s is not reported under 'What failed'" % t)
    if failed and re.search(r"nothing failed", wf, re.I):
        E.append("'What failed' says nothing failed, but these tests failed: " + ", ".join(failed))

    for num in typed_numbers(text, strict_numbers):
        E.append("typed number '%s' in claim.md: a measured number must come from the ledger as a "
                 "{{E..}} placeholder (put design constants in backticks)" % num)
    try:
        ledger = load_ledger(run)
    except ValueError as e:
        ledger = {}
        E.append(str(e))
    for key, spec in sorted(set(PH_RE.findall(text))):
        try:
            fmt(resolve(run, ledger, key), spec or None)
        except Exception as e:  # report every unresolved number, whatever the cause
            E.append("placeholder {{%s}} does not resolve: %s" % (key, e))
    for tid, v in verdicts.items():
        for eid in v.get("evidence", []):
            if eid not in ledger:
                W.append("verdict %s cites %s, which is not in evidence.json" % (tid, eid))

    open_text = secs.get("Open", "") + "\n" + secs.get("Conjecture", "")
    for a in st.get("assumptions", []):
        if a["status"] == "open" and not re.search(r"\b%s\b" % a["id"], open_text):
            E.append("assumption %s is unresolved and not listed under Conjecture or Open: %s"
                     % (a["id"], a["text"][:70]))
    for d in st.get("deviations", []):
        if not re.search(r"\b%s\b" % d["id"], text):
            E.append("deviation %s is not reported in claim.md: %s" % (d["id"], d["text"][:70]))

    known = set(st.get("sources", []))
    nov = (root / "novelty.md").read_text() if (root / "novelty.md").is_file() else ""
    for u in sorted(set(re.findall(r"https?://[^\s)>\]]+", cp.read_text()))):
        u = u.rstrip(".,;")
        if u not in known and u not in nov:
            E.append("source cited but never logged as opened: %s (burhan source add URL)" % u)

    idx = STATUS_LADDER.index(status)
    ver = st.get("verification")
    if idx >= STATUS_LADDER.index("machine_checked"):
        evals = st.get("evals", [])
        if not evals or evals[-1]["exit"] != 0:
            E.append("status %s needs a frozen evaluation that ran and exited cleanly" % status)
    if idx >= STATUS_LADDER.index("independently_checked"):
        if not ver or not ver.get("independent") or ver.get("result") not in ("confirmed", "partly"):
            E.append("status %s needs a recorded verification by a separate verifier "
                     "(burhan verify pack, then burhan verify record)" % status)
    if ver and ver.get("result") == "refuted" and idx > 0:
        E.append("the verifier refuted the claim: set Status back to draft until it is revised")
    E.extend(lens_errors(run, idx))
    if run.pilot:
        if idx > 1:
            E.append("a method pilot cannot rise above 'claimed'")
        if "method pilot" not in text.lower():
            E.append("a method pilot must say 'method pilot' in the claim")
    if st.get("mode") == "validation" and "validation" not in text.lower():
        E.append("a validation run must name the claim it tests (say 'validation of ...')")
    return E, W


def _needs_rehearsal(run):
    """Full and validation runs with an evaluation script rehearse it before the freeze."""
    return run.state.get("mode") in ("full", "validation") and "M" in TYPES[run.state["type"]]


def cmd_freeze(args):
    run = get_run(args)
    st = run.state
    if st.get("freeze"):
        die("the card is already frozen. To change a frozen file: burhan amend FILE --reason '...'")
    cardp = run.root / "card.md"
    text = strip_comments(cardp.read_text())
    secs = sections(text)
    errs = []
    for s in CARD_REQUIRED:
        if not secs.get(s, "").strip():
            errs.append("card section '%s' is missing or empty" % s)
        elif "TODO" in secs[s]:
            errs.append("card section '%s' still says TODO" % s)
    tests = card_tests(text)
    for kind, name in (("S", "success"), ("K", "kill"), ("M", "must-not-move")):
        if kind in TYPES[st["type"]] and not any(t.startswith(kind) for t in tests):
            errs.append("no %s test: add a line '- %s1: ...' under Tests" % (name, kind))
    files = frozen_list(text)
    if not files:
        errs.append("no frozen files listed: name the evaluation script or analysis plan under 'Frozen files'")
    for f in files:
        if not (run.root / f).is_file():
            errs.append("frozen file not found: %s" % f)
    if run.gated:
        for g in ("g1", "g2"):
            if st["gates"].get(g, {}).get("result") != "pass":
                errs.append("gate %s has not passed" % g.upper())
    if "M" in TYPES[st["type"]] and not st.get("sealed") and not args.no_sealed:
        errs.append("no held-out data is sealed (burhan seal FILE). If this run truly has none, "
                    "pass --no-sealed 'reason'; it is logged as a deviation")
    if _needs_rehearsal(run) and not args.no_dry and not errs:
        cur = _frozen_shas(run, files)
        if not any(d["exit"] == 0 and d.get("files") == cur for d in st.get("dry", [])):
            errs.append("no clean rehearsal of the evaluation as it now stands. Run it on development data: "
                        "burhan dry -- <command>. If a rehearsal is truly impossible, pass --no-dry 'reason'; "
                        "it is logged as a deviation")
    if errs:
        for e in errs:
            print("  - " + e)
        die("the card cannot be frozen yet (%d problems)" % len(errs))
    st["freeze"] = {"time": now(), "tests": tests,
                    "files": {f: {"sha": sha256(run.root / f), "unlocked": False} for f in ["card.md"] + files}}
    if args.no_sealed:
        run.deviation("no sealed held-out data: %s" % args.no_sealed, posthoc=False)
    if args.no_dry and _needs_rehearsal(run):
        run.deviation("evaluation frozen without a rehearsal: %s" % args.no_dry, posthoc=False)
    present = _manifest(run)
    (run.root / STATE_DIR / "manifest_freeze.json").write_text(json.dumps(present, indent=1) + "\n")
    st["freeze"]["files_present"] = len(present)
    run.save()
    run.log("freeze", tests=list(tests), files=["card.md"] + files)
    print("Frozen: card.md and %s" % ", ".join(files))
    print("Tests on record: " + ", ".join(sorted(tests)))
    print("Next: burhan eval -- <the frozen evaluation command>")


def _accept_unlocked(run):
    """Re-hash files that were unlocked by an amend. Returns frozen files changed with no amend."""
    changed = []
    for f, meta in run.state["freeze"]["files"].items():
        p = run.root / f
        cur = sha256(p) if p.is_file() else None
        if cur != meta["sha"]:
            if meta.get("unlocked"):
                meta["sha"] = cur
            else:
                changed.append(f)
        meta["unlocked"] = False
    return changed


def cmd_eval(args):
    run = get_run(args)
    st = run.state
    if not st.get("freeze"):
        die("freeze the card first (burhan freeze). The test is written before the result.")
    cmd = list(args.cmd or [])
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        die("usage: burhan eval [--reason '...'] -- <command>")
    changed = _accept_unlocked(run)
    if changed:
        die("frozen file changed since freeze: %s. Log it first: burhan amend FILE --reason '...'" % ", ".join(changed))
    for f, sha in st.get("sealed", {}).items():
        if not (run.root / f).is_file() or sha256(run.root / f) != sha:
            die("sealed file is missing or changed: %s" % f)
    frozen = [f for f in st["freeze"]["files"] if f != "card.md"]
    joined = " ".join(cmd)
    if not any(f in joined or Path(f).name in joined for f in frozen):
        die("the evaluation command must run a frozen file (%s)" % ", ".join(frozen))
    evals = st.setdefault("evals", [])
    if evals and not args.reason:
        die("the sealed data was already opened by evaluation #%d. A rerun needs --reason '...' "
            "and is logged as a deviation." % len(evals))
    run.save()      # keeps the hashes accepted above
    t0 = time.time()
    run.pause()
    try:
        proc = subprocess.run(cmd, cwd=run.root, capture_output=True, text=True)
    finally:
        run.resume()
    evals = run.state.setdefault("evals", [])
    n = len(evals) + 1
    logp = run.root / STATE_DIR / ("eval_%d.log" % n)
    logp.write_text(proc.stdout + ("\n--- stderr ---\n" + proc.stderr if proc.stderr else ""))
    sys.stdout.write(proc.stdout[-6000:])
    sys.stderr.write(proc.stderr[-3000:])
    entry = {"n": n, "time": now(), "cmd": cmd, "exit": proc.returncode,
             "seconds": round(time.time() - t0, 1), "log": "%s/eval_%d.log" % (STATE_DIR, n)}
    evals.append(entry)
    if n > 1:
        run.deviation("evaluation rerun #%d: %s" % (n, args.reason), posthoc=True)
    run.save()
    run.log("eval", **entry)
    print("\nburhan: evaluation #%d finished with exit code %d (log: %s)" % (n, proc.returncode, entry["log"]))
    sys.exit(proc.returncode)


def cmd_amend(args):
    run = get_run(args)
    fz = run.state.get("freeze")
    if not fz:
        die("nothing is frozen yet")
    rel = run.rel(args.file)
    if rel not in fz["files"]:
        die("%s is not a frozen file (frozen: %s)" % (args.file, ", ".join(fz["files"])))
    fz["files"][rel]["unlocked"] = True
    did = run.deviation("amended %s: %s" % (rel, args.reason), posthoc=bool(run.state.get("evals")))
    run.save()
    print("%s logged. %s is unlocked for editing and is re-hashed at the next eval." % (did, rel))
    print("The claim must report %s." % did)


def cmd_verdict(args):
    run = get_run(args)
    st = run.state
    fz = st.get("freeze")
    if not fz:
        die("freeze the card first")
    if args.test not in fz["tests"]:
        die("%s is not a test on the frozen card (tests: %s)" % (args.test, ", ".join(sorted(fz["tests"]))))
    if not st.get("evals") and not args.manual:
        die("no evaluation has run. Run `burhan eval -- ...` first, or pass --manual 'how it was judged'.")
    v = st.setdefault("verdicts", {})
    if args.test in v and v[args.test]["result"] != args.result:
        if not args.reason:
            die("%s already has the verdict %s. Changing it needs --reason '...' and is logged as a deviation."
                % (args.test, v[args.test]["result"]))
        run.deviation("verdict for %s changed from %s to %s: %s"
                      % (args.test, v[args.test]["result"], args.result, args.reason), posthoc=True)
    v[args.test] = {"result": args.result, "time": now(), "note": args.note or "",
                    "evidence": [e for e in (args.evidence or "").split(",") if e],
                    "manual": args.manual or ""}
    run.save()
    run.log("verdict", test=args.test, **v[args.test])
    print("%s: %s   (%s)" % (args.test, args.result.upper(), fz["tests"][args.test][:80]))
    if args.result == "fail":
        print("A failed test stands as written. Report %s first, under 'What failed' in claim.md." % args.test)


def cmd_check(args):
    run = get_run(args)
    errors, warnings = run_checks(run, strict_numbers=args.strict_numbers)
    for w in warnings:
        print("warn  " + w)
    for e in errors:
        print("FAIL  " + e)
    if errors:
        print("\n%d problem(s). The claim is not ready." % len(errors))
        sys.exit(1)
    print("PASS  every machine check holds. Status on the claim: %s"
          % claim_status((run.root / "claim.md").read_text()))


def cmd_verify(args):
    run = get_run(args)
    st = run.state
    if args.action == "pack":
        fz = st.get("freeze") or die("freeze and evaluate before asking for verification")
        verdicts = st.get("verdicts", {})
        order = sorted(fz["tests"], key=lambda t: (verdicts.get(t, {}).get("result") != "fail", t))
        L = ["# Verification request", "",
             "You are an independent verifier. You did not build this work. Try hard to show it is wrong.",
             "", "## Rules", "",
             "1. Work on a copy. Never modify the original folder.",
             "2. Recompute the key numbers with code you write yourself.",
             "3. Where it is cheap, rerun from scratch with a new seed, and test on data nobody has used.",
             "4. Audit for leakage: does anything read held-out data, future states or the answer?",
             "5. Check the comparison is fair: equal training, and a control that differs only in the claimed factor.",
             "6. For each claim report CONFIRMED, PARTLY or NOT CONFIRMED, with your numbers beside the claimed ones.",
             "7. Say whether the interpretation follows from the numbers. Fix nothing.", "",
             "## Pre-registered tests and their verdicts (failed first)", ""]
        for t in order:
            v = verdicts.get(t)
            L.append("- %s: %s. %s%s" % (t, (v["result"].upper() if v else "NO VERDICT"), fz["tests"][t],
                                        (" Note: " + v["note"]) if v and v.get("note") else ""))
        L += ["", "## Deviations logged", ""]
        L += ["- %s: %s" % (d["id"], d["text"]) for d in st.get("deviations", [])] or ["- none"]
        L += ["", "## Open assumptions", ""]
        L += ["- %s: %s" % (a["id"], a["text"]) for a in st.get("assumptions", []) if a["status"] == "open"] or ["- none"]
        L += ["", "## Assumptions marked as measured, and what the measurement covered", ""]
        L += ["- %s: %s Covered: %s. Evidence: %s" % (a["id"], a["text"], a.get("covers", "NOT STATED"), a.get("evidence", ""))
              for a in st.get("assumptions", []) if a["status"] == "measured"] or ["- none"]
        L += ["", "## Timeline", "", "- card frozen: %s" % fz["time"]]
        L += ["- %s existed for %d s before it was sealed" % (f, t["seconds_unsealed"])
              for f, t in st.get("seal_times", {}).items()]
        if fz.get("files_present") is not None:
            L.append("- %d files existed at the freeze; they are listed with their times in %s/manifest_freeze.json. "
                     "Check which models and results were made before the tests were fixed." % (fz["files_present"], STATE_DIR))
        L += ["", "## Claimed numbers", "", "| Id | Value | Source |", "| --- | --- | --- |"]
        ledger = load_ledger(run)
        for key in ledger:
            try:
                val = fmt(resolve(run, ledger, key))
            except Exception as e:
                val = "UNRESOLVED: %s" % e
            L.append("| %s | %s | %s |" % (key, val, ledger[key].get("source") or ledger[key].get("expr") or "constant"))
        L += ["", "## Frozen files (sha256)", ""]
        L += ["- %s  %s" % (f, m["sha"][:16]) for f, m in fz["files"].items()]
        L += ["", "## Evaluation runs", ""]
        L += ["- #%d: `%s` exit %d" % (e["n"], " ".join(e["cmd"]), e["exit"]) for e in st.get("evals", [])] or ["- none"]
        L += ["", "The claim itself is in claim.md. Read it after you have formed your own view of the numbers.", ""]
        (run.root / "verification_request.md").write_text("\n".join(L))
        run.log("verify_pack")
        print("wrote verification_request.md. Give it to a verifier with a separate context, or to a person.")
    else:
        if not args.by or not args.result:
            die("usage: burhan verify record --by NAME --result confirmed|partly|refuted [--independent] [--report FILE]")
        st["verification"] = {"by": args.by, "result": args.result, "independent": bool(args.independent),
                              "report": args.report or "", "time": now()}
        run.save()
        run.log("verify_record", **st["verification"])
        print("verification recorded: %s by %s" % (args.result, args.by))
        if not args.independent:
            print("Not marked independent: the status cannot rise above machine_checked.")
        if args.result == "partly":
            print("Partly confirmed: revise the claim to what was confirmed before raising its status.")


def register(sub):
    p = sub.add_parser("freeze", help="freeze the card and the evaluation before any result")
    p.add_argument("--no-sealed", metavar="REASON")
    p.add_argument("--no-dry", metavar="REASON", help="freeze without a rehearsal; logged as a deviation")
    p.set_defaults(fn=cmd_freeze)

    p = sub.add_parser("eval", help="run the frozen evaluation: burhan eval -- <command>")
    p.add_argument("--reason", help="needed for any run after the first")
    p.add_argument("cmd", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_eval)

    p = sub.add_parser("amend", help="unlock a frozen file and log the deviation")
    p.add_argument("file")
    p.add_argument("--reason", required=True)
    p.set_defaults(fn=cmd_amend)

    p = sub.add_parser("verdict", help="record pass or fail for a pre-registered test")
    p.add_argument("test")
    p.add_argument("result", choices=["pass", "fail"])
    p.add_argument("--evidence", help="ledger ids, comma separated")
    p.add_argument("--note")
    p.add_argument("--manual", help="how a test with no evaluation run was judged")
    p.add_argument("--reason", help="needed to change a recorded verdict")
    p.set_defaults(fn=cmd_verdict)

    p = sub.add_parser("check", help="run every machine check on the run and its claim")
    p.add_argument("--strict-numbers", action="store_true", help="flag every typed number, not only decimals and percentages")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("verify", help="pack a request for an independent verifier, or record the result")
    p.add_argument("action", choices=["pack", "record"])
    p.add_argument("--by")
    p.add_argument("--result", choices=["confirmed", "partly", "refuted"])
    p.add_argument("--independent", action="store_true", help="the verifier had a separate context and did not build the work")
    p.add_argument("--report")
    p.set_defaults(fn=cmd_verify)
