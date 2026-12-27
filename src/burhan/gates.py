"""Gates, assumptions and sources."""
from __future__ import annotations

import sys

from .core import die, get_run, novelty_rows, now
from .lens import lens_done, lens_on
from .integrity import run_checks

def cmd_gate(args):
    run = get_run(args)
    st = run.state
    gates = st.setdefault("gates", {})
    if run.gated and args.gate in ("g1", "g2") and lens_on(run) \
            and args.gate.upper() not in lens_done(run):
        die("record the lens line for %s first: burhan lens %s --passage ... --source ... --action ..."
            % (args.gate.upper(), args.gate.upper()))
    if not run.gated and args.gate in ("g1", "g2"):
        print("Gates G1 and G2 are skipped in %s mode. A pilot is never presented as research; "
              "a validation run names the claim it tests." % st["mode"])
        return
    if args.gate == "g1":
        if not args.verdict:
            die("g1 needs --verdict new|open|variant|known")
        rows = novelty_rows(run)
        need = args.min_searches or (3 if st["mode"] == "light" else 10)
        if len(rows) < need:
            die("novelty.md logs %d searches; G1 needs at least %d. A search that finds nothing "
                "is not proof of novelty, so log the empty ones too." % (len(rows), need))
        ok = args.verdict in ("new", "open")
        gates["g1"] = {"result": "pass" if ok else "fail", "verdict": args.verdict, "rows": len(rows),
                       "provisional": bool(args.provisional), "note": args.note or "", "time": now()}
    elif args.gate == "g2":
        if gates.get("g1", {}).get("result") != "pass":
            die("G1 has not passed yet")
        if not args.scores or not args.by:
            die("g2 needs --scores N,S,G,M,F (each 0, 1 or 2) and --by NAME (a critic who is not the generator)")
        try:
            s = [int(x) for x in args.scores.split(",")]
        except ValueError:
            s = []
        if len(s) != 5 or any(x not in (0, 1, 2) for x in s):
            die("--scores takes five values of 0, 1 or 2: novelty, significance, generality, mechanism, feasibility")
        ok = sum(s) >= 7 and s[0] > 0 and s[1] > 0
        gates["g2"] = {"result": "pass" if ok else "fail", "total": sum(s), "by": args.by, "time": now(),
                       "scores": dict(zip(["novelty", "significance", "generality", "mechanism", "feasibility"], s)),
                       "standard_needed": args.standard or "", "note": args.note or ""}
    else:
        errors, _ = run_checks(run)
        reasons = list(errors)
        ver = st.get("verification")
        if not ver or not ver.get("independent") or ver.get("result") not in ("confirmed", "partly"):
            reasons.append("no independent verification is recorded")
        g1 = gates.get("g1")
        if g1 and len(novelty_rows(run)) <= g1["rows"]:
            reasons.append("no fresh novelty search since G1: search again and log it in novelty.md")
        if lens_on(run) and "G3" not in lens_done(run):
            reasons.append("no lens line for G3 (burhan lens G3 ...)")
        if not g1 and not novelty_rows(run):
            reasons.append("no search is logged in novelty.md. A run without G1 (validation or pilot) still "
                           "checks, before the claim, whether someone else already tested it")
        ok = not reasons
        gates["g3"] = {"result": "pass" if ok else "fail", "time": now(), "reasons": reasons}
        for r in reasons:
            print("  - " + r)
    res = gates[args.gate]
    if res["result"] == "fail" and args.gate in ("g1", "g2"):
        st["loops"] = st.get("loops", 0) + 1
    run.save()
    run.log("gate", gate=args.gate, **res)
    print("Gate %s: %s" % (args.gate.upper(), res["result"].upper()))
    if res["result"] == "fail" and args.gate in ("g1", "g2"):
        if st["loops"] >= 5:
            print("Five returns used. Report the best candidates and what each lacks, then stop.")
        else:
            print("Back to problem choice (return %d of 5): reframe the question in card.md." % st["loops"])
    if res["result"] == "fail":
        sys.exit(1)


def cmd_assume(args):
    run = get_run(args)
    items = run.state.setdefault("assumptions", [])
    if args.action == "add":
        a = {"id": "A%d" % (len(items) + 1), "text": args.text, "status": "open", "time": now()}
        items.append(a)
        run.save()
        run.log("assume", **a)
        print("%s logged as OPEN. Resolve it by measuring it or sourcing it, or carry it in the claim "
              "under Conjecture or Open." % a["id"])
    elif args.action == "resolve":
        for a in items:
            if a["id"] == args.text:
                if not args.how or not args.evidence:
                    die("resolve needs --how measured|sourced|dropped and --evidence '...'")
                if args.how == "measured" and not args.covers:
                    die("a measurement resolves an assumption only for the cases it covered. Say which: "
                        "--covers 'the cases, range or conditions that were measured'. If the method will "
                        "meet cases outside that, log them as a separate assumption.")
                a.update(status=args.how, evidence=args.evidence, resolved=now())
                if args.covers:
                    a["covers"] = args.covers
                run.save()
                run.log("assume_resolved", **a)
                print("%s resolved: %s" % (a["id"], args.how))
                return
        die("no assumption with id %s" % args.text)
    else:
        for a in items:
            print("%s [%s] %s%s" % (a["id"], a["status"], a["text"],
                                    ("  (covers: %s)" % a["covers"]) if a.get("covers") else ""))
        if not items:
            print("no assumptions logged")


def cmd_source(args):
    run = get_run(args)
    src = run.state.setdefault("sources", [])
    if args.url not in src:
        src.append(args.url)
    run.save()
    run.log("source", url=args.url, title=args.title or "")
    print("logged as opened: %s" % args.url)


def register(sub):
    p = sub.add_parser("gate", help="record a gate: g1 novelty, g2 worth, g3 before the claim")
    p.add_argument("gate", choices=["g1", "g2", "g3"])
    p.add_argument("--verdict", choices=["new", "open", "variant", "known"])
    p.add_argument("--provisional", action="store_true", help="search coverage was limited")
    p.add_argument("--min-searches", type=int)
    p.add_argument("--scores")
    p.add_argument("--by")
    p.add_argument("--standard", help="what evidence a top claim would need")
    p.add_argument("--note")
    p.set_defaults(fn=cmd_gate)

    p = sub.add_parser("assume", help="log an assumption, resolve it, or list them")
    p.add_argument("action", choices=["add", "resolve", "list"])
    p.add_argument("text", nargs="?", help="the assumption (add) or its id (resolve)")
    p.add_argument("--how", choices=["measured", "sourced", "dropped"])
    p.add_argument("--evidence")
    p.add_argument("--covers", help="for --how measured: the cases, range or conditions the measurement covered")
    p.set_defaults(fn=cmd_assume)

    p = sub.add_parser("source", help="log a source you actually opened")
    p.add_argument("action", choices=["add"])
    p.add_argument("url")
    p.add_argument("--title")
    p.set_defaults(fn=cmd_source)
