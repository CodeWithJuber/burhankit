"""Freeze, evaluate, judge, check, verify: what ties a claim to its evidence."""
from __future__ import annotations

import argparse
import ast
import difflib
import json
import math
import operator
import os
import platform
import re
import shutil
import subprocess
import sys
import time

from . import gates, graph, sealed
from .core import (CODE, STATE_DIR, STATUS_LADDER, TYPES, FolderLock, _frozen_shas, _manifest, canonical,
                   card_test_lines, card_tests, claim_body, claim_status, count_evaluation, counted_evaluations, die,
                   digest, eval_command, frozen_list, frozen_script, get_run, inside, log_problems, lost_evaluations,
                   now, run_files, sections, sha256, strip_comments, with_imports)
from .ledger import (PH_RE, claim_checks, fmt, load_ledger, outside_sections, rendered_problem, resolve, support_problem,
                     unlogged_ids)
from .ledger import rests_on as made_from
from .lens import lens_errors

CARD_REQUIRED = ["Question", "In plain words", "Gap measure", "Strongest baseline", "Hypothesis",
                 "Tests", "Data and seeds", "Frozen files", "Evaluation command", "Given, not learned"]
CLAIM_REQUIRED = ["What failed", "Claim", "Scope", "Established", "Measured", "Inference",
                  "Conjecture", "Open", "Given, not learned"]
CLAIM_SECTIONS = CLAIM_REQUIRED + ["Layers", "Deviations and reruns", "What a stronger claim would need"]
# the kit's own documents: they change during a run and are nobody's verification report
KIT_FILES = {"card.md", "claim.md", "claim.rendered.md", "novelty.md", "evidence.json", "lens.md",
             "verification_request.md", "AGENTS.md", "AGENTS.burhan.md"}
HUMAN_LEVELS = ("human_explained", "peer_reviewed", "accepted")
NEEDS_G3 = "gate G3 has not passed: search for prior work again, log it in novelty.md, then burhan gate g3"
KEEP_LIMIT = 2_000_000      # bytes: a larger frozen file is hashed but its text is not kept for the diff
LINK_RE = re.compile(r"\[tests?:\s*([^\]]*)\]", re.I)
RULE_RE = re.compile(r"\{\s*pass\s+if\s+([^{}]*)\}\s*\.?\s*$", re.I)
RULE_OPS = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Eq: operator.eq}


# ---- frozen rules on card tests ----

def parse_rule(text):
    """The comparisons in a test's `{pass if E3 >= 10}` and the ledger ids they use, or None without one."""
    m = RULE_RE.search(text)
    if not m:
        if re.search(r"\{\s*pass\b", text, re.I):
            raise ValueError("the rule must be the last thing in the test, like {pass if E3 >= 10}")
        return None
    bad = ValueError("cannot read the rule '%s'. Compare ledger ids with numbers using < <= > >= == and `and`; "
                     "put any arithmetic in the ledger" % m.group(1).strip())
    try:
        tree = ast.parse(m.group(1).strip(), mode="eval").body
    except SyntaxError:
        raise bad from None
    parts, ids = tree.values if isinstance(tree, ast.BoolOp) and isinstance(tree.op, ast.And) else [tree], []
    for part in parts:
        if not isinstance(part, ast.Compare) or any(type(op) not in RULE_OPS for op in part.ops):
            raise bad
        for side in (part.left, *part.comparators):
            if isinstance(side, ast.Name):
                ids.append(side.id)
            elif not _is_number(side):
                raise bad
    if not ids:
        raise bad
    return parts, list(dict.fromkeys(ids))


def _is_number(node):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        node = node.operand
    return isinstance(node, ast.Constant) and type(node.value) in (int, float)


def rule_holds(rule, values):
    """Apply a parsed rule to the values of its ledger ids."""
    def side(node):
        if not isinstance(node, ast.Name):
            return ast.literal_eval(node)
        v = values[node.id]
        if not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError("%s is %r, which cannot be compared with a number" % (node.id, v))
        return v
    for part in rule[0]:
        sides = [side(n) for n in (part.left, *part.comparators)]
        if not all(RULE_OPS[type(op)](a, b) for op, a, b in zip(part.ops, sides, sides[1:])):
            return False
    return True


# ---- what a judgement rests on, and whether that has changed since ----

def last_eval(run):
    evals = run.state.get("evals", [])
    return evals[-1] if evals else None


def eval_problem(run):
    """Why no verdict can rest on the latest evaluation, or None when it finished cleanly."""
    e = last_eval(run)
    if not e:
        return "no evaluation has run"
    status = e.get("status", "finished")
    if status == "started":
        return "evaluation #%d is still running" % e["n"]
    if status == "interrupted":
        return "evaluation #%d was interrupted before it finished" % e["n"]
    if e["exit"] != 0:
        return "evaluation #%d ended with exit code %s" % (e["n"], e["exit"])
    return None


def _cited(ledger, ids):
    """These ledger ids and every id they are computed from."""
    out, todo = [], list(ids)
    while todo:
        key = todo.pop()
        if key in out:
            continue
        out.append(key)
        expr = ledger.get(key, {}).get("expr")
        if expr:
            try:
                todo += [n.id for n in ast.walk(ast.parse(expr, mode="eval")) if isinstance(n, ast.Name) and n.id in ledger]
            except SyntaxError:
                pass
    return sorted(out)


def _evidence_problem(run, ledger, ids, rule_ids=()):
    """Why these ledger ids cannot support a verdict, or None."""
    if not ids:
        return "it cites no number from the ledger (--evidence E1)"
    for key in ids:
        try:
            resolve(run, ledger, key)
        except Exception as e:
            return "%s does not resolve: %s" % (key, e)
    weak, n = {key: support_problem(run, ledger, key) for key in ids}, last_eval(run)["n"]
    for key in rule_ids:
        if weak[key]:
            return "its rule uses %s, which is not a number from evaluation #%d. %s" % (key, n, weak[key])
    if all(weak.values()):
        return "none of %s is a number from evaluation #%d. %s" % (", ".join(ids), n, "; ".join(weak.values()))
    return None


def values(run, ledger, ids):
    """'E3 = 25, T3 = 10': the cited numbers, for a person to hold against a test's own words."""
    out = []
    for key in ids:
        try:
            out.append("%s = %s" % (key, fmt(resolve(run, ledger, key))))
        except Exception:       # burhan check says why
            out.append("%s, which does not resolve" % key)
    return ", ".join(out) or "no number"


def _eval_id(e):
    return digest([e["n"], e.get("status"), e.get("manifest_sha")] if e else None)


def _basis(run, ids):
    """What a judgement rests on, as {name: hash}: the frozen tests and files, the latest evaluation,
    and the ledger entries it cites with their values and source files."""
    fz, e = run.state.get("freeze") or {"tests": {}, "files": {}}, last_eval(run)
    out = {"the frozen tests": digest(fz["tests"]),
           "the evaluation": _eval_id(e)}
    for f, meta in fz["files"].items():
        p = run.root / f
        out[f] = (sha256(p) if p.is_file() else "missing") + (" amended" if meta.get("unlocked") else "")
    try:
        ledger = load_ledger(run)
    except ValueError:
        ledger = {}
    for key in _cited(ledger, ids):
        entry = ledger.get(key)
        try:
            value = resolve(run, ledger, key)
        except Exception as err:
            value = "unresolved: %s" % err
        out[key] = digest([entry, repr(value)])
        if entry and "source" in entry:
            f = entry["source"].partition("#")[0]
            p = inside(run.root, f)
            out.setdefault(f, sha256(p) if p and p.is_file() else "missing")
    return out


def _claim_text(run):
    p = run.root / "claim.md"
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def claim_basis(run):
    """What a verification or a person's approval of the claim rests on: all of the above for every
    number in the claim and its verdicts, plus the verdicts and the claim's own words."""
    text, verdicts = _claim_text(run), run.state.get("verdicts", {})
    ids = [k for k, _ in PH_RE.findall(strip_comments(text))] + [i for v in verdicts.values() for i in v.get("evidence", [])]
    return {**_basis(run, ids), "the claim": digest(claim_body(text)),
            "the verdicts": digest({t: [v["result"], v.get("manual", "")] for t, v in verdicts.items()})}


def subject_sha(run):
    """One hash for the claim as it stands now. An approval that carries another one is out of date."""
    return digest(claim_basis(run))


def _changed(before, after):
    return sorted(k for k in {*before, *after} if before.get(k) != after.get(k))


def stale_verdicts(run):
    """{test: names of what changed since its verdict}. Verdicts from before schema 2 have nothing to compare."""
    if not run.state.get("freeze"):
        return {}
    out = {}
    for t, v in run.state.get("verdicts", {}).items():
        if "rests_on" in v:
            changed = _changed(v["rests_on"], _basis(run, v.get("evidence", [])))
            if changed:
                out[t] = changed
        elif not run.legacy:
            out[t] = ["its own record"]
    return out


def stale_verification(run):
    """Names of what changed since the verification; empty when it still holds or there is none."""
    ver = run.state.get("verification")
    if not ver or not run.state.get("freeze"):
        return []
    if "rests_on" not in ver:
        return [] if run.legacy else ["its own record"]
    return _changed(ver["rests_on"], claim_basis(run))


def report_problem(run, ver):
    """What is wrong with the verifier's report file, or None."""
    if not ver.get("report"):
        return "it names no report file"
    p = inside(run.root, ver["report"])
    if not p or not p.is_file():
        return "its report is not in the run folder: %s" % ver["report"]
    if sha256(p) != ver.get("report_sha"):
        return "its report %s is not the file that was recorded" % ver["report"]
    return None


def verifications(run):
    """Every recorded verification, oldest first. `same` says whether it was about the words the claim has now."""
    words, latest = digest(claim_body(_claim_text(run))), run.state.get("verification")
    earlier = [h for h in run.state.get("history", []) if h.get("kind") == "verification"]
    # a run from before schema 2 did not record the words, so only its latest verification can count for them
    return [{**v, "same": v.get("rests_on", {}).get("the claim", words if v is latest else None) == words}
            for v in earlier + ([latest] if latest else [])]


def not_confirmed(run):
    """The verifications that did not confirm the claim as it now stands. A later one does not undo them."""
    return [v for v in verifications(run) if v["same"] and v["result"] in ("partly", "refuted")]


def verification_lines(run):
    """Each recorded verification in a few words, oldest first."""
    return ["%s by %s on %s, for %s%s" % (v["result"], v["by"], v.get("time", "")[:10], "the claim as it stands" if v["same"] else
                                          "an earlier text of the claim", ": %s" % v["report"] if v.get("report") else "")
            for v in verifications(run)]


def verification_problems(run):
    """Why there is no independent verification to rely on, one line each."""
    ver = run.state.get("verification")
    out = ["%s %s the claim as it stands, and another verifier does not undo that: revise claim.md, then burhan verify pack"
           % (v["by"], "refuted" if v["result"] == "refuted" else "only partly confirmed") for v in not_confirmed(run)]
    if not ver or not ver.get("independent"):
        return ["no verification by a separate verifier is recorded (burhan verify pack, then burhan verify record)"] + out
    changed = stale_verification(run)
    if changed:
        out.append(_stale_line("the verification by %s" % ver["by"], changed, "burhan verify pack, then burhan verify record"))
    bad = report_problem(run, ver)
    if bad:
        out.append("the verification by %s cannot be relied on: %s" % (ver["by"], bad))
    if not out and ver["result"] != "confirmed":
        out.append("the verification by %s says '%s', not 'confirmed'" % (ver["by"], ver["result"]))
    return out


def _stale_line(what, changed, redo):
    return "%s is stale: %s changed after it was recorded (%s)" % (what, ", ".join(changed), redo)


def human_review(run, level):
    """The recorded approval of this level by a person, for the claim as it stands now, or None."""
    from . import review
    return review.approved(run, level)


# ---- the claim against the tests ----

def failure_lines(run):
    """The lines that must stand under 'What failed', and nothing else."""
    tests = (run.state.get("freeze") or {}).get("tests", {})
    failed = sorted(t for t, v in run.state.get("verdicts", {}).items() if v["result"] == "fail" and t in tests)
    return ["%s: FAIL. %s" % (t, tests[t]) for t in failed] + [
        "%s: finished and never judged (%s)" % (_nth(e), ", ".join(e["unjudged"])) for e in run.state.get("evals", []) if e.get("unjudged")]


def _nth(e):
    return "evaluation #%d" % e["n"]


def _never_judged(run, e):
    """The frozen tests that got no verdict from this evaluation, when it finished and could have given one."""
    if not e or e.get("status", "finished") != "finished" or e["exit"] != 0:
        return []
    st = run.state
    given = [*st.get("verdicts", {}).items(), *((h["test"], h) for h in st.get("history", []) if h.get("kind") == "verdict")]
    # a verdict from before schema 2 does not say which evaluation it is from
    judged = {t for t, v in given if v.get("rests_on", {}).get("the evaluation", _eval_id(e)) == _eval_id(e)}
    return sorted(set(st["freeze"]["tests"]) - judged)


def _said_to_fail(section):
    lines = [re.sub(r"^[-*]\s+", "", l.strip()) for l in section.splitlines() if l.strip()]
    if len(lines) == 1 and lines[0].lower().rstrip(".") in ("nothing failed", "none"):
        return []
    return lines


def statements(section):
    """A section as the units a reader takes as one statement: paragraphs and list items."""
    out, fresh = [], True
    for line in section.splitlines():
        if not line.strip():
            fresh = True
        elif fresh or re.match(r"^\s*([-*+]|\d+[.)])\s", line):
            out.append(line.strip())
            fresh = False
        else:
            out[-1] += " " + line.strip()
    return [s for s in out if s.lower().strip("-*+ .") != "none"]


def link_problems(run, secs):
    """Statements under Claim and Measured that do not rest on a passed, current test."""
    tests = (run.state.get("freeze") or {}).get("tests", {})
    verdicts, stale, out = run.state.get("verdicts", {}), stale_verdicts(run), []
    for name in ("Claim", "Measured"):
        for s in statements(secs.get(name, "")):
            links = [t for m in LINK_RE.findall(s) for t in re.split(r"[,\s]+", m) if t]
            where = "'%s' under %s" % (s if len(s) < 60 else s[:57] + "...", name)
            if not links:
                out.append("%s names no test: end it with [tests: S1]" % where)
            for t in dict.fromkeys(links):
                if t not in tests:
                    out.append("%s rests on %s, which is not a test on the frozen card" % (where, t))
                elif t not in verdicts:
                    out.append("%s rests on %s, which has no verdict" % (where, t))
                elif verdicts[t]["result"] != "pass":
                    out.append("%s rests on %s, which failed" % (where, t))
                elif t in stale:
                    out.append("%s rests on %s, whose verdict is stale" % (where, t))
    return out


def _urls(text):
    return {u.rstrip(".,;:!?*_") for u in re.findall(r"https?://[^\s)>\]|\"'`]+", strip_comments(text))}


def _eval_record_problems(run):
    """Evaluations whose manifest or log is no longer what was recorded."""
    out = []
    for e in run.state.get("evals", []):
        if not e.get("manifest_sha"):
            if not run.legacy and e.get("status") != "started":
                out.append("evaluation #%d has no manifest" % e["n"])
            continue
        p = run.root / e["manifest"]
        if not p.is_file() or sha256(p) != e["manifest_sha"]:
            out.append("the manifest of evaluation #%d is missing or was changed: %s" % (e["n"], e["manifest"]))
            continue
        m = json.loads(p.read_text(encoding="utf-8"))
        if any(m.get(k) != e.get(k) for k in m if k in e):
            out.append("the run state and the manifest of evaluation #%d no longer agree" % e["n"])
        log = run.root / e["log"]
        if m["log_sha"] and (not log.is_file() or sha256(log) != m["log_sha"]):
            out.append("the log of evaluation #%d is missing or was changed: %s" % (e["n"], e["log"]))
    return out


def run_checks(run, strict_numbers=False, status=None, without_data=False):
    """Every rule the kit can check by machine. Returns (errors, warnings). With `status`, the claim is
    checked as if it already had that status."""
    E, W = [], []
    st, root = run.state, run.root
    fz, verdicts, evals = st.get("freeze"), st.get("verdicts", {}), st.get("evals", [])
    text = _claim_text(run)
    typed = status is None
    status = status or claim_status(text)
    idx = STATUS_LADDER.index(status) if status else 0
    # A run from before schema 2 has no hashes to compare: what it cannot show is a warning, until it
    # asks for a status above 'claimed'.
    lenient = run.legacy and idx <= STATUS_LADDER.index("claimed")
    N = W if lenient else E
    unhashed = run.legacy and not any(e.get("manifest_sha") for e in evals)
    if unhashed and fz:
        N.append("this run is older than schema 2: its evaluation left no hashes, so later edits to its results would "
                 "not show. It cannot rise above 'claimed' until burhan eval --reason '...' runs again")

    if run.gated:
        for g in ("g1", "g2"):
            if st.get("gates", {}).get(g, {}).get("result") != "pass":
                E.append("gate %s has not passed (burhan gate %s ...)" % (g.upper(), g))
    E.extend(log_problems(run))
    lost = lost_evaluations(counted_evaluations(root), len(evals))
    if lost:
        E.append(lost)
    stale = stale_verdicts(run)
    if not fz:
        E.append("the problem card is not frozen (burhan freeze)")
    else:
        for f, meta in fz["files"].items():
            p = root / f
            if not p.is_file():
                E.append("frozen file is missing: %s" % f)
            elif meta.get("unlocked"):
                N.append("%s was amended: %s" % (f, "run the evaluation again (burhan eval --reason '...')"
                                                 if fz.get("command") or run.legacy else "record the verdicts again"))
            elif sha256(p) != meta["sha"]:
                E.append("frozen file changed after freeze with no amend: %s" % f)
        if evals and eval_problem(run):
            N.append("%s: no verdict can rest on it (burhan eval --reason '...')" % eval_problem(run))
        E.extend(_eval_record_problems(run))
        if _unread(run):
            W.append(_unread(run))
        for tid in fz["tests"]:
            v = verdicts.get(tid)
            if not v:
                E.append("no verdict recorded for test %s (burhan verdict %s pass|fail)" % (tid, tid))
            elif tid in stale:
                E.append(_stale_line("verdict %s" % tid, stale[tid], "judge it again: burhan verdict %s ..." % tid))
            elif not v.get("manual") and not unhashed:
                bad = _verdict_problem(run, v)
                if bad:
                    N.append("verdict %s has no support: %s" % (tid, bad))
    E.extend(sealed.problems(run, without_data))
    from . import checkpoint, contract, recurse, review    # they read the checks too, so they cannot be imported at the top
    more_errors, more_warnings = contract.problems(run)
    E.extend(review.problems(run, status) + more_errors)
    E.extend(recurse.problems(run) + checkpoint.problems(run))
    W.extend(more_warnings)

    if not text:
        E.append("claim.md is missing or empty")
        return E, W
    secs = sections(strip_comments(text))
    if status is None:
        E.append("claim.md needs exactly one line 'Status: <level>' with one of: " + ", ".join(STATUS_LADDER))
    for s in CLAIM_REQUIRED:
        if not secs.get(s, "").strip():
            E.append("claim section '%s' is missing or empty (write 'none' when there is nothing)" % s)

    kit_lines = failure_lines(run)
    said = _said_to_fail(secs.get("What failed", ""))
    if sorted(said) != sorted(kit_lines):
        for line in kit_lines:
            if line not in said:
                what = line.split(":")[0]
                (W if lenient and re.search(r"\b%s\b" % what, secs.get("What failed", "")) else E).append(
                    "%s is not reported under 'What failed' as the kit writes it (burhan failures)"
                    % ("failed test " + what if what in fz["tests"] else what + ", which nobody judged,"))
        if any(line not in kit_lines for line in said):
            N.append("'What failed' holds more than the failed tests. burhan failures writes those lines; "
                     "move your explanation to Inference")
    if kit_lines and re.search(r"nothing failed", secs.get("What failed", ""), re.I):
        E.append("'What failed' says nothing failed, but it must report: " + ", ".join(l.split(":")[0] for l in kit_lines))
    N.extend(link_problems(run, secs))
    N.extend(gates.claim_errors(run, text))
    N.extend(graph.problems(run))

    own_words = strip_comments(text)
    for line in kit_lines:      # a threshold quoted from the frozen card is not a typed result
        own_words = own_words.replace(line, "")
    more_errors, more_warnings = claim_checks(run, own_words, strict_numbers)
    E.extend(more_errors)
    W.extend(more_warnings)
    if typed and rendered_problem(run):     # burhan promote writes the page again itself
        (W if status in (None, "draft") else N).append(rendered_problem(run))
    try:
        ledger = load_ledger(run)
    except ValueError:      # said by claim_checks
        ledger = {}
    for tid, v in verdicts.items():
        for eid in v.get("evidence", []):
            if eid not in ledger:
                W.append("verdict %s cites %s, which is not in evidence.json" % (tid, eid))
        if v.get("manual"):
            W.append("verdict %s was judged by hand, not by an evaluation: %s" % (tid, v["manual"]))
        elif not v.get("by_rule") and tid in (fz or {}).get("tests", {}) and tid not in stale:
            W.append("no rule decided %s: somebody gave it %s on %s. Compare that with its words: %s"
                     % (tid, v["result"].upper(), values(run, ledger, v.get("evidence", [])), fz["tests"][tid]))
        if v["result"] == "fail" and tid.startswith("K"):
            W.append("the run's own kill test %s failed, so by its own plan the idea is wrong. Say that in the claim: %s"
                     % (tid, (fz or {}).get("tests", {}).get(tid, "")))
    marked = {f for e in evals for f in e.get("unnamed", [])}
    for key, entry in ledger.items():
        if not isinstance(entry, dict) or str(entry.get("source")).partition("#")[0] not in marked:
            continue
        try:
            unnamed = "unnamed" in made_from(run, ledger, key)
        except Exception:       # a file that changed or cannot be read, which claim_checks says
            continue
        if unnamed:
            W.append("%s reads %s, which changed while the evaluation ran and is named by no frozen file, nor by the command. "
                     "Show what wrote it" % (key, entry["source"].partition("#")[0]))

    open_text = secs.get("Open", "") + "\n" + secs.get("Conjecture", "")
    for a in st.get("assumptions", []):
        if a["status"] == "open" and not re.search(r"\b%s\b" % a["id"], open_text):
            E.append("assumption %s is unresolved and not listed under Conjecture or Open: %s"
                     % (a["id"], a["text"][:70]))
    for d in st.get("deviations", []):
        if not re.search(r"\b%s\b" % d["id"], strip_comments(text)):
            E.append("deviation %s is not reported in claim.md: %s" % (d["id"], d["text"][:70]))

    nov = root / "novelty.md"
    searched = nov.read_text(encoding="utf-8") if nov.is_file() else ""
    opened = set(st.get("sources", [])) | _urls(searched)
    for u in sorted(_urls(own_words) - opened - {s.rstrip(".,;:!?*_") for s in opened}):
        E.append("source cited but never logged as opened: %s (burhan source add URL)" % u)
    (E if st.get("schema", 1) >= 3 else W).extend(outside_sections(text, CLAIM_SECTIONS) + [
        "source cited but never logged as opened: %s (burhan source add %s)" % (x, x)
        for x in unlogged_ids(own_words, "\n".join([*st.get("sources", []), searched]))])

    if typed and idx > max([STATUS_LADDER.index(p["level"]) for p in st.get("promotions", [])], default=0):
        N.append("status %s was typed by hand: burhan promote %s checks its proof and records it" % (status, status))
    ver = st.get("verification")
    if idx >= STATUS_LADDER.index("machine_checked"):
        by_hand = not (fz or {}).get("command") and bool(verdicts) and all(v.get("manual") for v in verdicts.values())
        if eval_problem(run) and not by_hand:
            E.append("status %s needs a frozen evaluation that finished cleanly: %s" % (status, eval_problem(run)))
        E.extend("status %s: %s" % (status, line) for line in verification_problems(run))
        if run.gated and st.get("gates", {}).get("g3", {}).get("result") != "pass":
            (W if run.legacy else E).append(NEEDS_G3)
    elif ver and stale_verification(run):
        E.append(_stale_line("the verification by %s" % ver["by"], stale_verification(run),
                             "burhan verify pack, then burhan verify record"))
    if idx > 0 and (ver and ver.get("result") == "refuted" or any(v["result"] == "refuted" for v in not_confirmed(run))):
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


def _verdict_problem(run, v):
    """Why a recorded verdict has no support now, or None."""
    if eval_problem(run):
        return None         # said once for the whole run, not once for each verdict
    try:
        return _evidence_problem(run, load_ledger(run), v.get("evidence", []))
    except ValueError as e:
        return str(e)


# ---- freeze and amend ----

def _needs_rehearsal(run):
    """Full and validation runs with an evaluation script rehearse it before the freeze."""
    return run.state.get("mode") in ("full", "validation") and "M" in TYPES[run.state["type"]]


def card_problems(run, raw):
    """What stops this card from being frozen. Returns (errors, warnings)."""
    errs, warns, text = [], [], strip_comments(raw)
    secs, kinds = sections(text), TYPES[run.state["type"]]
    for s in CARD_REQUIRED:
        found = errs if s != "Evaluation command" or not run.legacy else warns
        if not secs.get(s, "").strip():
            found.append("card section '%s' is missing or empty" % s)
        elif "TODO" in secs[s]:
            found.append("card section '%s' still says TODO" % s)
    tests = card_test_lines(text)
    ids = [t for t, _ in tests]
    for t in sorted({t for t in ids if ids.count(t) > 1}):
        errs.append("test %s is on the card %d times: give each test its own id" % (t, ids.count(t)))
    for t, words in tests:
        try:
            parse_rule(words)
        except ValueError as e:
            errs.append("test %s: %s" % (t, e))
    for kind, name in (("S", "success"), ("K", "kill"), ("M", "must-not-move")):
        if kind in kinds and not any(t.startswith(kind) for t in ids):
            errs.append("no %s test: add a line '- %s1: ...' under Tests" % (name, kind))
    files = frozen_list(text)
    if not files:
        errs.append("no frozen files listed: name the evaluation script or analysis plan under 'Frozen files'")
    for f in files:
        p = inside(run.root, f)
        if not p:
            errs.append("frozen file is outside the run folder: %s. Copy it in, so the run holds what it rests on" % f)
        elif not p.is_file():
            errs.append("frozen file not found: %s" % f)
    if secs.get("Evaluation command", "").strip() and "TODO" not in secs["Evaluation command"]:
        try:
            cmd = eval_command(text)
        except ValueError as e:
            errs.append("card section 'Evaluation command': %s" % e)
        else:
            if cmd:
                errs.extend(command_problems(run, cmd, files))
            elif "M" in kinds:
                errs.append("a run of type %s needs an evaluation command on the card" % run.state["type"])
    return errs, warns


def command_problems(run, cmd, files):
    out = []
    if not frozen_script(cmd, run.root, files):
        out.append("the evaluation command must run a frozen file (%s), not only name it: `%s`. A command the kit "
                   "does not know can go in a shell script; freeze the script" % (", ".join(files), " ".join(cmd)))
    if not shutil.which(str(run.root / cmd[0]) if os.path.dirname(cmd[0]) else cmd[0]):
        out.append("command not found: %s" % cmd[0])
    return out


def _keep_frozen(run, f):
    """Keep the text of a frozen file, so a later change can be shown and not only noticed."""
    src, dst = run.root / f, run.root / STATE_DIR / "frozen" / f
    if src.stat().st_size <= KEEP_LIMIT:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)


def changes_since_freeze(run):
    """The card and the frozen files, then against now, as lines of a diff."""
    out = []
    for f, meta in run.state["freeze"]["files"].items():
        p, first = run.root / f, meta.get("first_sha")
        if not first or (p.is_file() and sha256(p) == first):
            continue
        kept = run.root / STATE_DIR / "frozen" / f
        if not p.is_file():
            out.append("%s: was frozen and is now missing" % f)
        elif not kept.is_file() or sha256(kept) != first:
            out.append("%s: changed from sha256 %s to %s. Its frozen text is not available" % (f, first[:16], sha256(p)[:16]))
        else:
            old, new = (x.read_text(encoding="utf-8", errors="replace").splitlines() for x in (kept, p))
            out += difflib.unified_diff(old, new, f + " (frozen)", f + " (now)", lineterm="")
    return out


def cmd_freeze(args):
    run = get_run(args)
    st = run.state
    if st.get("freeze"):
        die("the card is already frozen. To change a frozen file: burhan amend FILE --reason '...'")
    cardp = run.root / "card.md"
    if not cardp.is_file():
        die("card.md is missing")
    text = strip_comments(cardp.read_text(encoding="utf-8"))
    errs, warns = card_problems(run, text)
    tests, files = card_tests(text), frozen_list(text)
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
    for w in warns:
        print("warn  " + w)
    if errs:
        for e in errs:
            print("  - " + e)
        die("the card cannot be frozen yet (%d problems)" % len(errs))
    command, imported = eval_command(text), with_imports(run.root, files)[len(files):]
    st["freeze"] = {"time": now(), "tests": tests, "command": command, "files": {}}
    for f in ["card.md"] + files + imported:
        sha = sha256(run.root / f)
        st["freeze"]["files"][f] = {"sha": sha, "first_sha": sha, "unlocked": False}
        _keep_frozen(run, f)
    if args.no_sealed:
        run.deviation("no sealed held-out data: %s" % args.no_sealed, posthoc=False)
    if args.no_dry and _needs_rehearsal(run):
        run.deviation("evaluation frozen without a rehearsal: %s" % args.no_dry, posthoc=False)
    present = _manifest(run)
    (run.root / STATE_DIR / "manifest_freeze.json").write_text(json.dumps(present, indent=1) + "\n", encoding="utf-8")
    st["freeze"]["files_present"] = len(present)
    run.save()
    run.log("freeze", tests=list(tests), files=list(st["freeze"]["files"]), command=command)
    print("Frozen: card.md and %s" % ", ".join(files))
    if imported:
        print("Frozen too, because a frozen file imports it: %s" % ", ".join(imported))
    print("Tests on record: " + ", ".join("%s%s" % (t, " (the tool judges it)" if parse_rule(tests[t]) else "") for t in sorted(tests)))
    if _unread(run):
        print("Note: %s. The verifier will be told." % _unread(run))
    if command or run.legacy:
        print("Next: burhan eval" + ("" if command else " -- <the evaluation command>"))
    else:
        print("Next: burhan verdict ID pass|fail --manual '...'")


def _frozen_text(run, cmd):
    """The command and the text of the frozen files, to look for names in. The card and other prose open and write nothing."""
    out = ["'%s'" % a for a in cmd]
    for f in run.state["freeze"]["files"]:
        p = run.root / f
        if not f.endswith(".md") and p.is_file() and p.stat().st_size <= KEEP_LIMIT:
            out.append(p.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(out)


def _names_file(text, name):
    return re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(name.rpartition("/")[2]), text) is not None


def _names_folder(text, name):
    """Is the file's folder named as a place to look in: 'data', data/ or data/*.csv, and not data/other.json?"""
    folder = name.rpartition("/")[0]
    return bool(folder) and re.search(r"""['"/=]%s/?['"]|(?<![\w.-])%s/(?=[*{%%$'"\s]|$)""" % (
        re.escape(folder.rpartition("/")[2]), re.escape(folder)), text) is not None


def _unread(run):
    """What makes it doubtful that the evaluation opens the held-out data, or None."""
    cmd, held = run.state["freeze"].get("command"), run.state.get("sealed")
    if not cmd or not held:
        return None
    if any(d["exit"] == 0 and d["cmd"] == cmd for d in run.state.get("dry", [])):
        return ("nothing shows that the evaluation reads the held-out data: the same command also ran cleanly in the rehearsal, "
                "with the sealed files out of reach")
    text = _frozen_text(run, cmd)
    if not any(_names_file(text, f) or _names_folder(text, f) for f in held):
        return ("nothing shows that the evaluation reads the held-out data: neither the command nor a frozen file names %s"
                % ", ".join(held))
    return None


def _other_code(run):
    """Code and settings that no freeze covers and that changed or appeared since the freeze."""
    fz = run.state["freeze"]
    try:
        kept = json.loads((run.root / STATE_DIR / "manifest_freeze.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kept = []
    if any("sha" not in m for m in kept) or fz.get("files_present") is None:
        return []           # frozen by an older version, which kept no hashes
    then = {m["file"]: m["sha"] for m in kept}
    return [f for f, p in run_files(run.root) if p.suffix.lower() in CODE and f not in fz["files"]
            and f not in run.state.get("sealed", {}) and sha256(p) != then.get(f)]


def _few(names, most=10):
    """The first names, and how many more there are."""
    return names[:most] + (["and %d more" % (len(names) - most)] if len(names) > most else [])


def _accept_amended(run):
    """Take files that an amend unlocked as they now stand. Returns the problems; with any, nothing is taken."""
    fz, problems = run.state["freeze"], []
    amended = [f for f, m in fz["files"].items() if m.get("unlocked")]
    shas = {f: sha256(run.root / f) if (run.root / f).is_file() else None for f in fz["files"]}
    for f, sha in shas.items():
        if sha is None:
            problems.append("frozen file is missing: %s" % f)
        elif sha != fz["files"][f]["sha"] and f not in amended:
            problems.append("frozen file changed since freeze: %s. Log it first: burhan amend %s --reason '...'" % (f, f))
    tests, command, files = fz["tests"], fz.get("command"), []
    if "card.md" in amended and shas["card.md"]:
        text = (run.root / "card.md").read_text(encoding="utf-8")
        problems += card_problems(run, text)[0]
        tests, files = card_tests(text), frozen_list(text)
        gone = sorted(set(fz["tests"]) - set(tests))
        if gone:
            problems.append("test %s was on the frozen card. An amend may reword a test, not remove it" % ", ".join(gone))
        if not problems:
            command = eval_command(text)
    if problems:
        return problems
    files += [f for f in fz["files"] if f != "card.md" and f not in files]
    for f in with_imports(run.root, files) if amended else []:
        if f not in shas:
            shas[f] = sha256(run.root / f)
            fz["files"][f] = {"first_sha": shas[f]}
            _keep_frozen(run, f)
            print("Frozen too from now on: %s" % f)
    for f, sha in shas.items():
        fz["files"][f].update(sha=sha, unlocked=False)
    fz.update(tests=tests, command=command)
    return []


def cmd_amend(args):
    run = get_run(args)
    fz = run.state.get("freeze")
    if not fz:
        die("nothing is frozen yet")
    rel = run.rel(args.file)
    if rel not in fz["files"] and args.file in fz["files"]:
        rel = args.file
    if rel not in fz["files"]:
        die("%s is not a frozen file (frozen: %s)" % (args.file, ", ".join(fz["files"])))
    fz["files"][rel]["unlocked"] = True
    did = run.deviation("amended %s: %s" % (rel, args.reason), posthoc=bool(run.state.get("evals")))
    run.save()
    print("%s logged. %s is unlocked for editing and is hashed again at the next evaluation." % (did, rel))
    if run.state.get("verdicts"):
        print("Every verdict recorded so far is now stale: run the evaluation again, then judge each test again.")
    print("The claim must report %s." % did)


# ---- evaluate ----

def _evaluating(run):
    return FolderLock(run.root / STATE_DIR / "evaluating")


def settle_evals(run):
    """Mark evaluations that began and whose process is gone. They opened the sealed data all the same."""
    unfinished = [e for e in run.state.get("evals", []) if e.get("status") == "started"]
    if not unfinished:
        return
    lock = _evaluating(run)
    if lock.path.is_dir():
        if not lock.take(wait=False):
            return          # still running
        lock.drop()
        shutil.rmtree(lock.path, ignore_errors=True)
    for e in unfinished:
        e["status"] = "interrupted"
        _write_manifest(run, e)
    run.save()
    for e in unfinished:
        run.log("eval_interrupted", n=e["n"], manifest_sha=e["manifest_sha"])
        print("burhan: evaluation #%d was interrupted. It still counts as the opening of the sealed data." % e["n"],
              file=sys.stderr)


def _snapshot(run):
    out = {}
    for rel, p in run_files(run.root):
        try:
            s = p.stat()
        except OSError:     # gone since it was listed
            continue
        out[rel] = (s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    return out


def _write_manifest(run, entry):
    """One hashed file that says what an evaluation ran on and what it left behind."""
    log = run.root / entry["log"]
    data = canonical({**{k: v for k, v in entry.items() if not k.startswith("manifest")},
                      "log_sha": sha256(log) if log.is_file() else None,
                      "python": platform.python_version(), "platform": platform.platform()})
    entry["manifest"] = "%s/eval_%d.json" % (STATE_DIR, entry["n"])
    (run.root / entry["manifest"]).write_bytes(data)
    entry["manifest_sha"] = sha256(run.root / entry["manifest"])


def _eval_argv(run, given):
    """The command to run: the frozen one. What was typed may only repeat it."""
    fz = run.state["freeze"]
    frozen = fz.get("command")
    if frozen:
        if given and given != frozen:
            die("the frozen evaluation command is `%s`, and only that command counts. Run: burhan eval" % " ".join(frozen))
        return frozen
    if not run.legacy:
        die("the card names no evaluation command. Judge each test with: burhan verdict ID pass|fail --manual '...'")
    if not given:
        die("usage: burhan eval --reason '...' -- <command>  (this card was frozen without an evaluation command)")
    return given


def cmd_eval(args):
    run = get_run(args)
    st = run.state
    if not st.get("freeze"):
        die("freeze the card first (burhan freeze). The test is written before the result.")
    given = list(args.cmd or [])
    given = given[1:] if given[:1] == ["--"] else given
    before = last_eval(run)
    if before and before.get("status") == "started":
        die("evaluation #%d is still running" % before["n"])
    if before and not args.reason:
        die("the sealed data was already opened by evaluation #%d. A rerun needs --reason '...' "
            "and is logged as a deviation." % before["n"])
    unjudged = _never_judged(run, before)       # by the tests as they were for that evaluation
    bad = _accept_amended(run)
    if not bad:
        cmd = _eval_argv(run, given)
        bad = command_problems(run, cmd, [f for f in st["freeze"]["files"] if f != "card.md"])
    bad = bad or sealed.restore(run) or sealed.problems(run)
    if bad:
        die("the evaluation did not run.\n  - " + "\n  - ".join(bad))

    n, t0 = len(st.setdefault("evals", [])) + 1, time.time()
    entry = {"n": n, "status": "started", "started": now(), "time": now(), "cmd": cmd, "exit": None, "seconds": None,
             "log": "%s/eval_%d.txt" % (STATE_DIR, n), "frozen": {f: m["sha"] for f, m in st["freeze"]["files"].items()},
             "sealed": dict(st.get("sealed", {})), "outputs": {}, "manifest": None, "manifest_sha": None}
    other = _other_code(run)
    if other:
        entry["other_code"] = _few(other, 50)
    if before:
        entry["reason"] = args.reason
        if unjudged:
            before["unjudged"] = unjudged
        run.deviation("evaluation rerun #%d: %s%s" % (n, args.reason, " (%s finished and was never judged for %s)" % (
            _nth(before), ", ".join(unjudged)) if unjudged else ""), posthoc=True)
    lock = _evaluating(run)
    lock.path.mkdir(exist_ok=True)
    lock.take()
    st["evals"].append(entry)
    run.save()
    count_evaluation(run, entry)
    run.log("eval_started", n=n, cmd=cmd)
    log, err = run.root / entry["log"], run.root / STATE_DIR / ("eval_%d.err" % n)
    files = _snapshot(run)
    run.pause()
    try:
        with open(log, "wb") as fo, open(err, "wb") as fe:
            # the child inherits the lock: when this process is killed, the evaluation counts as running until it ends
            code = subprocess.run(cmd, cwd=run.root, stdout=fo, stderr=fe, **lock.for_child()).returncode
    finally:
        run.resume()
        if err.is_file():
            if err.stat().st_size:
                with open(log, "ab") as fo:
                    fo.write(b"\n--- stderr ---\n" + err.read_bytes())
            err.unlink()
    entry = run.state["evals"][n - 1]
    after = _snapshot(run)
    entry.update(status="finished", time=now(), exit=code, seconds=round(time.time() - t0, 1),
                 outputs={f: sha256(run.root / f) for f in after if after[f] != files.get(f)})
    text = _frozen_text(run, cmd)
    unnamed = sorted(f for f in entry["outputs"] if not _names_file(text, f))
    if unnamed:
        entry["unnamed"] = unnamed
    _write_manifest(run, entry)
    run.save()
    lock.drop()
    shutil.rmtree(lock.path, ignore_errors=True)
    run.log("eval", **{k: entry[k] for k in ("n", "cmd", "exit", "seconds", "log", "manifest_sha")})
    sys.stdout.write(log.read_text(encoding="utf-8", errors="replace")[-6000:])
    print("\nburhan: evaluation #%d finished with exit code %d (log: %s)" % (n, code, entry["log"]))
    print("Changed while it ran: %s" % (", ".join(_few(sorted(entry["outputs"]))) or "no file"))
    if unnamed:
        print("Named by no frozen file, nor by the command: %s. A number read from there is labelled so." % ", ".join(_few(unnamed)))
    if other:
        print("Not frozen, and changed or new since the freeze: %s. It is recorded, and the verifier will be told." % ", ".join(_few(other)))
    if unjudged:
        print("%s finished and was never judged for %s. That is on record: burhan failures writes it under 'What failed'."
              % (_nth(before).capitalize(), ", ".join(unjudged)))
    if code:
        print("No verdict can rest on it. Fix the cause, then: burhan eval --reason '...'")
    sys.exit(code)


# ---- judge ----

def cmd_verdict(args):
    run = get_run(args)
    st = run.state
    fz = st.get("freeze")
    if not fz:
        die("freeze the card first")
    if args.test not in fz["tests"]:
        die("%s is not a test on the frozen card (tests: %s)" % (args.test, ", ".join(sorted(fz["tests"]))))
    ids = [e for e in re.split(r"[,\s]+", args.evidence or "") if e]
    try:
        rule = parse_rule(fz["tests"][args.test])
        ledger = load_ledger(run)
    except ValueError as e:
        die(str(e))
    result = args.result
    if args.manual:
        if "M" in TYPES[st["type"]] and not run.legacy:
            die("--manual is for math and review runs. A run of type %s is judged on a number from its evaluation"
                % st["type"])
        if rule:
            die("%s has a rule on the frozen card, so the tool judges it: burhan verdict %s" % (args.test, args.test))
        if not fz.get("command") and any(m.get("unlocked") for m in fz["files"].values()):
            bad = _accept_amended(run)      # with no evaluation to rerun, judging again is what takes the amended plan
            if bad:
                die(bad[0])
    else:
        bad = eval_problem(run)
        if bad:
            die("%s, so %s cannot be judged (burhan eval)" % (bad, args.test))
        if any(m.get("unlocked") for m in fz["files"].values()) and not run.legacy:
            die("a frozen file was amended after the evaluation: run it again first (burhan eval --reason '...')")
        ids = list(dict.fromkeys((rule[1] if rule else []) + ids))
        if rule or not run.legacy or last_eval(run).get("manifest_sha"):
            bad = _evidence_problem(run, ledger, ids, rule[1] if rule else ())
            if bad:
                die("%s cannot be judged: %s" % (args.test, bad))
    if rule:
        try:
            holds = rule_holds(rule, {k: resolve(run, ledger, k) for k in rule[1]})
        except ValueError as e:
            die(str(e))
        judged = "pass" if holds else "fail"
        if result and result != judged:
            die("the rule on the frozen card gives %s for %s, not %s (%s)" % (
                judged.upper(), args.test, result, values(run, ledger, rule[1])))
        result = judged
    if not result:
        die("say how it came out: burhan verdict %s pass|fail" % args.test)

    v = st.setdefault("verdicts", {})
    old = v.get(args.test)
    if old and old["result"] != result:
        if not args.reason:
            die("%s already has the verdict %s. Changing it needs --reason '...' and is logged as a deviation."
                % (args.test, old["result"]))
        run.deviation("verdict for %s changed from %s to %s: %s" % (args.test, old["result"], result, args.reason), posthoc=True)
    if old:
        st.setdefault("history", []).append({"kind": "verdict", "test": args.test, **old})
    v[args.test] = {"result": result, "time": now(), "note": args.note or "", "evidence": ids,
                    "manual": args.manual or "", "by_rule": bool(rule), "rests_on": _basis(run, ids)}
    run.save()
    run.log("verdict", test=args.test, **{k: x for k, x in v[args.test].items() if k != "rests_on"},
            rests_on=digest(v[args.test]["rests_on"]))
    how = " by hand" if args.manual else " by its frozen rule" if rule else ""
    print("%s: %s%s   (%s)" % (args.test, result.upper(), how, fz["tests"][args.test]))
    if ids:
        print("  on: %s%s" % (values(run, ledger, ids), "" if rule else ". Does that meet the words above? No rule decided it, so "
                              "the verifier is asked to compare them."))
    if args.manual:
        print("Judged by hand: the claim stays at 'claimed' until an independent verifier's report is recorded.")
    if result == "fail":
        print("A failed test stands as written. `burhan failures` writes it under 'What failed' in claim.md.")


def cmd_failures(args):
    """Write the kit's own lines under 'What failed'. Other text there is left for its author to move."""
    run = get_run(args)
    p = run.root / "claim.md"
    if not p.is_file():
        die("claim.md is missing")
    text = p.read_text(encoding="utf-8")
    m = re.search(r"^#{1,4}\s+What failed[ \t]*\n(.*?)(?=^#{1,4}\s|\Z)", text, re.M | re.S)
    if not m:
        die("claim.md has no section 'What failed'")
    kit = failure_lines(run)
    old = [l for l in m.group(1).splitlines() if not re.match(r"^\s*([-*]\s+)?([SKMP]\d+: FAIL\. .*|evaluation #\d+: finished and never judged \(.*\)|nothing failed\.?|none\.?)\s*$", l, re.I)]
    body = "\n\n".join(kit or ["Nothing failed."]) + "\n\n" + re.sub(r"\A\s+|\s+\Z", "", "\n".join(old))
    p.write_text(text[:m.start(1)] + body.rstrip() + "\n\n" + text[m.end(1):], encoding="utf-8")
    print("What failed: " + ("; ".join(kit) if kit else "nothing"))
    missing = sorted(set((run.state.get("freeze") or {}).get("tests", {})) - set(run.state.get("verdicts", {})))
    if missing:
        print("Not judged yet: " + ", ".join(missing))
    if strip_comments("\n".join(old)).strip():
        print("Your own text is still in that section. Move it to Inference: burhan check wants only the lines above.")


# ---- check and verify ----

def cmd_check(args):
    run = get_run(args)
    status = claim_status(_claim_text(run))
    if args.unless_draft and (status == "draft" or not (run.root / "claim.md").is_file()):
        return
    errors, warnings = run_checks(run, strict_numbers=args.strict_numbers, without_data=args.without_data)
    away = sealed.absent(run) if args.without_data else []
    warnings += ["the sealed data %s is not here, so it was not checked (--without-data)" % f for f in away]
    for w in warnings:
        print("warn  " + w)
    for e in errors:
        print("FAIL  " + e)
    if errors:
        print("\n%d problem(s). The claim is not ready." % len(errors))
        sys.exit(1)
    print("PASS  every machine check holds%s. Status on the claim: %s" % (", but the held-out data was not checked" if away else "", status))


def _request(run):
    """The text of verification_request.md."""
    st = run.state
    fz, verdicts, stale = st["freeze"], st.get("verdicts", {}), stale_verdicts(run)
    order = sorted(fz["tests"], key=lambda t: (verdicts.get(t, {}).get("result") != "fail", t))
    ledger, evals = load_ledger(run), st.get("evals", [])
    L = ["# Verification request", ""]
    for t in order:
        if t.startswith("K") and verdicts.get(t, {}).get("result") == "fail":
            L += ["**The run's own kill test %s failed: %s** By its own plan the idea is wrong. Read the claim with that in mind."
                  % (t, fz["tests"][t]), ""]
    L += ["You are an independent verifier. You did not build this work. Try hard to show it is wrong.",
         "", "## Rules", "",
         "1. Work on a copy. Never modify the original folder.",
         "2. Recompute the key numbers with code you write yourself.",
         "3. Where it is cheap, rerun from scratch with a new seed, and test on data nobody has used.",
         "4. Audit for leakage: does anything read held-out data, future states or the answer?",
         "5. Check the comparison is fair: equal training, and a control that differs only in the claimed factor.",
         "6. For each claim report CONFIRMED, PARTLY or NOT CONFIRMED, with your numbers beside the claimed ones.",
         "7. Say whether the interpretation follows from the numbers. Fix nothing.",
         "8. Write the report as one file. It is saved in the run folder and its hash is recorded. If the claim, "
         "its numbers or the evaluation change after this request, your verification no longer counts for it.", "",
         "## Pre-registered tests and their verdicts (failed first)", ""]
    L += ["- %s finished and was never judged for %s before the next one ran. Its output is in %s"
          % (_nth(e), ", ".join(e["unjudged"]), e["log"]) for e in evals if e.get("unjudged")]
    for t in order:
        v = verdicts.get(t)
        notes = [] if not v else [w for w in (
            "Note: " + v["note"] if v.get("note") else "",
            "Judged by hand: " + v["manual"] if v.get("manual") else "",
            "Judged on: " + ", ".join(v["evidence"]) if v.get("evidence") else "",
            "STALE: %s changed after this verdict" % ", ".join(stale[t]) if t in stale else "") if w]
        L.append(" ".join(["- %s: %s. %s" % (t, v["result"].upper() if v else "NO VERDICT", fz["tests"][t])] + notes))
    L += ["", "## Decided without a rule: compare the words with the numbers", ""]
    L += ["- %s was given %s. Its words: %s. Its numbers: %s" % (t, verdicts[t]["result"].upper(), fz["tests"][t].rstrip("."),
                                                               values(run, ledger, verdicts[t]["evidence"]))
          for t in order if t in verdicts and verdicts[t].get("evidence") and not verdicts[t].get("by_rule")] or ["- none"]
    L += ["", "## Deviations logged", ""]
    L += ["- %s: %s" % (d["id"], d["text"]) for d in st.get("deviations", [])] or ["- none"]
    diff = changes_since_freeze(run)
    L += ["", "## Changes to the card and the frozen files since the freeze", ""]
    L += ["`-` is the text that was frozen before any result, `+` the text now. Judge the tests by both.", "",
          "````diff", *diff, "````"] if diff else ["- none"]
    L += ["", "## Open assumptions", ""]
    L += ["- %s: %s" % (a["id"], a["text"]) for a in st.get("assumptions", []) if a["status"] == "open"] or ["- none"]
    L += ["", "## Assumptions marked as measured, and what the measurement covered", ""]
    L += ["- %s: %s Covered: %s. Evidence: %s" % (a["id"], a["text"], a.get("covers", "NOT STATED"), a.get("evidence", ""))
          for a in st.get("assumptions", []) if a["status"] == "measured"] or ["- none"]
    L += ["", "## Assumptions marked as sourced or dropped, and the evidence that was given", ""]
    L += ["- %s (%s): %s. Evidence: %s" % (a["id"], a["status"], a["text"].rstrip("."), a.get("evidence", ""))
          for a in st.get("assumptions", []) if a["status"] in ("sourced", "dropped")] or ["- none"]
    L += ["", "## Earlier verifications of this run", ""]
    L += ["- %s" % said for said in verification_lines(run)] or ["- none"]
    L += ["", "## Timeline", "", "- card frozen: %s" % fz["time"]]
    L += ["- %s existed for %d s before it was sealed" % (f, t["seconds_unsealed"])
          for f, t in st.get("seal_times", {}).items()]
    if fz.get("files_present") is not None:
        L.append("- %d files existed at the freeze; they are listed with their times in %s/manifest_freeze.json. "
                 "Check which models and results were made before the tests were fixed." % (fz["files_present"], STATE_DIR))
    L += ["", "## Claimed numbers", "", "| Id | Value | Source |", "| --- | --- | --- |"]
    for key in ledger:
        try:
            val = fmt(resolve(run, ledger, key))
        except Exception as e:
            val = "UNRESOLVED: %s" % e
        L.append("| %s | %s | %s |" % (key, val, ledger[key].get("source") or ledger[key].get("expr") or "constant"))
    L += ["", "## Frozen files (sha256)", ""]
    L += ["- %s  %s" % (f, (m["sha"] or "missing")[:16]) for f, m in fz["files"].items()]
    L += ["", "## Evaluation runs", ""]
    for e in evals:
        end = "exit %s" % e["exit"] if e.get("status", "finished") == "finished" else e["status"].upper()
        L.append("- #%d: `%s` %s%s" % (e["n"], " ".join(e["cmd"]), end, "" if not e.get("manifest") else
                                       ". Changed while it ran: %s. Manifest: %s" % (", ".join(sorted(e["outputs"])) or "nothing", e["manifest"])))
        if e.get("unnamed"):
            L.append("  - named by no frozen file, nor by the command: %s. Find out what wrote it." % ", ".join(_few(e["unnamed"])))
        if e.get("other_code"):
            L.append("  - not frozen, and changed or new since the freeze: %s. Find out whether the evaluation uses it."
                     % ", ".join(e["other_code"]))
    L += [] if evals else ["- none"]
    if _unread(run):
        L.append("- %s. Check that the evaluation really read it." % _unread(run))
    L += ["", "The claim itself is in claim.md. Read it after you have formed your own view of the numbers.", ""]
    return "\n".join(L)


def cmd_verify(args):
    run = get_run(args)
    st = run.state
    if args.action == "pack":
        if not st.get("freeze"):
            die("freeze and evaluate before asking for verification")
        try:
            text = _request(run)
        except ValueError as e:
            die(str(e))
        (run.root / "verification_request.md").write_text(text, encoding="utf-8")
        st["pack"] = {"time": now(), "rests_on": claim_basis(run)}
        run.save()
        run.log("verify_pack", subject_sha=digest(st["pack"]["rests_on"]))
        print("wrote verification_request.md. Give it to a verifier with a separate context, or to a person.")
        print("Save the report in this folder, then: burhan verify record --by NAME --result ... --independent --report FILE")
        return
    if not args.by or not args.result:
        die("usage: burhan verify record --by NAME --result confirmed|partly|refuted [--independent] [--report FILE]")
    if not st.get("freeze"):
        die("freeze and evaluate before recording a verification")
    rel = report_sha = ""
    if args.report:
        rel = run.rel(args.report) or ""
        if not rel or not inside(run.root, rel) or not (run.root / rel).is_file() or not (run.root / rel).read_bytes().strip():
            die("the report must be a file with text in it, inside the run folder: %s" % args.report)
        if rel in KIT_FILES or rel in st["freeze"]["files"] or rel.startswith(STATE_DIR + "/"):
            die("%s is part of the run, not a verifier's report" % rel)
        report_sha = sha256(run.root / rel)
    if args.independent and not run.legacy and not rel:
        die("an independent verification needs its report in the run folder: --report FILE")
    # what the verifier saw is the claim as it was packed, not as it is now
    pack = st.get("pack")
    if not pack and not run.legacy:
        die("no request was packed: burhan verify pack fixes what the verifier is asked to judge")
    rests_on = pack["rests_on"] if pack else claim_basis(run)
    changed = _changed(rests_on, claim_basis(run))
    if changed:
        die("%s changed after the request was packed, so the verifier did not see it. Run burhan verify pack again "
            "and have the report brought up to date" % ", ".join(changed))
    for old in [st.get("verification"), *st.get("history", [])]:
        if old and report_sha and old.get("report_sha") == report_sha and _changed(old.get("rests_on", {}), rests_on):
            die("%s was already recorded for an earlier version of this claim. The verifier has to look at this one" % rel)
    if st.get("verification"):
        st.setdefault("history", []).append({"kind": "verification", **st["verification"]})
    st["verification"] = {"by": args.by, "result": args.result, "independent": bool(args.independent),
                          "report": rel, "report_sha": report_sha, "time": now(), "rests_on": rests_on}
    run.save()
    run.log("verify_record", **{**st["verification"], "rests_on": digest(rests_on)})
    print("verification recorded: %s by %s" % (args.result, args.by))
    if not args.independent:
        print("Not marked independent: the status cannot rise above claimed.")
    if args.result == "partly":
        print("Partly confirmed: revise the claim to what was confirmed, then pack it again for the verifier.")


def register(sub):
    p = sub.add_parser("freeze", help="freeze the card and the evaluation before any result")
    p.add_argument("--no-sealed", metavar="REASON")
    p.add_argument("--no-dry", metavar="REASON", help="freeze without a rehearsal; logged as a deviation")
    p.set_defaults(fn=cmd_freeze)

    p = sub.add_parser("eval", help="run the evaluation command that was frozen on the card")
    p.add_argument("--reason", help="needed for any run after the first")
    p.add_argument("cmd", nargs=argparse.REMAINDER, help="optional; it must be the frozen command")
    p.set_defaults(fn=cmd_eval)

    p = sub.add_parser("amend", help="unlock a frozen file and log the deviation")
    p.add_argument("file")
    p.add_argument("--reason", required=True)
    p.set_defaults(fn=cmd_amend)

    p = sub.add_parser("verdict", help="record pass or fail for a pre-registered test")
    p.add_argument("test")
    p.add_argument("result", nargs="?", choices=["pass", "fail"], help="left out when the test has a frozen rule")
    p.add_argument("--evidence", help="ledger ids, comma separated")
    p.add_argument("--note")
    p.add_argument("--manual", help="math and review runs: how a test with no evaluation was judged")
    p.add_argument("--reason", help="needed to change a recorded verdict")
    p.set_defaults(fn=cmd_verdict)

    p = sub.add_parser("failures", help="write the failed tests under 'What failed' in claim.md")
    p.set_defaults(fn=cmd_failures)

    p = sub.add_parser("check", help="run every machine check on the run and its claim")
    p.add_argument("--strict-numbers", action="store_true", help="flag every typed number in a run older than schema 2")
    p.add_argument("--unless-draft", action="store_true", help="say nothing while the claim is a draft (for git hooks)")
    p.add_argument("--without-data", action="store_true",
                   help="for a checkout without the held-out data, as in CI: a sealed file that is missing is a warning")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("verify", help="pack a request for an independent verifier, or record the result")
    p.add_argument("action", choices=["pack", "record"])
    p.add_argument("--by")
    p.add_argument("--result", choices=["confirmed", "partly", "refuted"])
    p.add_argument("--independent", action="store_true", help="the verifier had a separate context and did not build the work")
    p.add_argument("--report", help="the verifier's report, a file in the run folder")
    p.set_defaults(fn=cmd_verify)
