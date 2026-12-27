"""The ledger, the arithmetic it allows, the numbers in the claim, and the rendered claim."""
import hashlib
import json
import signal
import unittest

from schema2 import NewRun, OldRun
from burhan import ledger
from burhan.ledger import leftovers, safe_eval, typed_numbers


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Evaluated(NewRun):
    """A schema 2 run whose evaluation has written results.json."""

    def setUp(self):
        super().setUp()
        self.start()
        self.results = self.dir / "results.json"
        self.write(a=2.0, b=1.5, seeds=[1.0, 2.0, 3.0], bad=float("nan"), big=1e999, name="ridge")
        self.record_eval(1)

    def write(self, **data):
        self.results.write_text(json.dumps(data))

    def record_eval(self, n, status="finished", code=0, files=("results.json",)):
        evals = [e for e in self.state["evals"] if e["n"] != n]
        evals.append({"n": n, "status": status, "exit": code, "cmd": ["python3", "evaluate.py"], "time": "t",
                      "log": "x", "seconds": 0, "outputs": {f: sha(self.dir / f) for f in files}})
        self.edit_state(evals=evals)

    def add(self, key, ok=True, **kw):
        (flag, value), = kw.items()
        return self.b("evidence", "add", key, "--%s=%s" % (flag, value), ok=ok)

    @property
    def entries(self):
        return json.loads((self.dir / "evidence.json").read_text())

    def value(self, key):
        run = self.run_object()
        return ledger.resolve(run, ledger.load_ledger(run), key)


class Sources(Evaluated):
    def test_an_entry_records_the_hash_and_where_the_file_came_from(self):
        self.add("E1", source="results.json#a")
        e = self.entries["E1"]
        self.assertEqual((e["source"], e["sha"], e["origin"]), ("results.json#a", sha(self.results), "eval:1"))
        (self.dir / "notes.json").write_text('{"x": 9.5}')
        self.add("E2", source="notes.json#x")
        self.assertEqual(self.entries["E2"]["origin"], "other")

    def test_a_source_stays_inside_the_run_folder(self):
        outside = self.dir.parent / (self.dir.name + "_outside.json")
        outside.write_text('{"leaked": 1}')
        self.addCleanup(outside.unlink)
        (self.dir / "link.json").symlink_to(outside)
        (self.dir / "sub").mkdir()
        for src in ("../%s" % outside.name, str(outside), "link.json", "sub/../../%s" % outside.name):
            r = self.add("E9", ok=False, source=src + "#leaked")
            self.assertIn("inside the run folder", r.stderr, src)
        (self.dir / "sub" / "r.json").write_text('{"x": 1}')
        self.add("E9", source="sub/r.json#x")
        self.add("E9", source="./sub/r.json#x")
        self.assertEqual(self.entries["E9"]["source"], "sub/r.json#x")

    def test_results_edited_after_the_evaluation_are_an_error(self):
        self.add("E1", source="results.json#a")
        self.write(a=99.0, b=1.5)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.value("E1")
        self.assertIn("changed", self.b("evidence", "show", ok=True).stdout)
        self.claim(number="{{E1}}")
        self.assertIn("changed", self.b("render", ok=False).stderr)
        self.assertIn("evaluation #1", self.add("E2", ok=False, source="results.json#a").stderr)

    def test_a_rerun_needs_the_entry_to_be_recorded_again(self):
        self.add("E1", source="results.json#a")
        self.write(a=3.0)
        self.record_eval(2)
        with self.assertRaisesRegex(ValueError, "E1"):
            self.value("E1")
        self.add("E1", source="results.json#a")
        self.assertEqual((self.value("E1"), self.entries["E1"]["origin"]), (3.0, "eval:2"))

    def test_an_evaluation_that_crashed_gives_no_measured_number(self):
        self.record_eval(1, code=1)
        self.add("E1", source="results.json#a")
        self.assertEqual(self.entries["E1"]["origin"], "other")
        self.record_eval(1, status="interrupted", code=None)
        self.add("E1", source="results.json#a")
        self.assertEqual(self.entries["E1"]["origin"], "other")

    def test_a_ledger_written_by_hand_is_not_believed(self):
        (self.dir / "notes.json").write_text('{"x": 9.5}')
        for entry, word in (({"source": "results.json#a"}, "no recorded hash"),
                            ({"source": "notes.json#x", "sha": sha(self.dir / "notes.json"), "origin": "eval:1"}, "not an output"),
                            ({"source": "../x.json#a", "sha": "0", "origin": "eval:1"}, "inside the run folder"),
                            ("99", "needs one of"), ({}, "needs one of")):
            (self.dir / "evidence.json").write_text(json.dumps({"E1": entry}))
            with self.subTest(entry), self.assertRaisesRegex(ValueError, word):
                self.value("E1")
        (self.dir / "evidence.json").write_text("[1]")
        with self.assertRaisesRegex(ValueError, "evidence.json"):
            ledger.load_ledger(self.run_object())

    def test_nan_and_infinity_are_refused(self):
        for key in ("bad", "big"):
            self.assertIn("finite", self.add("E1", ok=False, source="results.json#" + key).stderr)
        for const in ("NaN", "Infinity", "-Infinity", "[1, NaN]"):
            self.assertIn("finite", self.add("C1", ok=False, const=const).stderr)

    def test_a_constant_is_a_number(self):
        for const in ('"99.9"', "true", "abc", "{}", "null", '["a"]'):
            r = self.add("C1", ok=False, const=const)
            self.assertIn("a number", r.stderr, const)
            self.assertNotIn("Traceback", r.stderr)
        self.add("C1", const="3")
        self.add("C2", const="[1, 2.5]")

    def test_an_id_that_no_placeholder_can_name_is_refused(self):
        for key in ("E-3", "3", "E 1", ""):
            self.assertNotEqual(self.b("evidence", "add", key, "--const", "3").returncode, 0, key)

    def test_which_numbers_can_support_a_verdict(self):
        (self.dir / "notes.json").write_text('{"x": 9.5}')
        self.add("E1", source="results.json#a")
        self.add("X1", source="notes.json#x")
        self.add("C1", const="3")
        for key, expr in (("E2", "100 * E1"), ("E3", "E1 / C1"), ("X2", "E1 - X1"), ("C2", "2 * C1"), ("C3", "99.9")):
            self.add(key, expr=expr)
        run = self.run_object()
        led = ledger.load_ledger(run)
        for key, word in (("E1", None), ("E2", None), ("E3", None), ("X1", "exploratory"), ("X2", "exploratory"),
                          ("C1", "constant"), ("C2", "constant"), ("C3", "constant"), ("NO", "not in evidence")):
            got = ledger.support_problem(run, led, key)
            self.assertTrue(got is None if word is None else word in got, (key, got))


class Stats(Evaluated):
    def test_statistics_on_typed_numbers_say_so(self):
        self.b("stats", "compare", "--a", "1.0,1.1,0.9", "--b", "2.0,2.1,1.9", "--out", "stats.json", ok=True)
        self.add("E1", source="stats.json#diff")
        self.assertEqual(self.entries["E1"]["origin"], "stats")
        self.claim(number="{{E1:.1f}}")
        self.b("render", ok=True)
        self.assertIn("-1.0 (from typed numbers)", (self.dir / "claim.rendered.md").read_text())
        run = self.run_object()
        self.assertIn("typed", ledger.support_problem(run, ledger.load_ledger(run), "E1"))

    def stats_file(self, name="stats.json", **inputs):
        """What burhan stats leaves: the result with its inputs, and its hash in the state."""
        p = self.dir / name
        p.write_text(json.dumps({"diff": -1.0, "p_permutation": 0.1, "provenance": {"command": "stats compare", "inputs": inputs}}))
        self.edit_state(stats_outputs={**self.state.get("stats_outputs", {}), name: sha(p)})

    def from_file(self, name, key="a"):
        return {"origin": "file", "file": name, "key": key, "sha256": sha(self.dir / name), "values": [1.0]}

    def why(self, key):
        run = self.run_object()
        led = ledger.load_ledger(run)
        return ledger.support_problem(run, led, key), ledger.label(run, led, key)

    def test_statistics_on_evaluation_results_count_as_measured(self):
        self.stats_file(a=self.from_file("results.json"), b=self.from_file("results.json", "b"))
        self.add("E1", source="stats.json#diff")
        self.assertEqual(self.entries["E1"]["origin"], "stats")
        self.assertEqual(self.why("E1"), (None, ""))
        self.claim(number="{{E1:.1f}}")
        self.b("render", ok=True)
        self.assertIn("burhan stats on evaluation results", (self.dir / "claim.rendered.md").read_text())

    def test_statistics_are_no_better_than_their_inputs(self):
        (self.dir / "notes.json").write_text('{"a": [1.0]}')
        self.stats_file(a=self.from_file("results.json"), b={"origin": "typed", "values": [2.0]})
        self.add("E1", source="stats.json#diff")
        self.assertEqual(self.why("E1")[1], "from typed numbers")
        self.stats_file("s2.json", a=self.from_file("results.json"), b=self.from_file("notes.json"))
        self.add("E2", source="s2.json#diff")
        self.assertEqual(self.why("E2")[1], "exploratory")
        self.stats_file("s3.json", a=self.from_file("stats.json", "diff"), b=self.from_file("results.json"))
        self.add("E3", source="s3.json#diff")       # statistics on statistics on a typed number
        self.assertIn("typed", self.why("E3")[0])

    def test_statistics_on_results_that_changed_since_are_stale(self):
        self.stats_file(a=self.from_file("results.json"), b=self.from_file("results.json", "b"))
        self.add("E1", source="stats.json#diff")
        self.write(a=3.0)
        self.record_eval(2)
        with self.assertRaisesRegex(ValueError, "burhan stats again"):
            self.value("E1")

    def test_a_statistics_file_edited_by_hand_is_refused(self):
        self.stats_file(a=self.from_file("results.json"), b=self.from_file("results.json", "b"))
        p = self.dir / "stats.json"
        p.write_text(p.read_text().replace("0.1", "0.01"))
        self.assertIn("changed since", self.add("E1", ok=False, source="stats.json#p_permutation").stderr)

    def test_a_result_that_the_latest_evaluation_did_not_write_says_so(self):
        self.add("E1", source="results.json#a")
        (self.dir / "other.json").write_text('{"x": 1}')
        self.record_eval(2, files=["other.json"])
        problem, words = self.why("E1")
        self.assertIn("earlier evaluation", problem)
        self.assertEqual(words, "from an earlier evaluation")


class Arithmetic(unittest.TestCase):
    names = {"E1": 2.0, "E2": 8.0, "n": 3, "seeds": [1.0, 2.0, 3.0], "s": "ab", "big": 10 ** 1000, "flag": True}

    def ev(self, expr):
        return safe_eval(expr, self.names.__getitem__)

    def test_ordinary_expressions(self):
        for expr, want in (("100 * (1 - E1 / E2)", 75.0), ("mean(seeds)", 2.0), ("max(E1, E2)", 8.0), ("E1 ** 2", 4.0),
                           ("seeds[-1] - seeds[0]", 2.0), ("round(E1 / 3, 2)", 0.67), ("sum([E1, E2]) / len(seeds)", 10 / 3),
                           ("sqrt(E2 * E1)", 4.0), ("-E1", -2.0), ("2 ** 100", 2 ** 100), ("10 ** -3", 0.001)):
            self.assertAlmostEqual(self.ev(expr), want, msg=expr)

    def test_expressions_that_would_eat_the_machine_are_refused_at_once(self):
        def too_slow(*_):
            raise AssertionError("still running")
        if hasattr(signal, "SIGALRM"):
            signal.signal(signal.SIGALRM, too_slow)
            signal.alarm(5)
            self.addCleanup(signal.alarm, 0)
        for expr in ("9**9**9", "2**200000", "2**-200000", "big**1000", "[1] * 10**9", "10**9 * [1]", "round(5, -10**9)",
                     "(1.5)**10000", "+".join(["1"] * 400), "(" * 240 + "1" + ")" * 240, "-" * 150 + "1",
                     "big * big * big * big"):
            with self.subTest(expr[:40]), self.assertRaises(ValueError):
                self.ev(expr)

    def test_only_numbers_take_part(self):
        for expr in ("s * 3", "s + s", "'a'", "[1] + [2]", "seeds * 2", "flag + 1", "(-8) ** 0.5", "[[1]] * 2",
                     "1e308 * 10", "E1 / 0", "seeds[99]", "seeds[0:1]", "s", "min(s)", "sqrt(-1)", "1 if 2 else 3", ""):
            with self.subTest(expr), self.assertRaises(ValueError):
                self.ev(expr)


class Doubling(Evaluated):
    def test_a_chain_of_entries_is_worked_out_once_each(self):
        led = {"E0": {"const": 1}}
        for i in range(1, 41):
            led["E%d" % i] = {"expr": "E%d / 2 + E%d / 2" % (i - 1, i - 1)}
        (self.dir / "evidence.json").write_text(json.dumps(led))
        self.assertEqual(self.value("E40"), 1.0)

    def test_an_entry_that_refers_to_itself(self):
        (self.dir / "evidence.json").write_text(json.dumps({"E1": {"expr": "E2"}, "E2": {"expr": "E1"}}))
        with self.assertRaisesRegex(ValueError, "itself"):
            self.value("E1")


class TypedNumbers(unittest.TestCase):
    def test_every_kind_of_typed_number_is_caught(self):
        for text, want in (
                ("We solved 95 out of 100 tasks.", ["95 out of 100"]), ("It won 19 of 20 rounds", ["19 of 20"]),
                ("a rate of 95/100", ["95/100"]), ("cut from 400ms to 120ms", ["400ms to 120ms"]), ("ran 3.2x faster", ["3.2x"]),
                ("ran \u00d73.2 faster", ["3.2"]), ("in 93.5 ms", ["93.5 ms"]), ("a rate of 1e-3", ["1e-3"]), ("up 5%", ["5%"]),
                ("up 5 percent", ["5 percent"]), ("0.5 \u00b10.2", ["0.5 \u00b10.2"]), ("\u00b10.2 wide", ["\u00b10.2"]),
                ("accuracy `94.2%` here", ["94.2%"]), ("p < `0.001`", ["0.001"]), ("p<0.05.", ["0.05"]),
                ("Error was 0.93.", ["0.93"]), ("Error was 0.93. Then", ["0.93"]), ("over 12,500 rows", ["12,500"]),
                ("between 3-5 seeds", ["3-5"]), ("3\u20135 seeds", ["3\u20135"]), ("n=50", ["50"]), ("F1=0.9", ["0.9"]),
                ("(0.12, 0.34)", ["0.12", "0.34"]), ("[0.1, 0.3]", ["0.1", "0.3"]), ("| 0.31 | 7 |", ["0.31", "7"]),
                ("fell to -3.2 points", ["-3.2"]), (".75 of it", [".75"]), ("```\naccuracy 0.99\n```", ["0.99"]),
                ("{{E1}}5% more", ["5%"]), ("12 times", ["12"]), ("a 7B model", ["7B"]), ("\u0669\u0665% done", ["\u0669\u0665%"]),
                ("it took \u00bd the time", ["\u00bd"]), ("acc95.5% wow", ["95.5%"]), ("x3.2 faster", ["3.2"]), ("2 \u00d7 10^6", None),
                ("the score was\n95. Then it rose", ["95"]), ("## Results\nB won 3 rounds", ["3"]),
                ("## B is 25% better", ["25%"]), ("[95% better](https://a.example/1)", ["95%"]), ("in 2010 tasks", ["2010"]),
                ("_0.93_ and __95%__", ["0.93", "95%"]), ("the count was\n\n5.", ["5"]), ("...5 of them", ["5"])):
            with self.subTest(text):
                got = typed_numbers(text, strict=True)
                self.assertTrue(got)
                if want:
                    self.assertEqual(got, want)

    def test_names_dates_and_layout_are_left_alone(self):
        for text in ("S1 passed, K1 did not fire, M1 failed, P12 held", "E3, A2, D1, T4, G1 and C1", "tests: S1, K1", "`E1`",
                     "on 2026-12-28 and 2026-12-28T10:30:00Z", "## 3. Results", "### 2.1 Setup", "# Claim 2",
                     "see https://example.org/2401.12345 now", "see [the paper](https://a.example/v1.5/3)", "<https://a.example/7>",
                     "1. first\n2. second\n\n10. tenth\n11) eleventh", "- item\n  1. nested",
                     "v2.3, python3.11, ResNet-50, Llama-3.1-8B, GPT-2, sha256, evaluate_v2.py, data/fold_3.json, 1.2.3",
                     "arXiv:2401.12345", "doi:10.1000/182", "evaluation #2", "Table 2, Figure 3 and Section 4.1", "note [1] and [^2]",
                     "(Phipson & Smyth, 2010)", "Smyth (2010)", "the 95th percentile and the 2nd run", "a 3D scene",
                     "commit 09adc9d", "{{E1}} against {{E2:.1f}}%", "<!-- 0.93 -->", "Status: claimed", "no numbers, two layers",
                     "| --- | --- |", "one of three, twice, half"):
            with self.subTest(text):
                self.assertEqual(typed_numbers(text, strict=True), [])

    def test_the_default_for_old_runs_has_not_moved(self):
        self.assertEqual(typed_numbers("error fell 12.5% to 0.031, 3 seeds, `0.5`"), ["12.5%", "0.031"])

    def test_leftover_braces(self):
        for text in ("{{E-3}}", "{{ E1 }", "{E1}}", "{{1E}}", "{{E1:}}", "{{}}", "{{E1", "E1}}"):
            self.assertTrue(leftovers(text), text)
        for text in ("{{E1}} and {{ E2:.1f }}", "{a}", "", "<!-- {{E-3}} -->"):
            self.assertEqual(leftovers(text), [], text)


class ClaimChecks(Evaluated):
    def checks(self, text, **kw):
        return ledger.claim_checks(self.run_object(), text, **kw)

    def test_a_new_run_is_checked_strictly_and_told_what_to_write(self):
        self.add("E1", source="results.json#a")
        errors, warnings = self.checks("B solved 95 out of 100 tasks, {{E1}} s each, {{E-3}}, {{E7}}")
        self.assertEqual(warnings, [])
        text = "\n".join(errors)
        self.assertEqual(len(errors), 3, text)
        for part in ("95 out of 100", "burhan evidence add E", "--source", "--const", "{{E-3}}", "E7 is not in evidence.json"):
            self.assertIn(part, text)
        self.assertEqual(self.checks("B took {{E1}} s."), ([], []))

    def test_an_old_run_is_warned_and_not_failed(self):
        self.edit_state(schema=1)
        errors, warnings = self.checks("B solved 95 out of 100 tasks in 400ms, {{E-3}}")
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 2, warnings)
        errors, _ = self.checks("B had 25.0% lower error")
        self.assertIn("typed number '25.0%'", errors[0])
        errors, _ = self.checks("over 100 tasks", strict_numbers=True)
        self.assertEqual(len(errors), 1)


class Rendered(Evaluated):
    def render(self, number):
        self.claim(number=number)
        self.b("render", ok=True)
        return (self.dir / "claim.rendered.md").read_text()

    def setUp(self):
        super().setUp()
        (self.dir / "notes.json").write_text('{"x": 9.5}')
        self.add("E1", source="results.json#a")
        self.add("E2", expr="100 * E1")
        self.add("X1", source="notes.json#x")
        self.add("C1", const="99.9")
        self.add("C2", expr="C1 * 1")
        self.add("C3", expr="E1 * 0 + C1")

    def test_what_a_number_rests_on_is_said_beside_it(self):
        for number, want in (("{{E1}}s", "had 2s lower"), ("{{E2:.0f}}%", "had 200% lower"), ("{{C1}}%", "had 99.9% (constant) lower"),
                             ("{{C2:.1f}}%", "had 99.9% (constant) lower"), ("{{X1}}", "had 9.5 (exploratory) lower"),
                             ("{{C3:.1f}}", "had 99.9 (uses constant C1) lower"), ("`--n {{C1}}`", "had `--n 99.9` (constant) lower"),
                             ("{{X1}}, {{C1}}", "had 9.5 (exploratory), 99.9 (constant) lower")):
            with self.subTest(number):
                self.assertIn(want, self.render(number))

    def test_the_provenance_table_says_it_too(self):
        out = self.render("{{C1}} {{X1}} {{E1}}")
        self.assertRegex(out, r"\| C1 \| 99\.9 \| constant \|")
        self.assertRegex(out, r"\| X1 \| 9\.5 \| notes\.json#x .*\| exploratory \|")
        self.assertRegex(out, r"\| E1 \| 2 \| results\.json#a .*\| evaluation 1 \|")

    def test_braces_left_over_stop_the_render(self):
        for number in ("{{E-3}}", "{{E1}", "{E1}}"):
            self.claim(number=number)
            self.assertIn("{", self.b("render", ok=False).stderr)
            self.assertFalse((self.dir / "claim.rendered.md").exists())

    def test_the_comments_in_the_template_do_not_need_an_entry(self):
        (self.dir / "evidence.json").write_text("{}")
        (self.dir / "claim.md").write_text("# Claim\n<!-- write {{E1}} here -->\nNothing measured.\n")
        self.b("render", ok=True)

    def test_a_format_cannot_ask_for_a_huge_field(self):
        self.claim(number="{{E1:9999999999.1f}}")
        self.assertIn("format", self.b("render", ok=False).stderr)


class OldRender(OldRun):
    def test_an_old_run_renders_as_before(self):
        self.to_verdicts()
        self.assertEqual(sorted(json.loads((self.dir / "evidence.json").read_text())["E1"]), ["note", "source"])
        self.b("evidence", "add", "C1", "--const", "3", ok=True)
        self.claim(number="{{C1}} {{E3:.1f}}%")
        self.b("render", ok=True)
        self.assertIn("had 3 25.0% lower", (self.dir / "claim.rendered.md").read_text())


if __name__ == "__main__":
    unittest.main()
