"""Hypotheses: what tests each one, how it stands, and whether it is already recorded."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher


# ---- is this hypothesis already recorded? ----

CLOSE = 0.65        # share of words in common that makes two hypotheses close; tests/test_graph.py holds the pairs
CLOSE_MODEL = 0.55  # the same for the cosine of two model2vec embeddings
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
            elif word[1:] != word[1:].lower() or re.search(r"\d", word):        # GSM8K, BERT, LLMs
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
    if a.names - b.names and b.names - a.names:
        return "differs in", how, "%s / %s" % (_named(a, a.names - b.names), _named(b, b.names - a.names))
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
