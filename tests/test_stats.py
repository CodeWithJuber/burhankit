"""Statistics for small samples: input checks, permutation tests, intervals, effect sizes, provenance."""
import itertools
import json
import math
import random
import subprocess
import sys
import unittest
from fractions import Fraction

from helpers import ROOT, RunCase
import stats_coverage
from burhan import stats
from burhan.core import sha256

try:
    import scipy.stats as scipy_stats
except ImportError:
    scipy_stats = None

NAN, INF = float("nan"), float("inf")


def brute_p(pool, chosen):
    """Two-sided p by exact arithmetic, straight from the definition."""
    pool = [Fraction(x) for x in pool]
    na, n = len(chosen), len(pool)

    def size(idx):
        inside = sum(pool[i] for i in idx)
        return abs(inside / na - (sum(pool) - inside) / (n - na))
    every = [size(c) for c in itertools.combinations(range(n), na)]
    return Fraction(sum(v >= size(chosen) for v in every), len(every))


class InputChecks(unittest.TestCase):
    def refuses(self, text, fn, *args, **kw):
        with self.assertRaises(ValueError) as e:
            fn(*args, **kw)
        self.assertIn(text, str(e.exception))
        self.assertNotIn("\n", str(e.exception))

    def test_every_value_must_be_a_finite_number(self):
        for bad in (NAN, INF, -INF, 10 ** 400, "1", None, True):
            for fn in (stats.compare, stats.permutation_test):
                self.refuses("value 2", fn, [1.0, bad, 3.0], [1.0, 2.0, 3.0])
                self.refuses("value 2", fn, [1.0, 2.0, 3.0], [1.0, bad, 3.0])
            self.refuses("value 2", stats.holm, [0.05, bad, 0.01])
        for fn in (stats.compare, stats.permutation_test):
            self.refuses("a needs", fn, [], [1.0, 2.0])
            self.refuses("b needs", fn, [1.0, 2.0], [])

    def test_one_run_per_side_gets_no_interval(self):
        for a, b, paired in (([1.0], [2.0], False), ([1.0], [2.0], True), ([1.0, 2.0], [2.0], False)):
            self.refuses("at least two", stats.compare, a, b, paired=paired)
            self.refuses("at least two" if len(a) == len(b) or not paired else "same number",
                         stats.t_interval, a, b, paired)

    def test_paired_data_needs_equal_lengths(self):
        for fn in (stats.compare, stats.permutation_test):
            self.refuses("a has 2, b has 3", fn, [1.0, 2.0], [1.0, 2.0, 3.0], paired=True)
        self.refuses("a has 2, b has 1", stats.paired_binary, [1, 0], [1])


class Permutation(unittest.TestCase):
    def test_smallest_p_is_what_brute_force_finds(self):
        rng = random.Random(3)
        for na, nb in itertools.product(range(1, 6), repeat=2):
            if na + nb > 8:
                continue
            for draw in (lambda: rng.random(), lambda: rng.randint(0, 3), lambda: rng.randint(0, 1), lambda: 7.0):
                pool = [float(draw()) for _ in range(na + nb)]
                every = {c: brute_p(pool, c) for c in itertools.combinations(range(na + nb), na)}
                for chosen in rng.sample(sorted(every), min(4, len(every))):
                    a = [pool[i] for i in chosen]
                    b = [x for i, x in enumerate(pool) if i not in chosen]
                    p, smallest = stats.permutation_test(a, b)
                    self.assertAlmostEqual(p, float(every[chosen]), places=12, msg=(a, b))
                    self.assertAlmostEqual(smallest, float(min(every.values())), places=12, msg=(a, b))
                    self.assertGreaterEqual(p, smallest)

    def test_without_ties_the_smallest_p_follows_from_the_sizes(self):
        rng = random.Random(4)
        for na, nb in itertools.product(range(2, 6), repeat=2):
            a, b = [rng.random() for _ in range(na)], [rng.random() for _ in range(nb)]
            sides = 2 if na == nb else 1        # equal groups can swap places; unequal ones cannot
            self.assertAlmostEqual(stats.permutation_test(a, b)[1], sides / math.comb(na + nb, na))
        self.assertEqual(stats.permutation_test([10, 11], [1, 2, 3]), (0.1, 0.1))

    def test_paired_smallest_p_counts_zero_differences(self):
        rng = random.Random(5)
        for k in range(1, 8):
            for zeros in range(k + 1):
                d = [0.0] * zeros + [rng.random() for _ in range(k - zeros)]
                p, smallest = stats.permutation_test(d, [0.0] * k, paired=True)
                brute = [abs(sum(s * x for s, x in zip(signs, d))) for signs in itertools.product((1, -1), repeat=k)]
                self.assertAlmostEqual(smallest, sum(v > max(brute) - 1e-9 for v in brute) / 2 ** k)
                self.assertAlmostEqual(p, smallest)

    def test_sampled_smallest_p_agrees_with_counting(self):
        rng = random.Random(6)
        for _ in range(300):
            na, nb = rng.randint(1, 5), rng.randint(1, 5)
            pool = [float(rng.choice((0, 1, 1, 2, 5))) for _ in range(na + nb)]
            k, mean = min(na, nb), sum(pool) / len(pool)
            got = stats._smallest_unpaired([x - mean for x in pool], k, 1e-9) / math.comb(na + nb, k)
            self.assertAlmostEqual(got, stats.permutation_test(pool[:na], pool[na:])[1], msg=(na, nb, pool))

    def test_a_sampled_p_is_never_zero(self):
        a, b = [10 + i / 10 for i in range(15)], [i / 10 for i in range(15)]
        r = stats.permutation_detail(a, b, n=500)
        self.assertEqual((r["method"], r["p"], r["smallest_possible_p"]), ("sampled", 1 / 501, 1 / 501))
        r = stats.permutation_detail(a + a, b + b, paired=True, n=500)
        self.assertEqual((r["method"], r["p"]), ("sampled", 1 / 501))
        ones = stats.permutation_detail([1.0] + [0.0] * 14, [0.0] * 15, n=500)     # one odd value: every draw is extreme
        self.assertEqual((ones["method"], ones["p"], ones["smallest_possible_p"]), ("sampled", 1.0, 1.0))
        half = stats.permutation_detail([1.0, 1.0] + [0.0] * 13, [0.0] * 15, n=500)
        self.assertGreaterEqual(half["p"], half["smallest_possible_p"])
        self.assertAlmostEqual(half["smallest_possible_p"], 2 * math.comb(28, 13) / math.comb(30, 15))
        few = stats.permutation_detail([1.0, 2.0] + [0.0] * 18, [0.0] * 20, paired=True, n=500)    # 18 pairs tie
        self.assertEqual((few["method"], few["smallest_possible_p"]), ("sampled", 0.5))
        self.assertGreaterEqual(few["p"], 0.5)

    def test_a_sampled_p_counts_the_observed_arrangement(self):
        rng = random.Random(10)
        a, b = [rng.gauss(0.5, 1) for _ in range(12)], [rng.gauss(0, 1) for _ in range(12)]
        for paired in (False, True):
            x, y = (a * 2, b * 2) if paired else (a, b)
            p = stats.permutation_detail(x, y, paired=paired, n=300)["p"]
            self.assertAlmostEqual(p * 301, round(p * 301), places=9)       # (b + 1) / (n + 1)
            self.assertTrue(0.01 < p < 0.5, p)

    def test_it_says_whether_every_arrangement_was_counted(self):
        r = stats.compare([1.0, 2.0, 3.0], [4.0, 6.0, 5.5])
        self.assertEqual((r["p_method"], r["p_arrangements"]), ("exact", 20))
        r = stats.compare([float(i) for i in range(12)], [i + 0.5 for i in range(12)])
        self.assertEqual((r["p_method"], r["p_arrangements"]), ("sampled", 20000))

    def test_scale_and_shift_do_not_change_the_answer(self):
        a, b = [0.3, 0.1, 0.2], [1.1, 1.4, 1.3, 1.2]
        want = stats.compare(a, b)
        for scale in (1e-300, 1e-20, 1e20, 1e300):
            got = stats.compare([x * scale for x in a], [x * scale for x in b])
            for key in ("p_permutation", "smallest_possible_p", "relative_change", "effect_size"):
                self.assertAlmostEqual(got[key], want[key], places=9, msg=(scale, key))
            self.assertAlmostEqual(got["interval"]["low"] / scale, want["interval"]["low"], places=9)
        # 0.1 + 0.2 and 0.3 differ in the last bit and must still count as a tie
        self.assertEqual(stats.permutation_test([0.1, 0.2], [0.3, 0.0]), stats.permutation_test([1, 2], [3, 0]))


class Intervals(unittest.TestCase):
    def test_t_quantile_matches_the_nist_table(self):
        """https://www.itl.nist.gov/div898/handbook/eda/section3/eda3672.htm"""
        table = {1: (3.078, 6.314, 12.706, 31.821, 63.657, 318.309), 2: (1.886, 2.920, 4.303, 6.965, 9.925, 22.327),
                 3: (1.638, 2.353, 3.182, 4.541, 5.841, 10.215), 4: (1.533, 2.132, 2.776, 3.747, 4.604, 7.173),
                 5: (1.476, 2.015, 2.571, 3.365, 4.032, 5.893), 9: (1.383, 1.833, 2.262, 2.821, 3.250, 4.297),
                 19: (1.328, 1.729, 2.093, 2.539, 2.861, 3.579), 30: (1.310, 1.697, 2.042, 2.457, 2.750, 3.385),
                 100: (1.290, 1.660, 1.984, 2.364, 2.626, 3.174), 1e9: (1.282, 1.645, 1.960, 2.326, 2.576, 3.090)}
        for df, row in table.items():
            for p, want in zip((0.90, 0.95, 0.975, 0.99, 0.995, 0.999), row):
                self.assertAlmostEqual(stats.t_quantile(p, df), want, delta=0.00051, msg=(p, df))

    def test_t_quantile_matches_closed_forms(self):
        def df4(p):
            c = math.sqrt(4 * p * (1 - p))
            return 2 * math.sqrt(math.cos(math.acos(c) / 3) / c - 1)
        for p in (0.55, 0.75, 0.9, 0.975, 0.995, 0.9999, 0.9999999):
            for df, want in ((1, math.tan(math.pi * (p - 0.5))), (2, (2 * p - 1) / math.sqrt(2 * p * (1 - p))), (4, df4(p))):
                self.assertAlmostEqual(stats.t_quantile(p, df) / want, 1, delta=1e-8, msg=(p, df))
                self.assertAlmostEqual(stats.t_quantile(1 - p, df) / want, -1, delta=1e-8)
            # the two methods meet where one hands over to the other
            self.assertAlmostEqual(stats.t_quantile(p, 1000) / stats.t_quantile(p, 1000.001), 1, delta=1e-7)
        self.assertEqual(stats.t_quantile(0.5, 3), 0)

    @unittest.skipUnless(scipy_stats, "scipy is not installed")
    def test_against_scipy(self):
        rng = random.Random(7)
        for _ in range(300):
            df, tail = math.exp(rng.uniform(0, 12)), 10 ** rng.uniform(-9, -0.4)
            self.assertAlmostEqual(stats.t_quantile(1 - tail, df) / scipy_stats.t.isf(1 - (1 - tail), df), 1, delta=1e-7)
            a, b = [[rng.gauss(0, s) for _ in range(rng.randint(3, 8))] for s in (1, 3)]
            want = scipy_stats.ttest_ind(a, b, equal_var=False).confidence_interval()
            got = stats.t_interval(a, b)
            self.assertAlmostEqual(got["low"], want.low, places=9)
            self.assertAlmostEqual(got["high"], want.high, places=9)
            n = min(len(a), len(b))
            want, got = scipy_stats.ttest_rel(a[:n], b[:n]).confidence_interval(), stats.t_interval(a[:n], b[:n], True)
            self.assertAlmostEqual(got["low"], want.low, places=9)
            self.assertAlmostEqual(got["high"], want.high, places=9)
            k, n = rng.randint(0, 20), rng.randint(20, 40)
            want, got = scipy_stats.binomtest(k, n).proportion_ci(method="wilson"), stats.wilson(k, n)["interval"]
            self.assertAlmostEqual(got["low"], want.low, places=9)
            self.assertAlmostEqual(got["high"], want.high, places=9)
            only_a, only_b, ties = (rng.randint(0, 12) for _ in range(3))
            got = stats.paired_binary([1] * only_a + [0] * only_b + [1] * ties + [1], [0] * only_a + [1] * only_b + [1] * ties + [1])
            want = scipy_stats.binomtest(only_a, only_a + only_b).pvalue if only_a + only_b else 1.0
            self.assertAlmostEqual(got["p_mcnemar"], want, places=12)

        def gap(x, y, axis):
            return x.mean(axis=axis) - y.mean(axis=axis)
        for size_a, size_b in ((2, 3), (4, 4), (3, 6)):
            a, b = [rng.gauss(0, 1) for _ in range(size_a)], [rng.gauss(1, 1) for _ in range(size_b)]
            want = scipy_stats.permutation_test((a, b), lambda x, y, axis: abs(gap(x, y, axis)), alternative="greater", n_resamples=INF)
            self.assertAlmostEqual(stats.permutation_test(a, b)[0], want.pvalue, places=12)
        a, b = [rng.lognormvariate(0, 1) for _ in range(12)], [rng.gauss(0, 1) for _ in range(9)]
        want = scipy_stats.bootstrap((a, b), gap, n_resamples=40000, method="BCa", random_state=1).confidence_interval
        got = stats.bootstrap_interval(a, b, n=40000)
        width = want.high - want.low
        self.assertAlmostEqual(got["low"], want.low, delta=0.03 * width)
        self.assertAlmostEqual(got["high"], want.high, delta=0.03 * width)

    def test_the_t_interval_is_primary_and_names_its_assumption(self):
        r = stats.compare([1.0, 1.1, 0.9], [2.0, 2.2, 1.9])
        self.assertEqual((r["interval"]["method"], r["bootstrap_interval"]["method"]), ("Welch t", "BCa bootstrap"))
        self.assertIn("normal", r["interval"]["assumes"])
        self.assertIs(r["interval"]["excludes_zero"], True)
        self.assertNotIn("ci_excludes_zero", r)
        r = stats.compare([1.0, 2.0, 3.0], [1.5, 2.6, 3.4], paired=True)
        self.assertEqual((r["interval"]["method"], r["interval"]["df"]), ("paired t", 2))

    def test_the_bca_interval_matches_a_scipy_result(self):
        a = [0.2, 0.3, 0.4, 0.5, 0.7, 0.9, 1.4, 2.1, 3.8, 9.0]
        r = stats.bootstrap_interval(a, [0.1, 0.2, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8])
        # scipy.stats.bootstrap, 200000 resamples: BCa 0.4675 to 4.26, percentile 0.265 to 3.3675
        self.assertAlmostEqual(r["low"], 0.4675, delta=0.05)
        self.assertAlmostEqual(r["high"], 4.26, delta=0.25)

    def test_swapping_the_sides_mirrors_the_bootstrap_interval(self):
        rng = random.Random(11)
        a, b = [rng.lognormvariate(0, 1) for _ in range(12)], [rng.gauss(0, 0.2) for _ in range(12)]
        one, two = stats.bootstrap_interval(a, b, n=20000), stats.bootstrap_interval(b, a, n=20000)
        width = one["high"] - one["low"]
        self.assertAlmostEqual(one["low"], -two["high"], delta=0.03 * width)
        self.assertAlmostEqual(one["high"], -two["low"], delta=0.03 * width)

    def test_runs_that_never_vary_get_no_interval(self):
        for paired in (False, True):
            r = stats.compare([1.0, 1.0, 1.0], [0.7, 0.7, 0.7], paired=paired)
            self.assertEqual((r["interval"]["low"], r["interval"]["excludes_zero"], r["effect_size"]), (None, None, None))
            self.assertIn("no noise to measure", r["interval"]["reason"])
            self.assertEqual(r["bootstrap_interval"]["method"], "percentile bootstrap")
            self.assertIn("acceleration is undefined", r["bootstrap_interval"]["note"])
        # differences that are equal except for rounding do not vary either
        self.assertIsNone(stats.compare([1.0, 1.1, 0.9], [2.0, 2.1, 1.9], paired=True)["interval"]["low"])

    def test_coverage_of_the_intervals(self):
        cover = stats_coverage.quick()
        for cell in cover:
            t, bca, old = cover[cell]
            if cell[1] == "normal":
                self.assertTrue(0.91 < t < 0.99, (cell, t))
                self.assertGreater(t, max(bca, old) + 0.02, cell)
        self.assertLess(cover["paired", "normal", 3][2], 0.80)      # what 0.1.1 printed as a 95% interval
        self.assertLess(cover["paired", "skewed", 5][0], 0.90)      # the t interval fails on skewed differences


class EffectSizes(unittest.TestCase):
    def test_an_improvement_on_a_negative_baseline_is_positive(self):
        r = stats.compare([-1.0, -1.1, -1.2], [-2.0, -2.1, -2.2])
        self.assertAlmostEqual(r["relative_change"], 1 / 2.1)
        self.assertIsNone(r["relative_change_reason"])

    def test_no_percentage_of_a_baseline_that_may_be_zero(self):
        r = stats.compare([1.0, 2.0, 3.0], [-1.0, 0.0, 1.0])
        self.assertIsNone(r["relative_change"])
        self.assertIn("baseline mean is zero", r["relative_change_reason"])
        r = stats.compare([1.0, 2.0, 3.0], [-1.0, 0.1, 1.5])
        self.assertIsNone(r["relative_change"])
        self.assertIn("includes zero", r["relative_change_reason"])

    def test_paired_effect_uses_the_spread_of_the_differences(self):
        a, b = [1.0, 5.0, 9.0], [0.0, 3.0, 8.0]         # differences 1, 2, 1
        self.assertAlmostEqual(stats.compare(a, b, paired=True)["effect_size"], (4 / 3) / math.sqrt(1 / 3))
        self.assertLess(stats.compare(a, b)["effect_size"], 0.4)
        self.assertEqual(stats.compare(a, b, paired=True)["spread_diff"], 1)


class OtherTests(unittest.TestCase):
    def test_holm(self):
        self.assertEqual(stats.holm([0.5]), [0.5])
        self.assertEqual(stats.holm([0.02, 0.02, 0.02]), [0.06] * 3)
        rng = random.Random(8)
        for _ in range(200):
            ps = [rng.choice((0.0, 0.01, 0.01, 0.04, rng.random(), 1.0)) for _ in range(rng.randint(1, 7))]
            adj = stats.holm(ps)
            pairs = sorted(zip(ps, adj))
            self.assertEqual([x for _, x in pairs], sorted(adj))        # a larger p never ends up smaller
            for (p, x), (q, y) in zip(pairs, pairs[1:]):
                self.assertTrue(p != q or x == y, (ps, adj))            # equal p-values stay equal
            self.assertTrue(all(p <= x <= 1 for p, x in zip(ps, adj)))
        for bad in ([], [0.5, -0.01], [1.01], None):
            with self.assertRaises(ValueError):
                stats.holm(bad)

    def test_mcnemar(self):
        r = stats.paired_binary([1, 1, 1, 1, 1, 0, 1], ["fail", 0, False, "0", 0.0, 0, True])
        self.assertEqual((r["only_a_passed"], r["only_b_passed"], r["both_passed"], r["both_failed"], r["ties"]), (5, 0, 1, 1, 2))
        self.assertEqual((r["p_mcnemar"], r["smallest_possible_p"]), (0.0625, 0.0625))
        for m in range(9):
            for only_a in range(m + 1):
                got = stats.paired_binary([1] * only_a + [0] * (m - only_a) + [1], [0] * only_a + [1] * (m - only_a) + [1])
                far = abs(only_a - m / 2)
                want = sum(math.comb(m, i) for i in range(m + 1) if abs(i - m / 2) >= far) / 2 ** m
                self.assertAlmostEqual(got["p_mcnemar"], want)
                self.assertGreaterEqual(got["p_mcnemar"], got["smallest_possible_p"])
        self.assertGreater(stats.paired_binary([1] * 3000, [0] * 3000)["p_mcnemar"], 0)
        with self.assertRaises(ValueError):
            stats.paired_binary([1, 0.5], [1, 1])

    def test_wilson(self):
        for passed, total, low, high in ((8, 10, 0.4901625, 0.9433178), (0, 20, 0.0, 0.1611252), (20, 20, 0.8388748, 1.0)):
            got = stats.wilson(passed, total)["interval"]
            self.assertAlmostEqual(got["low"], low, places=6)
            self.assertAlmostEqual(got["high"], high, places=6)
        for bad in ((1, 0), (-1, 5), (6, 5), (0.5, 5), (True, 5), (NAN, 5)):
            with self.assertRaises(ValueError):
                stats.wilson(*bad)

    def test_seeds_and_items_both_widen_the_interval(self):
        rng = random.Random(9)
        items = [rng.gauss(0, 1) for _ in range(60)]

        def arm(seed_sd, own_item_sd, seeds=4):
            own = [rng.gauss(0, own_item_sd) for _ in items]
            shifts = [rng.gauss(0, 1) for _ in range(seeds)]
            mid = sum(shifts) / seeds
            return [[x + y + seed_sd * (s - mid) for x, y in zip(items, own)] for s in shifts]
        quiet, by_seed, by_item = [stats.seeds_items(arm(*sd), arm(*sd))
                                   for sd in ((0.01, 0.01), (1, 0.01), (0.01, 1))]
        for loud, part in ((by_seed, "standard_error_seeds"), (by_item, "standard_error_items")):
            self.assertGreater(loud["interval"]["standard_error"], 10 * quiet["interval"]["standard_error"])
            self.assertAlmostEqual(loud["interval"]["standard_error"] / loud[part], 1, delta=0.15)
        self.assertLess(by_seed["interval"]["df"], 7)
        self.assertGreater(by_item["interval"]["df"], 50)

    def test_matched_seeds_cancel_what_they_share(self):
        shifts = [0.0, 1.0, 2.0, 5.0]
        b = [[s + i / 10 for i in range(20)] for s in shifts]
        a = [[x + 0.5 + 0.01 * (j - 2) * (i % 3) for i, x in enumerate(row)] for j, row in enumerate(b)]
        self.assertTrue(stats.seeds_items(a, b, paired=True)["interval"]["excludes_zero"])
        self.assertFalse(stats.seeds_items(a, b)["interval"]["excludes_zero"])

    def test_seeds_items_refuses_what_it_cannot_answer(self):
        ok = [[1, 0, 1], [1, 1, 0]]
        for a, b, text in (([[1, 0, 1]], ok, "one seed"), (ok, [[1, 0, 1], [1, 1]], "same items"), (ok, [], "each seed"),
                           ([1, 2], ok, "each seed"), ([[1], [0]], [[1], [1]], "two items"), ([[1, 0, NAN], ok[1]], ok, "seed 1")):
            with self.assertRaises(ValueError) as e:
                stats.seeds_items(a, b)
            self.assertIn(text, str(e.exception))
        with self.assertRaises(ValueError):
            stats.seeds_items(ok, ok + ok, paired=True)
        self.assertIsNone(stats.seeds_items(ok[:1] * 2, ok[:1] * 2)["interval"]["low"])


class Command(RunCase):
    def stats(self, *args, ok=True):
        r = self.b("stats", *args, ok=ok)
        return json.loads(r.stdout) if ok else r

    def write(self, name, data):
        (self.dir / name).write_text(json.dumps(data))

    def test_bad_input_gives_one_line_and_no_traceback(self):
        self.write("r.json", {"a": [1, 2, 3], "nan": [1, NAN], "deep": {"x": [1, 2]}, "n": 3})
        (self.dir / "broken.json").write_text("{")
        for args in (("compare",), ("compare", "--a", "1,2"), ("compare", "--a", "1,x", "--b", "2,3"),
                     ("compare", "--a", "1,", "--b", "2,3"), ("compare", "--a", "", "--b", "2,3"),
                     ("compare", "--a", "1,nan", "--b", "2,3"), ("compare", "--a", "1", "--b", "2"),
                     ("compare", "--a", "1,2", "--b", "1,2,3", "--paired"), ("compare", "--a", "1e400,2", "--b", "1,2"),
                     ("compare", "--a=-1.7e308,-1.7e308", "--b", "1.7e308,1.6e308"),
                     ("holm",), ("holm", "--p", ""), ("holm", "--p", "0.1,nan"), ("holm", "--p", "0.1,1.2"),
                     ("holm", "--p", "0.1", "--a", "1,2"), ("wilson", "--passed", "3"),
                     ("wilson", "--passed", "3.5", "--total", "4"), ("wilson", "--passed", "5", "--total", "4"),
                     ("paired-binary", "--a", "1,2", "--b", "1,0"), ("paired-binary", "--a", "1,0", "--b", "1"),
                     ("paired-binary", "--a", "1,0", "--b", "1,0", "--paired"),
                     ("seeds-items", "--a", "1,0;1", "--b", "1,0;1,0"), ("seeds-items", "--a", "1,0", "--b", "1,0"),
                     ("compare", "--from", "missing.json#a"), ("compare", "--from", "broken.json#a"), ("compare", "--from", "."),
                     ("compare", "--from", "r.json#deep.y", "--from", "r.json#a"), ("compare", "--from", "r.json#a.9", "--from", "r.json#a"),
                     ("compare", "--from", "r.json#a.b", "--from", "r.json#a"), ("compare", "--from", "r.json#n", "--from", "r.json#a"),
                     ("compare", "--from", "r.json#nan", "--from", "r.json#a"), ("compare", "--from", "r.json#deep"),
                     ("compare", "--from", "r.json#a", "--b", "1,2"), ("holm", "--from", "r.json"),
                     ("compare", "--a", "1,2", "--b", "2,3", "--out", "no/such/folder.json")):
            r = self.stats(*args, ok=False)
            self.assertEqual(r.returncode, 1, args)
            self.assertRegex(r.stderr, r"\Aburhan: stats: [^\n]+\n\Z", args)
            self.assertEqual(r.stdout, "", args)

    def test_typed_values(self):
        self.assertAlmostEqual(self.stats("compare", "--a=-1.0,-1.2,-1.1", "--b=-4.0,-5.0,-6.0")["diff"], 3.9)
        self.assertEqual(self.stats("holm", "--p", "0.01,0.04,0.03"), {"p": [0.01, 0.04, 0.03], "p_holm": [0.03, 0.06, 0.06]})
        self.assertEqual(self.stats("paired-binary", "--a", "1,pass,0", "--b", "0,0,fail")["only_a_passed"], 2)
        self.assertEqual(self.stats("wilson", "--passed", "8", "--total", "10")["rate"], 0.8)
        self.assertEqual(self.stats("seeds-items", "--a", "1,0,1;1,1,1", "--b", "0,0,1;1,0,1")["items"], 3)

    def test_values_from_a_file(self):
        self.write("r.json", {"m": {"a": [1, 2, 4], "b": [3, 5, 6]}, "p": [0.2, 0.01], "s": {"a": [[1, 0], [1, 1]], "b": [[0, 0], [1, 0]]},
                              "hits": [True, False, True], "k": {"passed": 3, "total": 4}})
        named = self.stats("compare", "--from", "r.json#m")
        self.assertEqual(named, self.stats("compare", "--from", "r.json#m.a", "--from", "r.json#m.b"))
        self.assertEqual(named, self.stats("compare", "--a", "1,2,4", "--b", "3,5,6"))
        self.assertEqual(self.stats("holm", "--from", "r.json#p")["p_holm"], [0.2, 0.02])
        self.assertEqual(self.stats("seeds-items", "--from", "r.json#s")["seeds_a"], 2)
        self.assertEqual(self.stats("wilson", "--from", "r.json#hits")["total"], 3)
        self.assertEqual(self.stats("wilson", "--from", "r.json#k")["rate"], 0.75)

    def test_a_result_in_a_run_records_where_its_numbers_came_from(self):
        self.start()
        self.write("runs.json", {"m": {"a": [1, 2, 4], "b": [3, 5, 6]}})
        r = self.stats("compare", "--from", "runs.json#m", "--out", "cmp.json")
        out = json.loads((self.dir / "cmp.json").read_text())
        p = out.pop("provenance")
        self.assertEqual(out, r)
        self.assertEqual(p["inputs"]["a"], {"origin": "file", "file": "runs.json", "key": "m.a",
                                            "sha256": sha256(self.dir / "runs.json"), "values": [1, 2, 4]})
        self.assertEqual((p["command"], p["seed"]), ("stats compare", 0))
        self.assertRegex(p["tool"], r"^burhan \d")
        self.assertIn("Welch", p["method"])
        self.assertEqual(self.state["stats_outputs"], {"cmp.json": sha256(self.dir / "cmp.json")})
        self.assertIn('"event": "stats"', (self.dir / ".burhan" / "log.jsonl").read_text())

        self.stats("holm", "--p", "0.01,0.04", "--out", "holm.json")
        p = json.loads((self.dir / "holm.json").read_text())["provenance"]
        self.assertEqual((p["inputs"], p["seed"]), ({"p": {"origin": "typed", "values": [0.01, 0.04]}}, None))
        self.stats("holm", "--p", "0.02,0.04", "--out", "holm.json")       # its own output may be replaced
        self.assertEqual(self.state["stats_outputs"], {f: sha256(self.dir / f) for f in ("cmp.json", "holm.json")})

    def test_results_written_at_the_same_time_are_all_recorded(self):
        self.start()
        procs = [subprocess.Popen([sys.executable, str(ROOT / "scripts" / "burhan"), "stats", "holm", "--p", "0.01",
                                   "--out", "h%d.json" % i], cwd=self.dir, stdout=subprocess.DEVNULL) for i in range(5)]
        self.assertEqual([p.wait() for p in procs], [0] * 5)
        self.assertEqual(sorted(self.state["stats_outputs"]), ["h%d.json" % i for i in range(5)])

    def test_out_never_replaces_other_work(self):
        self.start()
        self.b("seal", "heldout.json", ok=True)
        self.write("results.json", {"a": 1})
        for name in ("heldout.json", "results.json", "evaluate.py", "evidence.json", ".burhan/x.json"):
            self.assertIn("another name", self.stats("holm", "--p", "0.01", "--out", name, ok=False).stderr)
        self.assertFalse((self.dir / "heldout.json").exists())      # the name stays free for the sealed file
        self.assertNotIn("stats_outputs", self.state)

    def test_out_outside_a_run_replaces_only_its_own_files(self):
        notes = {"notes.md": "Two years of notes.", "data.json": '{"a": [1, 2]}', "list.json": "[1]", "empty.json": "",
                 "other.json": '{"provenance": {"tool": "burhan 0.2.0", "command": "eval"}}',
                 "deep.json": "[" * 100_000}
        for name, text in notes.items():
            (self.dir / name).write_text(text)
            r = self.stats("holm", "--p", "0.01", "--out", name, ok=False)
            self.assertIn("%s exists and was not written by burhan stats" % name, r.stderr)
            self.assertNotIn("Traceback", r.stderr)
            self.assertEqual((self.dir / name).read_text(), text)
        (self.dir / "folder").mkdir()
        self.assertIn("exists", self.stats("holm", "--p", "0.01", "--out", "folder", ok=False).stderr)
        self.stats("holm", "--p", "0.01", "--out", "holm.json")
        self.stats("holm", "--p", "0.02", "--out", "holm.json")
        self.assertEqual(json.loads((self.dir / "holm.json").read_text())["p"], [0.02])
        (self.dir / "run").mkdir()
        self.b("init", "run", "--lens", "none", ok=True)            # the same beside a run and inside one
        self.b("stats", "holm", "--p", "0.01", "--out", "notes.md", "--dir", "run", ok=False)
        self.b("stats", "holm", "--p", "0.01", "--out", "run/h.json", "--dir", "run", ok=True)
        (self.dir / "run" / "h.json").write_text("My notes.")
        self.b("stats", "holm", "--p", "0.01", "--out", "run/h.json", "--dir", "run", ok=False)

    def test_out_beside_a_run_is_written_but_not_recorded(self):
        (self.dir / "run").mkdir()
        self.b("init", "run", "--lens", "none", ok=True)
        r = self.b("stats", "holm", "--p", "0.01", "--out", "h.json", "--dir", "run", ok=True)
        self.assertIn("did not record it", r.stderr)
        self.write("r.json", [0.01])
        r = self.b("stats", "holm", "--from", "r.json", "--out", "run/h.json", "--dir", "run", ok=False)
        self.assertIn("outside the run folder", r.stderr)
        r = self.b("stats", "holm", "--from", "r.json", "--out", "r.json", ok=False)
        self.assertIn("overwrite an input", r.stderr)

    def test_sealed_data_cannot_be_read_through_stats(self):
        self.start()
        self.write("heldout.json", {"a": [1, 2, 3], "b": [2, 3, 5]})
        self.b("seal", "heldout.json", ok=True)
        r = self.stats("compare", "--from", "heldout.json", ok=False)
        self.assertIn("sealed", r.stderr)
        self.assertIn("run state", self.stats("holm", "--from", ".burhan/state.json#p", ok=False).stderr)

    def test_opened_data_may_be_read(self):
        self.to_verdicts()
        self.assertIn("p needs a list", self.stats("holm", "--from", "heldout.json#a", ok=False).stderr)


if __name__ == "__main__":
    unittest.main()
