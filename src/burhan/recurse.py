"""Child runs: a part that stays stuck becomes its own run, inside limits.

A child lives in child_runs/ID inside its parent, with its own card, sealed data, evaluation and claim. Its
files are its own evidence and never its parent's. The parent gets one statement about how the child ended,
stored as reported material, and still has to run its own test."""
from __future__ import annotations

import argparse
import calendar
import contextlib
import io
import json
import os
import re
import time

from . import contract, graph, integrity, review, sealed
from .core import SKIP, TYPES, Run, claim_status, die, get_run, holds_run, inside, log_problems, now, sections, strip_comments
from .ledger import PH_RE, load_ledger
from .lens import lens_done, lens_on

FOLDER = "child_runs"
SKIP.add(FOLDER)        # so no snapshot, manifest or list of outputs of the parent holds a child's file
LIMITS = {"depth": 3, "questions": 8, "hours": None}
MOST = 1000
FOR = ("test", "assumption", "hypothesis")
LEFT = ("What is left: answer with what is known, weaken the claim to what was shown, or park the question with the "
        "condition that would restart it")


# ---- the tree ----

def line_of(run):
    """This run and the runs above it, up to the root. ValueError when a parent is not where it was."""
    out = [run]
    while out[-1].state.get("parent"):
        here, name = out[-1].root, out[-1].state["parent"]["id"]
        up = here.parent.parent
        if here != up / FOLDER / name or not holds_run(up):
            raise ValueError("this is the child run %s, and the run that started it is not in %s" % (name, up))
        out.append(Run(up))
    return out


def open_child(run, c):
    """The child as a run, or None when its folder is gone or cannot be read."""
    folder = run.root / FOLDER / c["id"]
    try:
        return Run(folder) if holds_run(folder) else None
    except (OSError, ValueError):
        return None


def _below(run):
    for c in run.state.get("children", []):
        child = open_child(run, c)
        if child:
            yield c["id"], child
            yield from _below(child)


def limits(root):
    return {**LIMITS, **root.state.get("limits", {})}


def _seconds(stamp):
    return calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ"))


def _later(stamp, seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(_seconds(stamp) + seconds))


def _end(run, root):
    """When the time for this part of the tree is up, or None without a limit. The clock starts with the first child."""
    hours, tree = limits(root)["hours"], root.state.get("tree", [])
    ends = [(run.state.get("parent") or {}).get("until"),
            hours and _later(tree[0]["time"] if tree else now(), hours * 3600)]
    return min((e for e in ends if e), default=None)


def limit_hit(root, depth, end):
    """Which limit stops another child at this depth, or None."""
    most, tree = limits(root), root.state.get("tree", [])
    if depth > most["depth"]:
        return "a child may be at most %d level(s) below the root" % most["depth"]
    if len(tree) >= most["questions"]:
        return "all %d child questions of this tree are used" % most["questions"]
    if end and tree and now() < tree[-1]["time"]:
        return "the clock reads earlier than when %s was started, so the time limit cannot be checked" % tree[-1]["id"]
    if end and now() >= end:
        return "the time was up at %s" % end
    return None


def asked_before(root, question):
    """What in this tree already asks this: (where, its text) of every close question."""
    asked = [("the root question", review._question(root))] + [(t["id"], t["question"]) for t in root.state.get("tree", [])]
    model = graph._model()
    return [(where, text) for where, text in asked if text and graph.compare(text, question, model)[0] == "close"]


# ---- start ----

def _start(run, args):
    st, question = run.state, " ".join((args.text or "").split())
    if not question:
        die("usage: burhan child start 'the one question that is stuck' [--for S1] [--why '...']")
    if run.legacy:
        die("this run is older than schema 2 and keeps its sealed data in place, where a child could read it. "
            "Start the question as a run of its own: burhan init")
    try:
        line = line_of(run)
    except ValueError as e:
        die(str(e))
    root, depth = line[-1], len(line)
    if root is not run:
        root.resume()       # always from the child upwards, so two commands never wait for each other
    end = _end(run, root)
    hit = limit_hit(root, depth, end)
    if hit:
        die("no further child question can start: %s. %s. Only a person should raise a limit; it is logged as a "
            "deviation: burhan child limits --reason '...'" % (hit, LEFT))
    nodes = graph._nodes(run, {})
    kind = next((k for k in FOR if args.target in nodes[k]), None)
    if args.target and not kind:
        die("--for takes a test, an assumption or a hypothesis of this run (recorded: %s)"
            % (", ".join(i for k in FOR for i in nodes[k]) or "none"))
    if lens_on(run) and "stuck" not in lens_done(run):
        die("write the lens line for the stuck point first: burhan lens stuck --at STATE ...")
    same, reason = asked_before(root, question), " ".join((args.keep_both or "").split())
    if same and not reason:
        die("this is close to a question that is already asked in this tree:\n  - %s\nUse that one, or say why this one "
            "is needed too: --keep-both '...'" % "\n  - ".join("%s: %s" % s for s in same))
    name, began = "Q%d" % (len(root.state.get("tree", [])) + 1), now()
    folder = run.root / FOLDER / name
    if os.path.lexists(folder):
        die("%s/%s is there already, and this run did not start it. Move it away" % (FOLDER, name))
    until = end and _later(began, (_seconds(end) - _seconds(began)) // 2)
    child = {"id": name, "question": question, "for": args.target, "why": args.why or "", "started": began, "until": until,
             "status": "open", "evals": len(st.get("evals", []))}
    if same:
        child["keep_both"] = reason
    # on record before the folder exists: a start that was cut short still counts
    root.state.setdefault("tree", []).append({"id": name, "in": (st.get("parent") or {}).get("id"), "question": question, "time": began})
    if root is not run:
        root.save()
        root.log("child_question", **root.state["tree"][-1])
    st.setdefault("children", []).append(child)
    run.save()
    run.log("child_started", **child)
    _make(run, child, folder, depth, args.type or st["type"])
    left = limits(root)["questions"] - len(root.state["tree"])
    print("%s started in %s/%s: %s" % (name, FOLDER, name, question))
    print("Level %d of %d. Child questions left in the whole tree: %d. Time: %s." % (
        depth, limits(root)["depth"], left, "until %s, half of what was left" % until if until else
        "no limit is set (burhan child limits --hours N)"))
    print("Work in that folder: cd %s/%s && burhan status. When it is done, here: burhan child close %s" % (FOLDER, name, name))


def _make(run, c, folder, depth, kind):
    from . import cli       # it lists this module, so it cannot be imported at the top
    mode = "pilot" if run.pilot else "light"
    with contextlib.redirect_stdout(io.StringIO()):
        cli.cmd_init(argparse.Namespace(dir=str(folder), type=kind, mode=mode, lens=run.state["lens"], source=None,
                                        review=run.state.get("settings", {}).get("review")))
    card = folder / "card.md"
    card.write_text(contract.prefill(card.read_text(), {"predicate": {"question": c["question"]}}))
    child = Run(folder)
    child.state["parent"] = {**{k: c[k] for k in ("id", "question", "for", "why", "started", "until")}, "depth": depth}
    if lens_on(run):
        why = "the root run opened with this line, and the child question %s does not repeat it" % c["id"]
        child.state["lens_log"] = [{"state": s, "at": "", "passage": "", "source": "", "action": "", "skip": why, "time": now()}
                                   for s in ("S0", "G1", "G2", "G3")]
        with open(folder / "lens.md", "a") as f:
            f.write("| S0, G1, G2, G3 | skipped |  |  | skip: %s |\n" % why)
    child.save()
    child.log("child_of", **child.state["parent"])


# ---- end ----

def fired(run):
    """Kill tests that fired, with a verdict that still holds."""
    stale = integrity.stale_verdicts(run)
    return sorted(t for t, v in run.state.get("verdicts", {}).items() if t[0] == "K" and v["result"] == "fail" and t not in stale)


def outcome(child):
    """How a child ends, and what still stops that. Nobody chooses it: a kill test that fired refutes."""
    if fired(child):
        return "refuted", log_problems(child) + integrity._eval_record_problems(child) + sealed.problems(child) + problems(child)
    draft = claim_status(integrity._claim_text(child)) in (None, "draft")
    return "answered", ["its claim is still a draft (burhan promote claimed)"] * draft + integrity.run_checks(child)[0]


def changed_since(run, c):
    """What no longer holds about a child that ended with a result, or None."""
    if c["status"] not in ("answered", "refuted"):
        return None
    child = open_child(run, c)
    if not child:
        return "its folder is gone or cannot be read, so nobody can check what it found"
    return None if integrity.subject_sha(child) == c["subject"] else "it changed after that. Take the result again: burhan child close %s" % c["id"]


def _close(run, c):
    child = open_child(run, c)
    if not child:
        die("%s/%s holds no run that can be read. Park it: burhan child park %s --reason '...'" % (FOLDER, c["id"], c["id"]))
    if c["status"] in ("answered", "refuted") and not changed_since(run, c):
        die("%s already ended as %s, and it has not changed since" % (c["id"], c["status"]))
    how, bad = outcome(child)
    if bad:
        die("%s cannot end as %s yet:\n  - %s" % (c["id"], how, "\n  - ".join(bad)))
    statement = contract.evaluation(child)
    said = statement["predicate"]
    said["standing"] = "reported"       # whatever it shows in its own run, here nobody has measured it
    said["data"]["child"] = {"id": c["id"], "for": c["for"], "outcome": how}
    bad = contract.problems_in(statement)
    if bad:
        die("%s does not fit the shared contract:\n  - %s" % (c["id"], "\n  - ".join(bad)))
    raw = (json.dumps(statement, indent=1, ensure_ascii=False) + "\n").encode()
    held, _ = contract.keep(run, raw, statement, c["id"])
    _finish(run, c, status=how, statement=held["id"], subject=integrity.subject_sha(child))
    print("%s ended: %s. Its statement is stored as %s, reported material." % (c["id"], how, held["id"]))
    if " ".join(said["question"].split()) != c["question"]:
        print("Its card now asks something else than it was started with: %s" % review.plain(said["question"]))
    q, target, nodes = c["id"], c["for"], graph._nodes(run, {})
    if target in nodes["test"]:
        print("It passes no test here. Run your own test again: burhan eval --reason 'after %s', then judge %s." % (q, target))
    elif target in nodes["assumption"]:
        print("%s stays open. Measure it in this run, or resolve it as sourced and name %s as the evidence." % (target, q))
    elif target in nodes["hypothesis"]:
        print("%s still stands as its own tests in this run say (burhan graph)." % target)


def _park(run, c, reason):
    if c["status"] != "open" and not changed_since(run, c):
        die("%s already ended as %s" % (c["id"], c["status"]))
    reason, by = " ".join((reason or "").split()), ""
    desk = open_child(run, c) or run        # a person decides in the child; when its folder is gone, here
    asked, said = review._last(desk.state.get("review_requests", []), "park"), review.current(desk, "park")
    if said and said["decision"] == "reject":
        die("%s rejected parking %s: %s" % (review.plain(said["by"]), c["id"], review.plain(said["statement"])))
    if not said and (asked or run.state.get("settings", {}).get("review") == "gates"):
        die("a person decides whether %s is parked. In %s: %sburhan review approve park" % (
            c["id"], desk.root, "" if asked else "burhan review request park --note '...', then "))
    if said:
        by, reason = said["by"], reason or asked["note"]
    if not reason:
        die("parking %s needs --reason '...': what stopped it, and what would restart it" % c["id"])
    _finish(run, c, status="parked", reason=reason, by=by)
    print("%s is parked%s. The claim must list it under Open: %s: %s" % (c["id"], " as %s decided" % by if by else "", c["id"], reason))


def _finish(run, c, **how):
    for k in ("statement", "subject", "reason", "by"):
        c.pop(k, None)
    c.update(ended=now(), **how)
    if c["status"] != "parked" and c["until"] and c["ended"] > c["until"]:
        print("%s logged: it ended after its time was up." % run.deviation(
            "child question %s ended at %s, after its time limit of %s" % (c["id"], c["ended"], c["until"]), posthoc=bool(run.state.get("evals"))))
    run.save()
    run.log("child_ended", **c)


# ---- what a parent may not make of a child ----

def _names(ident, text):
    return re.search(r"\b%s\b" % re.escape(ident), PH_RE.sub("", text or "")) is not None


def problems(run):
    """What is wrong between this run, its children and the runs above it, one line each."""
    out, st, kids = [], run.state, run.state.get("children", [])
    folder = run.root / FOLDER
    for d in sorted(folder.iterdir()) if folder.is_dir() else []:
        if d.name not in {c["id"] for c in kids} and (holds_run(d) or not d.name.startswith(".")):
            out.append("%s/%s was not started with burhan child start: no limit counts it, and no list of this run's files "
                       "shows it" % (FOLDER, d.name))
    out += _shared_data(run)
    if not kids:
        return out
    secs = sections(strip_comments(integrity._claim_text(run)))
    for c in kids:
        q, target, verdicts = c["id"], c["for"], st.get("verdicts", {})
        if c["status"] == "open":
            out.append("child question %s is still open: %s (burhan child close %s, or burhan child park %s --reason '...')"
                       % (q, c["question"][:70], q, q))
        elif changed_since(run, c):
            out.append("child question %s ended as %s, but %s" % (q, c["status"], changed_since(run, c)))
        if c["status"] == "parked" and not _names(q, secs.get("Open", "")):
            out.append("child question %s was parked and is not listed under Open: %s" % (q, c["reason"][:70]))
        if c["status"] == "refuted" and not any(_names(q, s) for s in secs.values()):
            out.append("child question %s was refuted, and claim.md does not say so" % q)
        for s in ("Claim", "Established", "Measured"):
            if _names(q, secs.get(s, "")):
                out.append("%s stands under %s, but what a child found is only reported here. Measure it in this run, or move "
                           "it to Inference or Open" % (q, s))
        for t, v in verdicts.items():
            if _names(q, v.get("manual")):
                out.append("verdict %s was judged by pointing at %s. A child's result never passes a test of its parent" % (t, q))
        v, last = verdicts.get(target, {}), integrity.last_eval(run)
        if v.get("result") == "pass" and not v.get("manual") and last and last["n"] <= c["evals"] and v["time"] >= c["started"] \
                and any(h.get("test") == target and h.get("result") == "fail" for h in st.get("history", [])):
            out.append("%s had failed when %s was started, and it passes now on the same evaluation. Run your own test again: "
                       "burhan eval --reason 'after %s'" % (target, q, q))
        for a in st.get("assumptions", []):
            if a["status"] == "open" or not _names(q, a.get("evidence")):
                continue
            if a["id"] != target or c["status"] != "answered":
                out.append("%s was resolved with %s, which %s" % (a["id"], q, "was started for %s" % (target or "nothing in particular")
                                                                  if a["id"] != target else "is " + c["status"]))
            elif a["status"] == "measured":
                out.append("%s says measured and points at %s. That is reported, not measured here: resolve it as sourced, or "
                           "measure it in this run" % (a["id"], q))
    return out + _borrowed(run)


def _borrowed(run):
    """Files of a child that this run uses as if they were its own evidence."""
    st, out = run.state, []
    try:
        names = [("%s reads" % k, e["source"].partition("#")[0]) for k, e in load_ledger(run).items() if isinstance(e, dict) and "source" in e]
    except ValueError:      # burhan check says so
        names = []
    names.append(("the verification rests on", (st.get("verification") or {}).get("report")))
    for what, name in names:
        if name and (run.rel(run.root / name) or "").startswith(FOLDER + "/"):
            out.append("%s %s, a file of a child run. It is not evidence here" % (what, name))
    for f in (st.get("freeze") or {}).get("files", {}):
        p = inside(run.root, f)
        if f != "card.md" and p and p.is_file() and p.stat().st_size <= integrity.KEEP_LIMIT and FOLDER.encode() in p.read_bytes():
            out.append("%s names %s: an evaluation may not read what a child found. Copy the code you need into this run" % (f, FOLDER))
    return out


def _opened(run):
    """When this run opened its sealed data, or None."""
    times = [run.state.get("unsealed"), *(e.get("started") or e["time"] for e in run.state.get("evals", [])[:1])]
    return min((t for t in times if t), default=None)


def _shared_data(run):
    """Sealed data of this run that another run of the tree opened first. It was not unseen here."""
    try:
        root = line_of(run)[-1]
    except ValueError:      # a copy of a child, away from its parent
        return []
    mine, own, out = {sha: rel for rel, sha in run.state.get("sealed", {}).items()}, _opened(run), []
    for name, other in [("the root run", root), *_below(root)] if mine else []:
        first = _opened(other)
        if other.root != run.root and first and (not own or first <= own):
            out += ["the sealed data %s was opened by %s at %s, so it is not unseen here. Use other data"
                    % (mine[sha], name, first) for sha in other.state.get("sealed", {}).values() if sha in mine]
    return out


def next_step(run):
    """What a parent waits for and what a child does at its end, for `burhan status`. None: the run goes on as usual."""
    todo = next((c for c in run.state.get("children", []) if c["status"] == "open"), None)
    if todo:
        return "this run waits for the child question %s: cd %s/%s && burhan status, then here: burhan child close %s (or park)" % (
            todo["id"], FOLDER, todo["id"], todo["id"])
    link = run.state.get("parent")
    if not link:
        return None
    back = "%%s. In the parent run: burhan child close %s, or burhan child park %s --reason '...'" % (link["id"], link["id"])
    if fired(run):
        return back % ("the kill test %s fired, so this question is refuted" % ", ".join(fired(run)))
    if link["until"] and now() >= link["until"]:
        return back % ("the time for this question was up at %s. %s" % (link["until"], LEFT))
    if claim_status(integrity._claim_text(run)) not in (None, "draft") and not integrity.run_checks(run)[0]:
        return back % "this question has its answer"
    return None


# ---- commands ----

def _limits(run, args):
    if run.state.get("parent"):
        die("the limits belong to the root run and cover the whole tree. Set them there")
    given = {k: getattr(args, k) for k in LIMITS if getattr(args, k) is not None}
    if any(not 0 < v <= MOST for v in given.values()):
        die("a limit is more than 0 and at most %d" % MOST)
    old = limits(run)
    raised = [k for k, v in given.items() if old[k] is not None and v > old[k]]
    if raised and (run.state.get("tree") or run.state.get("freeze")):
        reason = " ".join((args.reason or "").split())
        if not reason:
            die("the work is under way, so raising a limit needs --reason '...' and is logged as a deviation")
        print("%s logged. The claim must report it." % run.deviation("limit on child questions raised (%s): %s" % (
            ", ".join("%s from %g to %g" % (k, old[k], given[k]) for k in raised), reason), posthoc=bool(run.state.get("evals"))))
    if given:
        run.state["limits"] = {**old, **given}
        run.save()
        run.log("child_limits", **run.state["limits"])
    _list(run)


def _list(run):
    link = run.state.get("parent")
    try:
        root = line_of(run)[-1]
    except ValueError as e:
        print("%s." % str(e).capitalize())
        root = run
    if link:
        print("This run is the child question %s, level %d%s%s" % (link["id"], link["depth"], ", for " + link["for"] if link["for"] else "",
                                                                  ", until " + link["until"] if link["until"] else ""))
    most, used = limits(root), len(root.state.get("tree", []))
    print("Limits for the whole tree: %d level(s), %d child question(s) (%d used), %s" % (
        most["depth"], most["questions"], used, "%g hour(s) from the first child, until %s" % (most["hours"], _end(root, root))
        if most["hours"] else "no time limit"))
    for c in run.state.get("children", []):
        gone = changed_since(run, c)
        print("%s [%s%s] %s" % (c["id"], c["status"], ", for " + c["for"] if c["for"] else "", c["question"]))
        print("   in %s/%s, started %s%s%s" % (FOLDER, c["id"], c["started"], ", ended " + c["ended"] if c.get("ended") else
                                               ", until " + c["until"] if c["until"] else "", ", reported as " + c["statement"] if c.get("statement") else ""))
        for words in (c.get("reason") and "parked%s: %s" % (" by " + review.plain(c["by"]) if c["by"] else "", c["reason"]), gone and "but " + gone):
            if words:
                print("   " + words)


def cmd_child(args):
    run = get_run(args)
    if args.action in ("start", "limits", "list"):
        return {"start": _start, "limits": _limits, "list": lambda run, _: _list(run)}[args.action](run, args)
    c = next((c for c in run.state.get("children", []) if c["id"] == args.text), None)
    if not c:
        link = run.state.get("parent") or {}
        die("no child question %s here (recorded: %s)%s" % (args.text or "''", ", ".join(c["id"] for c in run.state.get("children", [])) or "none",
                                                          ". This run is %s itself: end it from its parent, in ../.." % link["id"]
                                                          if link and link["id"] == args.text else ""))
    _close(run, c) if args.action == "close" else _park(run, c, args.reason)


def register(sub):
    p = sub.add_parser("child", help="give a stuck part its own run, inside limits, and take back what it found")
    p.add_argument("action", choices=["start", "list", "close", "park", "limits"])
    p.add_argument("text", nargs="?", help="the question (start), or the id of a child (close, park)")
    p.add_argument("--for", dest="target", metavar="ID", help="the test, assumption or hypothesis of this run it is for")
    p.add_argument("--why", help="why this part is stuck")
    p.add_argument("--type", choices=sorted(TYPES), help="with start; the type of this run when left out")
    p.add_argument("--keep-both", metavar="REASON", help="why the question is needed beside a close one in the tree")
    p.add_argument("--reason", help="why it is parked, or why a limit is raised")
    p.add_argument("--depth", type=int, help="with limits: levels of child questions below the root (%d)" % LIMITS["depth"])
    p.add_argument("--questions", type=int, help="with limits: child questions in the whole tree (%d)" % LIMITS["questions"])
    p.add_argument("--hours", type=float, help="with limits: hours for the whole tree, from its first child (no limit)")
    p.set_defaults(fn=cmd_child)
