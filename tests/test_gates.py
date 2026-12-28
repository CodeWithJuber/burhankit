"""The gates, the lens lines and the step shifts."""
import json
import re
import unittest

from helpers import RunCase
from schema2 import NewRun, OldRun
from burhan import gates, integrity, quran
from burhan.core import digest

ROW = "| {n} | {date} | {where} | {query} | {found} | open |\n"


class Searches(NewRun):
    def rows(self, *rows):
        with open(self.dir / "novelty.md", "a") as f:
            for n, row in enumerate(rows, 1):
                f.write(ROW.format(**{"n": n, "date": "2026-01-01", "where": "web", "query": "query %d" % n,
                                      "found": "nothing found", **row}))

    def g1(self, *extra, ok):
        return self.b("gate", "g1", "--verdict", "open", *extra, ok=ok)

    def test_ten_copies_of_one_search_do_not_pass_g1(self):
        self.start()
        self.rows(*[{"query": q} for q in ("Median of means!", "median  of means", "MEDIAN-OF-MEANS") * 4])
        r = self.g1(ok=False)
        self.assertIn("1 different", r.stderr)

    def test_a_search_with_no_date_or_no_place_does_not_count(self):
        self.start()
        self.rows(*[{} for _ in range(8)], {"date": "", "query": "nine"}, {"where": "-", "query": "ten"})
        r = self.g1(ok=False)
        self.assertIn("8 different", r.stderr)
        self.assertRegex(r.stderr, r"row 9\b.*date")
        self.assertRegex(r.stderr, r"row 10\b.*where")

    def test_ten_different_searches_pass(self):
        self.start()
        self.rows(*[{} for _ in range(10)])
        self.g1(ok=True)
        self.assertEqual(self.state["gates"]["g1"]["distinct"], 10)

    def test_a_pipe_inside_a_query_does_not_shift_the_columns(self):
        self.start()
        self.rows(*[{"query": "a \\| b %d" % i} for i in range(10)])
        self.g1(ok=True)

    def test_a_row_that_says_known_needs_a_reason_for_new(self):
        self.b("init", "--lens", "none", ok=True)
        self.rows(*[{} for _ in range(10)])
        page = self.dir / "novelty.md"
        text = page.read_text()
        page.write_text(text.replace("| open |", "| Known, see the link |", 2))
        r = self.b("gate", "g1", "--verdict", "new", ok=False)
        self.assertIn("says 'known' in row", r.stderr)
        self.assertNotIn("g1", self.state["gates"])
        self.b("gate", "g1", "--verdict", "new", "--reason", " ", ok=False)
        self.b("gate", "g1", "--verdict", "new", "--reason", "Both papers stop at small inputs.", ok=True)
        g1 = self.state["gates"]["g1"]
        self.assertEqual((g1["reason"], len(g1["known_rows"])), ("Both papers stop at small inputs.", 2))
        self.assertIn("Both papers stop at small inputs.", (self.dir / ".burhan" / "log.jsonl").read_text())
        for cell in ("nothing known", "unknown", "not known", "not yet known", "new", "variant"):
            page.write_text(text.replace("| open |", "| %s |" % cell))
            self.b("gate", "g1", "--verdict", "new", ok=True)
            self.assertNotIn("reason", self.state["gates"]["g1"])

    def test_a_lower_bar_makes_the_gate_provisional(self):
        self.start()
        self.rows({}, {}, {}, {})
        self.assertIn("--provisional", self.g1("--min-searches", "2", ok=False).stderr)
        self.g1("--min-searches", "2", "--provisional", ok=True)

    def test_a_fresh_search_before_the_claim_may_repeat_a_query(self):
        self.start()
        self.rows(*[{} for _ in range(10)])
        self.g1(ok=True)
        self.assertIn("no fresh novelty search", self.b("gate", "g3", ok=False).stdout)
        self.rows({"date": "2026-02-01"})
        self.assertNotIn("no fresh novelty search", self.b("gate", "g3", ok=False).stdout)

    def test_more_than_five_returns_stop_the_run_until_a_person_decides(self):
        self.start()
        self.rows(*[{} for _ in range(10)])
        for _ in range(6):
            r = self.b("gate", "g1", "--verdict", "known", ok=False)
        self.assertIn("a person", r.stdout)
        r = self.g1(ok=False)
        self.assertIn("a person", r.stderr)
        self.assertIn("burhan review approve returns", r.stderr)
        self.assertNotEqual(self.state["gates"]["g1"]["result"], "pass")
        said = [e for e in integrity.run_checks(self.run_object())[0] if "went back" in e]
        self.assertEqual(len(said), 1)
        self.assertIn("burhan review approve returns", said[0])
        self.edit_state(reviews=[{"gate": "returns", "decision": "reject", "by": "a person", "subject_sha": digest({"returns": 1})}])
        self.g1(ok=False)
        self.edit_state(reviews=[{"gate": "returns", "decision": "approve", "by": "a person", "subject_sha": digest({"returns": 1})}])
        self.g1(ok=True)

    def test_a_pass_after_five_returns_is_allowed(self):
        self.start()
        self.rows(*[{} for _ in range(10)])
        for _ in range(5):
            self.b("gate", "g1", "--verdict", "known", ok=False)
        self.g1(ok=True)

    def test_a_provisional_gate_must_be_named_in_the_claim(self):
        self.start()
        self.rows(*[{} for _ in range(10)])
        self.g1("--provisional", ok=True)
        run = self.run_object()
        self.assertIn("provisional", " ".join(gates.claim_errors(run, "B beats A.")))
        self.assertIn("provisional", " ".join(gates.claim_errors(run, "B beats A. <!-- provisional -->")))
        self.assertEqual(gates.claim_errors(run, "The novelty check is provisional: two databases only."), [])

    def test_a_pilot_and_a_validation_run_are_left_alone(self):
        top = self.dir
        for mode in ("pilot", "validation"):
            with self.subTest(mode):
                self.dir = top / mode
                self.dir.mkdir()
                self.b("init", "--mode", mode, "--lens", "none", ok=True)
                self.edit_state(loops=9, gates={"g1": {"provisional": True}})
                self.assertIn("skipped", self.b("gate", "g1", "--verdict", "new", ok=True).stdout)
                self.assertEqual(gates.claim_errors(self.run_object(), "a claim"), [])


class OldSearches(OldRun):
    def test_an_old_run_counts_rows_as_before(self):
        self.start()
        with open(self.dir / "novelty.md", "a") as f:
            f.write("".join(ROW.format(n=i, date="2026-01-01", where="web", query="same", found="none") for i in range(10)))
        self.b("gate", "g1", "--verdict", "open", ok=True)


class VerseTable(unittest.TestCase):
    def test_the_table_adds_up(self):
        self.assertEqual(len(quran.VERSES), 114)
        self.assertEqual(sum(quran.VERSES), 6236)
        # totals per manzil, as the source reports them next to its per-surah counts
        starts, totals = (1, 5, 10, 17, 26, 37, 50, 115), (669, 695, 665, 903, 856, 842, 1606)
        for a, b, total in zip(starts, starts[1:], totals):
            self.assertEqual(sum(quran.VERSES[a - 1:b - 1]), total)

    def test_references_that_exist(self):
        for ref, want in (("2:255", "2:255"), ("96:1-5", "96:1-5"), ("96:1-5, 3:191", "96:1-5, 3:191"),
                          ("114:6", "114:6"), ("Quran 12:87", "12:87"), ("94:5\u20136", "94:5-6"),
                          ("Sahih Muslim 5", "Sahih Muslim 5"), ("Sunan Abi Dawud 3582", "Sunan Abi Dawud 3582"),
                          ("Jami` at-Tirmidhi 2517", "Jami` at-Tirmidhi 2517"), ("Bukhari 52:28", "Bukhari 52:28"),
                          ("hadith: Musannaf of someone 12", "hadith: Musannaf of someone 12"),
                          ("12:87; Ibn Majah 79", "12:87, Ibn Majah 79")):
            with self.subTest(ref):
                self.assertEqual(quran.reference(ref), want)

    def test_references_that_do_not_exist(self):
        for ref, hint in (("200:500", "1 to 114"), ("0:1", "1 to 114"), ("115:1", "1 to 114"), ("2:999", "1 to 286"),
                          ("2:0", "1 to 286"), ("2:280-290", "1 to 286"), ("2:10-5", "backwards"), ("2:5-", "1 to 286"),
                          ("2:", "1 to 286"), ("banana", "S:V"), ("", "S:V"), ("2", "S:V"), ("Muslim", "number"),
                          ("Quran 200:500", "1 to 114"), ("surah 2:999", "1 to 286"), ("banana 12", "hadith"),
                          ("12:87, 2:999", "1 to 286"), ("2:285-3:1", "one surah"), ("12:87,", "S:V")):
            with self.subTest(ref):
                with self.assertRaises(ValueError) as e:
                    quran.reference(ref)
                self.assertIn(hint, str(e.exception))


class LensInput(NewRun):
    def lens(self, state, *args, ok=True):
        return self.b("lens", state, *args, ok=ok)

    def line(self, state, passage="12:87", *more, **kw):
        return self.lens(state, "--passage", passage, "--source", "Abdel Haleem; Al-Muyassar", "--action", "one action",
                         *more, **kw)

    def table(self):
        return [l for l in (self.dir / "lens.md").read_text().splitlines() if l.startswith("|")]

    def test_a_reference_that_does_not_exist_is_refused_with_the_valid_range(self):
        self.b("init", ok=True)
        for ref, hint in (("200:500", "1 to 114"), ("2:999", "1 to 286"), ("banana", "S:V"), ("2:10-5", "backwards")):
            self.assertIn(hint, self.line("S0", ref, ok=False).stderr)
        self.assertNotIn("lens_log", self.state)
        self.line("S0", "2:255")

    def test_a_skip_needs_a_full_sentence_of_its_own(self):
        self.b("init", ok=True)
        for reason in ("x", "n/a", "none", "not needed here", "none none none none none none", "- - - - - -", "1 2 3 4 5 6"):
            self.assertIn("five words", self.lens("S2", "--skip", reason, ok=False).stderr, reason)
        why = "this run repeats a published answer, so nothing old is criticised"
        self.lens("S2", "--skip", why)
        self.assertIn("S2", self.lens("S3", "--skip", why.upper() + ".", ok=False).stderr)
        self.lens("S3", "--skip", "the question has one part and cannot be split further")

    def test_pipes_and_newlines_cannot_break_the_table(self):
        self.b("init", ok=True)
        self.lens("stuck", "--at", "S6", "--passage", "12:87", "--source", "Abdel Haleem | Al-Muyassar\nsecond line",
                  "--action", "try a \\| b\r\n| S0 | forged | 1:1 | x | y |")
        rows = self.table()
        columns = [len(re.findall(r"(?<!\\)(?:\\\\)*\|", r)) for r in rows]
        self.assertEqual(set(columns), {6}, rows[-1])
        self.assertTrue(rows[-1].startswith("| stuck at S6 |"))

    def test_the_required_lines_are_the_root_question_the_passed_gates_and_stuck_points(self):
        self.b("init", ok=True)
        self.claim()

        def missing():
            return re.findall(r"no lens line for (.+?) \(burhan", self.b("check", ok=False).stdout)
        self.assertEqual(missing(), ["the root question, S0 or S1"])
        self.line("S1")                                             # either of the two is enough
        self.assertEqual(missing(), [])
        self.edit_state(gates={"g1": {"result": "pass", "rows": 1}, "g2": {"result": "fail"}})
        self.assertEqual(missing(), ["G1"])
        self.line("G1")
        self.b("adjust", "--at", "S5", "--change", "another candidate", "--step", "jump", ok=True)
        self.assertEqual(missing(), ["stuck"])
        self.line("stuck", "12:87", "--at", "S5")
        self.assertEqual(missing(), [])
        self.edit_state(verdicts={"S1": {"result": "fail"}}, lens_log=[])
        self.assertEqual(missing(), ["the root question, S0 or S1", "G1", "stuck"])

    def test_what_is_missing_comes_with_the_command_that_writes_it(self):
        self.b("init", ok=True)
        self.claim()
        self.edit_state(verdicts={"S1": {"result": "fail"}})
        said = next(l for l in self.b("check", ok=False).stdout.splitlines() if "no lens line for stuck" in l)
        self.assertIn("burhan lens stuck --at STATE --passage", said)
        self.assertIn("cannot be skipped", said)
        self.assertNotIn("--skip", said)

    def test_status_names_the_lens_line_that_the_next_gate_needs(self):
        def step():
            return re.search(r"Next: (.*)", self.b("status", ok=True).stdout).group(1)
        self.b("init", "--mode", "light", ok=True)
        self.assertIn("burhan lens G1 --passage", step())
        self.assertIn("burhan lens G1 --passage", self.hook("session-start").stdout)
        self.line("G1")
        self.assertNotIn("burhan lens", step())
        self.edit_state(gates={"g1": {"result": "pass", "rows": 3, "verdict": "open"}})
        self.assertIn("burhan lens G2 --passage", step())

    def test_the_session_message_names_the_bounded_lines(self):
        self.b("init", ok=True)
        out = self.hook("session-start").stdout
        self.assertIn("root question", out)
        self.assertNotIn("Open every state", out)
        self.assertIn("--lens none", (self.dir / "lens.md").read_text())


class OldLens(OldRun):
    def test_an_old_run_still_asks_for_every_state(self):
        self.b("init", ok=True)
        self.claim()
        out = self.b("check", ok=False).stdout
        for s in ("S0", "S1", "S4", "S9"):
            self.assertIn("no lens line for %s " % s, out)
        self.b("lens", "S3", "--skip", "one piece", ok=True)


class Ready(RunCase):
    def test_status_names_the_lens_when_only_its_line_is_missing(self):
        self.to_verdicts()
        self.claim(status="draft")
        self.assertIn("Next: burhan promote claimed", self.b("status", ok=True).stdout)
        p = self.dir / ".burhan" / "state.json"
        p.write_text(json.dumps({**self.state, "lens": "quranic"}))
        self.assertRegex(self.b("status", ok=True).stdout, "Next: .*burhan lens S0 --passage")


class Steps(RunCase):
    def test_a_step_is_one_small_recorded_change(self):
        self.b("init", ok=True)
        out = self.b("adjust", "--at", "S4", "--change", "drop the second premise", "--step", "+10", ok=True).stdout
        self.assertIn("one small change", out)
        self.assertIn("drop the second premise", out)
        err = self.b("adjust", "--at", "S4", "--change", "x", "--step", "15", ok=False).stderr
        self.assertIn("one small recorded change", err)
        self.assertRegex(err, r"label")


if __name__ == "__main__":
    unittest.main()
