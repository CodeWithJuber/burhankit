"""Decisions by a person: who may make them, what they cover, and when they stop counting."""
import json
import os
import re
import select
import subprocess
import sys
import time
import unittest
from unittest import mock

try:
    import pty
except ImportError:         # Windows has none
    pty = None

from helpers import ROOT, RunCase

from burhan import integrity, review
from burhan.core import Run

REASON = "I read the claim and the numbers myself"


def record(run, gate, decision="approve", by="Amina", **extra):
    """A decision on the subject as it is now, as `decide` writes it."""
    run.state.setdefault("reviews", []).append(
        {"gate": gate, "by": by, "decision": decision, "statement": REASON, "time": "2026-01-31T09:30:00",
         "subject_sha": review.subject_sha(run, gate), **extra})
    run.save()


class Rules(RunCase):
    """What needs a decision, and what a decision covers."""

    def run_at_claim(self, status="claimed"):
        self.to_verdicts()
        self.claim(status)
        return Run(self.dir)

    def test_nothing_waits_in_a_run_that_asked_for_nothing(self):
        run = self.run_at_claim()
        self.assertEqual((review.pending(run), review.problems(run)), ({}, []))
        self.assertEqual(review.status_lines(run), ["reviews by a person: none"])

    def test_a_request_blocks_until_it_is_decided(self):
        run = self.run_at_claim()
        out = self.b("review", "request", "claim", "--note", "look at the scope", ok=True).stdout
        self.assertIn("burhan review approve claim", out)
        run = Run(self.dir)
        self.assertEqual(review.pending(run), {"claim": "a review was requested: look at the scope"})
        self.assertIn("A person decides: burhan review approve claim", review.problems(run)[0])
        self.assertIn("WAITING for a person: claim", review.status_lines(run)[-1])
        record(run, "claim")
        self.assertEqual((review.pending(run), review.problems(run)), ({}, []))
        self.assertIn("claim approved by Amina", review.status_lines(run)[0])
        self.assertIn("already decided", self.b("review", "request", "claim", ok=False).stderr)

    def test_a_rejection_blocks_with_its_reason(self):
        run = self.run_at_claim()
        self.b("review", "request", "g2", ok=True)
        run = Run(self.dir)
        record(run, "g2", "reject")
        self.assertEqual(review.pending(run), {})
        self.assertEqual(review.problems(run), ["a review was requested. Amina rejected g2: " + REASON])
        self.assertIsNone(review.approved(run, "g2"))

    def test_the_latest_decision_counts(self):
        run = self.run_at_claim("human_explained")
        record(run, "human_explained")
        self.assertEqual(review.problems(run), [])
        record(run, "human_explained", "reject")
        self.assertRegex(review.problems(run)[0], "needs a person's recorded approval.* Amina rejected human_explained")

    def test_a_decision_goes_stale_when_its_subject_changes(self):
        run = self.run_at_claim()
        for gate in ("claim", "g3", "human_explained", "g1", "g2"):
            record(run, gate)
        everything = ["claim", "g3", "human_explained", "g1", "g2"]

        def holds():
            now = Run(self.dir)
            return [g for g in everything if review.current(now, g)]
        self.assertEqual(holds(), everything)
        text = (self.dir / "claim.md").read_text()
        (self.dir / "claim.md").write_text(text.replace("Status: claimed", "Status: machine_checked"))
        self.assertEqual(holds(), everything, "raising the status is what an approval is for")
        (self.dir / "claim.md").write_text(text.replace("One data set.", "Every data set."))
        self.assertEqual(holds(), ["g1", "g2"])
        (self.dir / "claim.md").write_text(text)
        self.assertEqual(holds(), everything)
        with open(self.dir / "results.json", "a") as f:
            f.write(" ")
        self.assertEqual(holds(), ["g1", "g2"])
        card = (self.dir / "card.md").read_text()
        (self.dir / "card.md").write_text(card.replace("Does B beat A?", "Does B beat C?"))
        self.assertEqual(holds(), [])

    def test_a_later_search_does_not_undo_a_decision_about_the_first_ones(self):
        run = self.run_at_claim()
        record(run, "g1")
        with open(self.dir / "novelty.md", "a") as f:
            f.write("| 99 | 2026-01-02 | web | one more | nothing | open |\n")
        self.assertTrue(review.current(Run(self.dir), "g1"))

    def test_a_stale_decision_says_so(self):
        run = self.run_at_claim("accepted")
        record(run, "accepted")
        self.assertEqual(review.problems(run), [])
        (self.dir / "claim.md").write_text((self.dir / "claim.md").read_text().replace("One data set.", "Every data set."))
        line = review.problems(Run(self.dir))[0]
        self.assertIn("status accepted needs a person's recorded approval", line)
        self.assertIn("Amina", line)
        self.assertIn("no longer counts", line)
        self.assertIn("NOT CURRENT", self.b("review", "list", ok=True).stdout)

    def test_each_human_level_needs_its_own_approval(self):
        run = self.run_at_claim("peer_reviewed")
        record(run, "human_explained")
        self.assertEqual(list(review.pending(run)), ["peer_reviewed"])
        self.assertEqual(review.problems(run, status="claimed"), [])
        self.assertIn("status accepted needs", review.problems(run, status="accepted")[0])

    def test_an_early_request_for_a_level_does_not_block_the_level_below(self):
        self.run_at_claim("machine_checked")
        self.b("review", "request", "human_explained", ok=True)
        run = Run(self.dir)
        self.assertEqual(list(review.pending(run)), ["human_explained"])
        self.assertEqual(review.problems(run), [])

    def test_five_returns_and_then_a_person(self):
        self.start()
        run = Run(self.dir)
        run.state["schema"] = 2         # the rule is newer than the runs that have no schema
        for loops, stopped in ((5, False), (6, True)):
            run.state["loops"] = loops
            self.assertEqual(review.stopped(run), stopped)
        self.assertIn("more than 5 times", review.problems(run)[0])
        record(run, "returns")
        self.assertFalse(review.stopped(run))
        self.assertEqual(review.problems(run), [])
        run.state["loops"] = 10
        self.assertFalse(review.stopped(run))
        run.state["loops"] = 11
        self.assertTrue(review.stopped(run), "one approval allows five more, not all")
        record(run, "returns", "reject")
        self.assertTrue(review.stopped(run))
        self.assertIn("rejected returns", review.problems(run)[0])

    def test_a_run_can_ask_for_every_gate(self):
        run = self.run_at_claim()
        run.state["settings"] = {"review": "gates"}
        self.assertEqual(set(review.pending(run)), {"g1", "g2", "claim"})
        run.state["verification"] = {"by": "v", "result": "confirmed", "independent": True, "report": "", "time": ""}
        self.assertEqual(set(review.pending(run)), {"g1", "g2", "claim", "g3"})
        for gate in ("g1", "g2", "claim", "g3"):
            record(run, gate)
        self.assertEqual(review.problems(run), [])
        self.assertEqual(set(review.pending(run, status="draft")), set())

    def test_pivot_and_park_need_a_proposal_and_either_answer_settles_them(self):
        self.run_at_claim()
        self.assertIn("--note", self.b("review", "request", "pivot", ok=False).stderr)
        self.b("review", "request", "pivot", "--note", "measure latency instead", ok=True)
        run = Run(self.dir)
        self.assertIn("measure latency instead", review.problems(run)[0])
        record(run, "pivot", "reject")
        self.assertEqual(review.problems(run), [])
        self.b("review", "request", "pivot", "--note", "a second idea", ok=True)
        self.assertEqual(list(review.pending(Run(self.dir))), ["pivot"], "a new proposal needs a new decision")

    def test_there_must_be_something_to_decide(self):
        self.start()
        for gate, words in (("g1", "run the gate first"), ("claim", "frozen card"), ("returns", "not gone back"), ("g9", "g9")):
            self.assertIn(words, self.b("review", "request", gate, ok=False).stderr)
        self.assertIn("one of: g1, g2", self.b("review", "approve", ok=False).stderr)

    def test_records_that_name_nobody_or_nothing_do_not_count(self):
        run = self.run_at_claim("accepted")
        for bad in ({"by": ""}, {"decision": "maybe"}, {"subject_sha": None}, {"subject_sha": "0" * 64}):
            run.state["reviews"] = []
            record(run, "accepted", **{k: v for k, v in bad.items() if k in ("by", "decision")})
            run.state["reviews"][-1].update(bad)
            with self.subTest(**bad):
                self.assertIsNone(review.current(run, "accepted"))
                self.assertTrue(review.problems(run))

    def test_a_note_cannot_paint_the_terminal(self):
        self.run_at_claim()
        self.b("review", "request", "park", "--note", "stop\x1b[2J\u202enow", ok=True)
        self.assertEqual(self.state["review_requests"][-1]["note"], "stop?[2J?now")

    def test_the_subject_is_the_one_integrity_uses(self):
        run = self.run_at_claim()
        with mock.patch.object(integrity, "claim_basis", lambda run: {"the claim": "abc"}, create=True):
            self.assertEqual(review.subject_sha(run, "accepted"), review.digest({"the claim": "abc"}))


class NoTerminal(RunCase):
    def test_a_decision_is_refused_without_a_terminal(self):
        self.to_verdicts()
        self.claim()
        for decision in ("approve", "reject"):
            r = self.b("review", decision, "claim", stdin="Amina\n%s\nCODE\n" % REASON, ok=False)
            self.assertIn("needs a person at a terminal", r.stderr)
        self.assertNotIn("reviews", self.state)

    @unittest.skipUnless(pty, "no pseudo-terminal on this system")
    def test_one_terminal_is_not_enough(self):
        self.to_verdicts()
        self.claim()
        main, side = pty.openpty()
        self.addCleanup(os.close, main)
        self.addCleanup(os.close, side)
        command = [sys.executable, str(ROOT / "scripts" / "burhan"), "review", "approve", "claim"]
        for streams in ({"stdin": side, "stdout": subprocess.PIPE}, {"stdin": subprocess.DEVNULL, "stdout": side}):
            r = subprocess.run(command, cwd=self.dir, stderr=subprocess.PIPE, text=True, timeout=60, **streams)
            self.assertEqual(r.returncode, 1)
            self.assertIn("needs a person at a terminal", r.stderr)
        self.assertNotIn("reviews", self.state)


@unittest.skipUnless(pty, "no pseudo-terminal on this system")
class AtTheTerminal(RunCase):
    def setUp(self):
        super().setUp()
        self.to_verdicts()
        self.claim()

    def person(self, *args, answers, before_code=lambda: None):
        """Run a command in a pseudo-terminal and answer each prompt. An answer of None types the code shown."""
        main, side = pty.openpty()
        p = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "burhan"), *args], cwd=self.dir,
                             stdin=side, stdout=side, stderr=side, start_new_session=True)
        os.close(side)
        seen, left, asked, until = "", list(answers), 0, time.monotonic() + 60
        prompts = ("Your name: ", "or more): ", "to confirm: ")
        try:
            while time.monotonic() < until:
                if select.select([main], [], [], 0.2)[0]:
                    try:
                        chunk = os.read(main, 65536)
                    except OSError:         # the other side is closed
                        break
                    if not chunk:
                        break
                    seen += chunk.decode(errors="replace")
                elif p.poll() is not None:
                    break
                if left and asked < 3 and seen.endswith(prompts[asked]):
                    if asked == 2:
                        before_code()
                    answer = left.pop(0)
                    code = re.search(r"Type (\w+) to confirm: $", seen)
                    os.write(main, (code.group(1) if answer is None else answer).encode() + (b"" if answer == "\x04" else b"\n"))
                    asked += 1
            return p.wait(10), seen.replace("\r\n", "\n")
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            os.close(main)

    def test_approve(self):
        self.b("review", "request", "claim", "--note", "ready to share", ok=True)
        code, seen = self.person("review", "approve", "claim", answers=["Amina", REASON, None])
        self.assertEqual(code, 0, seen)
        for words in ("approve claim", "Does B beat A?", "ready to share", "M1   FAIL", "claim.md", "evidence.json",
                      "other people may be shown the claim"):
            self.assertIn(words, seen)
        self.assertRegex(seen, r"[0-9a-f]{64}  claim\.md")
        r = self.state["reviews"][0]
        self.assertEqual(set(r), {"gate", "by", "decision", "statement", "time", "subject_sha"})
        self.assertEqual((r["gate"], r["by"], r["decision"], r["statement"]), ("claim", "Amina", "approve", REASON))
        run = Run(self.dir)
        self.assertEqual(review.current(run, "claim"), r)
        self.assertEqual(review.problems(run), [])
        logged = json.loads((self.dir / ".burhan" / "log.jsonl").read_text().splitlines()[-1])
        self.assertEqual((logged["event"], logged["gate"]), ("review", "claim"))
        self.assertIn("claim.md", json.dumps(logged))

    def test_reject(self):
        code, seen = self.person("review", "reject", "claim", answers=["Amina", REASON, None])
        self.assertEqual(code, 0, seen)
        self.assertEqual(self.state["reviews"][0]["decision"], "reject")
        self.assertIsNone(review.approved(Run(self.dir), "claim"))

    def test_nothing_is_recorded_when_an_answer_is_wrong(self):
        for answers, words in ((["Amina", REASON, "WRONG1"], "not the code"), (["Amina", "looks good to me"], "at least 5 words"),
                               (["  "], "needs a name"), (["\x04"], "nothing was recorded"),
                               (["Amina", "1 2 3 4 5 6 7"], "at least 5 words")):
            with self.subTest(answers=answers):
                code, seen = self.person("review", "approve", "claim", answers=answers)
                self.assertEqual(code, 1, seen)
                self.assertIn(words, seen)
        self.assertNotIn("reviews", self.state)
        self.assertNotIn('"event": "review"', (self.dir / ".burhan" / "log.jsonl").read_text())

    def test_work_that_changes_under_the_reader_is_not_approved(self):
        code, seen = self.person("review", "approve", "claim", answers=["Amina", REASON, None],
                                 before_code=lambda: self.claim(failed="Nothing of note."))
        self.assertEqual(code, 1, seen)
        self.assertIn("changed while you were reading", seen)
        self.assertNotIn("reviews", self.state)

    def test_other_commands_are_not_held_up_while_a_person_reads(self):
        code, seen = self.person("review", "approve", "g2", answers=["Amina", REASON, None],
                                 before_code=lambda: self.b("source", "add", "https://example.org", ok=True))
        self.assertEqual(code, 0, seen)
        self.assertEqual(len(self.state["reviews"]), 1)
        self.assertIn("https://example.org", self.state["sources"])

    def test_a_proposal_is_decided_on_the_files_it_was_made_for(self):
        self.b("review", "request", "park", "--note", "stop until new data arrives", ok=True)
        text = (self.dir / "claim.md").read_text()
        self.claim(failed="Something else.")
        code, seen = self.person("review", "approve", "park", answers=["Amina", REASON, None])
        self.assertEqual(code, 1, seen)
        self.assertIn("changed after this was proposed", seen)
        (self.dir / "claim.md").write_text(text)
        code, seen = self.person("review", "approve", "park", answers=["Amina", REASON, None])
        self.assertEqual(code, 0, seen)
        self.assertEqual(review.problems(Run(self.dir)), [])


if __name__ == "__main__":
    unittest.main()
