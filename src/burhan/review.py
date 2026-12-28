"""Decisions that belong to a person: who decided what, about exactly which state of the work.

The terminal check below stops shortcuts. It cannot prove who typed: a program that controls a
pseudo-terminal can answer like a person."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import sys

from . import integrity     # it asks for the reviews too, so names are looked up when used
from .core import claim_status, die, get_run, novelty_rows, now, sections, sha256, strip_comments

GATES = {
    "g1": "the question is new enough to work on",
    "g2": "the question is worth the work",
    "g3": "the run is ready to end in a claim",
    "pivot": "the method or the question changes as proposed",
    "park": "the work stops, with the condition that would restart it",
    "returns": "the run may go back to problem choice up to five more times",
    "claim": "other people may be shown the claim as it stands",
    "human_explained": "you can explain why the result holds, from the evidence and without the agent",
    "peer_reviewed": "someone who knows the field and did not do the work has reviewed it",
    "accepted": "the claim is accepted as it stands",
}
LEVELS = ("human_explained", "peer_reviewed", "accepted")
PROPOSALS = ("pivot", "park")       # either answer settles these; every other gate opens only on approval
MAX_RETURNS = 5
MIN_WORDS = 5
NO_TERMINAL = ("a decision needs a person at a terminal: stdin and stdout must both be one. An agent asks with "
               "`burhan review request GATE`, and the person decides in their own terminal")


def from_integrity(name, run, default):
    """A check that integrity owns. Until it has the check, the careful answer is used."""
    check = getattr(integrity, name, None)
    return check(run) if check else default


def digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def plain(text):
    """Text as it is safe to show: nothing in it can move the cursor, clear the screen or reverse the line."""
    return re.sub("[\0-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", "?", str(text))


# ---- what a decision is about ----

def claim_files(run):
    """{name: hash} of the files the claim rests on."""
    st = run.state
    names = ["claim.md", "card.md", "evidence.json", "novelty.md", *(st.get("freeze") or {}).get("files", {})]
    try:
        ledger = json.loads((run.root / "evidence.json").read_text(encoding="utf-8"))
        names += [e["source"].partition("#")[0] for e in ledger.values() if "source" in e]
    except (OSError, ValueError, AttributeError, TypeError):
        pass        # burhan check reports a broken ledger
    names.append((st.get("verification") or {}).get("report") or "")
    return _hashes(run, names)


def _hashes(run, names):
    found = [run.rel(run.root / n) for n in names if n]
    return {n: sha256(run.root / n) for n in dict.fromkeys(found) if n and (run.root / n).is_file()}


def _files(run, gate):
    """The files a person should read before deciding."""
    if gate in ("g3", "claim", *LEVELS):
        return claim_files(run)
    return _hashes(run, ["card.md", "claim.md" if gate in PROPOSALS else "novelty.md"])


def _question(run):
    p = run.root / "card.md"
    return sections(strip_comments(p.read_text(encoding="utf-8"))).get("Question", "") if p.is_file() else ""


def _claim_basis(run):
    """What a decision about the claim rests on. The status line is left out: an approval raises it."""
    files = claim_files(run)
    text = re.sub(r"(?im)^[\W\d]*status\s*[:=].*\n?", "", strip_comments((run.root / "claim.md").read_text(encoding="utf-8")))
    keep = {n: h for n, h in files.items() if n not in ("claim.md", "novelty.md", (run.state.get("verification") or {}).get("report"))}
    return {**keep, "the claim": " ".join(text.split()), "the verdicts":
            {t: [v["result"], v.get("manual", "")] for t, v in run.state.get("verdicts", {}).items()}}


def subject(run, gate):
    """What the decision covers, as JSON. ValueError when there is nothing to decide yet."""
    st = run.state
    if gate in PROPOSALS:
        asked = _last(st.get("review_requests", []), gate)
        if not asked:
            raise ValueError("say what is proposed first: burhan review request %s --note '...'" % gate)
        return asked
    if gate == "returns":
        block = _returns_block(run)
        if not block:
            raise ValueError("the run has not gone back to problem choice more than %d times" % MAX_RETURNS)
        return {"returns": block}
    if gate in ("g1", "g2"):
        record = st.get("gates", {}).get(gate)
        if not record:
            raise ValueError("run the gate first: burhan gate %s ..." % gate)
        # a later search does not undo a decision about the searches that were counted
        searches = novelty_rows(run)[:record["rows"]] if gate == "g1" else []
        return {"question": _question(run), "gate": record, "searches": searches}
    if not st.get("freeze") or not (run.root / "claim.md").is_file():
        raise ValueError("there is no claim to decide about: it needs a frozen card and claim.md")
    basis = from_integrity("claim_basis", run, None) or _claim_basis(run)
    return {**basis, "novelty.md": _hashes(run, ["novelty.md"]).get("novelty.md")} if gate == "g3" else basis


def subject_sha(run, gate):
    return digest(subject(run, gate))


def _returns_block(run):
    """0 for the first five returns, 1 for the next five, and so on."""
    return max(0, run.state.get("loops", 0) - 1) // MAX_RETURNS


def _last(items, gate):
    return next((x for x in reversed(items) if x.get("gate") == gate), None)


# ---- what has been decided, and what is still open ----

def current(run, gate):
    """The latest decision on this gate, approve or reject, or None when there is none or when what it
    was about has changed since."""
    last = _last(run.state.get("reviews", []), gate)
    if not last or not last.get("by") or last.get("decision") not in ("approve", "reject"):
        return None
    try:
        return last if last.get("subject_sha") == subject_sha(run, gate) else None
    except ValueError:
        return None


def approved(run, gate):
    """The current decision when it is an approval, or None."""
    last = current(run, gate)
    return last if last and last["decision"] == "approve" else None


def stopped(run):
    """True when the run has used its returns to problem choice and no person has allowed more."""
    return bool(_returns_block(run)) and not approved(run, "returns")


def _status(run):
    p = run.root / "claim.md"
    return claim_status(p.read_text(encoding="utf-8")) if p.is_file() else None


def _needed(run, status):
    """{gate: why a person must decide it}, for a claim of this status."""
    st, out = run.state, {}
    if run.gated and not run.legacy and _returns_block(run):
        out["returns"] = "the run went back to problem choice more than %d times" % (MAX_RETURNS * _returns_block(run))
    if st.get("settings", {}).get("review") == "gates":
        why = "this run asks a person at every gate"
        out.update({g: why for g in ("g1", "g2") if run.gated and st.get("gates", {}).get(g, {}).get("result") == "pass"})
        if status not in (None, "draft"):
            out["claim"] = why
            if st.get("verification"):      # g3 comes after the verification, so it is not asked for before
                out["g3"] = why
    for r in st.get("review_requests", []):
        out[r["gate"]] = "a review was requested" + (": " + plain(r["note"]) if r.get("note") else "")
    if status in LEVELS:
        out[status] = "status %s needs a person's recorded approval of the claim as it now stands" % status
    return out


def pending(run, status=None):
    """{gate: why} for every decision a person still has to make. With `status`, as if the claim
    already had that status."""
    return {g: why for g, why in _needed(run, status or _status(run)).items() if not current(run, g)}


def problems(run, status=None):
    """What the reviews still ask of the run, one line each, for `burhan check`."""
    status, out = status or _status(run), []
    waiting = pending(run, status)
    for g, why in _needed(run, status).items():
        if g in LEVELS and g != status:
            continue        # asked for early: it blocks that status, not the one below it
        if g in waiting:
            old = _last(run.state.get("reviews", []), g)
            stale = " What %s decided on %s no longer counts: its subject changed." % (plain(old.get("by")), old.get("time")) if old else ""
            out.append("%s.%s A person decides: burhan review approve %s" % (why, stale, g))
        elif g not in PROPOSALS and not approved(run, g):
            r = current(run, g)
            out.append("%s. %s rejected %s: %s" % (why, plain(r["by"]), g, plain(r["statement"])))
    return out


def status_lines(run):
    """The reviews in the words of `burhan status`."""
    waiting, done = pending(run), []
    for g in GATES:
        r = current(run, g)
        if r:
            done.append("%s %s by %s" % (g, {"approve": "approved", "reject": "rejected"}[r["decision"]], plain(r["by"])))
    out = ["reviews by a person: %s" % (", ".join(done) or "none")] if done or not waiting else []
    return out + (["WAITING for a person: %s   (burhan review approve|reject GATE)" % ", ".join(waiting)] if waiting else [])


# ---- asking and deciding ----

def ask(run, gate, note=""):
    """Record that a person must decide this gate. The caller saves nothing else."""
    note = plain(note).strip()
    if gate in PROPOSALS and not note:
        die("say what is proposed: burhan review request %s --note '...'" % gate)
    if gate not in PROPOSALS:
        try:
            subject(run, gate)
        except ValueError as e:
            die(str(e))
        if current(run, gate):
            die("%s already decided %s, and nothing it was about has changed" % (plain(current(run, gate)["by"]), gate))
    entry = {"gate": gate, "note": note, "time": now()}
    if gate in PROPOSALS:
        entry["files"] = _files(run, gate)
    run.state.setdefault("review_requests", []).append(entry)
    run.save()
    run.log("review_request", **entry)
    return entry


def _show(run, gate, decision):
    asked = _last(run.state.get("review_requests", []), gate)
    print("\nA decision for a person: %s %s" % (decision, gate))
    print("Approving means: %s." % GATES[gate])
    print("Run: %s" % plain(run.root))
    if _question(run):
        print("Question: %s" % plain(" ".join(_question(run).split())))
    if asked and asked["note"]:
        print("Asked for on %s: %s" % (asked["time"], plain(asked["note"])))
    if gate in ("g3", "claim", *LEVELS):
        tests = (run.state.get("freeze") or {}).get("tests", {})
        verdicts = run.state.get("verdicts", {})
        for t in sorted(tests, key=lambda t: (verdicts.get(t, {}).get("result") != "fail", t)):
            print("  %-4s %-10s %s" % (t, verdicts.get(t, {}).get("result", "no verdict").upper(), plain(tests[t])))
        own = problems(run)
        errors = [e for e in integrity.run_checks(run)[0] if e not in own]
        print("Machine checks: %s" % ("%d problem(s), listed by burhan check" % len(errors) if errors else "all pass"))
    print("Files, with the sha256 of each as it is now:")
    for name, sha in _files(run, gate).items():
        print("  %s  %s" % (sha, plain(name)))
    print("Read them first. The decision goes stale when what it is about changes.\n")


def _answer(prompt):
    try:
        return " ".join(plain(input(prompt)).split())
    except (EOFError, KeyboardInterrupt):
        print()
        die("stopped: nothing was recorded")


def decide(run, gate, decision):
    """Ask the person at the terminal, then record what they decided."""
    if not all(s is not None and s.isatty() for s in (sys.stdin, sys.stdout)):
        die(NO_TERMINAL)
    try:
        before = subject_sha(run, gate)
    except ValueError as e:
        die(str(e))
    if gate in PROPOSALS and subject(run, gate)["files"] != _files(run, gate):
        die("the card or the claim changed after this was proposed. Ask again: burhan review request %s --note '...'" % gate)
    _show(run, gate, decision)
    run.pause()     # a person may take long; nobody else has to wait
    by = _answer("Your name: ")
    if not re.search(r"\w", by):
        die("a decision needs a name: nothing was recorded")
    statement = _answer("Why, in your own words (%d words or more): " % MIN_WORDS)
    if len([w for w in statement.split() if re.search(r"[^\W\d_]", w)]) < MIN_WORDS:
        die("the statement needs at least %d words: nothing was recorded" % MIN_WORDS)
    code = "".join(secrets.choice("ACDEFHJKMNPRTWXY34679") for _ in range(6))
    if _answer("Type %s to confirm: " % code).upper() != code:
        die("that is not the code: nothing was recorded")
    run.resume()
    try:
        after = subject_sha(run, gate)
    except ValueError:
        after = None
    if after != before:
        die("the work changed while you were reading: nothing was recorded. Look at it again")
    entry = {"gate": gate, "by": by, "decision": decision, "statement": statement, "time": now(), "subject_sha": after}
    run.state.setdefault("reviews", []).append(entry)
    run.save()
    run.log("review", files=_files(run, gate), **entry)
    return entry


def cmd_review(args):
    if args.action != "list" and not args.gate:
        die("usage: burhan review %s GATE   (one of: %s)" % (args.action, ", ".join(GATES)))
    run = get_run(args)
    if args.action == "request":
        ask(run, args.gate, args.note or "")
        print("Requested: %s. burhan check fails until a person decides it, in their own terminal:" % args.gate)
        print("  burhan review approve %s     or     burhan review reject %s" % (args.gate, args.gate))
    elif args.action == "list":
        for r in run.state.get("reviews", []):
            stale = "" if r is current(run, r["gate"]) else "   NOT CURRENT"
            print("%s  %s %s by %s: %s%s" % (r["time"], r["decision"], r["gate"], plain(r["by"]), plain(r["statement"]), stale))
        for g, why in pending(run).items():
            print("WAITING  %s: %s" % (g, why))
        if not run.state.get("reviews") and not pending(run):
            print("no decision is recorded, and none is waiting")
    else:
        if args.note:
            die("--note goes with a request. You are asked for your reason here")
        entry = decide(run, args.gate, args.action)
        print("\nRecorded: %s %s by %s." % (entry["decision"], entry["gate"], entry["by"]))


def register(sub):
    p = sub.add_parser("review", help="decisions that belong to a person: request, approve, reject or list")
    p.add_argument("action", choices=["request", "approve", "reject", "list"])
    p.add_argument("gate", nargs="?", choices=list(GATES))
    p.add_argument("--note", help="with request: what is proposed, or what the person should look at")
    p.set_defaults(fn=cmd_review)
