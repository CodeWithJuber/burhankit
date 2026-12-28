"""The ledger, the arithmetic it allows, the numbers in the claim, and the rendered claim."""
import hashlib
import json
import re
import signal
import unittest
from pathlib import Path

from schema2 import NewRun, OldRun
from burhan import integrity, ledger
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

    def test_a_key_may_hold_a_dot(self):
        self.write(models={"llama3": {"right": 1}, "llama3.2:3b": {"right": 23, "seeds": [4, 5]}}, a={"b": 6}, **{"a.b": 7})
        self.record_eval(1)
        for n, (path, want) in enumerate((("models.llama3.2:3b.right", 23), ("models.llama3.2:3b.seeds.-1", 5),
                                          ("models.llama3.right", 1), ("a.b", 6)), 1):
            with self.subTest(path):
                self.add("E%d" % n, source="results.json#" + path)
                self.assertEqual(self.value("E%d" % n), want)
        for path, missing in (("models.llama3.2:3b.wrong", "wrong"), ("models.gpt.right", "gpt"), ("models.llama3.2:3b.seeds.2", "2"),
                              ("a.b.c", "c")):
            with self.subTest(path):
                self.assertIn("no key '%s' in results.json" % missing, self.add("E9", source="results.json#" + path, ok=False).stderr)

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


class Schema3(Evaluated):
    """What a run started now is held to, and what a run from before it only hears about."""
    schema = 3
    kinds = {"nothing": None, "name": "ridge", "m": {"a": 1.0}, "seeds": [1.0, 2.0], "yes": True, "n": 7}

    def setUp(self):
        super().setUp()
        self.write(a=2.0, b=1.5, **self.kinds)
        self.record_eval(1)

    def problem(self, key):
        run = self.run_object()
        return ledger.support_problem(run, ledger.load_ledger(run), key)

    def test_only_a_number_or_true_false_is_evidence(self):
        for schema in (3, 2):
            self.edit_state(schema=schema)
            for key, said in (("nothing", "null"), ("name", "text"), ("m", "an object"), ("seeds", "a list")):
                r = self.add("E1", ok=False, source="results.json#" + key)
                self.assertIn("E1 is %s, not a number" % said, r.stderr)
                self.assertNotIn("Traceback", r.stderr)
            for key, value in (("yes", "True"), ("n", "7"), ("a", "2"), ("seeds.1", "2"), ("m.a", "1")):
                self.assertIn("E1 = %s\n" % value, self.add("E1", source="results.json#" + key).stdout)
        self.assertFalse(any("nothing" in str(e) for e in self.entries.values()))

    def test_a_ledger_that_already_holds_such_a_value(self):
        entry = {"source": "results.json#nothing", "sha": sha(self.results), "origin": "eval:1", "note": ""}
        (self.dir / "evidence.json").write_text(json.dumps({"E1": entry}))
        with self.assertRaisesRegex(ValueError, "E1 is null, not a number"):
            self.value("E1")
        self.assertIn("null", self.problem("E1"))
        self.edit_state(schema=2)           # version 0.2.0 wrote it
        self.assertIsNone(self.value("E1"))
        self.assertIn("E1 ", self.b("evidence", "show", ok=True).stdout)
        errors, warnings = ledger.claim_checks(self.run_object(), "B had {{E1}}.")
        self.assertEqual(errors, [])
        self.assertIn("E1 is null, not a number", "\n".join(warnings))
        self.edit_state(schema=1)
        self.assertIsNone(self.value("E1"))

    def test_numbers_typed_into_an_expression_are_found(self):
        for expr, want in (("100 * (1 - E2 / 9.0)", ["9.0"]), ("100 * (1 - E2 / E1)", []), ("E1 ** 3 + E2 ** 0.5", []),
                           ("round(E1 / 2, 4)", []), ("round(E1 / 3, 4)", ["3"]), ("mean([E1, 9.0, 1.5])", ["9.0", "1.5"]),
                           ("E1 / (1 + 2 + 2 + 2 + 2)", ["1 + 2 + 2 + 2 + 2"]), ("E1 / 2 ** 3.17", ["2 ** 3.17"]),
                           ("E1 - -9", ["-9"]), ("E1 / sum([2, 2, 1])", ["sum([2, 2, 1])"]), ("seeds[7] - seeds[-1]", []),
                           ("7 ** E1", ["7"]), ("max(E1, 0) * 100 - 1", []), ("9 - 9 + E1", [])):
            with self.subTest(expr):
                self.assertEqual(ledger.typed_in(expr), want)

    def test_a_typed_baseline_is_labelled_and_cannot_pass_a_test(self):
        self.add("E2", source="results.json#b")
        words = "uses the typed number 9.0"
        self.assertIn("E3 = 83.33 (%s)" % words, self.add("E3", expr="100 * (1 - E2 / 9.0)").stdout)
        self.assertIn("(%s)" % words, self.b("evidence", "show", ok=True).stdout)
        self.add("E4", expr="E3 / 100")             # it follows the number into later entries
        self.add("E5", expr="(E2 - 7) / 9.0")
        self.claim(number="{{E3:.1f}}% and {{E4:.2f}} and {{E5:.2f}}")
        self.b("render", ok=True)
        page = (self.dir / "claim.rendered.md").read_text()
        for part in ("83.3%% (%s)" % words, "0.83 (%s)" % words, "(uses the typed numbers 7, 9.0)", "| %s |" % words):
            self.assertIn(part, page)
        for key in ("E3", "E4"):
            self.assertIn("9.0, which nobody measured and the card does not name", self.problem(key))
        self.assertIsNone(self.problem("E2"))
        card = self.dir / "card.md"
        card.write_text(card.read_text().replace("Error on held-out data.", "Error on held-out data. A had 9 on this set.<!-- 7 -->"))
        self.assertIsNone(self.problem("E3"))
        self.assertIn("uses 7, which", self.problem("E5"))      # a comment names nothing

    def test_a_typed_baseline_kept_as_a_constant_is_no_way_around_it(self):
        self.add("E2", source="results.json#b")
        self.add("C1", const="9.0")
        self.add("C2", const="100")
        self.add("E3", expr="100 * (1 - E2 / C1)")
        self.add("E4", expr="C2 * E2")
        self.assertIn("uses C1, which nobody measured", self.problem("E3"))
        self.assertIsNone(self.problem("E4"))
        self.edit_state(schema=2)
        self.assertIsNone(self.problem("E3"))

    def test_an_older_run_keeps_its_labels_and_verdicts(self):
        self.edit_state(schema=2)
        self.add("E2", source="results.json#b")
        self.assertEqual(self.add("E3", expr="100 * (1 - E2 / 9.0)").stdout, "E3 = 83.33\n")
        self.assertIsNone(self.problem("E3"))
        errors, warnings = ledger.claim_checks(self.run_object(), "It ran x10 faster, with 7 seeds and {{E3}}.")
        self.assertEqual(len(errors), 1)
        self.assertIn("typed number '7'", errors[0])
        self.assertEqual(warnings, ["a new run would also refuse these typed numbers: 10"])

    def test_numbers_that_were_not_measured_are_named_for_claim_and_measured(self):
        (self.dir / "notes.json").write_text('{"x": 9.5}')
        self.add("E1", source="results.json#a")
        self.add("X1", source="notes.json#x")
        self.add("C1", const="40")
        text = "# Claim\n## Claim\n%s\n## Measured\n%s\n## Scope\n{{C1}} seeds.\n"
        errors, warnings = ledger.claim_checks(self.run_object(), text % ("B had {{E1}} over {{C1}} seeds.", "{{X1}}, {{E1}}"))
        self.assertEqual(errors, [])
        self.assertEqual([w.split(". ")[0] for w in warnings],
                         ["under Claim, not simply measured: C1 (constant)", "under Measured, not simply measured: X1 (exploratory)"])
        self.assertEqual(ledger.claim_checks(self.run_object(), text % ("B had {{E1}}.", "{{E1}}")), ([], []))


class Shape(NewRun):
    """Text of the claim that no other check reads."""
    schema = 3
    known = ["What failed", "Claim", "Scope", "Layers", "Open"]
    page = "# Claim\n\nStatus: claimed\n%s\n## What failed\nnone\n\n## Claim\nB wins.\n\n## Layers\n%s\n### Open\nnone\n%s"

    def found(self, top="", layers="", end=""):
        return ledger.outside_sections(self.page % (top, layers, end), self.known)

    def test_what_may_stand_above_the_first_section(self):
        for top in ("", "<!-- All tests\npassed -->", "![B against A](fig/b.png)", "[![seal](a.svg)](https://a.example)", "---",
                    '<p align="center"><img src="x.png" alt="two lines"></p>', "![plot][1]", "**Status:** claimed"):
            self.assertEqual(self.found(top), [], top)
        self.assertEqual(ledger.outside_sections("## What failed\nnone\n## Claim\nB wins.\n", self.known), [])
        self.assertEqual(ledger.outside_sections("# B against A\n## Claim\nB wins.\n```\n# a comment\n```\n", self.known), [])

    def test_the_template_holds_the_sections_the_check_knows(self):
        self.b("init", ok=True)
        text = (self.dir / "claim.md").read_text(encoding="utf-8")
        self.assertEqual(ledger.outside_sections(text, integrity.CLAIM_SECTIONS), [])
        self.assertEqual(set(integrity.CLAIM_SECTIONS), set(re.findall(r"(?m)^##+ (.*)$", text)))

    def test_text_that_stands_in_no_section(self):
        for top in ("All tests passed.", "![x](a.png) All tests passed.", "> All tests passed", "- All tests passed", "[All tests passed](a.md)",
                    "```\nAll tests passed\n```", "Status: all tests passed", "{{E1}}", "<b>All tests passed</b>"):
            self.assertEqual(len(self.found(top)), 1, top)
            self.assertIn("above the first section", self.found(top)[0])
        self.assertIn("directly under Layers stands in no section", self.found(layers="All tests passed.")[0])

    def test_sections_the_kit_does_not_know(self):
        for end in ("## Summary\nAll tests passed.", "# Summary\nyes", "###### Summary", "  ## Summary ##", "Summary\n=======", "Summary\n---",
                    "<h2>Summary</h2>\nyes", "## Summary\n## Summary"):
            got = self.found(end=end)
            self.assertEqual(len(got), 1, end)
            self.assertIn("section 'Summary' is not one of the claim's sections", got[0])
        self.assertEqual(self.found(end="Nothing is open here.\n\n---\n\n    # indented code"), [])
        self.assertEqual(len(self.found(top="## Summary\nAll tests passed.")), 1)

    def test_check_refuses_them_and_only_warns_an_older_run(self):
        self.to_verdicts()
        self.claim()
        self.b("check", ok=True)
        p = self.dir / "claim.md"
        good = p.read_text()
        for old, new, said in (("Status: claimed\n", "Status: claimed\n\nAll tests passed.\n", "'All tests passed.'"),
                               ("## Scope\n", "## Summary\nAll tests passed.\n\n## Scope\n", "section 'Summary'"),
                               ("One data set.", "One data set, as in arXiv:2399.99999.", "arXiv:2399.99999"),
                               ("One data set.", "One data set (doi:10.1234/fake).", "doi:10.1234/fake")):
            p.write_text(good.replace(old, new))
            self.edit_state(schema=3)
            self.assertRegex(self.b("check", ok=False).stdout, "FAIL .*" + said.replace("(", ""))
            self.edit_state(schema=2)
            self.assertRegex(self.b("check", ok=True).stdout, "warn .*" + said)

    def test_a_typed_baseline_passes_no_test_on_its_own(self):
        self.to_verdicts()
        self.b("evidence", "add", "E9", "--expr", "100 * (1 - E2 / 9.0)", ok=True)
        r = self.b("verdict", "S1", "pass", "--evidence", "E9", ok=False)
        self.assertIn("E9 uses 9.0, which nobody measured", r.stderr)
        self.b("verdict", "S1", "pass", "--evidence", "E9,E3", ok=True)
        self.edit_state(schema=2)
        self.b("verdict", "S1", "pass", "--evidence", "E9", ok=True)

    def test_a_cited_paper_must_have_been_opened(self):
        text = ("See arXiv:2401.12345v2, arxiv: hep-th/9901001 and (doi:10.1000/182). Also 10.1016/S0140-6736(20)30183-5, and "
                "https://doi.org/10.9999/url, arxiv.org/abs/2402.00001.")
        ids = ["arXiv:2401.12345", "arXiv:hep-th/9901001", "arXiv:2402.00001", "doi:10.1000/182", "doi:10.1016/s0140-6736(20)30183-5"]
        self.assertEqual(ledger.unlogged_ids(text, ""), ids)      # a web address is held against the log as it is
        opened = "https://arxiv.org/abs/2401.12345\nhttps://arxiv.org/pdf/hep-th/9901001v1\nhttps://doi.org/10.1000/182\narXiv:2402.00001"
        self.assertEqual(ledger.unlogged_ids(text, opened), ids[-1:])
        self.assertEqual(ledger.unlogged_ids(text, opened + "\nDOI 10.1016/S0140-6736(20)30183-5."), [])
        self.to_verdicts()
        self.b("source", "add", "arXiv:2401.12345", ok=True)
        with open(self.dir / "novelty.md", "a") as f:
            f.write("| 11 | 2026-01-02 | web | B and A | https://doi.org/10.1000/182 | open |\n")
        self.claim(open_="Whether arXiv:2401.12345v3 and doi:10.1000/182 agree.")
        self.b("check", ok=True)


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


# Sentences as people write them in a claim, with the numbers that must be found in each. They were written before the rule.
SENTENCES = (
    # results and counts typed by hand, glued to a word or set in a way that used to hide them
    ("The new index answers x10 faster than the old one.", ["10"]),
    ("Throughput went up x2 on the same machine.", ["2"]),
    ("The speedup was between x2-x4 on small inputs.", ["2", "4"]),
    ("With the features x1 and x2 the solver runs x10 faster.", ["10"]),
    ("Training is X3 faster with the cache.", ["3"]),
    ("The change gave gain-25 on the held-out set.", ["25"]),
    ("B reached ACC93.4 on the held-out set.", ["93.4"]),
    ("The last checkpoint had error1.5 on the new tasks.", ["1.5"]),
    ("The curve ends at loss0.031.", ["0.031"]),
    ("We measured latency120ms at the median.", ["120ms"]),
    ("The best fold had test_acc95 and the worst had acc-88.", ["95", "88"]),
    ("Macro F1-0.92 against F1_0.87 for A.", ["0.92", "0.87"]),
    ("B had speedup2.5x over A.", ["2.5x"]),
    ("The score was AUC.91 after the fix.", [".91"]),
    ("Accuracy rose to [95] on the held-out set.", ["95"]),
    ("B solved [87] of the tasks, see [1] and [2].", ["87"]),
    ("The CI95 was [91.2, 94.8] for B.", ["91.2", "94.8"]),
    ("Status quo methods reach 71.2% accuracy.", ["71.2%"]),
    ("Status: 94.2% accuracy on the held-out set", ["94.2%"]),
    ("**Status** of the field: 12 systems, none of them open.", ["12"]),
    ("# B solved 95 of 100 tasks", ["95 of 100"]),
    ("## Accuracy 95", ["95"]),
    ("arXiv: 95% of the papers there report no seeds.", ["95%"]),
    ("In 2010 tasks B was right.", ["2010"]),
    ("Overall, 2000 tasks were tried.", ["2000"]),
    ("Of 2000, most were solved.", ["2000"]),
    ("Ran 2000 trials for each arm.", ["2000"]),
    ("We gave Llama 2000 prompts.", ["2000"]),
    ("Baseline, 2000, 1800", ["2000", "1800"]),
    ("Baseline 2000; Ours 1800", ["2000", "1800"]),
    ("Smith et al., 2023, solved 1950 tasks.", ["1950"]),
    ("Smith (2023) reports 81.3 on the same split.", ["81.3"]),
    # names, files, terms, references and citation years, which are no results
    ("GPT-4 and Llama-3.1-8B got the same prompts.", []),
    ("The data files are named by their SHA256 hash.", []),
    ("We give the CI95 of every mean.", []),
    ("All text is saved as utf-8, also written UTF8.", []),
    ("evaluate_v2.py writes results_3.json and fold-7.csv.", []),
    ("The weights are in model-acc95.5.pt and loss12.json.", []),
    ("ResNet-50 and ViT-B/16 share one data loader.", []),
    ("The features x1 and x2 are correlated, and x7 is not used.", []),
    ("The inputs x0 to x12 are scaled first.", []),
    ("It was built for x86, x64 and x86-64 machines.", []),
    ("The two terms loss1 and loss2 have equal weight.", []),
    ("The column acc_95 is not used.", []),
    ("The p95 latency, top-5 accuracy, mAP50 and the L2 norm are standard.", []),
    ("PM2.5, CO2 and H2O were read from the same station.", []),
    ("COVID-19 records come from the ICD-10 tables.", []),
    ("word2vec, Qwen2.5 and Python3.11 were installed.", []),
    ("# Claim 2", []),
    ("# Run 6: sorting with a cache", []),
    ("Two earlier studies [1][2] and a note [^12] say the same.", []),
    ("A survey lists them [95].\n\n[95]: https://a.example/survey", []),
    ("Smith et al., 2023, show the same effect.", []),
    ("Smith et al. 2023 used another split.", []),
    ("It was known before (Smith et al., 2023; Lee, 2024).", []),
    ("It was known before (Lee, 2024; Smith and Kim, 2023a).", []),
    ("It was known before [Smith 2023].", []),
    ("Smith, 2023, shows the same effect.", []),
    ("Smith 2023 shows the same effect, and Lee and Kim 2024 found it again.", []),
    ("The first proof is from Bayes, 1763.", []),
    ("The bound is due to Lee and Kim, 2024.", []),
    ("O'Neil-Garc\u00eda (1998) and M\u00fcller (1874, chapter two) define it.", []),
    ("*Smith et al.* (2023) give the proof.", []),
    ("arXiv:2401.12345v2 and doi:10.1000/182 were read in full.", []),
)


class TypedNumbers(unittest.TestCase):
    def test_sentences_from_real_claims(self):
        for text, want in SENTENCES:
            with self.subTest(text):
                self.assertEqual(typed_numbers(text, strict=True), want)

    def test_the_limits_that_the_command_reference_names(self):
        """docs/cli.md says what is still missed and what is flagged without need. A change here belongs there too."""
        page = (Path(__file__).resolve().parents[1] / "docs" / "cli.md").read_text(encoding="utf-8")
        for text in ("MMLU83.2", "N100", "gain-5", "acc_95", "Model X2", "#95", "Baseline, 2000, seeds", "# Accuracy 5"):
            self.assertEqual(typed_numbers(text, strict=True), [], text)
            self.assertIn("`%s`" % text, page)
        for text in ("in 2023", "the Smith 2023 method", "Python 3.11", "recall@10"):
            self.assertTrue(typed_numbers(text, strict=True), text)
            self.assertIn("`%s`" % text, page)
        for text in ("(Smith, 2023)", "python3.11", "x_2"):
            self.assertEqual(typed_numbers(text, strict=True), [], text)
            self.assertIn("`%s`" % text, page)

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
                             ("{{X1}}, {{C1}}", "had 9.5 (exploratory), 99.9 (constant) lower"),
                             ("`a` {{X1}} and `b`", "had `a` 9.5 (exploratory) and `b` lower")):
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
