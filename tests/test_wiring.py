"""The contract and the reviews as the other commands see them."""
import unittest

from helpers import ROOT, RunCase

from burhan import integrity, review
from burhan.core import Run

HANDOFF = str(ROOT / "contracts" / "vectors" / "valid" / "handoff-smallest.json")


class Wiring(RunCase):
    def test_check_and_status_show_a_waiting_decision(self):
        self.to_verdicts()
        self.claim()
        before = integrity.run_checks(Run(self.dir))[0]
        self.b("review", "request", "claim", ok=True)
        run = Run(self.dir)
        new = [e for e in integrity.run_checks(run)[0] if e not in before]
        self.assertEqual(new, review.problems(run))
        self.assertIn("WAITING for a person: claim", self.b("status", ok=True).stdout)

    def test_the_subject_of_a_level_is_the_same_everywhere(self):
        self.to_verdicts()
        self.claim("accepted")
        run = Run(self.dir)
        self.assertEqual(review.subject_sha(run, "accepted"), integrity.subject_sha(run))
        self.assertTrue([e for e in integrity.run_checks(run)[0] if "needs a person's recorded approval" in e])

    def test_init_from_a_handoff(self):
        self.b("init", "--lens", "none", "--from", HANDOFF, "--review", "gates", ok=True)
        self.assertIn("## Question\nDoes the second method make fewer errors than the first?\n", (self.dir / "card.md").read_text())
        self.assertEqual(self.state["settings"], {"review": "gates"})
        self.assertEqual(self.state["imports"][0]["kind"], "handoff")
        self.assertIn("reported material I1: handoff", self.b("status", ok=True).stdout)

    def test_init_from_a_bad_file_leaves_no_run(self):
        self.b("init", "--from", HANDOFF.replace("valid/handoff-smallest", "invalid/nan"), ok=False)
        self.assertFalse((self.dir / ".burhan").exists())

    def test_an_agent_may_not_decide(self):
        for cmd in ("burhan review approve claim", "burhan review reject claim", "script -qc 'burhan review reject g1' /dev/null"):
            self.assertIn('"deny"', self.hook("pre-tool", tool_name="Bash", tool_input={"command": cmd}).stdout, cmd)
        self.assertNotIn('"deny"', self.hook("pre-tool", tool_name="Bash", tool_input={"command": "burhan review list"}).stdout)


if __name__ == "__main__":
    unittest.main()
