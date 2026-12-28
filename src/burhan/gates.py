"""Gates, assumptions and sources."""
from __future__ import annotations

import re
import sys

from . import integrity     # it reads claim_errors below, so names are looked up when used
from .core import die, get_run, novelty_rows, now, strip_comments
from .lens import lens_done, lens_on

MAX_RETURNS = 5
BLANK = {"", "todo", "tbd", "na", "none"}


def _norm(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def searches(run):
    """The searches that count: (normalised queries, one per row; what is wrong with the other rows)."""
    good, bad = [], []
    for i, row in enumerate(novelty_rows(run), 1):
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", row.strip())[1:]] + [""] * 4
        empty = [name for name, c in (("date", cells[1]), ("where searched", cells[2]), ("query", cells[3]))
                 if _norm(c).replace(" ", "") in BLANK]
        if empty:
            bad.append("row %s has no %s" % (cells[0] or i, " or ".join(empty)))
        else:
            good.append(_norm(cells[3]))
    return good, bad


def _known_rows(run):
    """The rows of novelty.md whose verdict says that the answer is known."""
    out = []
    for i, row in enumerate(novelty_rows(run), 1):
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", row.strip())[1:]]
        if re.search(r"(?<!not )(?<!not yet )(?<!nothing )\bknown\b", " ".join(cells[5:]).lower()):
            out.append(cells[0] or str(i))
    return out


def _search_count(run):
    return len(novelty_rows(run)) if run.legacy else len(searches(run)[0])


def stopped(run):
    """True when the run went back to the problem more often than allowed and no person has decided to go on.
    Each recorded approval allows five more returns."""
    from . import review
    return review.stopped(run)


STOPPED = ("the run went back to the problem more than %d times. It stops here until a person decides what happens "
           "next (burhan review approve returns). Report the best candidates and what each lacks" % MAX_RETURNS)


def claim_errors(run, text):
    """What the gates still ask of the claim. `text` is claim.md; comments in it do not count."""
    out = []        # too many returns: review.problems says it, with who decided what
    if run.gated and run.state.get("gates", {}).get("g1", {}).get("provisional") \
            and not re.search(r"\bprovisional(ly)?\b", strip_comments(text), re.I):
        out.append("gate G1 passed as provisional, because the search coverage was limited. "
                   "The claim must say so, with the word 'provisional'")
    return out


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
    if args.gate in ("g1", "g2") and not run.legacy and stopped(run):
        die(STOPPED)
    if args.gate == "g1":
        if not args.verdict:
            die("g1 needs --verdict new|open|variant|known")
        usual = 3 if st["mode"] == "light" else 10
        need = args.min_searches or usual
        if run.legacy:
            rows = distinct = len(novelty_rows(run))
            wrong, kind = [], ""
        else:
            queries, wrong = searches(run)
            rows, distinct, kind = len(queries), len(set(queries)), "different "
            if need < usual and not args.provisional:
                die("fewer than %d searches is limited coverage: pass --provisional too, and the claim will say so" % usual)
        if distinct < need:
            die("novelty.md logs %d %ssearches; G1 needs at least %d. A search that finds nothing "
                "is not proof of novelty, so log the empty ones too.%s"
                % (distinct, kind, need, "".join("\n  - " + w for w in wrong)))
        known = [] if run.legacy or args.verdict != "new" else _known_rows(run)
        if known and not (args.reason or "").strip():
            die("novelty.md says 'known' in row %s, so the question is not new without an explanation. Correct the row, "
                "choose another verdict, or say why it is new all the same: --reason '...'" % ", ".join(known))
        ok = args.verdict in ("new", "open")
        gates["g1"] = {"result": "pass" if ok else "fail", "verdict": args.verdict, "rows": rows, "distinct": distinct,
                       "provisional": bool(args.provisional), "note": args.note or "", "time": now()}
        if known:
            gates["g1"].update(known_rows=known, reason=args.reason.strip())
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
        errors, _ = integrity.run_checks(run)
        reasons = [e for e in errors if e != integrity.NEEDS_G3]
        ver = st.get("verification")
        if not ver or not ver.get("independent") or ver.get("result") != "confirmed" or integrity.not_confirmed(run):
            reasons.append("no independent verifier has confirmed the claim as it stands")
        g1 = gates.get("g1")
        if g1 and _search_count(run) <= g1["rows"]:
            reasons.append("no fresh novelty search since G1: search again and log it in novelty.md")
        if lens_on(run) and "G3" not in lens_done(run):
            reasons.append("no lens line for G3 (burhan lens G3 ...)")
        if not g1 and not _search_count(run):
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
        if not run.legacy and stopped(run):
            print("Stopped: %s." % STOPPED)
        elif st["loops"] >= MAX_RETURNS:
            print("Five returns used. Report the best candidates and what each lacks, then stop.")
        else:
            print("Back to problem choice (return %d of %d): reframe the question in card.md." % (st["loops"], MAX_RETURNS))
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
    p.add_argument("--provisional", action="store_true", help="search coverage was limited; the claim must then say 'provisional'")
    p.add_argument("--reason", help="for g1 --verdict new when a row in novelty.md says 'known': why it is new all the same")
    p.add_argument("--min-searches", type=int, help="a lower number than usual also needs --provisional")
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
