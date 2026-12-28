"""Small statistics for small samples. Standard library only.

Made for the usual research situation: a handful of seeds or runs per condition,
where the question is whether a difference is larger than the noise.

A calculation raises ValueError with one plain line when its input cannot carry an answer.
"""
from __future__ import annotations

import bisect
import hashlib
import itertools
import json
import math
import random
import sys
from pathlib import Path
from statistics import NormalDist, fmean

from . import __version__
from .core import STATE_DIR, Run, die, find_root, get_run

LEVEL = 0.95
EXACT_LIMIT = 200_000       # rearrangements; 10 against 10 runs, or 17 pairs, are still counted in full
TIE = 1e-13                 # sums closer than this share of the data's size differ only by rounding
NORMAL = NormalDist()
NO_SPREAD = "the runs do not differ from each other, so there is no noise to measure: check that the seed changes anything"


# ---------------------------------------------------------------- input checks

def _numbers(xs, name):
    if not isinstance(xs, (list, tuple)) or not xs:
        raise ValueError("%s needs a list with at least one number" % name)
    out = []
    for i, x in enumerate(xs, 1):
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            raise ValueError("%s: value %d is not a number: %.40r" % (name, i, x))
        try:
            out.append(float(x))
        except OverflowError:
            raise ValueError("%s: value %d is too large" % (name, i)) from None
        if not math.isfinite(out[-1]):
            raise ValueError("%s: value %d is %s, and every value must be a finite number" % (name, i, out[-1]))
    return out


def _outcomes(xs, name):
    words = {"1": True, "1.0": True, "true": True, "pass": True, "0": False, "0.0": False, "false": False, "fail": False}
    if not isinstance(xs, (list, tuple)) or not xs:
        raise ValueError("%s needs a list with at least one pass or fail" % name)
    out = [words.get(str(x).strip().lower()) for x in xs]
    if None in out:
        i = out.index(None)
        raise ValueError("%s: value %d is not a pass (1) or a fail (0): %.40r" % (name, i + 1, xs[i]))
    return out


def _pair_check(a, b):
    if len(a) != len(b):
        raise ValueError("paired data needs the same number of values on both sides: a has %d, b has %d" % (len(a), len(b)))


def _diffs(a, b):
    _pair_check(a, b)
    return [x - y for x, y in zip(a, b)]


def _two_runs(a, b, what="run"):
    for name, xs in (("a", a), ("b", b)):
        if len(xs) < 2:
            raise ValueError("%s has one %s: an interval needs at least two on each side, because a single %s "
                             "cannot show how much %ss vary" % (name, what, what, what))


def _scaled(*groups):
    """The same numbers divided by one power of two, which is exact. Squares then stay in range at any scale."""
    e = math.frexp(max(abs(x) for g in groups for x in g))[1]
    return e, [[math.ldexp(x, -e) for x in g] for g in groups]


# ---------------------------------------------------------------- Student's t

def _t_two_sided(t, df):
    """P(|T| >= t): the regularised incomplete beta function, by its continued fraction (Lentz's method)."""
    if t == 0:
        return 1.0
    a, b, x, y = df / 2, 0.5, df / (df + t * t), t * t / (df + t * t)
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) - a * math.log1p(t * t / df) + b * math.log(y))
    swap = x > (a + 1) / (a + b + 2)        # the fraction converges fast only on one side
    if swap:
        a, b, x = b, a, y
    c, d = 1.0, 1 / (1 - (a + b) * x / (a + 1))
    h = d
    for m in range(1, 10_000):
        for top in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d, c = 1 / (1 + top * d), 1 + top / c
            h *= d * c
        if abs(d * c - 1) < 1e-15:
            break
    part = front * h / a
    return 1 - part if swap else part


def t_quantile(p, df):
    """The value a Student t variable stays below with probability p. df need not be whole."""
    if not 0 < p < 1 or not df > 0:
        raise ValueError("a t quantile needs 0 < p < 1 and df > 0")
    if p < 0.5:
        return -t_quantile(1 - p, df)
    if df > 1000:       # an expansion around the normal quantile, good to 1e-8 here
        z, z2 = -NORMAL.inv_cdf(1 - p), NORMAL.inv_cdf(1 - p) ** 2
        return z * (1 + (z2 + 1) / (4 * df) + ((5 * z2 + 16) * z2 + 3) / (96 * df ** 2)
                    + (((3 * z2 + 19) * z2 + 17) * z2 - 15) / (384 * df ** 3))
    tail, lo, hi = 2 * (1 - p), 0.0, 1.0
    if tail >= 1:
        return 0.0
    while _t_two_sided(hi, df) > tail:
        lo, hi = hi, 2 * hi
    while hi - lo > 1e-14 * hi:
        mid = (lo + hi) / 2
        if mid in (lo, hi):
            break
        lo, hi = (mid, hi) if _t_two_sided(mid, df) > tail else (lo, mid)
    return (lo + hi) / 2


# ---------------------------------------------------------------- intervals

def _var(xs):
    m = fmean(xs)
    return math.fsum((x - m) ** 2 for x in xs) / (len(xs) - 1)


def _flat(se, *groups):
    """True when the spread is no larger than rounding error."""
    return se <= 10 * sys.float_info.epsilon * max(abs(x) for g in groups for x in g)


def _t_range(mid, parts, level, se=None):
    """mid plus or minus t times the standard error. parts: (variance of a mean, its degrees of freedom).
    Several parts share one df by the Welch-Satterthwaite rule."""
    total = math.fsum(v for v, _ in parts)
    df = total ** 2 / math.fsum(v * v / k for v, k in parts)
    se = math.sqrt(total) if se is None else se
    half = t_quantile((1 + level) / 2, df) * se
    return {"low": mid - half, "high": mid + half, "standard_error": se, "df": df,
            "excludes_zero": mid - half > 0 or mid + half < 0}


def t_interval(a, b, paired=False, level=LEVEL):
    """Paired t, or Welch t, interval for mean(a) - mean(b)."""
    _two_runs(a, b)
    if paired:
        d = _diffs(a, b)
        mid, parts = fmean(d), [(_var(d) / len(d), len(d) - 1)]
    else:
        mid, parts = fmean(a) - fmean(b), [(_var(g) / len(g), len(g) - 1) for g in (a, b)]
    out = {"method": "paired t" if paired else "Welch t", "level": level,
           "assumes": "roughly normal data" + (" (the differences)" if paired else ""), "reason": None}
    if _flat(math.sqrt(sum(v for v, _ in parts)), a, b):
        return {**out, "low": None, "high": None, "standard_error": None, "df": None, "excludes_zero": None,
                "reason": NO_SPREAD}
    return {**out, **_t_range(mid, parts, level)}


def _percentile(ordered, q):
    pos = q * (len(ordered) - 1)
    i = min(int(pos), len(ordered) - 2)
    return ordered[i] + (pos - i) * (ordered[i + 1] - ordered[i])


def bootstrap_interval(a, b, paired=False, n=10000, seed=0, level=LEVEL):
    """BCa bootstrap interval for mean(a) - mean(b). Falls back to the plain percentile interval, and says so."""
    _two_runs(a, b)
    rng = random.Random(seed)
    groups = [(1, _diffs(a, b))] if paired else [(1, a), (-1, b)]
    mid = sum(s * fmean(g) for s, g in groups)
    means = sorted(sum(s * fmean(rng.choices(g, k=len(g))) for s, g in groups) for _ in range(n))
    tail = (1 - level) / 2
    out = {"method": "BCa bootstrap", "level": level, "resamples": n, "note": None}
    # acceleration from leaving one run out at a time, each side weighted by its size
    second = math.fsum((x - fmean(g)) ** 2 / len(g) ** 2 for _, g in groups for x in g)
    third = math.fsum(s * (x - m) ** 3 / len(g) ** 3 for s, g in groups for m in [fmean(g)] for x in g)
    slack = TIE * max(abs(x) for x in (*a, *b))
    below = (bisect.bisect_left(means, mid - slack) + bisect.bisect_right(means, mid + slack)) / (2 * n)
    why = None
    if _flat(math.sqrt(second), a, b):
        why = "the runs do not differ, so the acceleration is undefined and this interval has no real width"
    elif not 0 < below < 1:
        why = "every resample fell on one side of the difference, so the bias correction is undefined"
    else:
        accel, z0 = third / (6 * second ** 1.5), NORMAL.inv_cdf(below)
        shifted = [z0 + NORMAL.inv_cdf(q) for q in (tail, 1 - tail)]
        if min(1 - accel * z for z in shifted) <= 0:
            why = "the acceleration is too large for this sample"
        else:
            lo, hi = (NORMAL.cdf(z0 + z / (1 - accel * z)) for z in shifted)
    if why:
        lo, hi = tail, 1 - tail
        out.update(method="percentile bootstrap", note="BCa could not be used: " + why)
    return {**out, "low": _percentile(means, lo), "high": _percentile(means, hi)}


# ---------------------------------------------------------------- permutation test

def permutation_detail(a, b, paired=False, n=20000, seed=0):
    """Two-sided permutation test for the mean difference.

    Two-sided means: the share of rearrangements whose mean difference is at least as large as the
    observed one, whatever its sign. With unequal sizes only one of the two extreme arrangements is
    usually the largest, so the smallest p is 1 over the number of arrangements, not 2 over it.
    Exact when at most EXACT_LIMIT rearrangements exist. Otherwise sampled, with p = (b + 1) / (n + 1).
    """
    rng = random.Random(seed)
    a, b = _numbers(a, "a"), _numbers(b, "b")
    tol = TIE * math.fsum(abs(x) for x in a + b)
    if paired:
        d = _diffs(a, b)
        obs, total = abs(sum(d)), 2 ** len(d)
        if total <= EXACT_LIMIT:
            vals = d[:1]                    # flipping every sign changes nothing, so half of them are enough
            for x in d[1:]:
                vals = [v + x for v in vals] + [v - x for v in vals]
        else:
            vals = (sum(x if rng.random() < 0.5 else -x for x in d) for _ in range(n))
            smallest = min(1.0, 2 ** (1 + sum(abs(x) <= tol for x in d)) / total)
    else:
        center = fmean(a + b)
        pool = [x - center for x in a + b]
        k = min(len(a), len(b))             # the sums of the two sides mirror each other: use the shorter
        obs, total = abs(sum(pool[:k] if len(a) == k else pool[-k:])), math.comb(len(pool), k)
        if total <= EXACT_LIMIT:
            vals = map(sum, itertools.combinations(pool, k))
        else:
            vals = (sum(rng.sample(pool, k)) for _ in range(n))
            smallest = _smallest_unpaired(pool, k, tol) / total
    vals = [abs(v) for v in vals]
    extreme = sum(v >= obs - tol for v in vals)
    if total <= EXACT_LIMIT:
        top = max(vals)
        return {"p": extreme / len(vals), "smallest_possible_p": sum(v >= top - tol for v in vals) / len(vals),
                "method": "exact", "arrangements": total}
    smallest = max(smallest, 1 / (n + 1))
    return {"p": max((extreme + 1) / (n + 1), smallest), "smallest_possible_p": smallest,
            "method": "sampled", "arrangements": n}


def _smallest_unpaired(pool, k, tol):
    """How many ways of drawing k values give the largest possible |sum|. Equal values can stand in for each other."""
    s = sorted(pool)
    ends = [(abs(sum(s[:k])), s[:k], s[k - 1]), (abs(sum(s[-k:])), s[-k:], s[-k])]
    top = max(e[0] for e in ends)
    if top <= tol:
        return math.comb(len(s), k)
    return sum(math.comb(sum(abs(x - edge) <= tol for x in s), sum(abs(x - edge) <= tol for x in chosen))
               for size, chosen, edge in ends if size >= top - tol)


def permutation_test(a, b, paired=False, n=20000, seed=0):
    """(p, smallest possible p). See permutation_detail."""
    r = permutation_detail(a, b, paired, n, seed)
    return r["p"], r["smallest_possible_p"]


# ---------------------------------------------------------------- the commands

def compare(a, b, paired=False, seed=0):
    """Everything needed to judge whether a and b differ by more than their noise. b is the baseline."""
    a, b = _numbers(a, "a"), _numbers(b, "b")
    if paired:
        _pair_check(a, b)
    _two_runs(a, b)
    e, (a, b) = _scaled(a, b)
    ma, mb = fmean(a), fmean(b)
    diff = ma - mb
    interval, boot = t_interval(a, b, paired), bootstrap_interval(a, b, paired, seed=seed)
    perm = permutation_detail(a, b, paired, seed=seed)
    spread_a, spread_b = max(a) - min(a), max(b) - min(b)

    base_var = _var(b) / len(b)
    reason = None
    if _flat(abs(mb), b):
        reason = "the baseline mean is zero"
    elif not _flat(math.sqrt(base_var), b) and not _t_range(mb, [(base_var, len(b) - 1)], LEVEL)["excludes_zero"]:
        reason = "the 95% interval of the baseline mean includes zero, so a percentage of it means nothing"
    if paired:
        d = _diffs(a, b)
        sd, kind = math.sqrt(_var(d)), "mean difference / standard deviation of the differences"
    else:
        sd = math.sqrt(((len(a) - 1) * _var(a) + (len(b) - 1) * _var(b)) / (len(a) + len(b) - 2))
        kind = "mean difference / pooled standard deviation"

    def back(x):
        return None if x is None else math.ldexp(x, e)

    for part in (interval, boot):
        part.update({k: back(part[k]) for k in ("low", "high", "standard_error") if k in part})
    out = {
        "n_a": len(a), "n_b": len(b), "paired": paired,
        "mean_a": back(ma), "mean_b": back(mb), "diff": back(diff),
        "relative_change": None if reason else diff / abs(mb), "relative_change_reason": reason,
        "interval": interval, "bootstrap_interval": boot,
        "p_permutation": perm["p"], "smallest_possible_p": perm["smallest_possible_p"],
        "p_method": perm["method"], "p_arrangements": perm["arrangements"],
        "effect_size": None if _flat(sd, a, b) else diff / sd, "effect_size_kind": kind,
        "spread_a": back(spread_a), "spread_b": back(spread_b),
        "diff_exceeds_spread": abs(diff) > max(spread_a, spread_b),
        "note": "Report `interval` with its assumption. The bootstrap interval is a second opinion, and it is too "
                "narrow for fewer than about 20 runs. With few runs the smallest possible p is large.",
    }
    if paired:
        out["spread_diff"] = back(max(d) - min(d))
    return out


def holm(pvals):
    """Holm step-down adjusted p-values, in the input order."""
    pvals = _numbers(pvals, "p")
    for i, p in enumerate(pvals, 1):
        if not 0 <= p <= 1:
            raise ValueError("p: value %d is %g, and a p-value lies between 0 and 1" % (i, p))
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * pvals[i])
        adj[i] = min(1.0, running)
    return adj


def wilson(passed, total, level=LEVEL):
    """Wilson score interval for a pass rate."""
    for name, x in (("passed", passed), ("total", total)):
        if isinstance(x, bool) or not isinstance(x, int):
            raise ValueError("%s must be a whole number: %.40r" % (name, x))
    if total < 1 or not 0 <= passed <= total:
        raise ValueError("need 0 <= passed <= total and at least one trial, got %d of %d" % (passed, total))
    z = NORMAL.inv_cdf((1 + level) / 2)
    rate, spread = passed / total, z * z / total
    mid = (rate + spread / 2) / (1 + spread)
    half = z * math.sqrt(rate * (1 - rate) / total + spread / (4 * total)) / (1 + spread)
    return {"passed": passed, "total": total, "rate": rate,
            "interval": {"method": "Wilson score", "level": level, "low": max(0.0, mid - half) if passed else 0.0,
                         "high": min(1.0, mid + half) if passed < total else 1.0, "assumes": "independent trials"}}


def paired_binary(a, b):
    """Exact two-sided McNemar test: the same tasks, passed or failed under a and under b."""
    a, b = _outcomes(a, "a"), _outcomes(b, "b")
    _pair_check(a, b)
    pairs = list(zip(a, b))
    only_a, only_b = pairs.count((True, False)), pairs.count((False, True))
    m = only_a + only_b
    ways = one = 1
    for i in range(min(only_a, only_b)):
        one = one * (m - i) // (i + 1)
        ways += one
    tiny = sys.float_info.min       # a true p below this is still not zero
    sides = {x: wilson(sum(v), len(v)) for x, v in (("a", a), ("b", b))}
    return {"n": len(pairs), "rate_a": sides["a"]["rate"], "rate_b": sides["b"]["rate"],
            "rate_diff": (only_a - only_b) / len(pairs),
            "interval_a": sides["a"]["interval"], "interval_b": sides["b"]["interval"],
            "only_a_passed": only_a, "only_b_passed": only_b,
            "both_passed": pairs.count((True, True)), "both_failed": pairs.count((False, False)),
            "ties": len(pairs) - m, "p_mcnemar": max(tiny, min(1.0, 2 * ways / 2 ** m)), "p_method": "exact",
            "smallest_possible_p": max(tiny, min(1.0, 2 / 2 ** m)),
            "note": "Only the %d pairs that disagree carry evidence; the ties are counted but do not move p." % m}


def seeds_items(a, b, paired=False, n=2000, seed=0, level=LEVEL):
    """Difference in mean score when several seeds are each scored on the same items.

    Each resample draws seeds and items anew. The items are shared by every seed and by both sides, so one
    draw of items serves them all. It draws one fewer than there are, because drawing all of them makes the
    spread of a small sample come out too small. The spread of the resamples then gets a t multiplier.
    """
    sides = []
    for name, rows in (("a", a), ("b", b)):
        if not isinstance(rows, (list, tuple)) or not rows or not all(isinstance(r, (list, tuple)) for r in rows):
            raise ValueError("%s needs one list of item scores for each seed" % name)
        sides.append([_numbers([int(x) if isinstance(x, bool) else x for x in r], "%s, seed %d" % (name, i))
                      for i, r in enumerate(rows, 1)])
    sizes = {len(r) for rows in sides for r in rows}
    if len(sizes) != 1:
        raise ValueError("every seed on both sides must be scored on the same items, in the same order: "
                         "found lists of %s" % " and ".join(map(str, sorted(sizes))))
    m = sizes.pop()
    if paired:
        _pair_check(a, b)
    _two_runs(*sides, what="seed")
    if m < 2:
        raise ValueError("an interval needs at least two items")
    e, flat = _scaled(*(r for rows in sides for r in rows))
    a, b = flat[:len(a)], flat[len(a):]
    groups = [(1, [_diffs(x, y) for x, y in zip(a, b)])] if paired else [(1, a), (-1, b)]
    by_seed = [_var([fmean(r) for r in rows]) / len(rows) for _, rows in groups]
    by_item = _var([sum(s * fmean(col) for s, col in zip((1, -1), cols))
                    for cols in zip(*(zip(*rows) for _, rows in groups))]) / m
    means = [fmean(map(fmean, rows)) for rows in (a, b)]
    diff = means[0] - means[1]
    rng = random.Random(seed)
    draws = []
    for _ in range(n):
        items = rng.choices(range(m), k=m - 1)
        draws.append(sum(s * sum(sum(map(r.__getitem__, items)) for r in rng.choices(rows, k=len(rows) - 1))
                         / ((len(rows) - 1) * (m - 1)) for s, rows in groups))
    se = math.sqrt(_var(draws))
    out = {"method": "two-level bootstrap (seeds and items) with a t multiplier", "level": level, "resamples": n,
           "assumes": "seeds and items are each a random sample; seed means are roughly normal", "reason": None}
    if _flat(se, *a, *b) or not sum(by_seed) + by_item:
        out.update(low=None, high=None, standard_error=None, df=None, excludes_zero=None, reason=NO_SPREAD)
    else:
        out.update(_t_range(diff, [(v, len(rows) - 1) for v, (_, rows) in zip(by_seed, groups)] + [(by_item, m - 1)],
                            level, se))
        out.update({k: math.ldexp(out[k], e) for k in ("low", "high", "standard_error")})
    return {"seeds_a": len(a), "seeds_b": len(b), "items": m, "paired": paired,
            "mean_a": math.ldexp(means[0], e), "mean_b": math.ldexp(means[1], e), "diff": math.ldexp(diff, e),
            "interval": out, "standard_error_seeds": math.ldexp(math.sqrt(sum(by_seed)), e),
            "standard_error_items": math.ldexp(math.sqrt(by_item), e),
            "note": "The interval covers new seeds and new items. It is wide on purpose when item noise is large."}


# command -> (inputs, takes --paired, method, uses random numbers, usage)
COMMANDS = {
    "compare": (("a", "b"), True, "Welch or paired t interval, BCa bootstrap interval, two-sided permutation test", True,
                "--a 1.0,1.2,0.9 --b 1.5,1.6,1.4 [--paired]"),
    "paired-binary": (("a", "b"), False, "exact two-sided McNemar test, Wilson score intervals", False,
                      "--a 1,1,0 --b 1,0,0"),
    "wilson": (("passed", "total"), False, "Wilson score interval", False, "--passed 8 --total 10"),
    "seeds-items": (("a", "b"), True, "two-level bootstrap over seeds and items with a t multiplier", True,
                    "--a '1,0,1;1,1,1' --b '0,0,1;1,0,1' [--paired]"),
    "holm": (("p",), False, "Holm step-down correction", False, "--p 0.01,0.04"),
}


def _typed(action, name, text):
    """Values typed on the command line."""
    def number(tok, kind=float):
        try:
            return kind(tok)
        except ValueError:
            raise ValueError("--%s: not a %snumber: %.40r" % (name, "whole " if kind is int else "", tok)) from None
    if action == "wilson":
        return number(text, int)
    if action == "paired-binary":
        return _outcomes(text.split(","), "--" + name)
    if action == "seeds-items":
        return [[number(t) for t in row.split(",")] for row in text.split(";")]
    return [number(t) for t in text.split(",")]


def _from_file(spec, run):
    """Read FILE#KEY. Returns the value, and where it came from with the hash of the bytes that were read."""
    fname, _, key = spec.partition("#")
    path = Path(fname).resolve()
    for root in path.parents:
        if (root / STATE_DIR / "state.json").is_file():
            holder = Run(root)
            rel = holder.rel(path)
            if rel.startswith(STATE_DIR + "/"):
                raise ValueError("%s is part of the run state, not data" % rel)
            if rel in holder.state.get("sealed", {}) and not holder.state.get("evals"):
                raise ValueError("%s is sealed held-out data: it opens once, through burhan eval" % rel)
    if run and run.rel(path) is None:
        raise ValueError("%s is outside the run folder, so nobody could check it from the run: copy it in first" % fname)
    try:
        raw = path.read_bytes()
    except OSError as e:
        raise ValueError("cannot read %s: %s" % (fname or spec, e.strerror)) from None
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("%s is not valid JSON" % fname) from None
    for part in [x for x in key.split(".") if x]:
        try:
            data = data[int(part) if isinstance(data, list) else part]
        except (KeyError, IndexError, ValueError, TypeError):
            raise ValueError("no key '%s' in %s" % (part, fname)) from None
    return data, {"origin": "file", "file": run.rel(path) if run else fname, "key": key, "sha256": hashlib.sha256(raw).hexdigest()}


def _inputs(args, names, run):
    """name -> its value and where it came from."""
    typed = {n: getattr(args, n) for n in names if getattr(args, n) is not None}
    usage = "usage: burhan stats %s %s [--out FILE], or read the values with --from FILE.json#KEY" % (
        args.action, COMMANDS[args.action][4])
    if args.sources and typed:
        raise ValueError("give typed values or --from, not both")
    if typed:
        if len(typed) != len(names):
            raise ValueError(usage)
        return {n: {"origin": "typed", "values": _typed(args.action, n, t)} for n, t in typed.items()}
    if not args.sources or len(args.sources) not in (1, len(names)):
        raise ValueError(usage)
    found = [_from_file(s, run) for s in args.sources]
    if len(found) == len(names):
        return {n: {**where, "values": v} for n, (v, where) in zip(names, found)}
    (data, where), = found
    if args.action == "wilson" and isinstance(data, list):
        results = _outcomes(data, "the list")
        return {"passed": {**where, "values": sum(results)}, "total": {**where, "values": len(results)}}
    if not isinstance(data, dict) or not all(n in data for n in names):
        raise ValueError("%s must hold %s, or give --from once for each"
                         % (args.sources[0], " and ".join("'%s'" % n for n in names)))
    return {n: {**where, "key": (where["key"] + "." + n).lstrip("."), "values": data[n]} for n in names}


def _check_target(run, out, sources):
    """The name --out has inside the run, or None outside it. Refuses to write over anything `burhan stats` did not write."""
    path = Path(out).resolve()
    if path in [Path(s.partition("#")[0]).resolve() for s in sources or ()]:
        raise ValueError("--out would overwrite an input: %s" % out)
    rel, st = run.rel(path) if run else None, run.state if run else {}
    if rel and (rel.startswith(STATE_DIR + "/") or rel in st.get("sealed", {}) or rel in (st.get("freeze") or {}).get("files", {})):
        raise ValueError("%s is protected in this run: choose another name for --out" % rel)
    if path.exists() and not (_own_file(path) and (not rel or rel in st.get("stats_outputs", {}))):
        raise ValueError("%s exists and was not written by burhan stats: choose another name for --out" % (rel or out))
    return rel


def _own_file(path):
    """Does the file say that `burhan stats` wrote it? Outside a run there is no other record of that."""
    try:
        made = json.loads(path.read_text(encoding="utf-8"))["provenance"]
        return made["tool"].startswith("burhan ") and made["command"].startswith("stats ")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return False


def cmd_stats(args):
    names, takes_paired, method, random_numbers, _ = COMMANDS[args.action]
    try:
        for opt in ("a", "b", "p", "passed", "total", "paired"):
            if getattr(args, opt) not in (None, False) and opt not in names + (("paired",) if takes_paired else ()):
                raise ValueError("burhan stats %s does not use --%s" % (args.action, opt))
        run = get_run(args) if args.out and find_root(args.dir) else None
        rel = _check_target(run, args.out, args.sources) if args.out else None
        inputs = _inputs(args, names, run if rel else None)
        values = [inputs[n]["values"] for n in names]
        if args.action == "compare":
            out = compare(*values, paired=args.paired)
        elif args.action == "seeds-items":
            out = seeds_items(*values, paired=args.paired)
        elif args.action == "paired-binary":
            out = paired_binary(*values)
        elif args.action == "wilson":
            out = wilson(*values)
        else:
            out = {"p": values[0], "p_holm": holm(values[0])}
        shown = json.dumps(out, indent=1, allow_nan=False)
        if args.out:
            out["provenance"] = {"tool": "burhan " + __version__, "command": "stats " + args.action, "method": method,
                                 "seed": 0 if random_numbers else None, "inputs": inputs}
            written = (json.dumps(out, indent=1, allow_nan=False) + "\n").encode()
            Path(args.out).write_bytes(written)
    except OverflowError:
        die("stats: the numbers are too large")
    except OSError as e:
        die("stats: cannot write %s: %s" % (args.out, e.strerror))
    except ValueError as e:
        die("stats: %s" % e)
    if rel:
        sha = hashlib.sha256(written).hexdigest()
        run.state.setdefault("stats_outputs", {})[rel] = sha
        run.save()
        run.log("stats", command=args.action, file=rel, sha=sha)
    elif run:
        print("burhan: %s is outside the run folder, so the run did not record it" % args.out, file=sys.stderr)
    print(shown)


def register(sub):
    p = sub.add_parser("stats", help="small-sample statistics: compare runs, paired pass/fail, pass rates, "
                                     "seeds with many items, Holm correction",
                       epilog="Values are typed, or read with --from. " +
                              " ".join("%s: %s." % (k, v[4]) for k, v in COMMANDS.items()))
    p.add_argument("action", choices=list(COMMANDS))
    p.add_argument("--a", help="values for the method, separated by commas (seeds-items: ';' between seeds)")
    p.add_argument("--b", help="values for the baseline")
    p.add_argument("--paired", action="store_true", help="the first value of a belongs with the first of b, and so on")
    p.add_argument("--p", help="p-values, separated by commas")
    p.add_argument("--passed", help="how many trials passed")
    p.add_argument("--total", help="how many trials there were")
    p.add_argument("--from", dest="sources", action="append", metavar="FILE#KEY",
                   help="read the values from a JSON file: once for each input in the order above, "
                        "or once for a key that holds them all by name")
    p.add_argument("--out", metavar="FILE", help="also write the result, its inputs and their origin; "
                                                 "inside a run the file's hash is recorded")
    p.set_defaults(fn=cmd_stats)
