"""Nothing the kit does may lose a user's data or a line of the run's record.

These runs keep their sealed files in place, as runs from before schema 2 do. test_vault.py has the new layout."""
import json
import shutil
import sys
import tempfile
import threading
import time
import types
from pathlib import Path
from unittest import mock

from schema2 import OldRun

from burhan import core, guard


class DataSafety(OldRun):
    def sealed_run(self):
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)

    def test_a_rehearsal_that_writes_the_sealed_name_cannot_destroy_the_data(self):
        self.sealed_run()
        real = (self.dir / "heldout.json").read_bytes()
        (self.dir / "evaluate.py").write_text("open('heldout.json', 'w').write('{}')\n")
        r = self.b("dry", "--", sys.executable, "evaluate.py", ok=False)
        self.assertIn("heldout.json", r.stdout + r.stderr)
        self.assertEqual((self.dir / "heldout.json").read_bytes(), real)
        self.assertEqual((self.dir / "heldout.json.from_rehearsal").read_text(), "{}")
        self.assertNotEqual(self.state["dry"][-1]["exit"], 0)
        self.b("freeze", ok=False)      # such a rehearsal does not count

    def test_a_second_file_with_the_rehearsal_name_is_kept_too(self):
        self.sealed_run()
        (self.dir / "evaluate.py").write_text("open('heldout.json', 'w').write('{}')\n")
        for _ in range(2):
            self.b("dry", "--", sys.executable, "evaluate.py", ok=False)
        self.assertEqual(len(list(self.dir.glob("heldout.json.from_rehearsal*"))), 2)

    def test_two_rehearsals_cannot_run_at_once(self):
        self.sealed_run()
        (self.dir / "evaluate.py").write_text("import time\nprint('up', flush=True)\ntime.sleep(3)\n")
        first = threading.Thread(target=self.b, args=("dry", "--", sys.executable, "evaluate.py"))
        first.start()
        time.sleep(1)
        r = self.b("dry", "--", sys.executable, "evaluate.py", ok=False)
        first.join()
        self.assertIn("already running", r.stderr)
        self.assertTrue((self.dir / "heldout.json").is_file())

    def test_a_reused_process_id_does_not_hide_sealed_files_for_good(self):
        self.sealed_run()
        held = self.dir / ".burhan" / "held"
        held.mkdir()
        (self.dir / "heldout.json").rename(held / "heldout.json")
        (held / ".pid").write_text("1")     # alive, but it is not a rehearsal
        self.b("status", ok=True)
        self.assertTrue((self.dir / "heldout.json").is_file())

    def test_what_is_logged_during_a_long_command_survives_it(self):
        self.sealed_run()
        (self.dir / "evaluate.py").write_text("import time\ntime.sleep(2.5)\n")
        for step in ("dry", "eval"):
            t = threading.Thread(target=self.b, args=(step, "--", sys.executable, "evaluate.py"))
            t.start()
            time.sleep(1)
            self.b("assume", "add", "logged during %s" % step, ok=True)
            t.join()
            if step == "dry":
                self.b("freeze", ok=True)
        self.assertEqual([a["text"] for a in self.state["assumptions"]],
                         ["logged during dry", "logged during eval"])
        self.assertEqual(len(self.state["evals"]), 1)

    def test_parallel_commands_do_not_overwrite_each_other(self):
        self.start()
        done = []
        ts = [threading.Thread(target=lambda i=i: done.append(self.b("assume", "add", "note %d" % i))) for i in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual([r.stderr for r in done if r.returncode], [])
        self.assertEqual(len(self.state["assumptions"]), 8)
        self.assertEqual(len({a["id"] for a in self.state["assumptions"]}), 8)


    def test_a_file_that_another_command_has_open_is_tried_again(self):
        """Windows only. A command that changed the state died when another one was reading it."""
        tries = []

        def swap():
            tries.append(1)
            if len(tries) < 3:
                raise PermissionError(13, "in use")
            return "done"
        with mock.patch.object(core, "os", types.SimpleNamespace(name="posix")), self.assertRaises(PermissionError):
            core.patiently(swap)
        with mock.patch.object(core, "os", types.SimpleNamespace(name="nt")):
            self.assertEqual(core.patiently(swap), "done")


class HookBypass(OldRun):
    def denied(self, tool, **ti):
        out = self.hook("pre-tool", tool_name=tool, tool_input=ti).stdout
        return bool(out.strip()) and json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"

    def setUp(self):
        super().setUp()
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)

    def test_a_kit_command_is_no_cover_for_another_command(self):
        for cmd in ("burhan status && cat heldout.json", "burhan status; cat heldout.json",
                    "burhan status | cat heldout.json", "burhan status\ncat heldout.json",
                    "burhan status $(cat heldout.json)", "burhan status `cat heldout.json`",
                    "burhan status > /dev/null & cat heldout.json", "cat heldout.json # burhan status",
                    "echo burhan status heldout.json"):
            self.assertTrue(self.denied("Bash", command=cmd), cmd)

    def test_kit_commands_still_work(self):
        for cmd in ("burhan seal heldout.json", "python3 scripts/burhan status", "burhan status",
                    "/opt/kit/scripts/burhan seal heldout.json", "python3 train.py", "ls", "cat dev.json"):
            self.assertFalse(self.denied("Bash", command=cmd), cmd)

    def test_globs_and_broad_reads_that_reach_sealed_data(self):
        for cmd in ("cat held*.json", "cat h?ldout.json", "cat *.json", "cat ./*", "cat {dev,heldout}.json",
                    "grep -r a .", "cp -r . /tmp/copy", "tar cf x.tar ."):
            self.assertTrue(self.denied("Bash", command=cmd), cmd)

    def test_the_grep_tool(self):
        self.assertTrue(self.denied("Grep", pattern="a", path=str(self.dir / "heldout.json")))
        self.assertTrue(self.denied("Grep", pattern="a", output_mode="content"))
        self.assertTrue(self.denied("Grep", pattern="a", glob="held*"))
        self.assertFalse(self.denied("Grep", pattern="a", glob="*.py"))
        self.assertFalse(self.denied("Grep", pattern="a", path=str(self.dir / "evaluate.py")))

    def test_the_hook_config_covers_every_tool_that_reads(self):
        from helpers import ROOT
        cfg = json.loads((ROOT / "hooks" / "hooks.json").read_text())
        matcher = cfg["hooks"]["PreToolUse"][0]["matcher"].split("|")
        self.assertLessEqual({"Bash", "Read", "Grep", "Edit", "Write", "MultiEdit", "NotebookEdit"}, set(matcher))

    def test_working_from_a_parent_folder_is_no_bypass(self):
        parent = str(self.dir.parent)
        out = self.hook("pre-tool", cwd=parent, tool_name="Read",
                        tool_input={"file_path": str(self.dir / "heldout.json")}).stdout
        self.assertIn('"deny"', out)
        out = self.hook("pre-tool", cwd=parent, tool_name="Bash",
                        tool_input={"command": "cat %s/heldout.json" % self.dir.name}).stdout
        self.assertIn('"deny"', out)

    def test_a_host_that_names_the_file_path_is_guarded_too(self):
        self.dry()
        self.b("freeze", ok=True)
        for tool, name in (("Read", "heldout.json"), ("Write", "heldout.json"), ("Edit", "evaluate.py"), ("Write", ".burhan/state.json")):
            self.assertTrue(self.denied(tool, path=str(self.dir / name)), (tool, name))
        self.assertFalse(self.denied("Read", path=str(self.dir / "evaluate.py")))

    def test_a_folder_nobody_may_read_does_not_stop_the_check(self):
        with tempfile.TemporaryDirectory() as parent:
            run, locked = Path(parent) / "run", Path(parent) / "locked"
            shutil.copytree(self.dir, run)
            locked.mkdir()
            locked.chmod(0)     # stops nobody who runs the tests as root, so the error is also raised by hand below
            try:
                out = self.hook("pre-tool", cwd=parent, tool_name="Bash", tool_input={"command": "cat run/heldout.json"}).stdout
            finally:
                locked.chmod(0o700)
            self.assertIn('"deny"', out)
            real = Path.is_file

            def refused(path):
                if "locked" in path.parts:
                    raise PermissionError(13, "Permission denied")
                return real(path)
            with mock.patch.object(Path, "is_file", refused):
                self.assertEqual(guard.runs_below(parent), [run])
                self.assertIsNone(core.find_root(locked))

    def test_shell_writes_to_frozen_files_and_the_record(self):
        self.dry()
        self.b("freeze", ok=True)
        for cmd in ("echo x > evaluate.py", "sed -i s/a/b/ evaluate.py", "rm .burhan/log.jsonl", "rm -rf .burhan",
                    "echo x >> .burhan/log.jsonl", "cp other.py evaluate.py", "mv card.md old.md",
                    "touch .burhan/stop_marker", "tee card.md < x"):
            self.assertTrue(self.denied("Bash", command=cmd), cmd)
        for cmd in ("cat evaluate.py", "python3 evaluate.py dev.json > out.txt", "cat .burhan/log.jsonl",
                    "git diff card.md"):
            self.assertFalse(self.denied("Bash", command=cmd), cmd)


if __name__ == "__main__":
    import unittest
    unittest.main()
