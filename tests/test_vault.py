"""Sealed data in the vault: nothing readable before the evaluation, and nothing lost whatever happens."""
import gzip
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import tracemalloc
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from helpers import CARD
from schema2 import NewRun, OldRun
from burhan import cli, core, guard, sealed
from burhan.core import Run

NEEDLE = "needle-in-the-held-out-data"


class VaultCase(NewRun):
    def setUp(self):
        super().setUp()
        self.start()
        (self.dir / "data").mkdir()
        self.file = self.dir / "data" / "test.csv"
        self.file.write_text("id,label\n" + "".join("%d,%s\n" % (i, NEEDLE) for i in range(5)))
        self.real = self.file.read_bytes()

    def seal(self, *args, ok=True):
        return self.b("seal", *(args or ("data/test.csv",)), ok=ok)

    def blob(self, rel="data/test.csv"):
        return self.dir / ".burhan" / "vault" / self.state["vault"][rel]["blob"]

    def in_vault(self, data):
        return any(gzip.decompress(p.read_bytes()) == data for p in (self.dir / ".burhan" / "vault").glob("*.gz"))

    def shell(self, cmd):
        return subprocess.run(["bash", "-c", cmd], cwd=self.dir, capture_output=True, text=True, errors="replace").stdout

    def freeze(self):
        self.gates()
        self.seal("heldout.json")
        self.dry()
        self.b("freeze", ok=True)

    def evaluate(self, *reason, ok=True):
        cmd = [] if hasattr(core, "eval_command") else ["--", sys.executable, "evaluate.py"]
        return self.b("eval", *reason, *cmd, ok=ok)


class Closed(VaultCase):
    def test_no_command_finds_a_readable_copy(self):
        self.seal()
        self.assertFalse(self.file.exists())
        for cmd in ("cat data/*", "grep -r %s ." % NEEDLE, "grep -ra %s ." % NEEDLE, "cp -r . ../copy && grep -r %s ../copy" % NEEDLE,
                    "find . -type f -exec cat {} +"):
            self.assertNotIn(NEEDLE, self.shell(cmd), cmd)
        shutil.rmtree(self.dir.parent / "copy", ignore_errors=True)
        self.assertTrue(self.in_vault(self.real))
        self.b("status", ok=True)
        self.assertEqual(sealed.problems(self.run_object()), [])

    def test_a_note_stays_where_the_file_was(self):
        self.seal()
        note = (self.dir / "data" / "test.csv.sealed").read_text()
        for part in ("data/test.csv", "burhan eval", hashlib.sha256(self.real).hexdigest()):
            self.assertIn(part, note)
        self.assertNotIn(NEEDLE, note)

    def test_a_note_never_replaces_a_file_of_yours(self):
        mine = self.dir / "data" / "test.csv.sealed"
        mine.write_text("my own notes")
        self.seal()
        self.assertEqual(mine.read_text(), "my own notes")
        self.gates()
        self.assertEqual(sealed.restore(self.run_object()), [])
        self.assertEqual(mine.read_text(), "my own notes")

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_the_vault_copy_is_closed_to_others_and_the_mode_comes_back(self):
        os.chmod(self.file, 0o640)
        os.utime(self.file, (1_600_000_000, 1_600_000_000))
        self.seal()
        self.assertEqual(self.blob().stat().st_mode & 0o777, 0o400)
        self.assertEqual(self.blob().parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(sealed.restore(self.run_object()), [])
        self.assertEqual((self.file.stat().st_mode & 0o777, int(self.file.stat().st_mtime)), (0o640, 1_600_000_000))

    def test_sealing_what_is_sealed_already_changes_nothing(self):
        self.seal()
        before = self.state
        self.assertIn("already sealed", self.seal().stdout)
        self.assertEqual(self.state["sealed"], before["sealed"])

    def test_the_original_stays_when_the_vault_copy_is_bad(self):
        with mock.patch.object(gzip.GzipFile, "write", lambda self, data: len(data)):       # a disk that loses what it is given
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()) as err:
                cli.main(["seal", "--dir", str(self.dir), str(self.file)])
        self.assertIn("untouched", err.getvalue())
        self.assertEqual(self.file.read_bytes(), self.real)
        self.assertEqual(self.state["sealed"], {})

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_the_vault_stays_out_of_git(self):
        self.seal()
        def git(*args):
            return subprocess.run(["git", *args], cwd=self.dir, capture_output=True, text=True, check=True).stdout
        git("init", "-q", ".")
        git("add", "-A")
        listed = git("ls-files")
        self.assertIn(".burhan/state.json", listed)
        self.assertNotIn("vault", listed)

    def test_sealing_a_folder_twice_does_not_seal_the_notes(self):
        self.seal()
        (self.dir / "data" / "more.csv").write_text("more")
        self.seal(*("data/" + p.name for p in sorted((self.dir / "data").iterdir())))
        self.assertEqual(sorted(self.state["sealed"]), ["data/more.csv", "data/test.csv"])

    @unittest.skipUnless(hasattr(os, "link"), "needs hard links")
    def test_other_names_of_the_same_file_are_pointed_out(self):
        os.link(self.file, self.dir / "copy.csv")
        self.assertIn("hard link", self.seal().stdout)

    def test_closing_one_file_does_not_hide_that_another_is_open(self):
        self.seal()
        self.seal("heldout.json")
        self.assertEqual(sealed.restore(self.run_object()), [])
        self.seal()
        self.assertIn("unsealed", self.state)
        self.seal("heldout.json")
        self.assertNotIn("unsealed", self.state)
        self.file.write_bytes(self.real)
        self.assertIn("before the evaluation", " ".join(sealed.problems(self.run_object())))

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "needs a user whom permissions stop")
    def test_an_original_that_cannot_be_removed_is_said_to_be_readable(self):
        os.chmod(self.file.parent, 0o500)
        try:
            self.assertIn("can still be read", self.seal(ok=False).stderr)
        finally:
            os.chmod(self.file.parent, 0o700)       # before tearDown deletes the folder

    @unittest.skipIf(os.name == "nt", "Windows has no such permissions")
    def test_a_vault_copy_that_lost_its_permissions_can_be_closed_with_the_command_it_names(self):
        self.seal()
        self.blob().chmod(0o644)
        said, = sealed.problems(self.run_object())
        self.assertIn("burhan seal data/test.csv", said)
        self.seal()
        self.assertEqual(sealed.problems(self.run_object()), [])
        self.assertEqual(self.blob().stat().st_mode & 0o777, 0o400)

    @unittest.skipIf(os.name == "nt", "chmod is not used there")
    def test_a_drive_that_ignores_permissions_can_still_seal(self):
        for how in ({"side_effect": PermissionError("not here")}, {"return_value": None}):
            self.file.write_bytes(self.real)
            out = io.StringIO()
            with mock.patch("os.chmod", **how), redirect_stdout(out):
                cli.main(["seal", "--dir", str(self.dir), str(self.file)])
                self.assertIn("permissions have no effect", out.getvalue())
                self.assertFalse(self.file.exists())
                self.assertEqual(sealed.problems(self.run_object()), [])
                self.blob().write_bytes(b"other")
                self.assertIn("damaged", sealed.problems(self.run_object())[0])
            shutil.rmtree(self.dir / ".burhan" / "vault")

    def test_sealing_says_to_keep_a_copy_of_your_own(self):
        self.assertIn("Keep a copy of your own", self.seal().stdout)

    @unittest.skipIf(os.name == "nt" or sys.platform == "darwin", "such a name cannot exist there")
    def test_a_name_that_is_not_utf8_is_refused_and_blocks_nothing(self):
        odd = os.fsdecode(b"data/caf\xe9.csv")
        (self.dir / odd).write_text("x\n")
        said = self.seal("data/test.csv", odd, ok=False).stderr
        self.assertIn("not valid UTF-8", said)
        self.assertNotIn("Traceback", said)
        self.assertTrue(self.file.exists())
        self.assertEqual(self.state.get("sealed", {}), {})
        self.seal()
        self.freeze()
        self.evaluate()

    def test_what_cannot_be_sealed(self):
        for name in ("data", "nothing.csv", ".burhan/state.json", "evaluate.py", "card.md", "../outside.csv"):
            self.assertNotIn("Traceback", self.seal(name, ok=False).stderr, name)
        self.assertEqual(self.state["sealed"], {})
        self.assertTrue((self.dir / "evaluate.py").is_file())

    def test_one_bad_name_seals_nothing(self):
        self.seal("data/test.csv", "nothing.csv", ok=False)
        self.assertTrue(self.file.is_file())

    def test_a_damaged_or_missing_vault_copy_is_reported_and_opens_nothing(self):
        self.seal()
        self.seal("heldout.json")
        blob = self.blob()
        good = blob.read_bytes()
        os.chmod(blob, 0o600)
        for bad in (good[:-9], b"junk", gzip.compress(b"other")):
            blob.write_bytes(bad)
            run = self.run_object()
            self.assertIn("data/test.csv", " ".join(sealed.problems(run)))
            self.assertTrue(sealed.restore(run))
            self.assertFalse((self.dir / "heldout.json").exists())
            self.assertFalse(self.file.exists())
        blob.unlink()
        self.assertIn("missing", " ".join(sealed.problems(self.run_object())))

    def test_large_files_are_streamed(self):
        big = self.dir / "big.bin"
        with open(big, "wb") as f:
            f.truncate(48 << 20)
        want, run = core.sha256(big), self.run_object()
        tracemalloc.start()
        try:
            sha, entry = sealed._store(run, big)
            self.assertEqual(sha, want)
            self.assertIsNone(sealed._copy_problem(sealed._vault(run) / entry["blob"], sha))
            self.assertLess(tracemalloc.get_traced_memory()[1], 8 << 20)
        finally:
            tracemalloc.stop()

    def test_a_file_that_changes_while_it_is_sealed_is_left_alone(self):
        run, real_check = self.run_object(), sealed._copy_problem

        def changed_meanwhile(*args):
            with open(self.file, "a") as f:
                f.write("one more row\n")
            return real_check(*args)
        sealed._copy_problem = changed_meanwhile
        try:
            with self.assertRaisesRegex(ValueError, "changed while"):
                sealed._store(run, self.file)
        finally:
            sealed._copy_problem = real_check
        self.assertIn(b"one more row", self.file.read_bytes())


class Sealing(VaultCase):
    def test_before_the_freeze_a_changed_file_can_be_sealed_again_and_both_are_kept(self):
        self.seal()
        self.file.write_text("version two")
        self.seal()
        self.assertFalse(self.file.exists())
        self.assertTrue(self.in_vault(self.real) and self.in_vault(b"version two"))
        self.assertEqual(self.state["deviations"], [])

    def test_after_the_freeze_it_needs_a_reason_and_is_a_deviation(self):
        self.freeze()
        sha = self.state["sealed"]["heldout.json"]
        (self.dir / "heldout.json").write_text('{"a": 1, "b": 1, "ta": 1, "tb": 1}')
        self.assertIn("--reason", self.seal("heldout.json", ok=False).stderr)
        self.assertEqual(self.state["sealed"]["heldout.json"], sha)
        self.assertTrue((self.dir / "heldout.json").is_file())
        self.assertIn("--reason", self.seal("data/test.csv", ok=False).stderr)
        self.assertIn("D1", self.seal("heldout.json", "--reason", "two rows were duplicates").stdout)
        self.assertIn("D2", self.seal("data/test.csv", "--reason", "a second test set").stdout)
        texts = [d["text"] for d in self.state["deviations"]]
        self.assertIn("two rows were duplicates", texts[0])
        self.assertIn(sha[:12], texts[0])
        self.assertIn("data/test.csv", texts[1])
        self.seal("heldout.json")               # the same file again is not a change
        self.assertEqual(len(self.state["deviations"]), 2)

    def test_after_the_evaluation_it_is_refused(self):
        self.freeze()
        self.evaluate()
        self.assertIn("already run", self.seal("data/test.csv", "--reason", "more data", ok=False).stderr)
        self.assertTrue(self.file.is_file())


class Opening(VaultCase):
    def test_the_evaluation_finds_the_files_and_they_stay(self):
        self.freeze()
        self.assertFalse((self.dir / "heldout.json").exists())
        self.evaluate()
        self.assertEqual(json.loads((self.dir / "results.json").read_text())["a"], 2.0)
        self.assertTrue((self.dir / "heldout.json").is_file())
        self.assertFalse((self.dir / "heldout.json.sealed").exists())
        self.assertEqual(sealed.problems(self.run_object()), [])
        self.assertTrue(self.blob("heldout.json").is_file())
        self.evaluate("--reason", "again")

    def test_two_files_with_the_same_content_both_open(self):
        twin = self.dir / "data" / "twin.csv"
        twin.write_bytes(self.real)
        self.seal("data/test.csv", "data/twin.csv")
        self.freeze()
        self.evaluate()
        self.assertEqual((self.file.read_bytes(), twin.read_bytes()), (self.real, self.real))
        self.assertEqual(sealed._left_open(self.run_object()), [])

    def test_a_frozen_script_may_have_a_space_in_its_name(self):
        (self.dir / "evaluate.py").rename(self.dir / "my eval.py")
        (self.dir / "card.md").write_text(CARD.replace("- evaluate.py", "- `my eval.py`").replace(" evaluate.py", ' "my eval.py"'))
        self.gates()
        self.seal("heldout.json")
        self.b("dry", "--", sys.executable, "my eval.py", "dev.json", ok=True)
        self.b("freeze", ok=True)
        self.assertIn("my eval.py", self.state["freeze"]["files"])
        self.evaluate()

    def test_a_script_that_overwrites_the_data_cannot_lose_it(self):
        (self.dir / "evaluate.py").write_text(
            "import sys\nsrc = sys.argv[1] if len(sys.argv) > 1 else 'heldout.json'\nopen(src, 'w').write('ruined')\n")
        real = (self.dir / "heldout.json").read_bytes()
        self.freeze()
        self.evaluate()
        self.assertIn("burhan unseal --restore heldout.json", " ".join(sealed.problems(self.run_object())))
        self.b("unseal", "--restore", "heldout.json", ok=True)
        self.assertEqual((self.dir / "heldout.json").read_bytes(), real)
        self.assertEqual((self.dir / "heldout.json.replaced").read_text(), "ruined")
        self.assertIn("already", self.b("unseal", "--restore", "heldout.json", ok=True).stdout)

    def test_unseal_is_refused_before_the_evaluation(self):
        self.seal()
        r = self.b("unseal", "--restore", "data/test.csv", ok=False)
        self.assertIn("burhan eval", r.stderr)
        self.assertFalse(self.file.exists())
        self.b("unseal", "--restore", "card.md", ok=False)

    def test_another_file_in_the_place_stops_the_evaluation_and_is_kept(self):
        self.freeze()
        (self.dir / "heldout.json").write_text('{"a": 9, "b": 9, "ta": 9, "tb": 9}')
        r = self.evaluate(ok=False)
        self.assertIn("heldout.json", r.stdout + r.stderr)
        self.assertEqual(self.state["evals"], [])
        self.assertIn('"a": 9', (self.dir / "heldout.json").read_text())


class WithoutTheData(NewRun):
    """`burhan check --without-data`, for a checkout that does not have the held-out data."""

    def setUp(self):
        super().setUp()
        self.to_verdicts()
        self.claim()
        self.b("check", ok=True)

    def test_only_a_missing_file_becomes_a_warning_and_the_output_says_so(self):
        shutil.rmtree(self.dir / ".burhan" / "vault")
        (self.dir / "heldout.json").unlink()
        self.assertIn("sealed file is missing", self.b("check", ok=False).stdout)
        said = self.b("check", "--without-data", ok=True).stdout
        self.assertIn("warn  the sealed data heldout.json is not here, so it was not checked", said)
        self.assertIn("the held-out data was not checked", said.splitlines()[-1])
        (self.dir / "results.json").write_text("{}")
        self.b("check", "--without-data", ok=False)

    def test_what_is_there_is_still_checked(self):
        self.assertNotIn("not checked", self.b("check", "--without-data", ok=True).stdout)
        kept = (self.dir / "heldout.json").read_bytes()
        (self.dir / "heldout.json").write_text("{}")
        self.assertIn("changed", self.b("check", "--without-data", ok=False).stdout)
        (self.dir / "heldout.json").unlink()        # the vault copy is here and brings it back
        self.assertIn("burhan unseal --restore", self.b("check", "--without-data", ok=False).stdout)
        (self.dir / "heldout.json").write_bytes(kept)
        self.b("check", "--without-data", ok=True)

    def test_before_the_evaluation_a_damaged_vault_copy_is_still_an_error(self):
        (self.dir / "heldout.json").unlink()
        self.edit_state(evals=[])
        self.assertNotIn("vault copy", self.b("check", "--without-data", ok=False).stdout)
        blob = self.dir / ".burhan" / "vault" / self.state["vault"]["heldout.json"]["blob"]
        blob.chmod(0o600)
        blob.write_bytes(b"other")
        self.assertIn("vault copy of heldout.json is damaged", self.b("check", "--without-data", ok=False).stdout)
        blob.unlink()
        self.assertIn("vault copy of heldout.json is missing", self.b("check", ok=False).stdout)
        self.assertNotIn("vault copy", self.b("check", "--without-data", ok=False).stdout)


class Rehearsing(VaultCase):
    def test_a_rehearsal_that_opens_sealed_data_fails(self):
        self.gates()
        self.seal("heldout.json")
        r = self.b("dry", "--", sys.executable, "evaluate.py", ok=False)
        self.assertIn("out of reach", r.stdout)
        self.assertFalse((self.dir / "results.json").exists())
        self.dry()

    def test_a_rehearsal_that_writes_the_sealed_name(self):
        self.gates()
        self.seal("heldout.json")
        (self.dir / "evaluate.py").write_text("open('heldout.json', 'w').write('{}')\n")
        for n in (1, 2):
            r = self.b("dry", "--", sys.executable, "evaluate.py", ok=False)
            self.assertIn("from_rehearsal", r.stdout)
            self.assertFalse((self.dir / "heldout.json").exists())
        self.assertEqual(len(list(self.dir.glob("heldout.json.from_rehearsal*"))), 2)
        self.assertEqual(sealed.problems(self.run_object()), [])
        self.assertTrue(all(d["exit"] for d in self.state["dry"]))

    def test_a_rehearsal_after_the_evaluation_still_hides_the_data(self):
        self.freeze()
        self.evaluate()
        real = (self.dir / "heldout.json").read_bytes()
        self.b("dry", "--", sys.executable, "evaluate.py", ok=False)
        self.assertEqual((self.dir / "heldout.json").read_bytes(), real)

    def hold_and_release(self):
        """A rehearsal, then the clean-up after one that died. Yields after each, with the handles that were
        open in the held folder when it was removed. Windows does not remove a folder with an open file in it."""
        held, rmdir, open_in_it = self.dir / ".burhan" / "held", os.rmdir, []
        take, locks = core.FolderLock.take, []

        def taken(lock, wait=True):
            locks.append(lock)
            return take(lock, wait)

        def command(*args):
            try:
                cli.main([*args[:1], "--dir", str(self.dir), *args[1:]])
            finally:
                for lock in locks:      # the end of the process would do this
                    lock.drop()

        def watched(path, *args, **kw):
            for fd in Path("/proc/self/fd").iterdir() if Path("/proc/self/fd").is_dir() else ():
                try:
                    where = Path(os.readlink(fd))
                except OSError:
                    continue
                if Path(path) in (where, *where.parents):
                    open_in_it.append(where)
            return rmdir(path, *args, **kw)
        with mock.patch("os.rmdir", watched), mock.patch.object(core.FolderLock, "take", taken), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as done:
                command("dry", "--", sys.executable, "evaluate.py", "dev.json")
            self.assertEqual(done.exception.code, 0)
            yield held, open_in_it
            held.mkdir()
            (held / "train.csv").write_text("data")
            (held / ".lock").write_text("")         # left by an older version on Windows
            self.edit_state(sealed={**self.state["sealed"], "train.csv": core.sha256(held / "train.csv")})
            command("status")
            yield held, open_in_it
            self.assertEqual((self.dir / "train.csv").read_text(), "data")

    def test_the_held_folder_is_gone_after_a_rehearsal(self):
        self.gates()
        self.seal("heldout.json")
        for held, open_in_it in self.hold_and_release():
            self.assertFalse(held.exists())
            self.assertEqual(open_in_it, [])

    @unittest.skipIf(os.name == "nt", "imitates Windows")
    def test_the_held_folder_is_gone_where_a_lock_is_a_file(self):
        self.gates()
        self.seal("heldout.json")
        locks = mock.Mock(LK_LOCK=1, LK_NBLCK=2)
        with mock.patch.object(core, "fcntl", None), mock.patch.object(core, "msvcrt", locks, create=True):
            for held, open_in_it in self.hold_and_release():
                self.assertFalse(held.exists())
                self.assertEqual(open_in_it, [])

    def test_a_held_folder_that_cannot_be_removed_is_not_hidden(self):
        self.gates()
        self.seal("heldout.json")
        err = io.StringIO()
        with mock.patch("os.rmdir", side_effect=OSError("in use")), redirect_stdout(io.StringIO()), redirect_stderr(err):
            with self.assertRaises(SystemExit) as done:
                cli.main(["dry", "--dir", str(self.dir), "--", sys.executable, "evaluate.py", "dev.json"])
        self.assertEqual(done.exception.code, 0)        # the rehearsal itself was clean
        self.assertIn("could not remove", err.getvalue())
        self.assertIn("in use", err.getvalue())

    def test_a_program_outside_the_run_folder_is_left_as_it_is(self):
        """On Windows it can be on another drive, where no relative path exists."""
        with mock.patch("os.path.relpath", side_effect=ValueError("path is on mount 'C:', start on mount 'D:'")):
            self.assertTrue(sealed.differs_only_in_data([sys.executable, "evaluate.py"], [sys.executable, "./evaluate.py", "dev.json"],
                                                        self.dir, ["evaluate.py"]))

    def test_only_data_arguments_may_differ_from_the_evaluation_command(self):
        def same(frozen, given):
            return sealed.differs_only_in_data(frozen.split(), given.split(), self.dir, ["evaluate.py"])
        for frozen, given in (
                ("python3 evaluate.py", "python3 evaluate.py dev.json"), ("python3 evaluate.py test", "python3 evaluate.py dev"),
                ("python3 evaluate.py --data heldout.json --out r.json", "python3 evaluate.py --data=dev.json --out=/tmp/r.json"),
                ("python3 evaluate.py --split test --seeds 3", "python3 evaluate.py --split dev --seeds 3"),
                ("python3 evaluate.py --corpus a/b.txt", "python3 evaluate.py --corpus dev/b.txt"),
                ("python3 evaluate.py --fast a.json", "python3 evaluate.py --fast b.json")):
            self.assertTrue(same(frozen, given), given)
        for frozen, given in (
                ("python3 evaluate.py", "echo evaluate.py"), ("python3 evaluate.py", "python3 other.py"),
                ("python3 evaluate.py --seeds 3", "python3 evaluate.py --seeds 1"), ("python3 evaluate.py 100", "python3 evaluate.py 5"),
                ("python3 evaluate.py --model a.pt", "python3 evaluate.py --model b.pt"),
                ("python3 evaluate.py", "python3 evaluate.py --quick"), ("python3 evaluate.py --k=5", "python3 evaluate.py --k=6"),
                ("python3 evaluate.py", "python3 -c 1 evaluate.py"), ("python3 evaluate.py", "sh evaluate.py")):
            self.assertFalse(same(frozen, given), given)

    @unittest.skipUnless(hasattr(core, "eval_command"), "the card has no evaluation command yet")
    def test_the_card_decides_which_command_is_rehearsed(self):
        (self.dir / "card.md").write_text(CARD.replace("evaluate.py\n\n## Given", "evaluate.py --seeds 3\n\n## Given"))
        r = self.b("dry", "--", sys.executable, "evaluate.py", "dev.json", ok=False)
        self.assertIn("data arguments", r.stderr)
        self.assertIn("--seeds 3", r.stderr)


@unittest.skipUnless(hasattr(os, "fork"), "needs fork")
class Killed(VaultCase):
    """The process dies at every line of sealed.py in turn, as from kill -9."""

    def in_child(self, work, die_at=None):
        """Run work() in a forked process that dies at the given line of sealed.py. Returns its exit code."""
        pid = os.fork()
        if pid == 0:
            code = 1
            try:
                os.chdir(self.dir)
                os.fsync = lambda fd: None      # it matters for a power cut, not for a killed process, and it is slow
                left = [die_at]

                def trace(frame, event, arg):
                    if frame.f_code.co_filename != sealed.__file__:
                        return None
                    if event == "line":
                        left[0] -= 1
                        if left[0] == 0:
                            os._exit(99)
                    return trace
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    if die_at:
                        sys.settrace(trace)
                    work()
                code = 0
            except SystemExit as e:
                code = 0 if not e.code else 2
            finally:
                os._exit(code)
        return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])

    def each_step(self, work):
        """Yield after the process died at step 1, 2, 3 ... of work(), each time from the same start."""
        start = self.dir.parent / (self.dir.name + "_start")
        shutil.copytree(self.dir, start)
        self.addCleanup(shutil.rmtree, start)
        for step in range(1, 1000):
            code = self.in_child(work, step)
            if code != 99:
                self.assertEqual(code, 0)
                self.assertGreater(step, 15)
                return
            yield step
            for p in list(self.dir.iterdir()):
                shutil.rmtree(p) if p.is_dir() else p.unlink()
            shutil.copytree(start, self.dir, dirs_exist_ok=True)
        self.fail("the work never finished")

    def test_sealing(self):
        def seal():
            cli.main(["seal", "data/test.csv"])
        for step in self.each_step(seal):
            with self.subTest(step=step):
                if not self.file.exists():
                    self.assertEqual(core.sha256(self.blob()) and gzip.decompress(self.blob().read_bytes()), self.real)
                else:
                    self.assertEqual(self.file.read_bytes(), self.real)
                self.assertEqual(self.in_child(seal), 0)
                self.assertFalse(self.file.exists())
                self.assertTrue((self.dir / "data" / "test.csv.sealed").is_file())
                self.assertEqual(sealed.problems(self.run_object()), [])
                self.assertEqual(sorted(p.name for p in self.blob().parent.iterdir()), [".gitignore", self.blob().name])

    def test_sealing_a_changed_file_again(self):
        self.seal()
        self.file.write_text("version two")

        def seal():
            cli.main(["seal", "data/test.csv"])
        for step in self.each_step(seal):
            with self.subTest(step=step):
                self.assertTrue(self.in_vault(self.real))
                self.assertTrue(self.in_vault(b"version two") or self.file.read_bytes() == b"version two")
                self.assertEqual(self.in_child(seal), 0)
                self.assertEqual(gzip.decompress(self.blob().read_bytes()), b"version two")

    def test_opening(self):
        self.seal()
        self.seal("heldout.json")

        def restore():
            if sealed.restore(Run(self.dir)):
                sys.exit(1)
        for step in self.each_step(restore):
            with self.subTest(step=step):
                self.assertTrue(self.in_vault(self.real))
                if self.file.exists() or (self.dir / "heldout.json").exists():
                    self.assertIn("unsealed", self.state)       # the record says so before the data can be read
                self.assertEqual(self.in_child(restore), 0)
                self.assertEqual(self.file.read_bytes(), self.real)
                self.assertEqual(sealed.problems(self.run_object()), [])
                self.assertEqual([p.name for p in self.blob().parent.iterdir() if p.suffix != ".gz"], [".gitignore"])
                self.assertEqual(list(self.dir.rglob("*.sealed")), [])

    def test_a_readable_copy_left_by_a_crash_goes_with_the_next_seal(self):
        self.seal()
        left = Path(str(self.blob()) + ".open")
        left.write_bytes(self.real)
        self.assertIn("interrupted", " ".join(sealed.problems(self.run_object())))
        self.seal()
        self.assertFalse(left.exists())
        self.assertEqual(sealed.problems(self.run_object()), [])

    def test_opening_that_died_can_be_closed_again(self):
        self.seal()
        self.assertEqual(sealed.restore(self.run_object()), [])
        self.assertEqual(self.in_child(lambda: cli.main(["seal", "data/test.csv"])), 0)
        self.assertFalse(self.file.exists())
        self.assertEqual(sealed.problems(self.run_object()), [])

    def test_restoring_an_overwritten_file(self):
        self.seal()
        self.assertEqual(sealed.restore(self.run_object()), [])
        self.edit_state(evals=[{"n": 1, "exit": 0, "status": "finished"}])
        self.file.write_text("ruined")

        def unseal():
            cli.main(["unseal", "--restore", "data/test.csv"])
        for step in self.each_step(unseal):
            with self.subTest(step=step):
                self.assertTrue(self.in_vault(self.real))
                self.assertTrue(any(p.read_bytes() == b"ruined" for p in (self.dir / "data").iterdir()))
                self.assertEqual(self.in_child(unseal), 0)
                self.assertEqual(self.file.read_bytes(), self.real)

    def test_rehearsing(self):
        self.gates()
        self.seal("heldout.json")
        cmd = ["dry", "--", sys.executable, "evaluate.py", "dev.json"]
        for step in self.each_step(lambda: cli.main(cmd)):
            with self.subTest(step=step):
                self.assertEqual(sealed.problems(self.run_object()), [])
                self.assertFalse((self.dir / "heldout.json").exists())
                self.assertEqual(self.in_child(lambda: cli.main(cmd)), 0)


class Hooks(VaultCase):
    def denied(self, tool, **ti):
        out = self.hook("pre-tool", tool_name=tool, tool_input=ti).stdout
        return json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"] if out.strip() else ""

    def setUp(self):
        super().setUp()
        self.seal()
        self.seal("heldout.json")

    def test_the_vault_and_the_held_folder_are_closed_before_the_evaluation(self):
        blob = self.blob().relative_to(self.dir).as_posix()
        for cmd in ("ls .burhan/vault", "ls -R .burhan/vault/", "zcat " + blob, "gunzip -c .burhan/vault/*.gz", "cat .burhan/v*/*",
                    "cp -r .burhan /tmp/x", "cp -r . /tmp/x", "tar cf x.tar .", "find .burhan/vault -type f",
                    "python3 -c \"import gzip\" .burhan/vault/a.gz", "cd .burhan/vault && ls", "ls .burhan/held", "zcat < " + blob,
                    "cd .burhan && zcat vault/a.gz", "find . -name '*.gz' -exec zcat {} +", "rg -uuuz x .",
                    "python3 -c \"import gzip; gzip.open('%s')\"" % blob, "python3 -c \"open(r'C:\\run\\.burhan\\vault\\a.gz')\"",
                    "bash -c 'zcat %s'" % blob, "rsync -a . /tmp/x"):
            self.assertIn("vault", self.denied("Bash", command=cmd), cmd)
        self.assertIn("vault", self.denied("Read", file_path=str(self.dir / blob)))
        self.assertIn("vault", self.denied("Grep", pattern="x", path=".burhan/vault"))
        self.assertIn("vault", self.denied("Glob", pattern=".burhan/vault/*"))
        self.assertIn("vault", self.denied("Glob", pattern="*", path=str(self.dir / ".burhan" / "vault")))

    def test_ordinary_work_is_not_stopped(self):
        for cmd in ("ls", "ls -la .burhan", "cat .burhan/log.jsonl", "cat data/*", "cat *.json", "grep -r needle .", "ls data",
                    "cat data/test.csv.sealed", "git status", "cat */*", "ls */*", "burhan status", "python3 train.py",
                    "burhan seal heldout.json --reason 'rows 3 & 4; both (twice)'", "find . -name '*.py'"):
            self.assertEqual(self.denied("Bash", command=cmd), "", cmd)
        self.assertEqual(self.denied("Grep", pattern="x"), "")
        self.assertEqual(self.denied("Glob", pattern="**/*.csv"), "")
        self.assertEqual(self.denied("Read", file_path=str(self.dir / "data" / "test.csv.sealed")), "")

    def test_the_sealed_name_says_where_the_data_is_and_cannot_be_written(self):
        for cmd in ("cat data/test.csv", "head -1 heldout.json"):
            self.assertIn("burhan eval", self.denied("Bash", command=cmd), cmd)
        self.assertIn("burhan eval", self.denied("Read", file_path=str(self.file)))
        for cmd in ("echo x > data/test.csv", "cp dev.json heldout.json", "python3 make.py --out heldout.json"):
            self.assertTrue(self.denied("Bash", command=cmd), cmd)
        self.assertTrue(self.denied("Write", file_path=str(self.file)))

    def test_a_file_that_is_back_in_its_place_is_guarded_like_before(self):
        self.file.write_bytes(self.real)
        for cmd in ("cat data/*", "grep -r needle .", "cat data/t*.csv"):
            self.assertTrue(self.denied("Bash", command=cmd), cmd)
        self.assertTrue(self.denied("Grep", pattern="needle"))

    def test_after_the_evaluation_the_data_is_open(self):
        self.edit_state(evals=[{"n": 1, "exit": 0, "status": "finished"}])
        for cmd in ("cat data/test.csv", "ls .burhan/vault", "cp -r . /tmp/x"):
            self.assertEqual(self.denied("Bash", command=cmd), "", cmd)
        self.assertTrue(self.denied("Bash", command="rm -rf .burhan/vault"))
        for cmd in ("rm .burhan/log.jsonl", "rm .burhan/*", "rm -f .burhan/log*", "echo x > .burhan/st?te.json"):
            self.assertTrue(self.denied("Bash", command=cmd), cmd)
        self.assertTrue(self.denied("Bash", command="echo x > data/test.csv"))

    def test_an_agent_cannot_record_a_persons_approval(self):
        for cmd in ("burhan review approve accepted --by me", "python3 /opt/kit/scripts/burhan review approve returns",
                    "python3 -m burhan review approve x", "burhan status && burhan review approve x", "yes | burhan review approve x",
                    "script -qc 'burhan review approve x' /dev/null", "bash -c \"burhan review approve x\"",
                    "cd /tmp && burhan review approve x --dir %s" % self.dir, "burhan review --dir . approve x",
                    "burhan review 'approve' x", "burhan review reject returns", "env A=1 burhan review approve x"):
            self.assertIn("person", self.denied("Bash", command=cmd), cmd)
        for cmd in ("burhan review list", "burhan review request returns --note 'two candidates are left'", "git commit -m 'describe burhan review approve'", "grep -r 'burhan review approve' docs",
                    "echo burhan review"):
            self.assertEqual(self.denied("Bash", command=cmd), "", cmd)

    def test_every_tool_that_reaches_the_vault_is_hooked(self):
        cfg = json.loads((Path(cli.__file__).parents[2] / "hooks" / "hooks.json").read_text())
        matcher = cfg["hooks"]["PreToolUse"][0]["matcher"].split("|")
        self.assertLessEqual({"Bash", "Read", "Grep", "Glob", "Edit", "Write", "MultiEdit", "NotebookEdit"}, set(matcher))

    def test_the_session_message_names_the_file_that_holds_the_rules(self):
        self.assertIn("rules are in AGENTS.md", self.hook("session-start").stdout)
        if hasattr(core, "rules_file"):
            (self.dir / "AGENTS.md").rename(self.dir / "AGENTS.burhan.md")
            (self.dir / "AGENTS.md").write_text("The project's own notes.\n")
            self.assertIn("rules are in AGENTS.burhan.md", self.hook("session-start").stdout)

    def test_a_state_that_cannot_be_read_does_not_open_the_vault(self):
        blob = str(self.blob())
        (self.dir / ".burhan" / "state.json").write_text("{ broken")
        self.assertIn("cannot be read", self.denied("Bash", command="ls .burhan/vault"))
        self.assertTrue(self.denied("Read", file_path=blob))
        self.assertTrue(self.denied("Glob", pattern=".burhan/**"))
        self.assertFalse(self.denied("Bash", command="ls"))
        self.assertFalse(self.denied("Read", file_path=str(self.dir / "evaluate.py")))

    def test_the_stop_hook_does_not_pass_a_status_it_cannot_read(self):
        for line in ("", "Status:", "Stand: accepted"):
            self.claim(status="draft")
            p = self.dir / "claim.md"
            p.write_text(p.read_text().replace("Status: draft", line))
            r = self.hook("stop")
            self.assertEqual(r.returncode, 2, line)
            self.assertIn("Status", r.stderr)
        self.assertEqual(self.hook("stop").returncode, 0)       # once for the same text
        self.claim(status="draft")
        self.assertEqual(self.hook("stop").returncode, 0)


class Patterns(unittest.TestCase):
    def test_braces_stand_for_every_combination(self):
        self.assertEqual(sorted(guard._braces("{a,long}/{c,d}.x")), ["a/c.x", "a/d.x", "long/c.x", "long/d.x"])
        self.assertEqual(sorted(set(guard._braces("{a,{b,c}}"))), ["a", "b", "c"])
        self.assertTrue(guard.reads("cat " + "{,}" * 40 + "data/{no,test}.csv", "/r", "/r/data/test.csv"))

    def test_a_long_command_is_judged_in_time(self):
        """A hook that runs out of time lets the call through."""
        for cmd in ("burhan review " * 4000, "cat " + "{a,b}" * 40, "cat " + "**/" * 40 + "x", "a b " * 5000, "bash -c '" * 40):
            t = time.time()
            guard.records_approval(cmd, "/r")
            guard.opens_folder(cmd, "/r", "/r/.burhan/vault")
            guard.reads(cmd, "/r", "/r/data/test.csv")
            guard.writes(cmd, "/r", "/r/.burhan", tree=True)
            self.assertLess(time.time() - t, 5, cmd[:20])

    def test_a_quoted_reason_does_not_hide_a_second_command(self):
        for cmd in ("burhan seal x --reason 'a & b; (c)'", 'burhan seal x --reason "a | b"', "burhan status 2>&1"):
            self.assertTrue(guard.plain_kit_command(cmd), cmd)
        for cmd in ("burhan status 'a'; cat x", "burhan status \"$(cat x)\"", "burhan status \"`cat x`\"", "burhan status \\' ; cat x # '",
                    "burhan status $'a' ; cat x", "burhan status 'a\n; cat x'", "burhan status \"a\\\" ; cat x #\"", "burhan status ' ; cat x"):
            self.assertFalse(guard.plain_kit_command(cmd), cmd)


class OldLayout(OldRun):
    def test_an_old_run_keeps_its_sealed_file_in_place(self):
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.assertTrue((self.dir / "heldout.json").is_file())
        self.assertFalse((self.dir / ".burhan" / "vault").exists())
        self.assertNotIn("vault", self.state)
        self.dry()
        self.b("freeze", ok=True)
        self.assertIn("warn", self.b("seal", "dev.json", ok=True).stdout)


if __name__ == "__main__":
    unittest.main()
