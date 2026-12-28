"""The contract and the reviews as the other commands see them."""
from contextlib import redirect_stderr
import io
import json
import os
import subprocess
import sys
import unittest

from helpers import ROOT, RunCase

from burhan import cli, integrity, review
from burhan.core import FolderLock, Run

VECTORS = ROOT / "contracts" / "vectors"
HANDOFF = str(VECTORS / "valid" / "handoff-smallest.json")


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
        self.b("init", "--from", str(VECTORS / "invalid" / "nan.json"), ok=False)
        self.assertFalse((self.dir / ".burhan").exists())

    def test_a_console_without_the_characters_does_not_stop_a_command(self):
        """A Windows console uses an old code page. The import was stored, and then the command died on its own message."""
        self.b("init", "--lens", "none", ok=True)
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "burhan"), "hypothesis", "add", "\u0628\u0631\u0647\u0627\u0646 lowers the error"],
                           cwd=self.dir, capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp1252"})
        self.assertEqual((r.returncode, r.stderr), (0, b""))
        self.assertIn(b"\\u0628", r.stdout)

    def test_a_file_in_another_encoding_is_a_message(self):
        self.b("init", "--lens", "none", ok=True)
        (self.dir / "card.md").write_bytes("# Problem card \u00e9\n".encode("cp1252"))
        r = self.b("freeze", ok=False)
        self.assertIn("is not saved as UTF-8", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_a_hook_reads_utf_8_whatever_the_console_uses(self):
        self.start()
        self.b("seal", "heldout.json", ok=True)
        named = str(self.dir / "\u0628\u0631\u0647\u0627\u0646" / ".." / "heldout.json")
        event = {"cwd": str(self.dir), "tool_name": "Read", "tool_input": {"file_path": named}}
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "burhan"), "hook", "pre-tool"], cwd=self.dir, capture_output=True,
                           input=json.dumps(event, ensure_ascii=False).encode(), env={**os.environ, "PYTHONIOENCODING": "ascii"})
        self.assertIn(b'"deny"', r.stdout, r.stderr)

    def test_a_refused_command_gives_the_run_back(self):
        self.b("init", "--lens", "none", ok=True)
        with self.assertRaises(SystemExit) as stopped, redirect_stderr(io.StringIO()):
            cli.main(["seal", "--dir", str(self.dir), "no-such-file.csv"])
        self.assertTrue(stopped.exception.code)
        self.assertFalse(FolderLock.held)
        self.assertTrue(FolderLock(self.dir / ".burhan").take(wait=False))
        FolderLock.drop_all()

    def test_an_agent_may_not_decide(self):
        for cmd in ("burhan review approve claim", "burhan review reject claim", "script -qc 'burhan review reject g1' /dev/null"):
            self.assertIn('"deny"', self.hook("pre-tool", tool_name="Bash", tool_input={"command": cmd}).stdout, cmd)
        self.assertNotIn('"deny"', self.hook("pre-tool", tool_name="Bash", tool_input={"command": "burhan review list"}).stdout)


if __name__ == "__main__":
    unittest.main()
