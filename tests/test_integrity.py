"""A claim may not outlive its evidence: the log chain, the frozen evaluation, stale records, status proof."""
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

from helpers import CARD, ROOT, RunCase
from burhan import core, integrity

PY = sys.executable
CARD_PY = shlex.quote(PY)       # as a card writes it: a Windows path holds backslashes


def kill_all(process):
    """End a process and everything it started, without warning."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        os.killpg(process.pid, signal.SIGKILL)


class Base(RunCase):
    def ready(self, card=CARD, script=None):
        """A run that is one command away from the freeze."""
        self.start()
        (self.dir / "card.md").write_text(card)
        if script:
            (self.dir / "evaluate.py").write_text(script)
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.dry()

    def frozen(self, **kw):
        self.ready(**kw)
        self.b("freeze", ok=True)

    def card(self, old, new):
        self.assertIn(old, CARD)
        return CARD.replace(old, new)

    def fails(self, *args, says):
        r = self.b(*args, ok=False)
        self.assertIn(says, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r

    def edit(self, name, old, new):
        p = self.dir / name
        self.assertIn(old, p.read_text())
        p.write_text(p.read_text().replace(old, new))

    def set_state(self, change):
        p = self.dir / ".burhan" / "state.json"
        st = json.loads(p.read_text())
        change(st)
        p.write_text(json.dumps(st))

    def make_legacy(self):
        def old(st):
            for k in ("schema", "log", "promotions", "pack"):
                st.pop(k, None)
            for e in st["evals"]:
                for k in ("status", "started", "frozen", "sealed", "outputs", "manifest", "manifest_sha"):
                    e.pop(k, None)
            for v in st["verdicts"].values():
                v.pop("rests_on", None)
            for f in (st.get("freeze") or {}).get("files", {}).values():
                f.pop("first_sha", None)
            st["freeze"].pop("command", None)
        self.set_state(old)
        log = self.dir / ".burhan" / "log.jsonl"
        lines = [{k: v for k, v in json.loads(l).items() if k != "prev"} for l in log.read_text().splitlines()]
        log.write_text("".join(json.dumps(l) + "\n" for l in lines))
        self.edit("card.md", "## Evaluation command\n%s evaluate.py\n\n" % CARD_PY, "")
        self.set_state(lambda st: st["freeze"]["files"]["card.md"].update(sha=core.sha256(self.dir / "card.md")))


class LogChain(Base):
    def setUp(self):
        super().setUp()
        self.to_verdicts()
        self.claim()
        self.b("check", ok=True)
        self.log = self.dir / ".burhan" / "log.jsonl"
        self.lines = self.log.read_text().splitlines()

    def broken(self, lines, says):
        self.log.write_text("".join(l + "\n" for l in lines))
        self.fails("check", says=says)

    def test_every_line_carries_the_hash_of_the_line_before(self):
        self.assertEqual(json.loads(self.lines[0])["prev"], "")
        for a, b in zip(self.lines, self.lines[1:]):
            self.assertEqual(json.loads(b)["prev"], core._line_sha(a.encode()))
        self.assertEqual(self.state["log"], {"head": core._line_sha(self.lines[-1].encode()), "lines": len(self.lines)})

    def test_an_edited_line_shows(self):
        self.broken([l.replace('"critic"', '"someone"') for l in self.lines], "log was changed")

    def test_a_deleted_line_shows(self):
        self.broken(self.lines[:3] + self.lines[4:], "log was cut")
        self.b("assume", "add", "x", ok=True)       # writing on does not heal it
        self.fails("check", says="log was cut")

    def test_moved_lines_show(self):
        self.broken([*self.lines[:2], self.lines[3], self.lines[2], *self.lines[4:]], "log was changed")

    def test_a_cut_log_shows_even_after_more_commands(self):
        self.broken(self.lines[:-1], "log was cut")
        self.b("assume", "add", "x", ok=True)
        self.fails("check", says="log was cut")
        with open(self.log, "a") as f:
            f.write(self.lines[-1] + "\n")          # filling the count does not help either
        self.fails("check", says="log was changed")

    def test_the_last_line_edited_shows(self):
        self.broken(self.lines[:-1] + [self.lines[-1].replace("claimed", "draft")], "log was changed")

    def test_a_deleted_log_shows(self):
        self.log.unlink()
        self.fails("check", says="log was cut")

    def test_lines_added_by_hand_show(self):
        self.broken(self.lines + ['{"event": "gate", "gate": "g3", "result": "pass"}'], "log was changed")

    def test_a_writer_that_died_between_log_and_state_leaves_a_valid_run(self):
        before = self.state["log"]
        self.b("assume", "add", "kept", ok=True)
        self.set_state(lambda st: st.update(log=before, assumptions=[]))
        self.b("check", ok=True)
        self.b("source", "add", "https://example.org/a", ok=True)
        self.b("check", ok=True)

    def test_an_older_log_starts_its_chain_where_it_is(self):
        self.make_legacy()
        self.assertNotIn('"prev"', self.log.read_text())
        self.b("check", ok=True)
        self.b("source", "add", "https://example.org/a", ok=True)
        self.b("source", "add", "https://example.org/b", ok=True)
        self.b("check", ok=True)
        self.edit(".burhan/log.jsonl", '"critic"', '"someone"')     # the old part is covered too
        self.fails("check", says="log was changed")


class Evaluation(Base):
    def test_the_card_must_hold_a_command_that_runs_a_frozen_file(self):
        self.ready()
        line = "%s evaluate.py\n\n## Given" % CARD_PY
        for cmd, says in (("echo evaluate.py", "must run a frozen file"),
                          ("%s my_evaluate.py" % CARD_PY, "must run a frozen file"),
                          ("%s my_evaluate.py evaluate.py" % CARD_PY, "must run a frozen file"),
                          ("%s -c 1 evaluate.py" % CARD_PY, "must run a frozen file"),
                          ("pyhton-not-there evaluate.py", "command not found"),
                          ("%s evaluate.py > out.txt" % CARD_PY, "without a shell"),
                          ("%s evaluate.py\n%s other.py" % (CARD_PY, CARD_PY), "one command on one line"),
                          ("none", "needs an evaluation command"),
                          ("TODO", "still says TODO"), ("", "missing or empty")):
            (self.dir / "my_evaluate.py").write_text("print(1)\n")
            (self.dir / "card.md").write_text(self.card(line, cmd + "\n\n## Given"))
            self.fails("freeze", says=says)
        (self.dir / "card.md").write_text(self.card(line, "```\n%s \\\n  evaluate.py\n```\n\n## Given" % CARD_PY))
        self.b("freeze", ok=True)
        self.assertEqual(self.state["freeze"]["command"], [PY, "evaluate.py"])

    def test_only_the_frozen_command_counts(self):
        self.frozen()
        for cmd in (["echo", "evaluate.py"], [PY, "evaluate.py", "dev.json"], [PY, "./evaluate.py"], [PY]):
            self.fails("eval", "--", *cmd, says="only that command counts")
        self.assertEqual(self.state["evals"], [])
        self.b("eval", ok=True)
        self.assertEqual(self.state["evals"][0]["cmd"], [PY, "evaluate.py"])

    def test_frozen_files_stay_inside_the_run_folder(self):
        outside = self.dir.parent / ("outside-%s.py" % self.dir.name)
        outside.write_text("print(1)\n")
        self.addCleanup(outside.unlink)
        self.ready()
        (self.dir / "link.py").symlink_to(outside)
        for f in ("../" + outside.name, str(outside), "link.py", "sub/../evaluate.py"):
            (self.dir / "card.md").write_text(self.card("- evaluate.py", "- evaluate.py\n- " + f))
            self.fails("freeze", says="outside the run folder")

    def test_an_evaluation_leaves_a_hashed_manifest(self):
        self.to_verdicts()
        e = self.state["evals"][0]
        self.assertEqual((e["n"], e["status"], e["exit"], e["cmd"]), (1, "finished", 0, [PY, "evaluate.py"]))
        self.assertEqual(e["outputs"], {"results.json": core.sha256(self.dir / "results.json")})
        self.assertEqual(e["sealed"], {"heldout.json": core.sha256(self.dir / "heldout.json")})
        self.assertEqual(e["frozen"], {f: core.sha256(self.dir / f) for f in ("card.md", "evaluate.py")})
        raw = (self.dir / e["manifest"]).read_bytes()
        m = json.loads(raw)
        self.assertEqual(e["manifest_sha"], core.sha256(self.dir / e["manifest"]))
        self.assertEqual(raw, core.canonical(m))
        self.assertEqual(m["log_sha"], core.sha256(self.dir / e["log"]))
        self.assertLessEqual({"python", "platform", "started", "time", "seconds"}, set(m))

    def test_a_tampered_record_of_the_evaluation_shows(self):
        self.to_verdicts()
        self.claim()
        self.b("check", ok=True)
        for name in ("eval_1.json", "eval_1.txt"):
            p = self.dir / ".burhan" / name
            was = p.read_bytes()
            p.write_bytes(was.replace(b"done", b"fine") if name.endswith("txt") else was.replace(b'"exit":0', b'"exit":1'))
            self.fails("check", says="evaluation #1 is missing or was changed")
            p.write_bytes(was)
        self.b("check", ok=True)
        self.set_state(lambda st: st["evals"][0]["outputs"].update({"results.json": "0" * 64}))
        self.fails("check", says="no longer agree")

    def test_output_that_was_only_rewritten_counts_as_output(self):
        self.frozen()
        self.b("eval", ok=True)
        self.b("eval", "--reason", "again", ok=True)
        self.assertEqual(list(self.state["evals"][1]["outputs"]), ["results.json"])
        self.assertIn("evaluation rerun #2: again", self.state["deviations"][0]["text"])

    def start_long(self):
        self.frozen(script="import sys, time\nif len(sys.argv) > 1: sys.exit()\n"
                           "open('results.json', 'w').write('{\"a\": 1}')\nprint('half', flush=True)\ntime.sleep(30)\n")
        p = subprocess.Popen([PY, str(ROOT / "scripts" / "burhan"), "eval"], cwd=self.dir, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        for _ in range(100):
            if self.state["evals"] and (self.dir / "results.json").is_file():
                break
            time.sleep(0.1)
        return p

    def test_a_killed_evaluation_is_on_record_and_counts_as_the_opening(self):
        p = self.start_long()
        self.assertEqual(self.state["evals"][0]["status"], "started")
        self.assertIn("still running", self.b("status", ok=True).stdout)
        self.assertEqual(self.state["evals"][0]["status"], "started")
        self.fails("eval", "--reason", "x", says="still running")
        kill_all(p)
        p.wait()
        r = self.b("status", ok=True)
        self.assertIn("interrupted", r.stdout)
        e = self.state["evals"][0]
        self.assertEqual((e["status"], e["exit"], e["outputs"]), ("interrupted", None, {}))
        self.assertIn("half", (self.dir / e["log"]).read_text())
        self.assertFalse((self.dir / ".burhan" / "evaluating").exists())
        self.assertEqual(core.sha256(self.dir / e["manifest"]), e["manifest_sha"])
        self.fails("verdict", "S1", "pass", says="was interrupted")
        self.fails("seal", "dev.json", says="already run")
        self.fails("eval", says="already opened by evaluation #1")

    @unittest.skipIf(os.name == "nt", "on Windows a script cannot inherit the lock of the kit that started it")
    def test_an_evaluation_whose_parent_died_is_still_running_until_it_ends(self):
        p = self.start_long()
        p.kill()      # only the kit; the script lives on
        p.wait()
        try:
            self.b("status", ok=True)
            self.assertEqual(self.state["evals"][0]["status"], "started")
        finally:
            kill_all(p)
        time.sleep(0.3)
        self.b("status", ok=True)
        self.assertEqual(self.state["evals"][0]["status"], "interrupted")

    def test_a_crashed_evaluation_carries_no_verdict(self):
        self.frozen(script="import json, sys\njson.dump({'a': 1}, open('results.json', 'w'))\nsys.exit(len(sys.argv) < 2)\n")
        self.b("eval", ok=False)
        self.assertEqual(self.state["evals"][0]["exit"], 1)
        self.b("evidence", "add", "E1", "--source", "results.json#a", ok=True)
        self.fails("verdict", "S1", "pass", "--evidence", "E1", says="ended with exit code 1")
        self.assertIn("exit code 1", self.b("status", ok=True).stdout)

    def test_output_that_is_not_text_does_not_break_the_record(self):
        self.frozen(script="import sys\nif len(sys.argv) < 2: sys.stdout.buffer.write(b'\\xff\\xfe')\n"
                           "print('err', file=sys.stderr)\n")
        self.b("eval", ok=True)
        self.assertEqual(self.state["evals"][0]["status"], "finished")
        self.assertIn(b"--- stderr ---\nerr", (self.dir / ".burhan" / "eval_1.txt").read_bytes())

    def test_a_command_that_never_needed_the_sealed_data_is_pointed_out(self):
        self.frozen(card=self.card("%s evaluate.py\n" % CARD_PY, "%s evaluate.py dev.json\n" % CARD_PY))
        self.b("eval", ok=True)
        self.b("verify", "pack", ok=True)
        self.assertIn("also ran cleanly in the rehearsal", (self.dir / "verification_request.md").read_text())


class Stale(Base):
    def setUp(self):
        super().setUp()
        self.to_verdicts()
        self.claim()
        self.verify()
        self.b("check", ok=True)

    def test_an_edited_result_makes_its_verdicts_and_the_verification_stale(self):
        self.edit("results.json", "1.5", "0.5")
        out = self.fails("check", says="verdict S1 is stale").stdout
        self.assertRegex(out, "verdict S1 is stale: .*E2, E3,.*results.json changed")
        self.assertIn("verdict M1 is stale", out)       # its number stands in the same edited file
        self.assertIn("the verification by v is stale", out)
        self.assertIn("STALE", self.b("status", ok=True).stdout)
        with open(self.dir / "novelty.md", "a") as f:
            f.write("| 11 | d | web | fresh | nothing found | open |\n")
        self.fails("gate", "g3", says="verdict S1 is stale")
        self.fails("verdict", "S1", "pass", "--evidence", "E3", says="S1 cannot be judged")

    def test_a_changed_ledger_entry_makes_its_verdicts_stale(self):
        self.b("evidence", "add", "E3", "--expr", "100 * (1 - E2 / E1) + 1", ok=True)
        self.fails("check", says="verdict S1 is stale: E3 changed")
        self.b("verdict", "S1", "pass", "--evidence", "E3", ok=True)
        self.assertNotIn("verdict S1 is stale", self.b("check", ok=False).stdout)

    def test_a_ledger_entry_nothing_rests_on_changes_nothing(self):
        self.b("evidence", "add", "E9", "--const", "3", ok=True)
        self.b("check", ok=True)

    def test_a_changed_claim_makes_the_verification_stale_and_a_new_status_does_not(self):
        self.g3()
        self.b("promote", "machine_checked", ok=True)
        self.b("check", ok=True)
        self.edit("claim.md", "One data set.", "Every data set, every language.")
        self.fails("check", says="the verification by v is stale: the claim changed")
        self.assertIn("STALE: the claim changed", self.b("status", ok=True).stdout)

    def test_a_rerun_makes_every_verdict_stale_and_keeps_the_old_ones(self):
        self.b("eval", "--reason", "again", ok=True)
        out = self.fails("check", says="verdict S1 is stale: the evaluation changed").stdout
        self.assertIn("verdict M1 is stale", out)
        self.judge()
        self.claim(devs="D1: rerun")
        self.fails("check", says="the verification by v is stale")
        self.verify(text="CONFIRMED again.\n")
        self.b("check", ok=True)
        old = self.state["history"]
        self.assertEqual(sorted(h.get("test", h["kind"]) for h in old), ["K1", "M1", "P1", "S1", "verification"])

    def test_an_amend_holds_everything_until_the_evaluation_runs_again(self):
        self.b("amend", "card.md", "--reason", "a lower bar", ok=True)
        self.fails("check", says="card.md was amended: run the evaluation again")
        self.edit("card.md", "at least 10% below A", "at least 1% below A")
        self.claim(devs="D1: a lower bar")
        out = self.fails("check", says="verdict S1 is stale").stdout
        self.assertIn("card.md was amended", out)
        self.fails("verdict", "S1", "pass", "--evidence", "E3", says="amended after the evaluation")
        self.b("eval", "--reason", "the bar changed", ok=True)
        self.assertIn("at least 1% below A", self.state["freeze"]["tests"]["S1"])
        self.judge()
        self.claim(devs="D1: a lower bar. D2: rerun.")
        self.b("verify", "pack", ok=True)
        req = (self.dir / "verification_request.md").read_text()
        self.assertIn("-- S1: B error at least 10% below A", req)       # the frozen text
        self.assertIn("+- S1: B error at least 1% below A", req)        # beside the text now

    def test_an_amend_may_not_remove_a_test(self):
        self.b("amend", "card.md", "--reason", "M1 is inconvenient", ok=True)
        self.edit("card.md", "- M1: runtime within 5%\n", "")
        self.edit("card.md", "- P1:", "- M2: something easy\n- P1:")
        self.fails("eval", "--reason", "x", says="test M1 was on the frozen card")
        self.assertEqual(len(self.state["evals"]), 1)

    def test_an_amended_file_that_is_gone_is_reported_and_not_a_crash(self):
        self.b("amend", "evaluate.py", "--reason", "x", ok=True)
        (self.dir / "evaluate.py").unlink()
        self.fails("check", says="frozen file is missing: evaluate.py")
        self.fails("eval", "--reason", "y", says="frozen file is missing: evaluate.py")
        self.b("verify", "pack", ok=True)
        self.assertIn("is now missing", (self.dir / "verification_request.md").read_text())
        self.set_state(lambda st: st["freeze"]["files"]["evaluate.py"].update(sha=None))    # as version 0.1.1 left it
        self.b("verify", "pack", ok=True)


class Verdicts(Base):
    RULED = CARD.replace("at least 10% below A", "at least 10% below A {pass if E3 >= 10}") \
                .replace("- K1: we are wrong if B is worse than A", "- K1: we are wrong if B is worse than A;\n"
                         "  E3 is the gain of B over A {pass if E3 > 0}") \
                .replace("runtime within 5%", "runtime within 5% {pass if -5 <= T3 <= 5}") \
                .replace("the gain is under 50%", "the gain is under 50% {pass if E3 > 10 and E3 < 50}")

    def ruled(self):
        self.frozen(card=self.RULED)
        self.b("eval", ok=True)
        for args in (("E1", "--source", "results.json#a"), ("E2", "--source", "results.json#b"),
                     ("E3", "--expr", "100 * (1 - E2 / E1)"), ("T1", "--source", "results.json#ta"),
                     ("T2", "--source", "results.json#tb"), ("T3", "--expr", "100 * (T2 / T1 - 1)")):
            self.b("evidence", "add", *args, ok=True)

    def test_a_frozen_rule_gives_the_verdict(self):
        self.ruled()
        self.b("verdict", "S1", ok=True)
        self.b("verdict", "K1", "pass", ok=True)
        self.fails("verdict", "M1", "pass", says="gives FAIL for M1, not pass (T3 = 10)")
        self.b("verdict", "M1", ok=True)
        self.b("verdict", "P1", ok=True)
        got = {t: (v["result"], v["evidence"], v["by_rule"]) for t, v in self.state["verdicts"].items()}
        self.assertEqual(got, {"S1": ("pass", ["E3"], True), "K1": ("pass", ["E3"], True),
                               "M1": ("fail", ["T3"], True), "P1": ("pass", ["E3"], True)})
        self.fails("verdict", "S1", "pass", "--manual", "looked at it", says="--manual is for math and review")

    def test_a_rule_does_not_accept_a_number_from_elsewhere(self):
        self.ruled()
        self.b("evidence", "add", "E3", "--const", "99", ok=True)
        self.fails("verdict", "S1", says="its rule uses E3, which is not a number from evaluation #1")
        (self.dir / "mine.json").write_text('{"x": 99}')
        self.b("evidence", "add", "E3", "--source", "mine.json#x", ok=True)
        self.fails("verdict", "S1", says="its rule uses E3")

    def test_a_rule_that_cannot_be_read_is_refused_at_the_freeze(self):
        self.ready()
        for rule, says in (("{pass if E3 >= 10%}", "cannot read the rule"), ("{pass if 3 > 2}", "cannot read the rule"),
                           ("{pass if E3 > 1 or E1 > 1}", "cannot read the rule"), ("{pass if E3 = 10}", "cannot read the rule"),
                           ("{pass if E3 != 10}", "cannot read the rule"), ("{pass if open('x')}", "cannot read the rule"),
                           ("{pass if E3 > 1} mostly", "must be the last thing")):
            (self.dir / "card.md").write_text(self.card("within 5%", "within 5% " + rule))
            self.fails("freeze", says=says)

    def test_rules(self):
        for text, values, want in (("x {pass if E3 >= 10}", {"E3": 10}, True), ("x {pass if E3 > 10}", {"E3": 10}, False),
                                   ("x {pass if E3 >= 10 and E4 < -0.5}", {"E3": 11, "E4": -1}, True),
                                   ("x {pass if E3 >= 10 and E4 < -0.5}", {"E3": 11, "E4": 0}, False),
                                   ("x {pass if 10 <= E7 <= 25}", {"E7": 30}, False), ("x {pass if E1 == E2}", {"E1": 4, "E2": 4}, True)):
            self.assertIs(integrity.rule_holds(integrity.parse_rule(text), values), want, text)
        self.assertIsNone(integrity.parse_rule("no rule"))
        for bad in (float("nan"), float("inf"), "12", None, [1]):
            with self.assertRaises(ValueError):
                integrity.rule_holds(integrity.parse_rule("x {pass if E3 > 1}"), {"E3": bad})

    def test_a_verdict_needs_a_number_from_the_evaluation(self):
        self.frozen()
        self.fails("verdict", "S1", "pass", says="no evaluation has run")
        self.b("eval", ok=True)
        self.fails("verdict", "S1", "pass", says="cites no number")
        self.fails("verdict", "S1", "pass", "--evidence", "E1", says="E1 does not resolve")
        self.b("evidence", "add", "C1", "--const", "10", ok=True)
        (self.dir / "mine.json").write_text('{"x": 99}')
        self.b("evidence", "add", "O1", "--source", "mine.json#x", ok=True)
        self.b("evidence", "add", "E1", "--source", "results.json#a", ok=True)
        self.b("evidence", "add", "X1", "--expr", "E1 - O1", ok=True)
        for e in ("C1", "O1", "X1", "C1,O1"):
            self.fails("verdict", "S1", "pass", "--evidence", e, says="is a number from evaluation #1")
        self.b("evidence", "add", "X2", "--expr", "E1 - C1", ok=True)
        self.b("verdict", "S1", "pass", "--evidence", "X2", ok=True)

    def test_an_origin_typed_into_the_ledger_is_not_believed(self):
        self.to_verdicts()
        (self.dir / "mine.json").write_text('{"x": 99}')
        led = json.loads((self.dir / "evidence.json").read_text())
        led["O1"] = {"source": "mine.json#x", "sha": core.sha256(self.dir / "mine.json"), "origin": "eval:1", "note": ""}
        (self.dir / "evidence.json").write_text(json.dumps(led))
        out = self.b("verdict", "S1", "pass", "--evidence", "O1", ok=False).stderr
        self.assertRegex(out, "S1 cannot be judged: .*(is a number from evaluation #1|not an output of that evaluation)")

    def test_two_tests_with_one_id_are_refused(self):
        self.ready(card=self.card("- K1:", "- S1: B error at least 1% below A\n- K1:"))
        self.fails("freeze", says="test S1 is on the card 2 times")

    def test_a_test_may_run_over_two_lines(self):
        self.assertEqual(core.card_tests("## Tests\n- S1: at least\n  50% lower\n- K1: x\n\n  a note\n")["S1"], "at least 50% lower")

    def manual_run(self):
        self.b("init", "--type", "math", "--lens", "none", ok=True)
        (self.dir / "card.md").write_text(self.card("%s evaluate.py\n" % CARD_PY, "none\n").replace("evaluate.py", "plan.md")
                                          .replace("Type: empirical", "Type: math"))
        (self.dir / "plan.md").write_text("prove it\n")
        self.gates()
        self.b("freeze", ok=True)
        for t in ("S1", "K1", "M1", "P1"):
            self.b("verdict", t, "pass", "--manual", "re-derived by hand", ok=True)
        self.claim(failed="Nothing failed.", number="a")

    def test_a_judgement_by_hand_is_labelled_and_needs_a_verifier_to_rise(self):
        self.manual_run()
        out = self.b("check", ok=True).stdout
        self.assertIn("S1 was judged by hand", out)
        self.assertIn("PASS (by hand)", self.b("status", ok=True).stdout)
        self.fails("eval", says="names no evaluation command")
        self.fails("promote", "machine_checked", says="no verification by a separate verifier")
        self.verify()
        self.assertIn("Judged by hand: re-derived", (self.dir / "verification_request.md").read_text())
        self.g3()
        self.b("promote", "machine_checked", ok=True)
        self.b("check", ok=True)

    def test_without_an_evaluation_an_amended_plan_is_taken_by_judging_again(self):
        self.manual_run()
        self.b("amend", "plan.md", "--reason", "a gap in step two", ok=True)
        (self.dir / "plan.md").write_text("prove it better\n")
        self.fails("check", says="plan.md was amended: record the verdicts again")
        for t in ("S1", "K1", "M1", "P1"):
            self.b("verdict", t, "pass", "--manual", "re-derived by hand", ok=True)
        self.claim(failed="Nothing failed.", number="a", devs="D1: the plan had a gap.")
        self.b("check", ok=True)


class ClaimLinks(Base):
    def setUp(self):
        super().setUp()
        self.to_verdicts()

    def test_each_statement_names_the_tests_it_rests_on(self):
        self.claim()
        self.b("check", ok=True)
        for old, new, says in ((" [tests: S1, K1]", "", "names no test"), ("S1, K1", "S1, S9", "S9, which is not a test"),
                               ("S1, K1", "S1, M1", "M1, which failed"), (" [tests: S1]", " [tests: ]", "names no test"),
                               ("S1 passed. [tests: S1]", "- S1 passed. [tests: S1]\n- And it is fast.", "'- And it is fast.' under Measured")):
            self.claim()
            self.edit("claim.md", old, new)
            self.fails("check", says=says)

    def test_a_wrapped_statement_needs_one_link(self):
        self.assertEqual(integrity.statements("a\nb [tests: S1]\n\n- c\n  d\n- e\n\nnone\n"), ["a b [tests: S1]", "- c d", "- e"])

    def test_a_second_heading_does_not_hide_the_first(self):
        self.claim()
        self.edit("claim.md", "### Inference", "### Measured\nS1 passed. [tests: S1]\n\n### Inference")
        self.edit("claim.md", "S1 passed. [tests: S1]\n### Measured", "B always wins.\n### Measured")
        self.fails("check", says="'B always wins.' under Measured names no test")

    def test_a_statement_cannot_rest_on_a_test_without_a_current_verdict(self):
        self.claim()
        self.set_state(lambda st: st["verdicts"].pop("K1"))
        self.fails("check", says="rests on K1, which has no verdict")
        self.b("verdict", "K1", "pass", "--evidence", "E1", ok=True)
        self.edit("results.json", "1.5", "1.4")
        self.fails("check", says="rests on S1, whose verdict is stale")

    def test_what_failed_holds_the_kits_lines_and_nothing_else(self):
        for failed, says in (("All tests passed, including M1.", "failed test M1 is not reported"),
                             ("M1: FAIL. runtime within 50%", "failed test M1 is not reported"),
                             ("M1: FAIL. runtime within 5%\n\nAll tests passed, including M1.", "holds more than the failed tests"),
                             ("M1: FAIL. runtime within 5%\nP1: FAIL. x", "holds more than the failed tests")):
            self.claim(failed=failed)
            self.fails("check", says=says)

    def test_the_kit_writes_the_failure_lines(self):
        self.claim(failed="<!-- by id -->\nIt was slow because of the cache.")
        out = self.b("failures", ok=True).stdout
        self.assertIn("Move it to Inference", out)
        text = (self.dir / "claim.md").read_text()
        self.assertIn("## What failed\nM1: FAIL. runtime within 5%\n\n<!-- by id -->\nIt was slow because of the cache.\n\n## Claim", text)
        self.edit("claim.md", "It was slow because of the cache.\n", "")
        self.b("promote", "claimed", ok=True)
        self.b("check", ok=True)
        self.b("failures", ok=True)
        self.assertEqual((self.dir / "claim.md").read_text().count("M1: FAIL"), 1)

    def test_with_no_failure_the_kit_says_so(self):
        self.b("verdict", "M1", "pass", "--evidence", "T3", "--reason", "toy", ok=True)
        self.claim(failed="M1: FAIL. runtime within 5%", devs="D1: toy")
        self.fails("check", says="holds more than the failed tests")
        self.b("failures", ok=True)
        self.assertIn("## What failed\nNothing failed.\n\n## Claim", (self.dir / "claim.md").read_text())
        self.b("promote", "claimed", ok=True)

    def test_a_hidden_or_partial_link_is_not_a_logged_source(self):
        with open(self.dir / "novelty.md", "a") as f:
            f.write("| 12 | d | web | q | https://example.org/abs/2401.12345 | known |\n<!-- https://example.org/hidden -->\n")
        self.claim(more="\nSee https://example.org/abs/2401.12345.\n")
        self.b("check", ok=True)
        for u in ("https://example.org/abs/2401", "https://example.org/hidden"):
            self.claim(more="\nSee %s for more.\n" % u)
            self.fails("check", says="never logged as opened: " + u)


class Status(Base):
    def setUp(self):
        super().setUp()
        self.to_verdicts()

    def level(self, level):
        (self.dir / "claim.md").write_text(core.with_status((self.dir / "claim.md").read_text(), level))

    def test_a_status_typed_by_hand_is_an_error_at_every_level(self):
        self.claim(status="draft")
        self.b("check", ok=True)
        self.level("claimed")
        self.fails("check", says="status claimed was typed by hand")
        self.b("promote", "claimed", ok=True)
        self.b("check", ok=True)
        self.verify()
        self.g3()
        self.level("machine_checked")
        self.fails("check", says="status machine_checked was typed by hand")
        self.b("promote", "machine_checked", ok=True)
        self.b("check", ok=True)
        self.level("claimed")       # stepping down by hand is always allowed
        self.b("check", ok=True)

    def test_every_level_above_claimed_needs_a_report_that_exists(self):
        self.claim()
        self.fails("promote", "machine_checked", says="no verification by a separate verifier")
        self.b("verify", "pack", ok=True)
        rec = ("verify", "record", "--by", "v", "--result", "confirmed", "--independent")
        self.fails(*rec, says="needs its report in the run folder")
        self.fails(*rec, "--report", "nowhere.md", says="inside the run folder")
        self.fails(*rec, "--report", "/etc/hostname", says="inside the run folder")
        self.fails(*rec, "--report", "claim.md", says="is part of the run")
        (self.dir / "report.md").write_text("  \n")
        self.fails(*rec, "--report", "report.md", says="with text in it")
        (self.dir / "report.md").write_text("CONFIRMED\n")
        self.b(*rec, "--report", "report.md", ok=True)
        self.g3()
        self.b("promote", "independently_checked", ok=True)
        self.assertEqual(self.state["promotions"][-1]["verification"]["report_sha"], core.sha256(self.dir / "report.md"))
        (self.dir / "report.md").write_text("CONFIRMED, really\n")
        self.fails("check", says="is not the file that was recorded")
        (self.dir / "report.md").unlink()
        self.fails("check", says="is not in the run folder")

    def test_a_verification_that_is_not_independent_lifts_nothing(self):
        self.claim()
        self.b("verify", "pack", ok=True)
        self.b("verify", "record", "--by", "me", "--result", "confirmed", ok=True)
        self.fails("promote", "machine_checked", says="no verification by a separate verifier")

    def test_the_verifier_is_only_quoted_on_what_it_was_shown(self):
        self.claim()
        rec = ("verify", "record", "--by", "v", "--result", "confirmed", "--independent", "--report", "report.md")
        (self.dir / "report.md").write_text("CONFIRMED\n")
        self.fails(*rec, says="no request was packed")
        self.b("verify", "pack", ok=True)
        self.edit("claim.md", "One data set.", "Every data set.")
        self.fails(*rec, says="the claim changed after the request was packed")
        self.edit("claim.md", "Every data set.", "One data set.")
        self.b(*rec, ok=True)
        self.edit("claim.md", "One data set.", "Every data set.")
        self.b("verify", "pack", ok=True)
        self.fails(*rec, says="already recorded for an earlier version")

    def test_the_top_levels_need_a_person(self):
        self.claim()
        self.verify()
        self.g3()
        for level in ("human_explained", "peer_reviewed", "accepted"):
            self.fails("promote", level, says="needs a person's recorded approval")
            self.level(level)
            self.fails("check", says="needs a person's recorded approval")
            sha = integrity.subject_sha(core.Run(self.dir))
            good = {"gate": level, "by": "A Person", "decision": "approve", "statement": "I can explain it", "time": core.now(),
                    "subject_sha": sha}
            for bad in ({"gate": "g3"}, {"decision": "reject"}, {"subject_sha": "0" * 64}, {"by": ""}):
                self.set_state(lambda st: st.update(reviews=[{**good, **bad}]))
                self.fails("promote", level, says="needs a person's recorded approval")
            self.set_state(lambda st: st.update(reviews=[good]))
            self.b("promote", level, ok=True)
            self.b("check", ok=True)
        self.edit("claim.md", "One data set.", "Every data set.")
        self.fails("check", says="needs a person's recorded approval")

    def test_a_crashed_or_missing_evaluation_lifts_nothing(self):
        self.claim()
        self.verify()
        self.set_state(lambda st: st["evals"][0].update(exit=1))
        self.fails("promote", "machine_checked", says="needs a frozen evaluation that finished cleanly")

    def test_the_status_line_is_read_in_every_dress(self):
        for line, want in (("Status: draft", "draft"), ("**Status:** accepted", "accepted"), ("**Status**: accepted", "accepted"),
                           ("- Status: Peer reviewed.", "peer_reviewed"), ("| Status | accepted |", "accepted"),
                           ("<b>Status:</b> machine-checked", "machine_checked"), ("> _Status_: `claimed`", "claimed"),
                           ("status = accepted", "accepted"), ("Status:", None), ("Status: done", None), ("", None),
                           ("Status: claimed (almost accepted)", None), ("Status: draft\n**Status:** accepted", None),
                           ("<!-- Status: draft -->", None), ("<!-- Status: accepted -->\nStatus: draft", "draft")):
            self.assertEqual(core.claim_status("# Claim\n\n%s\n\nWords.\n" % line), want, line)

    def test_a_status_nobody_can_read_is_an_error(self):
        for line in ("Status: finished", "", "Status: draft\n**Status:** accepted"):
            self.claim(status="draft")
            self.edit("claim.md", "Status: draft", line)
            self.fails("check", says="needs exactly one line 'Status: <level>'")
        self.fails("promote", "claimed", says="more than one line")
        self.claim(status="draft")
        self.edit("claim.md", "Status: draft", "**Status:** accepted")
        self.fails("check", says="status accepted was typed by hand")
        self.edit("claim.md", "**Status:** accepted", "")
        self.b("promote", "claimed", ok=True)
        self.assertEqual(core.claim_status((self.dir / "claim.md").read_text()), "claimed")


class OlderRuns(Base):
    def test_a_run_from_before_schema_2_still_passes_and_stays_at_claimed(self):
        self.to_verdicts()
        self.claim(failed="M1 failed.", status="draft")
        self.edit("claim.md", "Status: draft", "Status: claimed")
        self.edit("claim.md", " [tests: S1, K1]", "")
        self.make_legacy()
        r = self.b("check", ok=True)
        self.assertIn("older than schema 2", r.stdout)
        self.b("verify", "record", "--by", "v", "--result", "confirmed", "--independent", ok=True)
        self.edit("claim.md", "Status: claimed", "Status: independently_checked")
        self.fails("check", says="cannot rise above 'claimed'")

    def test_a_new_evaluation_lets_an_older_run_rise(self):
        self.to_verdicts()
        self.claim()
        self.make_legacy()
        self.fails("eval", "--reason", "x", "--", "echo", "evaluate.py", says="must run a frozen file")
        self.b("eval", "--reason", "new record", "--", PY, "evaluate.py", ok=True)
        self.judge()
        self.claim(devs="D1: rerun for the new record.")
        self.b("check", ok=True)
        self.fails("promote", "machine_checked", says="no verification by a separate verifier")
        self.verify()
        self.b("promote", "machine_checked", ok=True)
        self.b("check", ok=True)

    def test_the_worked_example_still_passes(self):
        shutil.copytree(ROOT / "examples" / "median-of-means", self.dir / "run")
        r = self.b("check", "--dir", "run", ok=True)
        self.assertIn("PASS", r.stdout)
        before = (ROOT / "examples" / "median-of-means" / ".burhan" / "state.json").read_bytes()
        self.assertEqual((self.dir / "run" / ".burhan" / "state.json").read_bytes(), before)    # checking writes nothing


class CommandLine(Base):
    def test_a_mistyped_command_or_option_gets_a_hint(self):
        self.start()
        for args, says in ((["chek"], "Did you mean 'check'?"), (["amend", "card.md", "--reson", "x"], "Did you mean '--reason'?"),
                           (["check", "--strict-number-s"], "Did you mean '--strict-numbers'?"),
                           (["verdict", "S1", "pas"], "Did you mean 'pass'?"), (["zzz"], "is not a command")):
            r = self.fails(*args, says=says) if "--reson" not in args else self.b(*args, ok=False)
            self.assertEqual(r.returncode, 2)
            self.assertLess(len(r.stderr.splitlines()), 4)

    def test_values_may_start_with_a_minus_sign(self):
        self.start()
        self.b("stats", "compare", "--a", "-1,-2,-3", "--b", "-4.5,-5,-6", ok=True)
        self.b("evidence", "add", "C1", "--const", "-3", ok=True)
        self.b("evidence", "add", "C2", "--expr", "-C1", "--note", "-", ok=True)
        self.b("adjust", "--at", "S6", "--change", "x", "--step", "-10", "--before", "-0.2", "--after", "-.1", ok=True)
        self.assertEqual((self.state["attempts"][0]["step"], self.state["attempts"][0]["gap_before"]), ("-10", "-0.2"))
        self.assertIn("C2     = 3", self.b("evidence", "show", ok=True).stdout)

    def test_a_missing_file_is_a_message(self):
        self.b("init", ok=True)
        (self.dir / "card.md").unlink()
        self.fails("freeze", says="card.md is missing")
        (self.dir / ".burhan" / "state.json").write_text("{")
        self.fails("status", says="cannot be read")

    def test_init_starts_schema_2_and_says_the_lens_is_on(self):
        out = self.b("init", ok=True).stdout
        self.assertEqual(self.state["schema"], 2)
        self.assertEqual(len([l for l in out.splitlines() if "Quranic lens is on" in l and "--lens none" in l]), 1)
        shutil.rmtree(self.dir / ".burhan")
        self.assertNotIn("lens", self.b("init", "--lens", "none", ok=True).stdout)

    def test_a_project_with_its_own_agents_file_gets_one_pointer(self):
        (self.dir / "AGENTS.md").write_text("# My project\n")
        self.b("init", ok=True)
        text = (self.dir / "AGENTS.md").read_text()
        self.assertTrue(text.startswith("# My project\n"))
        self.assertEqual(text.count("AGENTS.burhan.md"), 1)
        self.assertEqual(core.rules_file(core.Run(self.dir)), "AGENTS.burhan.md")
        self.assertIn("rules: AGENTS.burhan.md", self.b("status", ok=True).stdout)
        shutil.rmtree(self.dir / ".burhan")
        self.b("init", ok=True)
        self.assertEqual((self.dir / "AGENTS.md").read_text(), text)

    def test_the_rules_file_is_the_one_that_holds_the_rules(self):
        self.b("init", ok=True)
        run = core.Run(self.dir)
        self.assertEqual(core.rules_file(run), "AGENTS.md")
        (self.dir / "AGENTS.md").write_text("# My project\n")
        self.assertTrue(Path(core.rules_file(run)).is_file())


@unittest.skipUnless(shutil.which("git") and os.name == "posix", "needs git and a shell")
class GitHook(Base):
    def test_a_commit_is_checked_against_every_run_in_the_repository(self):
        repo = self.dir
        env = {**os.environ, "PATH": "%s:%s" % (repo / "bin", os.environ["PATH"]), "GIT_CONFIG_GLOBAL": os.devnull}

        def git(*a):
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *a], cwd=repo, env=env,
                                  capture_output=True, text=True)
        git("init", "-q")
        (repo / "bin").mkdir()
        (repo / "bin" / "burhan").write_text("#!/bin/sh\nexec %s %s \"$@\"\n" % (CARD_PY, ROOT / "scripts" / "burhan"))
        (repo / "bin" / "burhan").chmod(0o755)
        shutil.copy(ROOT / "hooks" / "git" / "pre-commit", repo / ".git" / "hooks" / "pre-commit")
        self.dir = repo / "my study"        # a run in a subfolder, with a space in its name
        self.dir.mkdir()
        self.b("init", "--lens", "none", ok=True)
        git("add", "-A")
        self.assertEqual(git("commit", "-qm", "a draft").returncode, 0)
        self.edit("claim.md", "Status: draft", "**Status:** accepted")
        (self.dir / "claim.md").write_text((self.dir / "claim.md").read_text() + "\n55.5% better\n")
        git("add", "-A")
        r = git("commit", "-qm", "a typed number")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("typed number '55.5", r.stdout + r.stderr)
        self.assertIn("my study", r.stdout + r.stderr)
        self.edit("claim.md", "**Status:** accepted", "Status: draft")
        git("add", "-A")
        self.assertEqual(git("commit", "-qm", "back to a draft").returncode, 0)


class Together(Base):
    def test_a_note_taken_during_the_evaluation_is_in_the_log_chain(self):
        self.frozen(script="import json, sys, time\ntime.sleep(0 if len(sys.argv) > 1 else 2)\n"
                           "json.dump({'a': 2.0}, open('results.json', 'w'))\n")
        t = threading.Thread(target=self.b, args=("eval",))
        t.start()
        time.sleep(1)
        self.b("assume", "add", "seen while it ran", ok=True)
        t.join()
        self.assertEqual(core.log_problems(core.Run(self.dir)), [])
        self.assertEqual(self.state["evals"][0]["status"], "finished")
        self.assertEqual(len(self.state["assumptions"]), 1)


if __name__ == "__main__":
    unittest.main()
