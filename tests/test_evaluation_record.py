"""What an evaluation leaves behind may not be hidden: unjudged results, imported code, lost records, earlier answers."""
import json
import os
import shutil
import subprocess
import unittest

from helpers import CARD
from test_integrity import CARD_PY, Base

from burhan import core, integrity

BY_HAND = "no rule decided"
# the first evaluation goes against B, the next one for it
SCRIPT = ("import json, os, sys\nsrc = sys.argv[1] if len(sys.argv) > 1 else 'heldout.json'\nd = json.load(open(src))\n"
          "d['b'] = d['b'] if os.path.exists('results.json') else 2.6\n"
          "json.dump(d, open('results.json' if src == 'heldout.json' else 'results_dev.json', 'w'))\n")


class Record(Base):
    def text(self, name):
        return (self.dir / name).read_text(encoding="utf-8")

    def request(self):
        self.b("verify", "pack", ok=True)
        return self.text("verification_request.md")

    def warns(self):
        return "\n".join(l for l in self.b("check").stdout.splitlines() if l.startswith("warn"))

    def numbers(self):
        for key, how, what in (("E1", "--source", "results.json#a"), ("E2", "--source", "results.json#b"),
                               ("E3", "--expr", "100 * (1 - E2 / E1)"), ("T1", "--source", "results.json#ta"),
                               ("T2", "--source", "results.json#tb"), ("T3", "--expr", "100 * (T2 / T1 - 1)")):
            self.b("evidence", "add", key, how, what, ok=True)

    def write(self, name, text):
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


class NeverJudged(Record):
    LINE = "evaluation #1: finished and never judged (K1, M1, P1, S1)"

    def test_a_result_that_nobody_judged_is_reported_as_a_failure(self):
        self.frozen(script=SCRIPT)
        self.b("eval", ok=True)
        self.numbers()
        self.assertIn("E3     = -30", self.b("evidence", "show", ok=True).stdout)
        self.assertIn("never judged for K1, M1, P1, S1", self.b("eval", "--reason", "seed", ok=True).stdout)
        self.numbers()
        self.judge()
        self.assertIn("never judged for K1, M1, P1, S1", self.state["deviations"][0]["text"])
        self.claim(devs="D1: rerun with another seed.")
        self.fails("check", says="evaluation #1, which nobody judged, is not reported under 'What failed'")
        self.fails("promote", "claimed", says="evaluation #1, which nobody judged")
        self.assertIn(self.LINE, self.b("failures", ok=True).stdout)
        self.b("promote", "claimed", ok=True)
        self.b("check", ok=True)
        self.b("failures", ok=True)
        self.assertEqual(self.text("claim.md").count(self.LINE), 1)
        self.assertIn("evaluation #1 finished and was never judged for K1, M1, P1, S1 before the next one ran. Its output is in "
                      ".burhan/eval_1.txt", self.request())
        self.edit("claim.md", self.LINE, "")
        self.edit("claim.md", "M1: FAIL. runtime within 5%", "Nothing failed.")
        self.fails("check", says="it must report: M1, evaluation #1")

    def test_only_the_tests_without_a_verdict_are_named(self):
        self.to_verdicts()
        self.b("eval", "--reason", "again", ok=True)            # every test was judged on the first one
        self.assertNotIn("unjudged", self.state["evals"][0])
        self.b("verdict", "S1", "pass", "--evidence", "E3", ok=True)
        self.b("amend", "card.md", "--reason", "one more test", ok=True)
        self.edit("card.md", "- P1:", "- P2: the gain is above 1%\n- P1:")
        self.b("eval", "--reason", "once more", ok=True)
        self.assertEqual(self.state["evals"][1]["unjudged"], ["K1", "M1", "P1"])        # P2 was not asked of it

    def test_an_evaluation_that_crashed_could_not_be_judged(self):
        self.frozen(script="import json, os, sys\nagain = os.path.exists('results.json')\n"
                           "if len(sys.argv) < 2: json.dump({'a': 1}, open('results.json', 'w'))\n"
                           "sys.exit(len(sys.argv) < 2 and not again)\n")
        self.b("eval", ok=False)
        self.b("eval", "--reason", "the crash is mended", ok=True)
        self.assertNotIn("unjudged", self.state["evals"][0])


class DecidedWithoutARule(Record):
    def test_the_numbers_stand_beside_the_words(self):
        self.ready(card=self.card("- P1: the gain is under 50%", "- P1: the gain is under 50% {pass if E3 < 50}"))
        self.write("heldout.json", json.dumps({"a": 1.5, "b": 2.0, "ta": 10.0, "tb": 11.0}))
        self.b("seal", "heldout.json", ok=True)
        self.b("freeze", ok=True)
        self.b("eval", ok=True)
        self.numbers()
        out = self.b("verdict", "S1", "pass", "--evidence", "E3", ok=True).stdout       # against its own words
        self.assertIn("S1: PASS   (B error at least 10% below A)\n  on: E3 = -33.33. Does that meet the words above?", out)
        out = self.b("verdict", "P1", ok=True).stdout
        self.assertIn("  on: E3 = -33.33\n", out)
        self.claim()
        warned = self.warns()
        self.assertIn("no rule decided S1: somebody gave it PASS on E3 = -33.33. Compare that with its words: "
                      "B error at least 10% below A", warned)
        self.assertNotIn(BY_HAND + " P1", warned)
        section = self.request().split("## Decided without a rule: compare the words with the numbers")[1].split("##")[0]
        self.assertIn("- S1 was given PASS. Its words: B error at least 10% below A. Its numbers: E3 = -33.33", section)
        self.assertNotIn("P1", section)


class EarlierAnswers(Record):
    def setUp(self):
        super().setUp()
        self.to_verdicts()
        self.claim()

    def test_partly_lifts_nothing(self):
        self.verify("partly", text="PARTLY: the size does not hold.\n")
        with open(self.dir / "novelty.md", "a", encoding="utf-8") as f:
            f.write("| 11 | d | web | fresh | nothing found | open |\n")
        self.fails("gate", "g3", says="no independent verifier has confirmed the claim as it stands")
        for level in ("machine_checked", "independently_checked"):
            self.fails("promote", level, says="v only partly confirmed the claim as it stands")
        self.assertIn("Next: v only partly confirmed the claim as it stands", self.b("status", ok=True).stdout)
        self.verify(report="second.md", text="CONFIRMED by a second one.\n")
        self.fails("promote", "machine_checked", says="another verifier does not undo that")
        self.fails("gate", "g3", says="no independent verifier has confirmed")
        self.b("check", ok=True)            # 'claimed' may stand
        self.edit("claim.md", "One data set.", "One data set, and the size is uncertain.")
        self.verify(report="third.md", text="CONFIRMED: the smaller claim.\n")
        self.b("gate", "g3", ok=True)
        self.b("promote", "machine_checked", ok=True)

    def test_a_refutation_is_not_undone_by_asking_somebody_else(self):
        self.verify("refuted", text="REFUTED.\n")
        self.fails("check", says="the verifier refuted the claim")
        self.verify(report="second.md", text="CONFIRMED by a friend.\n")
        self.fails("check", says="the verifier refuted the claim")
        self.fails("promote", "machine_checked", says="v refuted the claim as it stands")
        day = self.state["verification"]["time"][:10]
        out = self.b("status", ok=True).stdout
        self.assertIn("earlier verification: refuted by v on %s, for the claim as it stands: report.md" % day, out)
        section = self.request().split("## Earlier verifications of this run")[1].split("##")[0]
        self.assertIn("- refuted by v on %s, for the claim as it stands: report.md" % day, section)
        self.edit("claim.md", "One data set.", "One data set only.")
        self.assertIn("refuted by v on %s, for an earlier text of the claim" % day, self.request())
        self.write("third.md", "CONFIRMED: the smaller claim.\n")
        self.b("verify", "record", "--by", "w", "--result", "confirmed", "--independent", "--report", "third.md", ok=True)
        self.b("check", ok=True)


class ImportedCode(Record):
    IMPORTS = "from metric import error\n"

    def with_helper(self):
        self.start()
        self.edit("evaluate.py", "import json, sys\n", "import json, sys\n" + self.IMPORTS)
        self.write("metric.py", "import pack.sub\n\ndef error(x):\n    return x\n")
        self.write("pack/__init__.py", "from . import near\n")
        self.write("pack/near.py", "")
        self.write("pack/sub.py", "import os\n")
        self.write("unused.py", "")
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.dry()

    IMPORTED = ["metric.py", "pack/__init__.py", "pack/near.py", "pack/sub.py"]

    def test_what_a_frozen_file_imports_is_frozen_too(self):
        self.with_helper()
        out = self.b("freeze", ok=True).stdout
        self.assertIn("Frozen too, because a frozen file imports it: ", out)
        self.assertEqual(sorted(self.state["freeze"]["files"]), ["card.md", "evaluate.py", *self.IMPORTED])
        self.write("metric.py", "def error(x):\n    return x / 2\n")
        self.fails("eval", says="frozen file changed since freeze: metric.py")
        self.fails("check", says="frozen file changed after freeze with no amend: metric.py")
        r = self.hook("pre-tool", tool_name="Edit", tool_input={"file_path": str(self.dir / "pack" / "sub.py")})
        self.assertIn("frozen", r.stdout)

    def test_a_rehearsal_is_of_the_imported_code_as_well(self):
        self.with_helper()
        self.write("pack/near.py", "x = 1\n")
        self.fails("freeze", says="no clean rehearsal of the evaluation as it now stands")
        self.dry()
        self.b("freeze", ok=True)

    def test_an_amended_file_brings_its_new_imports_along(self):
        self.frozen()
        self.b("amend", "evaluate.py", "--reason", "a shared helper", ok=True)
        self.write("late.py", "")
        self.edit("evaluate.py", "import json, sys\n", "import json, sys\nimport late\n")
        self.assertIn("Frozen too from now on: late.py", self.b("eval", ok=True).stdout)
        self.assertIn("late.py", self.state["evals"][0]["frozen"])

    def test_every_way_to_import_a_file_of_the_run(self):
        for name, text in {"code/run.py": "import near\nfrom lib import tool, VALUE\nfrom deep.down.here import f\nimport json, numpy\n",
                           "code/near.py": "def f():\n    from lib.lazy import x\n", "code/lib/__init__.py": "from .inner import y\n",
                           "code/lib/tool.py": "from .. import top\n", "code/lib/lazy.py": "", "code/lib/inner.py": "",
                           "code/top.py": "", "deep/down/here.py": "import near  # again\n", "code/broken.py": "def (",
                           "code/lone.py": ""}.items():
            self.write(name, text)
        self.assertEqual(sorted(core.with_imports(self.dir, ["code/run.py", "code/broken.py", "gone.py", "notes.txt"])), sorted([
            "code/run.py", "code/broken.py", "gone.py", "notes.txt", "code/near.py", "code/lib/__init__.py", "code/lib/tool.py",
            "code/lib/lazy.py", "code/lib/inner.py", "code/top.py", "deep/down/here.py"]))

    def test_a_link_out_of_the_run_is_not_followed(self):
        outside = self.dir.parent / (self.dir.name + "_outside.py")
        outside.write_text("x = 1\n", encoding="utf-8")
        self.addCleanup(outside.unlink)
        self.write("run.py", "import linked\n")
        try:
            (self.dir / "linked.py").symlink_to(outside)
        except OSError:
            self.skipTest("this system makes no links")
        self.assertEqual(core.with_imports(self.dir, ["run.py"]), ["run.py"])

    def test_other_code_that_changed_since_the_freeze_is_recorded(self):
        self.start()
        self.write("settings.toml", "scale = 1\n")
        self.write("same.yaml", "x: 1\n")
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.dry()
        self.b("freeze", ok=True)
        self.write("settings.toml", "scale = 2\n")
        self.write("plugin.R", "x <- 1\n")
        self.write("notes.txt", "not code\n")
        out = self.b("eval", ok=True).stdout
        self.assertIn("Not frozen, and changed or new since the freeze: plugin.R, settings.toml.", out)
        self.assertEqual(self.state["evals"][0]["other_code"], ["plugin.R", "settings.toml"])
        self.assertIn('"other_code":["plugin.R","settings.toml"]', self.text(".burhan/eval_1.json"))
        self.assertIn("not frozen, and changed or new since the freeze: plugin.R, settings.toml. Find out", self.request())


class HeldOutData(Record):
    def unread(self, card=CARD, script=None, sealed="heldout.json"):
        """What the freeze says about a command and a script like these, or nothing."""
        self.start()
        self.write("card.md", card)
        self.edit("evaluate.py", "'heldout.json'", "'dev.json'")
        if script:
            self.write("evaluate.py", script)
        self.gates()
        self.b("seal", sealed, ok=True)
        out = self.b("freeze", "--no-dry", "a toy", ok=True).stdout
        return "".join(l for l in out.splitlines() if l.startswith("Note:"))

    def test_nothing_that_names_the_data_is_pointed_out(self):
        self.assertIn("neither the command nor a frozen file names heldout.json", self.unread())
        self.b("eval", ok=True)
        self.assertIn("nothing shows that the evaluation reads the held-out data", self.warns())
        self.assertIn("nothing shows that the evaluation reads the held-out data: neither", self.request())

    def test_the_command_that_ran_without_the_data_is_pointed_out_by_check_too(self):
        self.ready(card=self.card("%s evaluate.py\n" % CARD_PY, "%s evaluate.py dev.json\n" % CARD_PY))
        self.assertIn("nothing shows that the evaluation reads the held-out data", self.b("freeze", ok=True).stdout)
        self.b("eval", ok=True)
        self.assertIn("the same command also ran cleanly in the rehearsal", self.warns())

    def test_a_name_in_the_command_in_the_script_or_of_the_folder_is_enough(self):
        to = lambda words: self.card("%s evaluate.py\n" % CARD_PY, "%s evaluate.py %s\n" % (CARD_PY, words))
        whole, folder = "heldout.json", "data/held/a.json"
        for sealed, words, script, quiet in ((whole, "heldout.json", None, True), (whole, "", "open('heldout.json')\n", True),
                                             (whole, "", "open('not-heldout.json')\n", False), (folder, "--data data/held", "", True),
                                             (folder, "data/held/", "", True), (folder, "data/held/dev.json", "", False),
                                             (folder, "", "p = Path('data') / 'held'\n", True), (folder, "", "held = 3\n", False),
                                             (folder, "", "for f in glob('data/held/*.json'): pass\n", True)):
            with self.subTest(sealed=sealed, words=words, script=script):
                self.tearDown()
                self.setUp()
                self.write(folder, "{}")
                self.assertEqual(self.unread(to(words), script or None, sealed) == "", quiet)


class ChangedWhileItRan(Record):
    WORDS = "written by nothing in the frozen files, as far as the kit can see"

    def test_a_file_that_no_frozen_file_names_is_marked(self):
        self.frozen(script="import json, sys\nif len(sys.argv) < 2:\n"
                           "    json.dump({'a': 2.0}, open('results.json', 'w'))\n"
                           "    json.dump({'x': 99.5}, open('no' + 'tes.json', 'w'))\n")      # as another program would
        out = self.b("eval", ok=True).stdout
        self.assertIn("Changed while it ran: notes.json, results.json", out)
        self.assertNotIn("It wrote", out)
        self.assertIn("Named by no frozen file, nor by the command: notes.json.", out)
        self.assertEqual(self.state["evals"][0]["unnamed"], ["notes.json"])
        self.b("evidence", "add", "N1", "--source", "notes.json#x", ok=True)
        self.b("evidence", "add", "N2", "--expr", "N1 / 2", ok=True)
        self.b("evidence", "add", "E1", "--source", "results.json#a", ok=True)
        self.claim(number="{{N1}} and {{N2}} and {{E1}}")
        page = self.b("render", ok=True) and self.text("claim.rendered.md")
        self.assertIn("99.5 (%s)" % self.WORDS, page)
        self.assertIn("| N2 | 49.75 | computed: N1 / 2 | %s |" % self.WORDS, page)
        self.assertRegex(page, r"\| E1 \| 2 \|.*\| evaluation 1 \|")
        warned = self.warns()
        self.assertIn("N1 reads notes.json, which changed while the evaluation ran and is named by no frozen file", warned)
        self.assertNotIn("E1 reads", warned)
        self.assertIn("named by no frozen file, nor by the command: notes.json. Find out what wrote it.", self.request())


class LostRecord(Record):
    def older(self):
        """A run whose record was put back to before its evaluation."""
        self.frozen()
        kept = {n: (self.dir / ".burhan" / n).read_bytes() for n in ("state.json", "log.jsonl")}
        self.b("eval", ok=True)
        for n in ("manifest", "log"):       # git stash -u takes these too
            (self.dir / self.state["evals"][0][n]).unlink()
        return kept

    def test_an_older_state_does_not_make_the_next_evaluation_the_first(self):
        kept = self.older()
        newer = {n: (self.dir / ".burhan" / n).read_bytes() for n in kept}
        for n, data in kept.items():
            (self.dir / ".burhan" / n).write_bytes(data)
        for args in (["eval"], ["status"], ["check"], ["seal", "dev.json"]):
            r = self.fails(*args, says="evaluation #1 (started ")
            self.assertIn("git stash pop", r.stderr)
        self.assertIn("evaluation #1 (started ", "\n".join(integrity.run_checks(core.Run(self.dir))[0]))     # the hooks read this
        for n, data in newer.items():
            (self.dir / ".burhan" / n).write_bytes(data)
        self.b("status", ok=True)
        self.fails("eval", says="already opened by evaluation #1")

    def test_a_state_that_is_gone_does_not_make_room_for_a_new_run(self):
        self.older()
        (self.dir / ".burhan" / "state.json").unlink()
        self.fails("status", says="evaluation #1 (started ")
        self.fails("init", says="start a new run in another folder")

    def test_a_copy_without_the_vault_still_opens(self):
        self.to_verdicts()
        self.claim()
        shutil.rmtree(self.dir / ".burhan" / "vault")
        self.b("status", ok=True)
        self.assertIn("evaluations run: 1", self.b("status", ok=True).stdout)

    @unittest.skipUnless(shutil.which("git") and os.name == "posix", "needs git")
    def test_git_stash_is_noticed_and_git_stash_pop_mends_it(self):
        self.start()
        self.edit("card.md", "%s evaluate.py\n" % CARD_PY, "%s evaluate.py\n" % CARD_PY)
        self.gates()
        self.b("freeze", "--no-sealed", "a toy", "--no-dry", "a toy", ok=True)

        def git(*a):
            r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *a], cwd=self.dir,
                               env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull}, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        git("init", "-q")
        git("add", "card.md")
        git("commit", "-qm", "the card")
        self.b("eval", ok=True)
        git("stash", "-u")
        self.fails("status", says="evaluation #1 (started ")
        git("stash", "pop")
        self.assertIn("evaluations run: 1", self.b("status", ok=True).stdout)


class Logs(Record):
    def test_no_log_has_a_name_that_git_often_ignores(self):
        self.frozen()
        self.b("eval", ok=True)
        self.assertEqual([self.state["dry"][0]["log"], self.state["evals"][0]["log"]], [".burhan/dry_1.txt", ".burhan/eval_1.txt"])
        self.assertIn("done", self.text(".burhan/dry_1.txt") + self.text(".burhan/eval_1.txt"))
        self.assertEqual(list((self.dir / ".burhan").glob("*.log")), [])


class BadNewsFirst(Record):
    def test_a_fired_kill_test_is_a_warning_and_opens_the_request(self):
        self.to_verdicts()
        self.claim()
        self.assertNotIn("kill test", self.warns())
        self.b("verdict", "K1", "fail", "--evidence", "E1", "--reason", "read again", ok=True)
        self.claim(devs="D1: K1 was read again.")
        self.b("failures", ok=True)
        self.assertIn("the run's own kill test K1 failed", self.warns())
        first = self.request().split("\n")[2]
        self.assertTrue(first.startswith("**The run's own kill test K1 failed: we are wrong if B is worse than A**"), first)

    def test_an_assumption_resolved_by_a_phrase_is_shown_with_it(self):
        self.to_verdicts()
        for text in ("the samples are independent", "the clock is right", "the noise is flat"):
            self.b("assume", "add", text, ok=True)
        self.b("assume", "resolve", "A1", "--how", "sourced", "--evidence", "common knowledge", ok=True)
        self.b("assume", "resolve", "A2", "--how", "dropped", "--evidence", "not used", ok=True)
        section = self.request().split("## Assumptions marked as sourced or dropped")[1].split("\n## ")[0]
        self.assertIn("- A1 (sourced): the samples are independent. Evidence: common knowledge", section)
        self.assertIn("- A2 (dropped): the clock is right. Evidence: not used", section)
        self.assertNotIn("A3", section)


class LastGate(Record):
    def test_status_names_each_step_and_no_level_is_reached_without_g3(self):
        self.to_verdicts()
        self.claim()
        self.verify()
        self.fails("promote", "machine_checked", says="gate G3 has not passed")
        self.fails("promote", "independently_checked", says="gate G3 has not passed")
        self.assertIn("Next: search for prior work again, log it in novelty.md, then burhan gate g3", self.b("status", ok=True).stdout)
        self.g3()
        self.assertIn("Next: burhan promote machine_checked", self.b("status", ok=True).stdout)
        self.b("promote", "machine_checked", ok=True)
        self.assertIn("Next: hand off", self.b("status", ok=True).stdout)

    def test_a_status_raised_before_this_rule_can_still_pass_the_gate(self):
        self.to_verdicts()
        self.claim()
        self.verify()
        self.g3()
        self.b("promote", "machine_checked", ok=True)
        self.set_state(lambda st: st["gates"].pop("g3"))
        self.fails("check", says="gate G3 has not passed")
        self.b("gate", "g3", ok=True)
        self.b("check", ok=True)


class RunsOf020(Record):
    def test_a_run_of_version_0_2_0_opens_and_goes_on(self):
        self.to_verdicts()
        self.claim()

        def old(st):
            for record, name in ((st["evals"][0], "eval_1"), (st["dry"][0], "dry_1")):
                (self.dir / record["log"]).rename(self.dir / ".burhan" / (name + ".log"))
                record["log"] = ".burhan/%s.log" % name
            integrity._write_manifest(core.Run(self.dir), st["evals"][0])
            for v in st["verdicts"].values():
                v["rests_on"]["the evaluation"] = integrity._eval_id(st["evals"][0])
        self.set_state(old)
        kept = json.loads(self.text(".burhan/manifest_freeze.json"))
        self.write(".burhan/manifest_freeze.json", json.dumps([{k: m[k] for k in ("file", "bytes", "modified")} for m in kept]))
        (self.dir / ".burhan" / "vault" / "evaluations").unlink()
        self.b("check", ok=True)
        self.write("new.py", "")
        self.request()
        self.b("eval", "--reason", "again", ok=True)
        self.assertNotIn("other_code", self.state["evals"][1])      # that freeze kept no hashes to compare
        self.assertEqual(self.state["evals"][1]["log"], ".burhan/eval_2.txt")
        self.judge()
        self.claim(devs="D1: again.")
        self.b("check", ok=True)


if __name__ == "__main__":
    unittest.main()
