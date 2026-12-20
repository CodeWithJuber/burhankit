"""End-to-end tests for the burhan CLI. Standard library only: python3 -m unittest discover -s tests -v"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from burhan import stats  # noqa: E402
from burhan.cli import safe_eval, typed_numbers  # noqa: E402

CARD = """# Problem card

Type: empirical
Mode: full

## Question
Does B beat A?

## In plain words
We compare two things.

## Intention
A test.

## Gap measure
Error on held-out data.

## Strongest baseline
A, which differs from B in one setting.

## Hypothesis
B is better.

## Tests
- S1: B error at least 10% below A
- K1: we are wrong if B is worse than A
- M1: runtime within 5%
- P1: the gain is under 50%

## Data and seeds
heldout.json is sealed.

## Frozen files
- evaluate.py

## Given, not learned
none

## Budget
small
"""

CLAIM = """# Claim

Status: {status}

## What failed
{failed}

## Claim
B had {number} lower error than A.

## Scope
One data set.

## Layers
### Established
none
### Measured
S1 passed.
### Inference
none
### Conjecture
none
### Open
{open}

## Given, not learned
none

## Deviations and reruns
{devs}
"""


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name).resolve()

    def tearDown(self):
        self.tmp.cleanup()

    def b(self, *args, stdin=None, ok=None):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "burhan"), *args], cwd=self.dir,
                           capture_output=True, text=True, input=stdin)
        if ok is True:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        if ok is False:
            self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def hook(self, kind, **data):
        data.setdefault("cwd", str(self.dir))
        return self.b("hook", kind, stdin=json.dumps(data))

    def claim(self, status="claimed", failed="M1 failed.", number="{{E3:.1f}}%", open_="none", devs="none"):
        (self.dir / "claim.md").write_text(CLAIM.format(status=status, failed=failed, number=number, open=open_, devs=devs))

    def start(self):
        self.b("init", "--lens", "none", ok=True)    # these tests exercise the checks without a lens
        (self.dir / "card.md").write_text(CARD)
        (self.dir / "heldout.json").write_text(json.dumps({"a": 2.0, "b": 1.5, "ta": 10.0, "tb": 11.0}))
        (self.dir / "dev.json").write_text(json.dumps({"a": 3.0, "b": 2.5, "ta": 10.0, "tb": 10.5}))
        (self.dir / "evaluate.py").write_text(
            "import json, sys\nsrc = sys.argv[1] if len(sys.argv) > 1 else 'heldout.json'\nd = json.load(open(src))\n"
            "out = 'results.json' if src == 'heldout.json' else 'results_dev.json'\n"
            "json.dump({'a': d['a'], 'b': d['b'], 'ta': d['ta'], 'tb': d['tb']}, open(out, 'w'))\nprint('done')\n")

    def dry(self, ok=True):
        return self.b("dry", "--", sys.executable, "evaluate.py", "dev.json", ok=ok)

    def gates(self):
        rows = "".join("| %d | 2026-01-01 | web | query %d | nothing found | open |\n" % (i, i) for i in range(10))
        with open(self.dir / "novelty.md", "a") as f:
            f.write(rows)
        self.b("gate", "g1", "--verdict", "open", ok=True)
        self.b("gate", "g2", "--scores", "1,2,1,2,2", "--by", "critic", ok=True)

    def to_verdicts(self):
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.dry()
        self.b("freeze", ok=True)
        self.b("eval", "--", sys.executable, "evaluate.py", ok=True)
        self.b("evidence", "add", "E1", "--source", "results.json#a", ok=True)
        self.b("evidence", "add", "E2", "--source", "results.json#b", ok=True)
        self.b("evidence", "add", "E3", "--expr", "100 * (1 - E2 / E1)", ok=True)
        for t, v in (("S1", "pass"), ("K1", "pass"), ("M1", "fail"), ("P1", "pass")):
            self.b("verdict", t, v, ok=True)

    def test_gate_needs_logged_searches(self):
        self.start()
        r = self.b("gate", "g1", "--verdict", "new", ok=False)
        self.assertIn("at least 10", r.stderr)

    def test_known_question_goes_back_to_the_problem(self):
        self.start()
        rows = "".join("| %d | d | web | q%d | found it | known |\n" % (i, i) for i in range(10))
        with open(self.dir / "novelty.md", "a") as f:
            f.write(rows)
        r = self.b("gate", "g1", "--verdict", "known", ok=False)
        self.assertIn("Back to problem choice", r.stdout)

    def test_g2_needs_seven_and_no_zero_on_novelty(self):
        self.start()
        self.gates()
        self.b("gate", "g2", "--scores", "0,2,2,2,2", "--by", "critic", ok=False)
        self.b("gate", "g2", "--scores", "1,1,1,1,1", "--by", "critic", ok=False)

    def test_freeze_refuses_an_unfinished_card(self):
        self.b("init", ok=True)
        r = self.b("freeze", ok=False)
        self.assertIn("TODO", r.stdout)

    def test_sealed_data_is_blocked_until_the_frozen_evaluation(self):
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        r = self.hook("pre-tool", tool_name="Read", tool_input={"file_path": str(self.dir / "heldout.json")})
        self.assertIn('"deny"', r.stdout)
        r = self.hook("pre-tool", tool_name="Bash", tool_input={"command": "cat heldout.json"})
        self.assertIn('"deny"', r.stdout)
        r = self.hook("pre-tool", tool_name="Bash", tool_input={"command": "python3 train.py"})
        self.assertEqual(r.stdout.strip(), "")
        self.b("eval", "--", sys.executable, "evaluate.py", ok=False)  # not frozen yet
        self.dry()
        self.b("freeze", ok=True)
        r = self.hook("pre-tool", tool_name="Edit", tool_input={"file_path": str(self.dir / "evaluate.py")})
        self.assertIn("frozen", r.stdout)
        self.b("eval", "--", sys.executable, "evaluate.py", ok=True)
        r = self.b("eval", "--", sys.executable, "evaluate.py", ok=False)
        self.assertIn("already opened", r.stderr)
        r = self.hook("pre-tool", tool_name="Read", tool_input={"file_path": str(self.dir / "heldout.json")})
        self.assertEqual(r.stdout.strip(), "")  # after the one evaluation, reading is allowed

    def test_eval_must_run_a_frozen_file(self):
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.dry()
        self.b("freeze", ok=True)
        r = self.b("eval", "--", sys.executable, "-c", "print(1)", ok=False)
        self.assertIn("frozen file", r.stderr)

    def test_claim_checks(self):
        self.to_verdicts()
        self.claim(number="25.0%")                       # a typed number
        r = self.b("check", ok=False)
        self.assertIn("typed number", r.stdout)
        self.claim(failed="Nothing failed.")              # hiding the failed test
        r = self.b("check", ok=False)
        self.assertIn("M1", r.stdout)
        self.claim()                                      # honest claim
        self.b("check", ok=True)
        self.b("render", ok=True)
        self.assertIn("25.0%", (self.dir / "claim.rendered.md").read_text())
        self.claim(status="independently_checked")        # status needs a verifier
        r = self.b("check", ok=False)
        self.assertIn("separate verifier", r.stdout)
        self.b("verify", "pack", ok=True)
        req = (self.dir / "verification_request.md").read_text()
        self.assertLess(req.index("- M1: FAIL"), req.index("- S1: PASS"))   # failed tests first
        self.b("verify", "record", "--by", "v", "--result", "confirmed", "--independent", ok=True)
        self.b("check", ok=True)
        self.b("gate", "g3", ok=False)                    # no fresh search yet
        with open(self.dir / "novelty.md", "a") as f:
            f.write("| 11 | d | web | fresh search | nothing found | open |\n")
        self.b("gate", "g3", ok=True)

    def test_assumptions_and_sources_must_be_accounted_for(self):
        self.to_verdicts()
        self.b("assume", "add", "the samples are independent", ok=True)
        self.claim()
        r = self.b("check", ok=False)
        self.assertIn("A1", r.stdout)
        self.claim(open_="A1: independence was not tested.")
        self.b("check", ok=True)
        with open(self.dir / "claim.md", "a") as f:
            f.write("\nSee https://example.org/paper for background.\n")
        r = self.b("check", ok=False)
        self.assertIn("never logged as opened", r.stdout)
        self.b("source", "add", "https://example.org/paper", ok=True)
        self.b("check", ok=True)

    def test_amend_logs_a_deviation_that_must_be_reported(self):
        self.to_verdicts()
        self.claim()
        (self.dir / "evaluate.py").write_text((self.dir / "evaluate.py").read_text() + "# changed\n")
        r = self.b("check", ok=False)
        self.assertIn("changed after freeze", r.stdout)
        self.b("amend", "evaluate.py", "--reason", "fixed a comment", ok=True)
        r = self.hook("pre-tool", tool_name="Edit", tool_input={"file_path": str(self.dir / "evaluate.py")})
        self.assertEqual(r.stdout.strip(), "")
        r = self.b("check", ok=False)
        self.assertIn("D1", r.stdout)
        r = self.b("eval", "--reason", "rerun after amend", "--", sys.executable, "evaluate.py", ok=True)
        self.claim(devs="D1: a comment was added. D2: the evaluation was rerun after that.")
        self.b("check", ok=True)

    def test_stop_hook_blocks_a_failing_claim_once(self):
        self.to_verdicts()
        self.claim(number="25.0%")
        r = self.hook("stop")
        self.assertEqual(r.returncode, 2)
        self.assertIn("typed number", r.stderr)
        self.assertEqual(self.hook("stop").returncode, 0)        # no loop on an unchanged claim
        self.claim(status="draft", number="25.0%")
        self.assertEqual(self.hook("stop").returncode, 0)        # drafts may be unfinished

    def test_quranic_lens_covers_every_state_and_the_stuck_point(self):
        self.b("init", "--lens", "quranic", ok=True)
        lens = (self.dir / "lens.md").read_text()
        for row in ("| S0 Frame |", "| R Recurse, or stuck |", "12:87", "| S7 Combine |", "| S10 Hand off |"):
            self.assertIn(row, lens)
        self.assertIn("burhan lens stuck --at STATE", self.hook("session-start").stdout)

    def test_the_quranic_lens_is_on_by_default(self):
        self.b("init", ok=True)
        self.assertTrue((self.dir / "lens.md").exists())
        self.assertEqual(json.loads((self.dir / ".burhan" / "state.json").read_text())["lens"], "quranic")
        self.assertIn("Lens: quranic", self.hook("session-start").stdout)

    def test_no_lens_means_no_lens_prompt(self):
        self.b("init", "--lens", "none", ok=True)
        self.assertFalse((self.dir / "lens.md").exists())
        self.assertNotIn("Lens:", self.hook("session-start").stdout)

    def lens(self, state, ok=True, **kw):
        args = ["lens", state]
        for k, v in kw.items():
            args += ["--" + k, v]
        return self.b(*args, ok=ok)

    def full_lens_line(self, state, **kw):
        return self.lens(state, passage="12:87", source="Abdel Haleem; Al-Muyassar", action="one action", **kw)

    def test_a_lens_line_must_be_complete_and_a_stuck_point_cannot_be_skipped(self):
        self.b("init", "--lens", "quranic", ok=True)
        self.lens("S0", ok=False, passage="96:1-5")                      # no source, no action
        self.lens("stuck", ok=False, at="S6", skip="no time")            # stuck cannot be skipped
        self.lens("stuck", ok=False, passage="12:87", source="x", action="y")   # stuck needs --at
        self.full_lens_line("stuck", at="S6")
        self.lens("S2", skip="light loop, no old answer to criticise")
        self.assertIn("stuck at S6", (self.dir / "lens.md").read_text())

    def test_lens_lines_gate_the_claim_including_the_stuck_point(self):
        self.to_verdicts()                         # no lens yet; M1 failed, so the work was stuck
        self.claim()
        self.b("check", ok=True)                   # a run without a lens is checked as before
        self.full_lens_line("stuck", at="S6")      # the lens is turned on at the stuck point
        r = self.b("check", ok=False)
        for s in ("S0", "S1", "G1", "G2", "S2", "S3", "S4", "S5", "S6", "S7", "S9", "D", "A"):
            self.assertIn("no lens line for %s " % s, r.stdout)
        self.assertNotIn("no lens line for stuck", r.stdout)
        with open(self.dir / "lens.md", "a") as f:   # a hand-typed row does not count
            f.write("| S0 | typed | 96:1-5 | x | y |\n")
        self.assertIn("no lens line for S0 ", self.b("check", ok=False).stdout)
        for s in ("S0", "S1", "G1", "G2", "S2", "S4", "S5", "S6", "S7", "S9", "D", "A"):
            self.full_lens_line(s)
        self.lens("S3", skip="one piece only")
        self.b("check", ok=True)
        self.assertIn("lens lines:", self.b("status", ok=True).stdout)
        self.claim(status="independently_checked")
        self.b("verify", "record", "--by", "v", "--result", "confirmed", "--independent", ok=True)
        self.assertIn("no lens line for S8", self.b("check", ok=False).stdout)
        self.full_lens_line("S8")
        self.b("check", ok=True)
        with open(self.dir / "novelty.md", "a") as f:
            f.write("| 11 | d | web | fresh search | nothing found | open |\n")
        self.assertIn("no lens line for G3", self.b("gate", "g3", ok=False).stdout)
        self.full_lens_line("G3")
        self.b("gate", "g3", ok=True)

    def test_with_a_lens_g1_and_g2_need_their_line_at_the_gate(self):
        self.b("init", "--lens", "quranic", ok=True)
        with open(self.dir / "novelty.md", "a") as f:
            f.write("".join("| %d | d | web | q%d | nothing found | open |\n" % (i, i) for i in range(10)))
        r = self.b("gate", "g1", "--verdict", "open", ok=False)
        self.assertIn("lens line for G1", r.stderr + r.stdout)
        self.assertNotIn("g1", json.loads((self.dir / ".burhan" / "state.json").read_text())["gates"])
        self.full_lens_line("G1")
        self.b("gate", "g1", "--verdict", "open", ok=True)
        self.b("gate", "g2", "--scores", "1,2,1,2,2", "--by", "critic", ok=False)
        self.full_lens_line("G2")
        self.b("gate", "g2", "--scores", "1,2,1,2,2", "--by", "critic", ok=True)

    def test_a_planned_jump_means_stuck(self):
        self.b("init", "--lens", "quranic", ok=True)
        self.claim()
        self.assertNotIn("no lens line for stuck", self.b("check", ok=False).stdout)
        r = self.b("adjust", "--at", "S5", "--change", "move to candidate C3", "--step", "jump", ok=True)
        self.assertIn("burhan lens stuck --at S5", r.stdout)
        self.assertIn("no lens line for stuck", self.b("check", ok=False).stdout)
        self.full_lens_line("stuck", at="S5")
        self.assertNotIn("no lens line for stuck", self.b("check", ok=False).stdout)

    def test_step_shifts_can_be_recorded_at_any_state(self):
        self.b("init", ok=True)
        for at, step in (("S0", "+10"), ("S4", "+20"), ("S6", "-10"), ("A", "+10%"), ("A", "half"), ("S2", "jump")):
            self.b("adjust", "--at", at, "--change", "one premise", "--step", step, ok=True)
        for step in ("10", "+15", "-5", "0", "+0", "twice"):
            self.b("adjust", "--at", "A", "--change", "x", "--step", step, ok=False)
        out = self.b("status", ok=True).stdout
        self.assertIn("T1 +10 at S0", out)
        self.assertIn("T6 jump at S2", out)

    def test_pilot_is_capped_and_labelled(self):
        self.b("init", "--mode", "pilot", ok=True)
        (self.dir / "card.md").write_text(CARD)
        (self.dir / "evaluate.py").write_text("print('ok')\n")
        self.b("freeze", "--no-sealed", "nothing held out in this toy", ok=True)
        self.b("eval", "--", sys.executable, "evaluate.py", ok=True)
        for t in ("S1", "K1", "M1", "P1"):
            self.b("verdict", t, "pass", ok=True)
        (self.dir / "claim.md").write_text(CLAIM.format(status="claimed", failed="Nothing failed.", number="some",
                                                        open="none", devs="D1: no sealed data."))
        r = self.b("check", ok=False)
        self.assertIn("method pilot", r.stdout)


    def test_validation_mode_skips_novelty_gates_but_must_name_its_parent(self):
        self.b("init", "--mode", "validation", "--lens", "none", ok=True)
        (self.dir / "card.md").write_text(CARD)
        (self.dir / "evaluate.py").write_text("print('ok')\n")
        self.b("freeze", "--no-sealed", "toy", ok=False)           # a validation run rehearses too
        self.b("dry", "--", sys.executable, "evaluate.py", ok=True)
        self.b("freeze", "--no-sealed", "toy", ok=True)
        self.b("eval", "--", sys.executable, "evaluate.py", ok=True)
        for t in ("S1", "K1", "M1", "P1"):
            self.b("verdict", t, "pass", ok=True)
        body = CLAIM.format(status="claimed", failed="Nothing failed.", number="some", open="none", devs="D1: no sealed data.")
        (self.dir / "claim.md").write_text(body)
        r = self.b("check", ok=False)
        self.assertIn("validation", r.stdout)
        (self.dir / "claim.md").write_text(body + "\nThis is a validation of the earlier claim.\n")
        self.b("check", ok=True)
        self.b("verify", "record", "--by", "v", "--result", "confirmed", "--independent", ok=True)
        r = self.b("gate", "g3", ok=False)                 # no G1 ran, but a search before the claim is still needed
        self.assertIn("no search is logged", r.stdout)
        with open(self.dir / "novelty.md", "a") as f:
            f.write("| 1 | d | web | has anyone tested this | nothing found | nothing found |\n")
        self.b("gate", "g3", ok=True)

    def test_rehearsal_comes_before_the_freeze_and_cannot_open_sealed_data(self):
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        before = (self.dir / "heldout.json").read_bytes()
        r = self.b("freeze", ok=False)
        self.assertIn("rehearsal", r.stdout)
        r = self.b("dry", "--", sys.executable, "evaluate.py", ok=False)   # defaults to the sealed file
        self.assertIn("out of reach", r.stdout)
        self.assertFalse((self.dir / "results.json").exists())            # nothing was computed from it
        self.assertEqual((self.dir / "heldout.json").read_bytes(), before)  # and it is back in place
        self.assertFalse((self.dir / ".burhan" / "held").exists())
        self.b("freeze", ok=False)                                        # a failed rehearsal does not count
        self.dry()
        with open(self.dir / "evaluate.py", "a") as f:
            f.write("# changed after the rehearsal\n")
        self.b("freeze", ok=False)                                        # the script that was rehearsed is not this one
        self.dry()
        self.b("freeze", ok=True)
        self.b("eval", "--", sys.executable, "evaluate.py", ok=True)

    def test_freezing_without_a_rehearsal_is_a_logged_deviation(self):
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.b("freeze", "--no-dry", "the evaluation needs the full test set to run at all", ok=True)
        state = json.loads((self.dir / ".burhan" / "state.json").read_text())
        self.assertIn("without a rehearsal", state["deviations"][0]["text"])

    def test_a_stale_rehearsal_gives_sealed_files_back(self):
        self.start()
        self.b("seal", "heldout.json", ok=True)
        held = self.dir / ".burhan" / "held"
        held.mkdir()
        (self.dir / "heldout.json").rename(held / "heldout.json")
        (held / ".pid").write_text("999999999")                           # a rehearsal that died
        self.b("status", ok=True)
        self.assertTrue((self.dir / "heldout.json").is_file())
        self.assertFalse(held.exists())

    def test_a_measurement_must_say_what_it_covered(self):
        self.start()
        self.b("assume", "add", "the contact law has no scale of its own", ok=True)
        r = self.b("assume", "resolve", "A1", "--how", "measured", "--evidence", "probe.json", ok=False)
        self.assertIn("covered", r.stderr)
        self.b("assume", "resolve", "A1", "--how", "measured", "--evidence", "probe.json",
               "--covers", "head-on impacts only", ok=True)
        self.assertIn("head-on impacts only", self.b("assume", "list", ok=True).stdout)
        self.b("assume", "add", "a second one", ok=True)
        self.b("assume", "resolve", "A2", "--how", "dropped", "--evidence", "no longer relied on", ok=True)

    def test_the_timeline_goes_to_the_verifier(self):
        self.to_verdicts()
        self.b("assume", "add", "x", ok=True)
        self.b("assume", "resolve", "A1", "--how", "measured", "--evidence", "e", "--covers", "small cases", ok=True)
        manifest = json.loads((self.dir / ".burhan" / "manifest_freeze.json").read_text())
        self.assertIn("evaluate.py", [m["file"] for m in manifest])
        self.b("verify", "pack", ok=True)
        req = (self.dir / "verification_request.md").read_text()
        self.assertIn("heldout.json existed for", req)
        self.assertIn("files existed at the freeze", req)
        self.assertIn("Covered: small cases", req)

    def test_an_expression_may_start_with_a_minus_sign(self):
        self.to_verdicts()
        self.b("evidence", "add", "E4", "--expr", "-E3", ok=True)
        r = self.b("evidence", "show", ok=True)
        self.assertIn("-25", r.stdout)


class Units(unittest.TestCase):
    def test_safe_eval(self):
        self.assertAlmostEqual(safe_eval("100 * (1 - a / b)", {"a": 1.0, "b": 4.0}.__getitem__), 75.0)
        self.assertEqual(safe_eval("mean([a, b])", {"a": 1.0, "b": 3.0}.__getitem__), 2.0)
        for bad in ("__import__('os').system('true')", "a.real", "open('x')", "lambda: 1"):
            with self.assertRaises(Exception):
                safe_eval(bad, {"a": 1.0}.__getitem__)

    def test_typed_numbers(self):
        self.assertEqual(typed_numbers("error fell 12.5% to 0.031"), ["12.5%", "0.031"])
        self.assertEqual(typed_numbers("`0.5` threshold, {{E1:.2f}}, version v2.3, 3 seeds, [x](http://a/1.5)"), [])
        self.assertEqual(typed_numbers("3 seeds", strict=True), ["3"])

    def test_stats(self):
        a, b = [1.0, 1.1, 0.9, 1.05], [2.0, 2.1, 1.9, 2.05]
        r = stats.compare(a, b, paired=True)
        self.assertTrue(r["ci_excludes_zero"] and r["diff_exceeds_spread"])
        self.assertAlmostEqual(r["smallest_possible_p"], 2 / 16)
        p, min_p = stats.permutation_test([1, 2, 3], [1, 2, 3])
        self.assertEqual(p, 1.0)
        self.assertEqual(stats.holm([0.01, 0.04, 0.03]), [0.03, 0.06, 0.06])


if __name__ == "__main__":
    unittest.main()
