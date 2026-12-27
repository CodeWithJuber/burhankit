"""Small statistics for small samples. Standard library only.

Made for the usual research situation: a handful of seeds or runs per condition,
where the question is whether a difference is larger than the noise.
"""
from __future__ import annotations

import itertools
import json
import math
import random
import statistics
from pathlib import Path

from .core import die


def _diffs(a, b):
    if len(a) != len(b):
        raise ValueError("paired samples need the same length")
    return [x - y for x, y in zip(a, b)]


def bootstrap_ci(a, b, paired=False, n=10000, seed=0, level=0.95):
    """Percentile bootstrap interval for mean(a) - mean(b)."""
    rng = random.Random(seed)
    out = []
    if paired:
        d = _diffs(a, b)
        for _ in range(n):
            out.append(statistics.fmean(rng.choices(d, k=len(d))))
    else:
        for _ in range(n):
            out.append(statistics.fmean(rng.choices(a, k=len(a))) - statistics.fmean(rng.choices(b, k=len(b))))
    out.sort()
    lo = out[int((1 - level) / 2 * (n - 1))]
    hi = out[int((1 + level) / 2 * (n - 1))]
    return lo, hi


def permutation_test(a, b, paired=False, n=20000, seed=0):
    """Two-sided permutation p-value for the mean difference, and the smallest p this sample size can give.

    Exact when the number of rearrangements is small, sampled otherwise.
    """
    rng = random.Random(seed)
    if paired:
        d = _diffs(a, b)
        obs = abs(statistics.fmean(d))
        k = len(d)
        if 2 ** k <= n:
            vals = [abs(sum(s * x for s, x in zip(signs, d)) / k) for signs in itertools.product((1, -1), repeat=k)]
        else:
            vals = [abs(sum(rng.choice((1, -1)) * x for x in d) / k) for _ in range(n)]
        min_p = 2 / (2 ** k)
    else:
        obs = abs(statistics.fmean(a) - statistics.fmean(b))
        pool = list(a) + list(b)
        na = len(a)
        total = math.comb(len(pool), na)
        if total <= n:
            vals = []
            idx = range(len(pool))
            for comb in itertools.combinations(idx, na):
                s = set(comb)
                ga = [pool[i] for i in comb]
                gb = [pool[i] for i in idx if i not in s]
                vals.append(abs(statistics.fmean(ga) - statistics.fmean(gb)))
        else:
            vals = []
            for _ in range(n):
                rng.shuffle(pool)
                vals.append(abs(statistics.fmean(pool[:na]) - statistics.fmean(pool[na:])))
        min_p = min(1.0, 2 / total)
    p = sum(v >= obs - 1e-15 for v in vals) / len(vals)
    return p, min(1.0, min_p)


def holm(pvals):
    """Holm step-down adjusted p-values, in the input order."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * pvals[i])
        adj[i] = min(1.0, running)
    return adj


def compare(a, b, paired=False, seed=0):
    """Everything needed to judge whether a and b differ by more than their noise."""
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    lo, hi = bootstrap_ci(a, b, paired=paired, seed=seed)
    p, min_p = permutation_test(a, b, paired=paired, seed=seed)
    spread_a, spread_b = max(a) - min(a), max(b) - min(b)
    diff = ma - mb
    return {
        "n_a": len(a), "n_b": len(b), "paired": paired,
        "mean_a": ma, "mean_b": mb, "diff": diff,
        "relative_change": (diff / mb) if mb else None,
        "ci95_low": lo, "ci95_high": hi,
        "p_permutation": p, "smallest_possible_p": min_p,
        "spread_a": spread_a, "spread_b": spread_b,
        "diff_exceeds_spread": abs(diff) > max(spread_a, spread_b),
        "ci_excludes_zero": lo > 0 or hi < 0,
        "note": "With few samples the smallest possible p is large. Report the spread and the interval, not only p.",
    }


def cmd_stats(args):
    if args.action == "holm":
        ps = [float(x) for x in args.p.split(",")]
        out = {"p": ps, "p_holm": holm(ps)}
    else:
        if not args.a or not args.b:
            die("usage: burhan stats compare --a 1.0,1.2,0.9 --b 1.5,1.6,1.4 [--paired] [--out file.json]")
        a = [float(x) for x in args.a.split(",")]
        b = [float(x) for x in args.b.split(",")]
        out = compare(a, b, paired=args.paired)
    text = json.dumps(out, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n")
    print(text)


def register(sub):
    p = sub.add_parser("stats", help="small-sample statistics: compare two sets of runs, or Holm correction")
    p.add_argument("action", choices=["compare", "holm"])
    p.add_argument("--a")
    p.add_argument("--b")
    p.add_argument("--paired", action="store_true")
    p.add_argument("--p")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_stats)
