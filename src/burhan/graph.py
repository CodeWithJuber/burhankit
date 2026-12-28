"""Hypotheses: what tests each one, how it stands, and whether it is already recorded."""
from __future__ import annotations

import ast
import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from . import integrity     # it imports this module too, so its names are looked up when they are used
from .core import card_tests, claim_status, die, get_run, now, sections, strip_comments
from .ledger import fmt, load_ledger, resolve

# Links a person records: relation -> what it goes from and to. The rest the run already holds.
LINKS = {"tests": ("test", "hypothesis"), "assumes": ("hypothesis", "assumption"), "informs": ("source", "hypothesis"),
         "refines": ("hypothesis", "hypothesis"), "replaces": ("hypothesis", "hypothesis"),
         "competes_with": ("hypothesis", "hypothesis")}
DERIVED = {"measures": ("evidence", "test", "burhan verdict ID --evidence E1"),
           "computed_from": ("evidence", "evidence", "burhan evidence add ID --expr '...'"),
           "rests_on": ("claim", "test", "[tests: S1] in claim.md")}
NO_CIRCLE = ("refines", "replaces", "assumes", "computed_from")


# ---- what the run holds ----

def _nodes(run, ledger):
    """{kind: {id: text}}. An id is unique only within its kind: a ledger id may also be called S1."""
    st, card = run.state, run.root / "card.md"
    if st.get("freeze"):
        tests = st["freeze"]["tests"]
    else:       # before the freeze a test may be linked as the card has it now
        tests = {t: x for t, x in card_tests(card.read_text(encoding="utf-8")).items() if "TODO" not in x} if card.is_file() else {}
    return {"hypothesis": {h["id"]: h["text"] for h in st.get("hypotheses", [])}, "test": tests,
            "evidence": {k: str(e.get("source") or e.get("expr") or e.get("const")) for k, e in ledger.items()},
            "assumption": {a["id"]: a["text"] for a in st.get("assumptions", [])},
            "source": {u: u for u in st.get("sources", [])},
            "claim": {"claim": "Status: %s" % claim_status(integrity._claim_text(run))}}


def _recorded(run, relation=None):
    return [l for l in run.state.get("links", []) if not l.get("removed") and relation in (None, l["relation"])]


def _ledger(run):
    """The ledger, or an empty one when it cannot be read: burhan check says so."""
    try:
        return {k: e for k, e in load_ledger(run).items() if isinstance(e, dict)}
    except (ValueError, AttributeError):
        return {}


def _claim(run):
    """The text under Claim and Measured, and the tests it rests on."""
    secs = sections(strip_comments(integrity._claim_text(run)))
    text = "\n\n".join(secs.get(name, "") for name in ("Claim", "Measured"))
    return text, list(dict.fromkeys(t for m in integrity.LINK_RE.findall(text) for t in re.split(r"[,\s]+", m) if t))


def _derived(run, ledger):
    """The links nobody has to record, read from the verdicts, the ledger and the claim."""
    out = [(e, "measures", t) for t, v in run.state.get("verdicts", {}).items() for e in v.get("evidence", [])]
    for key, entry in ledger.items():
        try:
            tree = ast.parse(str(entry.get("expr") or "0"), mode="eval")
        except (SyntaxError, ValueError):
            continue
        out += [(key, "computed_from", n) for n in sorted({n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} & ledger.keys())]
    return [{"from": a, "relation": r, "to": b} for a, r, b in out + [("claim", "rests_on", t) for t in _claim(run)[1]]]


def _circle(pairs):
    """The names that stand in a circle of links, or between two circles."""
    pairs = set(pairs)
    while True:
        starts, ends = {a for a, _ in pairs}, {b for _, b in pairs}
        kept = {(a, b) for a, b in pairs if b in starts and a in ends}
        if kept == pairs:
            return sorted(starts)
        pairs = kept


# ---- how a hypothesis stands ----

def standings(run):
    """{hypothesis: (standing, why)}, worked out from the verdicts each time and never stored.

    refuted    a kill test fired
    stale      a verdict it needs is out of date
    open       a test has no verdict yet, or nothing that was judged could speak for it
    mixed      every test is judged, no kill test fired, and another test failed
    supported  every test passed, and one of them was a success test or a prediction

    A kill test that did not fire and a must-not-move test that held leave a hypothesis alive. They are
    not evidence for it. Nor is a test that was linked when its result could already be known: it may
    count against the hypothesis, not for it."""
    verdicts, stale, out = run.state.get("verdicts", {}), integrity.stale_verdicts(run), {}
    for h in run.state.get("hypotheses", []):
        links = {l["from"]: l for l in _recorded(run, "tests") if l["to"] == h["id"]}
        came_out = {t: verdicts.get(t, {}).get("result") for t in sorted(links)}
        failed = [t for t in came_out if came_out[t] == "fail"]
        fired = [t for t in failed if t.startswith("K") and t not in stale]
        waiting = [t for t in came_out if not came_out[t]]
        speaks = [t for t in came_out if t[0] in "SP"]
        early = [t for t in speaks if not links[t].get("after_result")]
        if fired:
            how = "refuted", "%s fired" % ", ".join(fired)
        elif stale.keys() & links.keys():
            how = "stale", "the verdict is out of date for %s" % ", ".join(sorted(stale.keys() & links.keys()))
        elif not links:
            how = "open", "no test is linked to it"
        elif waiting:
            how = "open", "there is no verdict yet for %s" % ", ".join(waiting)
        elif failed:
            how = "mixed", "%s failed, and no kill test fired" % ", ".join(failed)
        elif early:
            how = "supported", "%s passed" % ", ".join(early)
        elif speaks:
            how = "open", "a result that could already be known cannot support it (%s)" % ", ".join(speaks)
        else:
            how = "open", "a kill or must-not-move test can count against it, not for it (%s)" % ", ".join(came_out)
        out[h["id"]] = how
    return out


def problems(run):
    """What is wrong between the hypotheses, their tests and the claim, one line each. A run that
    records no hypothesis has none."""
    hyps = {h["id"]: h for h in run.state.get("hypotheses", [])}
    if not hyps:
        return []
    ledger, out = _ledger(run), []
    nodes, how, tested = _nodes(run, ledger), standings(run), _recorded(run, "tests")
    for l in _recorded(run):
        for end, kind in zip(("from", "to"), LINKS[l["relation"]]):
            if l[end] not in nodes[kind]:
                link = "%s %s %s" % (l["from"], l["relation"], l["to"])
                out.append("the link '%s' points to %s, which is no longer there (burhan link %s --remove --reason '...')"
                           % (link, l[end], link))
    for relation in NO_CIRCLE:
        circle = _circle((l["from"], l["to"]) for l in _recorded(run) + _derived(run, ledger) if l["relation"] == relation)
        if circle:
            out.append("'%s' goes round in a circle: %s" % (relation, ", ".join(circle)))
    if run.state.get("freeze"):
        loose = sorted(nodes["test"].keys() - {l["from"] for l in tested})
        if loose:
            out.append("no hypothesis is linked to %s, so nothing shows what a result there speaks for or against "
                       "(burhan link %s tests H1)" % (", ".join(loose), loose[0]))
    text, used = _claim(run)
    for t in used:
        links = [l for l in tested if l["from"] == t and l["to"] in hyps]
        gone = [l["to"] for l in links if hyps[l["to"]].get("retired") or how[l["to"]][0] == "refuted"]
        if gone and not any(l["to"] not in gone and not l.get("after_result") for l in links):
            h = gone[0]
            out.append("the claim rests on %s, a test of %s, which %s" % (t, h, "is refuted: " + how[h][1] if how[h][0] == "refuted"
                                                                          else "was retired: " + hyps[h]["retired"]["reason"]))
    for h in hyps:
        if re.search(r"\b%s\b" % h, text) and not any(l["to"] == h for l in tested):
            out.append("the claim names %s, which has no test" % h)
    return out


# ---- is this hypothesis already recorded? ----

CLOSE = 0.65        # share of words in common that makes two hypotheses close; tests/test_graph.py holds the pairs
CLOSE_MODEL = 0.55  # the same for the cosine of two model2vec embeddings
WORTH_A_LOOK = 0.4  # below CLOSE, and still enough to show the nearest one: a rewording shares few words
MODEL_VAR = "BURHAN_MODEL2VEC"
# Words that point up or down. Verbs are matched by their stem, comparatives as written: "lower" points
# down, while "low" is a plain word.
_UP = "increase raise rise climb boost improve enhance strengthen accelerate expand extend lengthen widen grow " \
      "help promote encourage stimulate enable up above"
_DOWN = "decrease lower reduce reduction cut drop fall decline diminish shrink weaken worsen shorten narrow degrade " \
        "deteriorate harm hurt hinder impair damage prevent inhibit suppress block stop lessen minimise down below"
_MORE = "more most higher greater larger bigger better best faster quicker stronger longer wider heavier warmer hotter " \
        "richer safer easier cheaper earlier quickly rapidly useful"
_LESS = "less least fewer fewest smaller worse worst slower slows slowed slowing weaker shorter narrower lighter cooler " \
        "colder poorer riskier harder dearer later slowly useless rarely seldom"
_BEATS, _LOSES = {"beat", "outperform", "exceed", "surpass", "outdo"}, {"underperform", "trail", "lag"}
_NOT = {"not", "no", "never", "none", "without", "cannot", "neither", "fail", "fails", "failed", "lack", "lacks", "unable", "hardly"}
_EMPTY = set("a an the of in on at to for from by with and or as than that which who whose it its their them they this these "
             "those there is are was were be been being do does did done has have had having will would can could may might "
             "make makes made give gives gave given get gets got use uses used using take takes taking taken so such very much "
             "many also often when while if once because then ones one's nor any behind per".split())
_AMOUNT = set("number numbers amount amounts level levels degree extent risk risks chance chances likelihood".split())
_LATER = {"when", "after", "once", "if", "because", "with", "under", "whenever"}     # what follows is the cause
_MUTUAL = {"correl", "associ", "relat", "differ", "equal", "similar", "interact", "coexist"}
_IRREGULAR = {"children": "child", "people": "person", "men": "man", "women": "woman", "mice": "mouse", "daily": "day",
              "yearly": "year", "rose": "rise", "risen": "rise", "grew": "grow", "grown": "grow", "fell": "fall", "fallen": "fall",
              "shrank": "shrink", "shrunk": "shrink", "affect": "effect", "affects": "effect", "affected": "effect"}
_NUMBERS = {w: float(n) for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen twenty".split())}
_NUMBERS.update(thirty=30.0, forty=40.0, fifty=50.0, sixty=60.0, seventy=70.0, eighty=80.0, ninety=90.0, hundred=100.0,
                thousand=1000.0, million=1e6, billion=1e9)
_UNITS = {u: names[0] for names in (l.split() for l in (
    "% percent", "ms millisecond milliseconds", "s sec second seconds", "min minute minutes", "h hr hour hours",
    "day days", "week weeks", "month months", "year years", "mg milligram milligrams", "g gram grams", "kg kilogram kilograms",
    "mm millimetre millimetres millimeter millimeters", "cm centimetre centimetres centimeter centimeters",
    "m metre metres meter meters", "km kilometre kilometres kilometer kilometers", "mile miles", "k kelvin", "c celsius",
    "kb", "mb", "gb", "tb", "hz", "khz", "mhz", "ghz")) for u in names}
_NUMBER = r"(?:(?<![\w.)-])[-\u2212])?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:e[+-]?\d+)?"
_TOKEN = re.compile(_NUMBER + r"|[^\W_]+(?:['\u2019][^\W\d_]+)?|%", re.I)
# said in one way before the words are read: a bound on a number does not point up or down
_PHRASES = [(re.compile(pattern, re.I), put) for pattern, put in (
    (r"\bat least\b|\bno (less|fewer) than\b|\u2265|>=", " minimum "), (r"\bat most\b|\bup to\b|\bno more than\b|\u2264|<=", " maximum "),
    (r"\b(less|fewer|lower|smaller) than (?=\d)|\bbelow (?=\d)|<", " under "),
    (r"\b(more|greater|higher|larger) than (?=\d)|\babove (?=\d)|>", " over "),
    (r"\bspeed(s|ing|ed)?\b(.*?)\bup\b", r"accelerate\2"), (r"\b(lose|loses|lost) to\b", "underperform"),
    (r"\bper cent\b", "percent"), (r"n['\u2019]t\b", " not"))]


def _stem(word):
    word = _IRREGULAR.get(word, word)

    def cut(word, ends, keep):
        for end, put in ends:
            left = word[:-len(end)]
            if word.endswith(end) and len(left) >= keep and re.search("[aeiouy]", left):
                return left + put
        return word

    if not re.search(r"(ss|us|is|eed)$", word):
        word = cut(word, (("ies", "y"), ("ied", "y"), ("ings", ""), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")), 3)
    word = cut(word, (("ation", ""), ("ment", ""), ("ness", ""), ("ity", ""), ("ly", "")), 4)
    word = cut(cut(word, (("e", ""), ("y", "")), 3), (("at", ""),), 5)
    word = re.sub(r"([^aeious])\1$", r"\1", word)
    return re.sub(r"our$", "or", re.sub(r"(?<=...)is$", "iz", word))


_SIGN = {**{_stem(w): 1 for w in _UP.split()}, **{_stem(w): -1 for w in _DOWN.split()}}
_COMPARE = {**{w: 1 for w in _MORE.split()}, **{w: -1 for w in _LESS.split()}}


class Reading:
    """A hypothesis as the comparison sees it: content words by stem and in order, which way its
    direction words point, its numbers and its names."""

    def __init__(self, text):
        text = unicodedata.normalize("NFKC", " ".join(text.split()))
        text = text.lower() if text.isupper() else text
        for pattern, put in _PHRASES:
            text = pattern.sub(put, text)
        self.words, self.order, self.signs, self.numbers, self.names, self.said = [], [], [], Counter(), set(), []
        raw, flip, low, value = _TOKEN.findall(text), 1, "", None
        for i, word in enumerate(raw):
            before, low, counted = low, re.sub(r"['\u2019]s$", "", word.lower()), value is not None
            value = _NUMBERS.get(low)
            if value is None and re.fullmatch(_NUMBER, low):
                value = float(low.replace(",", "").replace("\u2212", "-"))
            stem = _stem(low)
            if value is not None:
                self._word("%g" % value, word)
                self.numbers[value, _UNITS.get(raw[i + 1].lower(), "") if i + 1 < len(raw) else ""] += 1
            elif counted and low in _UNITS:
                self._word(_UNITS[low], word)
            elif word == "A" and (i or re.search(r"[^su]s$|^(and|or)$", " ".join(raw[1:2]))):   # "A beats B", not "A tax"
                self._word(low, word, name=True)
            elif low in _NOT:
                flip = -flip
            elif stem in _BEATS or stem in _LOSES:
                self.order.append("than")
                flip = self._point(flip if stem in _BEATS else -flip)
            elif low in _COMPARE or stem in _SIGN:
                if low not in ("up", "down") or not (before in _COMPARE or _stem(before) in _SIGN):     # "slows down" points once
                    flip = self._point(flip * (_COMPARE.get(low) or _SIGN[stem]))
            elif low == "than":
                self.order.append("than")
            elif word[1:] != word[1:].lower() or re.search(r"\d", word):        # GSM8K, mRNA, DNAs
                self._word(low[:-1] if re.search(r"[A-Z\d]s$", word) else low, word, name=True)
            elif low in _AMOUNT and (raw[i + 1:i + 2] == ["of"] or self.said and self.said[-1] == raw[i - 1]):
                pass            # "the number of deer" and "deer numbers" are about deer
            elif low not in _EMPTY:
                self._word(stem, word, name=word[0].isupper() and (i > 0 or len(word) == 1))
        if flip < 0:
            self.signs.append(-1)
        self.cause_last = bool(_LATER & {w.lower() for w in raw[1:]}) \
            or bool(re.search(r"\b(is|are|was|were|been|being|be)\b.*\bby\b", text, re.I))

    def _word(self, stem, word, name=False):
        self.words.append(stem)
        self.order.append(stem)
        self.said.append(word)
        if name:
            self.names.add(stem)

    def _point(self, sign):
        self.signs.append(sign)
        self.order.append("direction")
        return 1


def _named(reading, names):
    return " ".join(reading.said[reading.words.index(n)] for n in sorted(names))


def _crossed(a, b):
    """Whether what stands on the left of the relation in one stands on its right in the other."""
    both = [w for w in dict.fromkeys(a.order) if w in b.order]
    for pivot in ["than"] if "than" in both else both:
        i, j = a.order.index(pivot), b.order.index(pivot)
        left_a, right_a, left_b, right_b = (Counter(w for w in part if w not in ("than", "direction"))
                                            for part in (a.order[:i], a.order[i + 1:], b.order[:j], b.order[j + 1:]))
        if (left_a - left_b) & (right_b - right_a) and (right_a - right_b) & (left_b - left_a):
            return True
    return False


def compare(one, two, model=None):
    """(relation, likeness, detail) of two hypotheses. The relation is `close`, `opposite`, `differs in`
    or `other`. Likeness is the share of content words they have in common, from 0 to 1."""
    a, b = Reading(one), Reading(two)
    words_a, words_b, turned = Counter(a.words), Counter(b.words), 1
    for x in list(words_a - words_b):
        for y in list(words_b - words_a):
            if any(x == p + y or y == p + x for p in ("un", "in", "im", "ir", "il", "non", "dis")) \
                    or x.replace("less", "ful") == y or y.replace("less", "ful") == x:
                words_b[x], turned = words_b[x] + words_b.pop(y), -turned
    total = sum(words_a.values()) + sum(words_b.values())
    likeness = 2 * sum((words_a & words_b).values()) / total if total else float(a.order == b.order)
    how, enough = likeness, CLOSE
    if model and likeness < CLOSE:
        how, enough = model(one, two), CLOSE_MODEL
    if how < enough:
        return "other", how, ""

    if a.numbers - b.numbers and b.numbers - a.numbers:
        def said(numbers):
            return ", ".join(("%g %s" % n).strip() for n in sorted(numbers))
        return "differs in", how, "%s / %s" % (said(a.numbers - b.numbers), said(b.numbers - a.numbers))
    only_a, only_b = a.names - words_b.keys(), b.names - words_a.keys()
    if only_a and only_b:
        return "differs in", how, "%s / %s" % (_named(a, only_a), _named(b, only_b))
    if a.words == b.words and len(a.signs) == len(b.signs):
        flipped = a.signs != b.signs
    else:
        flipped = math.prod(a.signs) != math.prod(b.signs) * turned
    crossed = _crossed(a, b) and not _MUTUAL & words_a.keys() & words_b.keys()
    if "than" in a.order and "than" in b.order:
        if crossed and flipped:         # "A is faster than B" and "B is slower than A" say the same
            crossed = flipped = False
    elif a.cause_last != b.cause_last:      # "X raises Y" and "Y rises with X" too
        crossed = False
    if crossed:
        return "differs in", how, "which is which: the two sides are swapped"
    changes = [c for c in SequenceMatcher(None, a.words, b.words, autojunk=False).get_opcodes() if c[0] != "equal"]
    if len(changes) == 1 and changes[0][0] == "replace" and turned > 0:     # one thing put in the place of another
        _, i, j, k, l = changes[0]
        return "differs in", how, "%s / %s" % (" ".join(a.said[i:j]), " ".join(b.said[k:l]))
    return "opposite" if flipped else "close", how, ""


def _model():
    """The likeness of two sentences by a model2vec model in a local folder, or None. Nothing is downloaded."""
    folder = os.environ.get(MODEL_VAR)
    if not folder:
        return None
    try:
        if not Path(folder).is_dir():       # the library would take a name that is no folder as a model to fetch
            raise OSError("it is not a folder")
        os.environ["HF_HUB_OFFLINE"] = "1"
        from model2vec import StaticModel
        model = StaticModel.from_pretrained(Path(folder).resolve())
    except Exception as e:      # not installed, or not a model
        print("burhan: %s=%s cannot be used (%s). Comparing words only." % (MODEL_VAR, folder, e), file=sys.stderr)
        return None

    def likeness(one, two):
        x, y = (v.astype(float) for v in model.encode([one, two]))
        size = math.sqrt((x @ x) * (y @ y))
        return float(x @ y / size) if size else 0.0
    return likeness


# ---- commands ----

def cmd_hypothesis(args):
    run = get_run(args)
    hyps = run.state.setdefault("hypotheses", [])
    text, reason, keep_both = (" ".join((x or "").split()) for x in (args.text, args.reason, args.keep_both))
    if args.action == "retire":
        h = next((h for h in hyps if h["id"] == text), None)
        if not h:
            die("no hypothesis with id %s (recorded: %s)" % (text or "''", ", ".join(h["id"] for h in hyps) or "none"))
        if not reason:
            die("retiring %s needs --reason '...'" % h["id"])
        if h.get("retired"):
            die("%s was already retired: %s" % (h["id"], h["retired"]["reason"]))
        h["retired"] = {"time": now(), "reason": reason}
        run.save()
        run.log("hypothesis_retired", id=h["id"], reason=reason)
        print("%s is retired. It stays on record with its tests." % h["id"])
        return
    if not text:
        die("usage: burhan hypothesis add 'one statement a test could refute'")
    model = _model() if hyps else None
    found = sorted(((h, *compare(h["text"], text, model)) for h in hyps), key=lambda f: -f[2])
    close = [f for f in found if f[1] == "close"]

    def shown(h, likeness):
        return "%s (%d%% alike%s): %s" % (h["id"], round(100 * likeness),
                                          ", retired: " + h["retired"]["reason"] if h.get("retired") else "", h["text"])
    if close and not keep_both:
        die("this is close to\n  - %s\nUse the one that is there, or say why both are needed: --keep-both '...'"
            % "\n  - ".join(shown(h, likeness) for h, _, likeness, _ in close))
    new = {"id": "H%d" % (len(hyps) + 1), "text": text, "time": now()}
    if keep_both:
        new.update(keep_both=keep_both, close_to=[h["id"] for h, *_ in close])
    hyps.append(new)
    run.save()
    run.log("hypothesis", **new)
    print("%s recorded: %s" % (new["id"], text))
    for h, relation, likeness, detail in found:
        if relation in ("opposite", "differs in"):
            print("  %s %s" % ("opposite of" if relation == "opposite" else "differs in %s from" % detail, shown(h, likeness)))
    if found and found[0][1] == "other" and found[0][2] >= WORTH_A_LOOK:
        print("  nearest: %s\n  The words do not show whether both say the same. Read it before you go on." % shown(found[0][0], found[0][2]))
    print("Next: say which tests on the card test it: burhan link S1 tests %s" % new["id"])


def cmd_link(args):
    run = get_run(args)
    st, a, relation, b = run.state, args.source, args.relation, args.target
    if relation in DERIVED:
        die("'%s' is read from the run and not typed: %s" % (relation, DERIVED[relation][2]))
    if relation not in LINKS:
        die("'%s' is not a link (one of: %s)" % (relation, ", ".join("%s %s %s" % (x, r, y) for r, (x, y) in LINKS.items())))
    same = [(a, b), (b, a)] if relation == "competes_with" else [(a, b)]
    old = next((l for l in _recorded(run, relation) if (l["from"], l["to"]) in same), None)
    nodes = _nodes(run, {})
    known = relation == "tests" and (bool(st.get("evals")) or a in st.get("verdicts", {}))      # its result may be known
    if args.remove:
        if not old:
            die("there is no link '%s %s %s'" % (a, relation, b))
        if not (args.reason or "").strip():
            die("removing a link needs --reason '...'")
        if known and a in nodes["test"]:
            die("%s has been evaluated, so what it tests stays on record. Retire %s if it no longer stands" % (a, b))
        old["removed"] = {"time": now(), "reason": args.reason}
        run.save()
        run.log("link_removed", **{k: old[k] for k in ("from", "relation", "to")}, reason=args.reason)
        print("removed: %s %s %s" % (a, relation, b))
        return
    for name, kind in zip((a, b), LINKS[relation]):
        if name not in nodes[kind]:
            other = next((k for k in nodes if name in nodes[k]), None)
            die("'%s' goes from a %s to a%s %s. %s" % (
                relation, LINKS[relation][0], "n" if LINKS[relation][1][0] == "a" else "", LINKS[relation][1],
                "%s is a%s %s" % (name, "n" if other[0] in "ae" else "", other) if other else
                "There is no %s %s (one of: %s)" % (kind, name, ", ".join(nodes[kind]) or "none recorded")))
    if old:
        die("that link is already recorded")
    if a == b:
        die("%s cannot be linked to itself" % a)
    if relation in NO_CIRCLE and _circle([(l["from"], l["to"]) for l in _recorded(run, relation)] + [(a, b)]):
        die("'%s %s %s' would close a circle" % (a, relation, b))
    if relation == "replaces" and not next(h for h in st["hypotheses"] if h["id"] == b).get("retired"):
        die("%s still stands. Retire it first: burhan hypothesis retire %s --reason '...'" % (b, b))
    link = {"from": a, "relation": relation, "to": b, "time": now()}
    if known:
        link["after_result"] = True
    st.setdefault("links", []).append(link)
    run.save()
    run.log("link", **{k: link[k] for k in link if k != "time"})
    print("linked: %s %s %s" % (a, relation, b))
    if known:
        print("The result of %s could already be known, so it can count against %s but not for it." % (a, b))


def describe(run):
    """The whole graph as plain data: nodes, links and problems."""
    ledger, st, how = _ledger(run), run.state, standings(run)
    more, stale = {("claim", "claim"): {}}, integrity.stale_verdicts(run)
    for h in st.get("hypotheses", []):
        more["hypothesis", h["id"]] = {"standing": how[h["id"]][0], "why": how[h["id"]][1],
                                       "retired": h["retired"]["reason"] if h.get("retired") else None,
                                       "keep_both": h.get("keep_both"), "close_to": h.get("close_to", [])}
    for t, v in st.get("verdicts", {}).items():
        more["test", t] = {"result": v["result"], "stale": t in stale}
    for a in st.get("assumptions", []):
        more["assumption", a["id"]] = {"status": a["status"]}
    for key in ledger:
        try:
            more["evidence", key] = {"value": fmt(resolve(run, ledger, key))}
        except Exception:       # burhan evidence show says why
            more["evidence", key] = {"value": None}
    ends = {**LINKS, **DERIVED}
    links = [{**l, "derived": False} for l in _recorded(run)] + [{**l, "derived": True} for l in _derived(run, ledger)]
    return {"nodes": [{"id": "%s:%s" % (kind, name), "kind": kind, "name": name, "text": text, **more.get((kind, name), {})}
                      for kind, named in _nodes(run, ledger).items() for name, text in named.items()],
            "links": [{**l, "from": "%s:%s" % (ends[l["relation"]][0], l["from"]), "to": "%s:%s" % (ends[l["relation"]][1], l["to"])}
                      for l in links],
            "problems": problems(run)}


def _label(node):
    """What a node shows, on one line and with every character that means something to Mermaid as a code."""
    state = [str(node[k]) for k in ("standing", "result", "status", "value") if node.get(k) is not None]
    state += [w for w in ("retired", "stale") if node.get(w)]
    head = "" if node["kind"] in ("claim", "source") else " ".join([node["name"], ", ".join(state)]).strip() + ": "
    words = " ".join((head + node["text"]).split())
    words = words if len(words) <= 100 else words[:97] + "..."
    return re.sub(r"[^\w .,:/()=+'-]", lambda m: "#%d;" % ord(m.group()), words)


def mermaid(graph):
    """The graph as Mermaid text. Nodes are numbered: a ledger id may be any word, `end` too."""
    linked = {l[end] for l in graph["links"] for end in ("from", "to")}
    nodes = [n for n in graph["nodes"] if n["id"] in linked or n["kind"] in ("hypothesis", "test", "claim")]
    ids = {n["id"]: "n%d" % i for i, n in enumerate(nodes, 1)}
    shapes = {"hypothesis": '["%s"]', "test": '{{"%s"}}', "evidence": '[("%s")]', "assumption": '>"%s"]', "source": '(["%s"])',
              "claim": '[["%s"]]'}
    out = ["flowchart LR"] + ["  " + ids[n["id"]] + shapes[n["kind"]] % _label(n) for n in nodes]
    for l in graph["links"]:
        if l["from"] in ids and l["to"] in ids:
            out.append("  %s %s|%s| %s" % (ids[l["from"]], "---" if l["relation"] == "competes_with" else "-->",
                                           l["relation"].replace("_", " "), ids[l["to"]]))
    return "\n".join(out)


def _as_text(graph):
    by_id, out = {n["id"]: n for n in graph["nodes"]}, []

    def ends(node, relation, here, there):
        return [by_id.get(l[there], {"name": l[there].partition(":")[2], "text": "no longer there"})
                for l in graph["links"] if l["relation"] == relation and l[here] == node["id"]]
    hyps = [n for n in graph["nodes"] if n["kind"] == "hypothesis"]
    for h in hyps:
        out.append("%s [%s%s] %s" % (h["name"], h["standing"], ", retired" if h["retired"] else "", h["text"]))
        out.append("   because %s" % h["why"])
        if h["retired"]:
            out.append("   retired: %s" % h["retired"])
        if h["keep_both"]:
            out.append("   kept beside %s: %s" % (", ".join(h["close_to"]) or "the others", h["keep_both"]))
        for t in ends(h, "tests", "to", "from"):
            came_out = {"pass": "did not fire", "fail": "fired"} if t["name"].startswith("K") else {"pass": "passed", "fail": "failed"}
            numbers = ", ".join("%s = %s" % (e["name"], e.get("value")) for e in ends(t, "measures", "to", "from")) if "id" in t else ""
            out.append("   %s %s%s%s: %s" % (t["name"], came_out.get(t.get("result"), "no verdict"), ", out of date" if t.get("stale") else "",
                                             " (%s)" % numbers if numbers else "", t["text"]))
        for a in ends(h, "assumes", "from", "to"):
            out.append("   assumes %s (%s): %s" % (a["name"], a.get("status"), a["text"]))
        for relation, words in (("refines", "refines"), ("replaces", "replaces"), ("competes_with", "competes with")):
            out += ["   %s %s" % (words, x["name"]) for x in ends(h, relation, "from", "to")]
        out += ["   competes with %s" % x["name"] for x in ends(h, "competes_with", "to", "from")]
        out += ["   informed by %s" % x["name"] for x in ends(h, "informs", "to", "from")]
    if not hyps:
        out.append("no hypothesis is recorded: burhan hypothesis add '...'")
    used = [t["name"] for t in ends({"id": "claim:claim"}, "rests_on", "from", "to")]
    out.append("the claim rests on: %s" % (", ".join(used) or "no test"))
    return "\n".join(out + ["! " + p for p in graph["problems"]])


def cmd_graph(args):
    graph = describe(get_run(args))
    print(json.dumps(graph, indent=1, ensure_ascii=False) if args.json else mermaid(graph) if args.mermaid else _as_text(graph))


def register(sub):
    p = sub.add_parser("hypothesis", help="record a hypothesis, or retire one")
    p.add_argument("action", choices=["add", "retire"])
    p.add_argument("text", nargs="?", help="the hypothesis (add) or its id (retire)")
    p.add_argument("--keep-both", metavar="REASON", help="why this one is needed beside a close one that is recorded")
    p.add_argument("--reason", help="why it is retired")
    p.set_defaults(fn=cmd_hypothesis)

    p = sub.add_parser("link", help="link a test, an assumption, a source or a hypothesis to a hypothesis")
    p.add_argument("source", metavar="from")
    p.add_argument("relation", help=", ".join("%s %s %s" % (a, r, b) for r, (a, b) in LINKS.items()))
    p.add_argument("target", metavar="to")
    p.add_argument("--remove", action="store_true", help="take the link away; needs --reason")
    p.add_argument("--reason")
    p.set_defaults(fn=cmd_link)

    p = sub.add_parser("graph", help="hypotheses, their standing and what each one rests on")
    how = p.add_mutually_exclusive_group()
    how.add_argument("--mermaid", action="store_true", help="as a Mermaid flowchart")
    how.add_argument("--json", action="store_true", help="as JSON")
    p.set_defaults(fn=cmd_graph)
