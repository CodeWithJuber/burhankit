"""How often do the intervals in burhan.stats hold the true value? A 95% interval should hold it 95% of the time.

  python3 tests/stats_coverage.py           quick look, a few seconds, also run by the test suite
  python3 tests/stats_coverage.py --full    the tables in docs/cli.md, about 10 minutes on 4 cores

Seeded, standard library only. The last column of each group is the percentile bootstrap that version 0.1.1
printed as its "95%" interval, kept here to show why it was replaced.
"""
import argparse
import math
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from burhan import stats  # noqa: E402

SIZES = (3, 4, 5, 10, 20)
SHAPES = {      # how one value is drawn, and its true mean
    "normal": (lambda r: r.gauss(0, 1), 0.0),
    "skewed": (lambda r: r.lognormvariate(0, 1), math.exp(0.5)),
    "heavy-tailed": (lambda r: r.gauss(0, 1) / math.sqrt(r.gammavariate(1.5, 2) / 3), 0.0),    # Student t, 3 df
}
SEED_COUNTS = (2, 3, 5, 10)
SEED_EFFECTS = {"none": 0.0, "small": 0.02, "large": 0.1}      # spread of the pass rate between seeds
ITEMS = 100


def old_percentile(a, b, paired, n, seed):
    """The interval of version 0.1.1."""
    rng = random.Random(seed)
    if paired:
        d = [x - y for x, y in zip(a, b)]
        out = sorted(fmean(rng.choices(d, k=len(d))) for _ in range(n))
    else:
        out = sorted(fmean(rng.choices(a, k=len(a))) - fmean(rng.choices(b, k=len(b))) for _ in range(n))
    return out[int(0.025 * (n - 1))], out[int(0.975 * (n - 1))]


def runs_cell(job):
    design, shape, n, reps, resamples = job
    rng = random.Random("%s %s %d" % (design, shape, n))
    other = "normal" if design == "one side" else shape
    (draw_a, mean_a), (draw_b, mean_b) = SHAPES[shape], SHAPES[other]
    paired = design == "paired"
    truth = mean_a if paired else mean_a - mean_b
    hits = [0, 0, 0]
    for rep in range(reps):
        a = [draw_a(rng) for _ in range(n)]
        b = [0.0] * n if paired else [draw_b(rng) for _ in range(n)]     # paired: a holds the differences
        t, boot = stats.t_interval(a, b, paired), stats.bootstrap_interval(a, b, paired, resamples, rep)
        for i, (lo, hi) in enumerate(((t["low"], t["high"]), (boot["low"], boot["high"]),
                                      old_percentile(a, b, paired, resamples, rep))):
            hits[i] += lo <= truth <= hi
    return [h / reps for h in hits]


def seeds_cell(job):
    """Pass or fail on shared items, two methods that are equally good, so the true difference is zero."""
    effect, n, reps, resamples = job
    rng = random.Random("seeds %s %d" % (effect, n))
    hits = 0
    for rep in range(reps):
        items = [rng.betavariate(2, 1) for _ in range(ITEMS)]
        shifts = [[rng.gauss(0, SEED_EFFECTS[effect]) for _ in range(n)] for _ in "ab"]
        a, b = ([[int(rng.random() < p + s) for p in items] for s in side] for side in shifts)
        r = stats.seeds_items(a, b, n=resamples, seed=rep)["interval"]
        hits += r["low"] <= 0 <= r["high"]
    return hits / reps


def quick():
    """Coverage of (t, BCa, old percentile) for a few cells."""
    return {(design, shape, n): runs_cell((design, shape, n, 400, 200))
            for design, shape, n in (("paired", "normal", 3), ("paired", "normal", 10), ("paired", "skewed", 5),
                                     ("unpaired", "normal", 3), ("unpaired", "normal", 5))}


def full(reps, resamples):
    print("%d simulated data sets per cell, %d resamples each. Simulation error is about %.1f points.\n"
          % (reps, resamples, 196 * math.sqrt(0.95 * 0.05 / reps)))
    with ProcessPoolExecutor() as pool:
        for design, title, shapes in (
                ("paired", "Paired differences", list(SHAPES)),
                ("unpaired", "Two separate groups of n runs, both with the same shape", list(SHAPES)),
                ("one side", "Two separate groups of n runs, one normal and the other as named", ["skewed", "heavy-tailed"])):
            jobs = [(design, s, n, reps, resamples) for n in SIZES for s in shapes]
            got = dict(zip(jobs, pool.map(runs_cell, jobs)))
            print("%s. Each cell: t interval / BCa / old percentile.\n" % title)
            print("| n | " + " | ".join(shapes) + " |\n| --- |" + " --- |" * len(shapes))
            for n in SIZES:
                print("| %d | " % n + " | ".join(" / ".join("%.1f" % (100 * c) for c in got[(design, s, n, reps, resamples)])
                                                 for s in shapes) + " |", flush=True)
            print()
        jobs = [(e, n, reps // 4, 1000) for n in SEED_COUNTS for e in SEED_EFFECTS]
        got = dict(zip(jobs, pool.map(seeds_cell, jobs)))
        print("Seeds and items: %d pass or fail items, by how much the seed moves the pass rate.\n" % ITEMS)
        print("| seeds per side | " + " | ".join("%s (%g)" % e for e in SEED_EFFECTS.items()) + " |\n| --- |" + " --- |" * 3)
        for n in SEED_COUNTS:
            print("| %d | " % n + " | ".join("%.1f" % (100 * got[(e, n, reps // 4, 1000)]) for e in SEED_EFFECTS) + " |")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--reps", type=int, default=4000)
    ap.add_argument("--resamples", type=int, default=2000)
    args = ap.parse_args()
    if args.full:
        full(args.reps, args.resamples)
    else:
        for cell, cover in quick().items():
            print("%-9s %-7s n=%-3d t %.3f  BCa %.3f  old percentile %.3f" % (*cell, *cover))
