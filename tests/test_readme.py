"""The quick start in the README, run word for word in an empty folder."""
import os
import re
import shutil
import subprocess
import sys
import unittest

from helpers import ROOT, RunCase


def quick_start():
    """The code blocks between 'Quick start' and the next section, in order. A block holds headings of its own."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    part = text.split("\n## Quick start\n")[1].split("\n## Use it anywhere")[0]
    return re.findall(r"^```bash\n(.*?)^```", part, re.M | re.S)


@unittest.skipIf(os.name == "nt" or not shutil.which("bash") or not shutil.which("python3"), "it needs bash and python3")
class QuickStart(RunCase):
    def run_block(self, block, folder):
        done = subprocess.run(["bash", "-e", "-c", block], cwd=folder, capture_output=True, text=True, encoding="utf-8",
                              env={**os.environ, "PATH": "%s%s%s" % (self.dir / "bin", os.pathsep, os.environ["PATH"])})
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def test_it_works_as_it_stands(self):
        (self.dir / "bin").mkdir()
        (self.dir / "empty").mkdir()
        tool = self.dir / "bin" / "burhan"          # what the first block installs
        tool.write_text('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, ROOT / "scripts" / "burhan"), encoding="utf-8")
        tool.chmod(0o755)
        _, work, after = quick_start()
        out = self.run_block(work, self.dir / "empty")
        study = self.dir / "empty" / "my-study"
        self.assertIn("M1: FAIL by its frozen rule", out)
        self.assertIn("claim.md now says: Status: claimed", out)
        self.assertNotIn("warn", out)
        self.assertRegex((study / "claim.rendered.md").read_text(encoding="utf-8"), r"the median had \d+% lower error than the mean\. ")
        (study / "report.md").write_text("I ran it again and got the same numbers.\n", encoding="utf-8")     # the verifier's part
        out = self.run_block(after, study)
        self.assertIn("Gate G3: PASS", out)
        self.assertIn("claim.md now says: Status: machine_checked", out)
        self.assertRegex(self.run_block("burhan check\nburhan status", study), r"PASS  every machine check holds\.[^\0]*Next: hand off")


if __name__ == "__main__":
    unittest.main()
