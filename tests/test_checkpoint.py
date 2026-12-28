"""Checkpoints: what they hold, what restoring cannot undo, and what is said after a command was killed."""
import json
import os
import shutil
import signal
import subprocess
import sys
import time

from helpers import ROOT
from schema2 import NewRun, OldRun

from burhan import checkpoint, core, integrity
from test_integrity import kill_all

KILL = getattr(signal, "SIGKILL", signal.SIGTERM)     # Windows ends a process at once with either

BURHAN = [sys.executable, str(ROOT / "scripts" / "burhan")]
LONG = ("import sys, time\nif len(sys.argv) > 1: sys.exit()\nopen('results.json', 'w').write('{\"a\": 1')\n"
        "print('half', flush=True)\ntime.sleep(30)\n")


class Base(NewRun):
    def fails(self, *args, says):
        r = self.b(*args, ok=False)
        self.assertIn(says, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def edit(self, name, old, new):
        p = self.dir / name
        self.assertIn(old, p.read_text())
        p.write_text(p.read_text().replace(old, new))

    def says(self, words, *args):
        r = self.b(*args, ok=True)
        self.assertIn(words, r.stdout)
        return r.stdout

    def errors(self):
        return "\n".join(integrity.run_checks(self.run_object())[0])

    def ready(self):
        """A run whose next step is the first evaluation."""
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.dry()
        self.b("freeze", ok=True)

    def folder(self, name):
        return self.dir / ".burhan" / "checkpoints" / name

    def events(self):
        return [json.loads(line) for line in (self.dir / ".burhan" / "log.jsonl").read_text().splitlines()]


class Saving(Base):
    def test_it_holds_plain_copies_of_the_runs_own_files_and_lists_the_rest(self):
        self.to_verdicts()
        self.claim()
        (self.dir / "weights.bin").write_bytes(b"x" * 100)
        self.says("saved in .burhan/checkpoints/", "checkpoint", "--note", "before the talk")
        entry = self.state["checkpoints"][-1]
        here = self.folder(entry["id"])
        m = json.loads((here / "manifest.json").read_text())
        self.assertEqual((m["note"], entry["manifest_sha"]), ("before the talk", core.sha256(here / "manifest.json")))
        self.assertEqual(set(m["files"]), {"card.md", "claim.md", "evidence.json", "novelty.md", "evaluate.py"})
        for name, f in m["files"].items():
            self.assertEqual((here / "files" / name).read_bytes(), (self.dir / name).read_bytes())
            self.assertEqual(f["sha"], core.sha256(self.dir / name))
        for name in ("state.json", "log.jsonl"):
            self.assertEqual(m["record"][name], core.sha256(here / name))
        self.assertEqual(m["not_saved"]["weights.bin"], {"sha": core.sha256(self.dir / "weights.bin"), "bytes": 100})
        self.assertEqual(m["sealed"], self.state["sealed"])
        self.says("before the talk", "checkpoint", "--list")

    def test_no_checkpoint_holds_the_sealed_data(self):
        self.ready()
        self.b("checkpoint", ok=True)
        self.b("eval", ok=True)     # it lies open now, and is still not copied
        self.b("checkpoint", ok=True)
        want = self.state["sealed"]["heldout.json"]
        for p in (self.dir / ".burhan" / "checkpoints").rglob("*"):
            self.assertFalse(p.is_file() and core.sha256(p) == want, p)

    def test_a_file_that_is_sealed_after_the_checkpoint_shows_and_recover_removes_its_copy(self):
        self.start()
        self.edit("card.md", "- evaluate.py", "- evaluate.py\n- answers.key")       # a name that does not look like data
        (self.dir / "answers.key").write_text("42")
        self.b("checkpoint", ok=True)
        self.edit("card.md", "\n- answers.key", "")
        self.b("seal", "answers.key", ok=True)
        self.assertIn("checkpoint CP1 holds a readable copy of the sealed data answers.key", self.errors())
        self.fails("restore", "CP1", says="answers.key is sealed data now")
        self.says("answers.key in checkpoint CP1 was a readable copy", "recover")
        self.assertFalse((self.folder("CP1") / "files" / "answers.key").exists())
        self.assertNotIn("readable copy", self.errors())
        self.b("restore", "CP1", ok=True)       # the rest of it still works
        self.assertFalse((self.dir / "answers.key").exists())

    def test_the_freeze_and_each_evaluation_make_one_when_something_changed(self):
        self.ready()
        self.assertEqual([(c["note"], c["auto"]) for c in self.state["checkpoints"]], [("before the freeze", True)])
        self.b("eval", ok=True)
        self.assertEqual(len(self.state["checkpoints"]), 1)     # the same files as before the freeze
        self.edit("claim.md", "Status: draft", "Status: draft\n\nWords.")
        self.b("eval", "--reason", "again", ok=True)
        self.assertEqual(self.state["checkpoints"][-1]["note"], "before evaluation #2")

    def test_a_checkpoint_that_cannot_be_written_stops_no_evaluation(self):
        self.ready()
        self.edit("claim.md", "Status: draft", "Status: draft\n\nWords.")
        shutil.rmtree(self.folder(""))
        self.folder("").write_text("a file where the folder belongs")
        self.assertIn("no checkpoint was made", self.b("eval", ok=True).stderr)
        self.fails("checkpoint", says="no checkpoint was made")

    def test_an_automatic_one_does_not_read_through_big_data(self):
        self.start()
        run = self.run_object()
        (self.dir / "big.bin").write_bytes(b"0" * 1000)
        limit, checkpoint.HASH_LIMIT = checkpoint.HASH_LIMIT, 900
        try:
            entry = checkpoint.make(run, "x", auto=True)
        finally:
            checkpoint.HASH_LIMIT = limit
        self.assertEqual(checkpoint._manifest(run, entry)["not_saved"]["big.bin"], {"sha": None, "bytes": 1000})
        by_hand = checkpoint.make(run, "x")
        self.assertIsNotNone(checkpoint._manifest(run, by_hand)["not_saved"]["big.bin"]["sha"])


class Restoring(Base):
    def test_the_files_come_back_and_a_second_restore_undoes_it(self):
        self.to_verdicts()
        self.b("checkpoint", ok=True)
        os.chmod(self.dir / "evaluate.py", 0o755)
        mode = (self.dir / "evaluate.py").stat().st_mode
        first = (self.dir / "claim.md").read_text()
        (self.dir / "claim.md").write_text("Status: draft\nother words\n")
        name = self.state["checkpoints"][-1]["id"]
        self.says("Put back as at " + name, "restore", name)
        self.assertEqual((self.dir / "claim.md").read_text(), first)
        self.assertEqual((self.dir / "evaluate.py").stat().st_mode, mode)      # untouched: it had not changed
        last = self.events()[-1]
        self.assertEqual((last["event"], last["checkpoint"], last["files"]), ("restored", name, ["claim.md"]))
        self.b("restore", last["undo"], ok=True)
        self.assertEqual((self.dir / "claim.md").read_text(), "Status: draft\nother words\n")
        self.assertEqual(self.errors().count("log"), 0)

    def test_sealed_data_that_was_opened_stays_opened(self):
        """Restore to before the evaluation, then try to evaluate as if for the first time."""
        self.ready()
        self.b("checkpoint", ok=True)
        before = self.state["checkpoints"][-1]["id"]
        self.b("eval", ok=True)
        self.edit("evaluate.py", "print('done')", "print('tuned')")
        kept = self.state
        self.b("restore", before, ok=True)
        for field in ("evals", "unsealed", "sealed", "freeze"):
            self.assertEqual(self.state[field], kept[field])
        self.fails("eval", says="the sealed data was already opened by evaluation #1")
        self.fails("seal", "heldout.json", says="an evaluation has already run")
        self.b("eval", "--reason", "again", ok=True)
        self.assertIn("evaluation rerun #2: again", self.state["deviations"][-1]["text"])

    def test_a_failed_test_does_not_vanish(self):
        self.to_verdicts()
        first = self.state["checkpoints"][0]["id"]      # from before the freeze: no verdict existed
        kept, lines = self.state, self.events()
        (self.dir / "claim.md").write_text("Status: draft\n")
        self.b("restore", first, ok=True)
        for field in ("verdicts", "evals", "deviations", "unsealed"):
            self.assertEqual(self.state.get(field), kept.get(field), field)
        self.assertEqual(self.events()[:len(lines)], lines)     # the log only grows
        self.assertIn("failed test M1 is not reported", self.errors())

    def test_reviews_verifications_and_children_since_then_stay(self):
        self.to_verdicts()
        self.b("checkpoint", ok=True)
        name = self.state["checkpoints"][-1]["id"]
        self.claim()
        self.verify()
        self.b("child", "start", "Does the noise grow after the first hour?", ok=True)
        (self.dir / "child_runs" / "Q1" / "card.md").write_text("a child's card\n")
        self.edit_state(reviews=[{"gate": "claim", "by": "Amina", "decision": "reject"}])
        kept = self.state
        self.b("restore", name, ok=True)
        for field in ("verification", "children", "tree", "reviews", "promotions"):
            self.assertEqual(self.state[field], kept[field], field)
        self.assertEqual((self.dir / "child_runs" / "Q1" / "card.md").read_text(), "a child's card\n")
        self.assertIn("child question Q1 is still open", self.errors())
        self.assertIn("the verification by v is stale", self.errors())

    def test_a_verdict_that_rests_on_what_was_put_back_is_stale(self):
        self.to_verdicts()
        first = self.state["checkpoints"][0]["id"]
        self.says("Stale now: verdict K1, verdict M1, verdict P1, verdict S1", "restore", first)     # the ledger was empty then
        self.assertIn("verdict S1 is stale", self.errors())

    def test_a_frozen_file_that_changes_back_is_a_deviation_and_needs_a_new_evaluation(self):
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.b("checkpoint", ok=True)
        self.edit("card.md", "at least 10% below A", "at least 20% below A")
        self.edit("card.md", "- P1: the gain is under 50%", "- P1: the gain is under 50%\n- P2: the gain is above 1%")
        self.dry()
        self.b("freeze", ok=True)
        self.b("eval", ok=True)
        self.says("D1 logged: card.md was frozen and is changed by this", "restore", "CP1")
        self.assertIn("restored card.md as at checkpoint CP1", self.state["deviations"][0]["text"])
        self.assertTrue(self.state["deviations"][0]["after_eval"])
        self.assertIn("card.md was amended", self.errors())
        self.fails("eval", "--reason", "again", says="test P2 was on the frozen card")     # a frozen test cannot be restored away
        self.assertIn("P2", self.state["freeze"]["tests"])

    def test_an_edited_checkpoint_is_refused(self):
        self.to_verdicts()
        self.b("checkpoint", ok=True)
        name = self.state["checkpoints"][-1]["id"]
        (self.dir / "claim.md").write_text("Status: draft\n")
        for part in ("files/claim.md", "manifest.json", "log.jsonl"):
            p = self.folder(name) / part
            whole = p.read_bytes()
            p.write_bytes(whole.replace(b"a", b"b", 1))
            self.fails("restore", name, says="was changed")
            p.unlink()
            self.fails("restore", name, says="missing or was changed")
            p.write_bytes(whole)
        self.assertEqual((self.dir / "claim.md").read_text(), "Status: draft\n")
        self.assertEqual(self.b("restore", "CP99").returncode, 1)
        self.b("restore", name, ok=True)

    def test_a_shortened_log_is_refused_even_when_the_state_agrees(self):
        self.to_verdicts()
        self.b("checkpoint", ok=True)
        name, log = self.state["checkpoints"][-1]["id"], self.dir / ".burhan" / "log.jsonl"
        whole = log.read_bytes().splitlines(keepends=True)
        (self.dir / "claim.md").write_text("Status: draft\n")
        log.write_bytes(b"".join(whole[:-1]))       # delete what came after the checkpoint
        self.fails("restore", name, says="log was cut")
        log.write_bytes(b"".join(whole[:5]))        # and with a state that was changed to fit
        self.edit_state(log={"head": core._line_sha(whole[4].rstrip(b"\n")), "lines": 5})
        self.assertEqual(core.log_problems(self.run_object()), [])
        self.fails("restore", name, says="no longer begins with the lines that %s saved" % name)
        self.assertIn("no longer begins with the lines", self.errors())

    def test_an_older_state_and_log_put_back_by_hand_show(self):
        self.ready()
        self.b("checkpoint", ok=True)
        name = self.state["checkpoints"][-1]["id"]
        self.b("eval", ok=True)
        for part in ("state.json", "log.jsonl"):
            shutil.copyfile(self.folder(name) / part, self.dir / ".burhan" / part)
        self.assertEqual(core.log_problems(self.run_object()), [])      # the older pair fits together
        self.assertIn(".burhan holds checkpoint %s, evaluation #1, and the run state does not know it" % name, self.errors())

    def test_it_waits_for_an_evaluation_and_a_rehearsal(self):
        self.ready()
        self.b("checkpoint", ok=True)
        name = self.state["checkpoints"][-1]["id"]
        self.edit("evaluate.py", "print('done')", "import time; time.sleep(3)")
        self.b("amend", "evaluate.py", "--reason", "x", ok=True)
        p = subprocess.Popen([*BURHAN, "eval"], cwd=self.dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            if self.state["evals"]:
                break
            time.sleep(0.05)
        self.fails("restore", name, says="evaluation #1 is still running")
        self.assertIn("still running", self.b("recover", ok=True).stdout)
        p.wait(30)
        self.says("Put back", "restore", name)

    def test_a_link_out_of_the_run_is_not_written_through(self):
        self.ready()
        self.b("checkpoint", ok=True)
        outside = self.dir.parent / (self.dir.name + "_outside.md")
        outside.write_text("mine")
        self.addCleanup(outside.unlink)
        (self.dir / "claim.md").unlink()
        (self.dir / "claim.md").symlink_to(outside)
        self.fails("restore", self.state["checkpoints"][-1]["id"], says="claim.md now points out of the run folder")
        self.assertEqual(outside.read_text(), "mine")

    def test_an_older_run_keeps_sealed_data_in_place_and_it_is_not_copied(self):
        old = OldRun("b")
        old.dir, old.tmp = self.dir, self.tmp
        old.start()
        (self.dir / "answers.key").write_text("42")
        old.b("seal", "answers.key", ok=True)
        self.edit("card.md", "- evaluate.py", "- evaluate.py\n- answers.key")
        old.b("checkpoint", ok=True)
        self.assertTrue((self.dir / "answers.key").is_file())
        self.assertFalse((self.folder("CP1") / "files" / "answers.key").exists())

    def test_an_older_run_can_be_restored_too(self):
        old = OldRun("b")
        old.dir, old.tmp = self.dir, self.tmp
        old.start()
        old.b("checkpoint", ok=True)
        (self.dir / "claim.md").write_text("Status: draft\n")
        old.b("restore", "CP1", ok=True)
        self.assertIn("## Claim", (self.dir / "claim.md").read_text())


class AfterAKill(Base):
    def kill_during(self, *args, at):
        """Run a command in a process that is killed just before the call `at`, as in 'Run.log:2' for the second one."""
        name, _, n = at.partition(":")
        code = ("import os, signal, shutil, sys\nsys.path.insert(0, %r)\nfrom burhan import cli, core, checkpoint\n"
                "owner = {'Run': core.Run, 'checkpoint': checkpoint}[%r]\nold, left = getattr(owner, %r), [%d]\n"
                "def new(*a, **k):\n    left[0] -= 1\n    if not left[0]: os.kill(os.getpid(), %d)\n    return old(*a, **k)\n"
                "setattr(owner, %r, new)\nsys.argv = ['burhan', *%r]\ncli.main()\n"
                % (str(ROOT / "src"), name.split(".")[0], name.split(".")[1], int(n or 1), KILL, name.split(".")[1], list(args)))
        r = subprocess.run([sys.executable, "-c", code], cwd=self.dir, capture_output=True, text=True)
        self.assertEqual(abs(r.returncode), KILL, r.stdout + r.stderr)

    def test_nothing_is_reported_about_a_run_that_was_not_cut_short(self):
        self.to_verdicts()
        self.claim()
        self.verify()
        self.b("assume", "add", "x", ok=True)
        self.b("hypothesis", "add", "B beats A", ok=True)
        self.b("child", "start", "Does the noise grow after the first hour?", ok=True)
        self.b("checkpoint", ok=True)
        self.says("Nothing was cut short", "recover")

    def test_a_killed_evaluation(self):
        self.start()
        (self.dir / "evaluate.py").write_text(LONG)
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.dry()
        self.b("freeze", ok=True)
        time.sleep(1.1)     # file times have a resolution of one second here
        p = subprocess.Popen([*BURHAN, "eval"], cwd=self.dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        for _ in range(100):
            if self.state["evals"] and (self.dir / "results.json").is_file():
                break
            time.sleep(0.1)
        kill_all(p)
        p.wait()
        out = self.says("evaluation #1 began at", "recover")
        for words in ("was killed before it ended", "It stays on record", "no verdict can rest on it", "may be incomplete: results.json",
                      ".burhan/eval_1.txt", "Safe to do next: "):
            self.assertIn(words, out)
        self.assertNotIn("heldout.json", out)
        self.assertEqual([e["status"] for e in self.state["evals"]], ["interrupted"])
        self.b("restore", self.state["checkpoints"][0]["id"], ok=True)
        self.assertEqual([e["status"] for e in self.state["evals"]], ["interrupted"])
        self.fails("eval", says="already opened by evaluation #1")

    def test_a_command_killed_between_the_state_and_the_log(self):
        self.to_verdicts()
        self.kill_during("assume", "add", "the noise is flat", at="Run.log")
        self.assertEqual(self.state["assumptions"][0]["text"], "the noise is flat")
        self.says("recorded in the state, with no line in the log: assumption A1", "recover")
        self.assertEqual(self.events()[-1]["named"], ["assumption A1"])
        self.says("Nothing was cut short", "recover")
        self.assertEqual(core.log_problems(self.run_object()), [])

    def test_a_command_killed_between_the_log_and_the_state(self):
        self.ready()
        self.kill_during("amend", "evaluate.py", "--reason", "x", at="Run.save")
        self.assertEqual(self.state["deviations"], [])
        self.says("written to the log, and never to the state: deviation D1. That command did not take effect", "recover")
        self.b("amend", "evaluate.py", "--reason", "x", ok=True)
        self.assertEqual(self.state["deviations"][0]["id"], "D1")
        self.says("Nothing was cut short", "recover")

    def test_a_last_log_line_whose_hash_was_not_saved(self):
        self.ready()
        self.kill_during("assume", "add", "x", at="Run._write:2")       # the line is in the log, its hash is not in the state
        self.assertEqual(self.events()[-1]["event"], "assume")
        self.says("the last line of the log was written, and the state had not noted it yet", "recover")
        self.assertEqual(self.state["log"]["lines"], len(self.events()))

    def test_an_evaluation_killed_before_its_first_log_line(self):
        self.ready()
        self.kill_during("eval", at="Run.log:2")        # the first line says that the data was opened
        out = self.says("recorded in the state, with no line in the log: evaluation #1", "recover")
        self.assertIn("evaluation #1 began at", out)
        self.fails("eval", says="already opened by evaluation #1")

    def test_a_checkpoint_killed_anywhere_is_finished_or_cleared(self):
        self.ready()
        self.edit("claim.md", "Status: draft", "Status: draft\n\nWords.")
        self.kill_during("checkpoint", at="Run.save")
        self.says("a checkpoint was not finished, and its files were removed", "recover")
        self.assertEqual(len(self.state["checkpoints"]), 1)
        self.kill_during("checkpoint", at="Run.log")
        self.assertIn("checkpoint CP2 was complete but for its name", self.b("recover", ok=True).stdout)
        self.b("restore", "CP2", ok=True)
        self.says("Nothing was cut short", "recover")

    def test_a_restore_killed_halfway_can_be_finished_or_undone(self):
        for finish in (True, False):
            with self.subTest(finish=finish):
                self.tearDown()
                self.setUp()
                self.ready()
                self.b("checkpoint", ok=True)
                name = self.state["checkpoints"][-1]["id"]
                old = {n: (self.dir / n).read_text() for n in ("claim.md", "novelty.md")}
                new = {"claim.md": "Status: draft\nnew\n", "novelty.md": "new\n"}
                for n, text in new.items():
                    (self.dir / n).write_text(text)
                self.kill_during("restore", name, at="checkpoint._put:2")
                self.assertEqual([(self.dir / n).read_text() for n in old], [old["claim.md"], "new\n"])
                self.assertIn("restoring %s stopped halfway" % name, self.errors())
                self.says("restoring %s stopped halfway" % name, "recover")
                self.b("restore", name if finish else self.state["restoring"]["undo"], ok=True)
                self.assertEqual({n: (self.dir / n).read_text() for n in old}, old if finish else new)
                self.assertNotIn("stopped halfway", self.errors())
                if finish:      # the way back is still the files from before the first try
                    self.b("restore", self.events()[-1]["undo"], ok=True)
                    self.assertEqual({n: (self.dir / n).read_text() for n in new}, new)

    def test_a_child_whose_start_was_cut_short(self):
        self.ready()
        self.kill_during("child", "start", "Does the noise grow after the first hour?", at="Run.log")
        out = self.says("child question Q1 is on record, and its folder holds no run", "recover")
        self.assertIn("with no line in the log: child question Q1", out)
        self.b("child", "park", "Q1", "--reason", "never began", ok=True)
