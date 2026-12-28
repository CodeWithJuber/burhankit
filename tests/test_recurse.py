"""Child runs: their limits, how they end, and what a parent may not make of them."""
import contextlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from helpers import CARD, ROOT
from schema2 import NewRun
from test_review import record

from burhan import integrity, recurse
from burhan.core import FolderLock, find_root, run_files

QUESTION = "Does the noise grow after the first hour?"
OTHERS = ["Which month holds the largest flood?", "Can a smaller lens focus infrared light?", "Why do two judges disagree on spelling?",
          "How many sheep graze near the river?", "Is copper cheaper than aluminium wire?", "Do violins drift out of tune overnight?",
          "Will salted bread keep longer?", "Are left turns slower at night?", "Has the glacier lost its northern tongue?"]


class Tree(NewRun):
    trees = {}      # finished trees to copy, by name

    @contextlib.contextmanager
    def within(self, *names):
        """Work in a child, as an agent does that changed into its folder."""
        home = self.dir
        self.dir = home.joinpath(*[p for n in names for p in ("child_runs", n)])
        try:
            yield
        finally:
            self.dir = home

    def fresh(self, *more):
        """A run with a question of its own and nothing else."""
        self.b("init", "--lens", "none", *more, ok=True)
        (self.dir / "card.md").write_text(CARD)

    def fails(self, *args, says):
        r = self.b(*args, ok=False)
        self.assertIn(says, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout + r.stderr

    def edit(self, name, old, new):
        p = self.dir / name
        self.assertIn(old, p.read_text())
        p.write_text(p.read_text().replace(old, new))

    def work(self, worse=False):
        """Take the child in self.dir as far as a claim. With `worse`, its kill test fires."""
        (self.dir / "card.md").write_text(CARD.replace("Does B beat A?", self.state["parent"]["question"]))
        (self.dir / "heldout.json").write_text(json.dumps({"a": 4.0, "b": 5.0 if worse else 3.0, "ta": 10.0, "tb": 11.0}))
        (self.dir / "evaluate.py").write_text(
            "import json, os\nd = json.load(open('heldout.json')) if os.path.exists('heldout.json') else {}\n"
            "json.dump(d, open('results.json', 'w'))\n")
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.b("freeze", ok=True)
        self.b("eval", ok=True)
        for args in (("E1", "--source", "results.json#a"), ("E2", "--source", "results.json#b"), ("E3", "--expr", "100 * (1 - E2 / E1)"),
                     ("T1", "--source", "results.json#ta"), ("T2", "--source", "results.json#tb"), ("T3", "--expr", "100 * (T2 / T1 - 1)")):
            self.b("evidence", "add", *args, ok=True)
        bad = "fail" if worse else "pass"
        for t, v, e in (("S1", bad, "E3"), ("K1", bad, "E1,E2"), ("M1", "fail", "T3"), ("P1", "pass", "E3")):
            self.b("verdict", t, v, "--evidence", e, ok=True)
        if not worse:
            self.claim()

    def tree(self, target="S1", worse=False):
        """A judged parent whose child Q1 is ready to be closed."""
        key = (target, worse)
        if key in Tree.trees:
            shutil.copytree(Tree.trees[key].name, self.dir, dirs_exist_ok=True)
            return
        self.to_verdicts()
        self.b("assume", "add", "the noise is flat", ok=True)
        if target == "H1":
            self.b("hypothesis", "add", "B beats A when the noise is flat", ok=True)
        self.b("child", "start", QUESTION, "--for", target, "--why", "the error jumps", ok=True)
        with self.within("Q1"):
            self.work(worse)
        Tree.trees[key] = tempfile.TemporaryDirectory()
        shutil.copytree(self.dir, Tree.trees[key].name, dirs_exist_ok=True)

    def errors(self):
        return "\n".join(integrity.run_checks(self.run_object())[0])

    def refuse(self, tool, **ti):
        """What the pre-tool hook says to this call from the folder in self.dir: its reason, or ''."""
        r = self.hook("pre-tool", tool_name=tool, tool_input=ti)
        return r.stdout + r.stderr


class Starting(Tree):
    def test_a_child_knows_its_parent_its_depth_and_what_is_left(self):
        self.fresh()
        self.b("child", "limits", "--hours", "10", ok=True)
        r = self.b("child", "start", QUESTION, "--for", "S1", "--why", "the error jumps", ok=True)
        self.assertIn("Child questions left in the whole tree: 7", r.stdout)
        entry = self.state["children"][0]
        self.assertEqual([entry[k] for k in ("id", "question", "for", "why", "status")], ["Q1", QUESTION, "S1", "the error jumps", "open"])
        self.assertIn("Q1 [open, for S1] " + QUESTION, self.b("child", "list", ok=True).stdout)
        with self.within("Q1"):
            link = self.state["parent"]
            self.assertEqual([link[k] for k in ("id", "question", "for", "why", "depth")], ["Q1", QUESTION, "S1", "the error jumps", 1])
            self.assertEqual(recurse._seconds(link["until"]) - recurse._seconds(link["started"]), 5 * 3600)
            self.assertIn("## Question\n" + QUESTION, (self.dir / "card.md").read_text())
            self.assertEqual(self.state["mode"], "light")
            self.assertIn("This run is the child question Q1, level 1", self.b("child", "list", ok=True).stdout)

    def test_a_child_is_for_something_the_parent_holds(self):
        self.fresh()
        self.fails("child", "start", QUESTION, "--for", "A7", says="--for takes a test, an assumption or a hypothesis")
        self.b("hypothesis", "add", "B beats A when the noise is flat", ok=True)
        self.b("child", "start", QUESTION, "--for", "H1", ok=True)

    def test_an_older_run_cannot_start_one(self):
        self.fresh()
        self.edit_state(schema=1)
        self.fails("child", "start", QUESTION, says="older than schema 2")

    def test_the_checks_read_a_run_whose_evaluations_have_no_start_time(self):
        self.to_verdicts()
        self.edit_state(schema=1, evals=[{k: e[k] for k in ("n", "time", "cmd", "exit", "seconds", "log", "outputs")} for e in self.state["evals"]])
        self.assertNotIn("Q1", self.errors())

    def test_a_question_already_asked_in_the_tree_is_refused(self):
        self.fresh()
        self.fails("child", "start", "Does B beat A?", says="the root question: Does B beat A?")
        self.b("child", "start", QUESTION, ok=True)
        self.fails("child", "start", "does the noise grow after the first hour", says="Q1: " + QUESTION)
        self.b("child", "start", OTHERS[0], ok=True)
        with self.within("Q2"):     # neither a sibling's question nor an ancestor's
            self.fails("child", "start", QUESTION, says="Q1: " + QUESTION)
            self.fails("child", "start", OTHERS[0], says="Q2: ")
            self.fails("child", "start", "Does B beat A?", says="the root question")
        self.b("child", "start", QUESTION, "--keep-both", "the first one stopped halfway", ok=True)
        self.assertEqual(self.state["children"][-1]["keep_both"], "the first one stopped halfway")

    def test_an_opposite_question_and_one_that_differs_are_new(self):
        self.fresh()
        self.b("child", "start", QUESTION, ok=True)
        self.b("child", "start", "Does the noise grow after the third hour?", ok=True)
        self.b("child", "start", "Does the noise shrink after the first hour?", ok=True)

    def test_the_root_lens_lines_are_not_asked_again_and_a_stuck_point_is(self):
        self.b("init", ok=True)
        (self.dir / "card.md").write_text(CARD)
        stuck = ("lens", "stuck", "--at", "S5", "--passage", "2:286", "--source", "a translation", "--action", "split the question")
        self.fails("child", "start", QUESTION, says="write the lens line for the stuck point first")
        self.b(*stuck, ok=True)
        self.b("child", "start", QUESTION, ok=True)
        with self.within("Q1"):
            self.edit_state(gates={g: {"result": "pass"} for g in ("g1", "g2", "g3")})
            self.assertNotIn("no lens line", self.errors())
            self.assertIn("does not repeat it", (self.dir / "lens.md").read_text())
            self.fails("child", "start", OTHERS[0], says="write the lens line for the stuck point first")
            self.b(*stuck, ok=True)
            self.b("child", "start", OTHERS[0], ok=True)


class Limits(Tree):
    def ways_out(self, text):
        for way in ("answer with what is known", "weaken the claim", "park the question"):
            self.assertIn(way, text)

    def test_the_depth_is_limited(self):
        self.fresh()
        for n in range(3):
            with self.within(*["Q%d" % (i + 1) for i in range(n)]):
                self.b("child", "start", OTHERS[n], ok=True)
        with self.within("Q1", "Q2", "Q3"):
            self.assertEqual(self.state["parent"]["depth"], 3)
            self.ways_out(self.fails("child", "start", OTHERS[3], says="at most 3 level(s) below the root"))

    def test_the_whole_tree_shares_one_count_and_a_deleted_child_still_counts(self):
        self.fresh()
        self.b("child", "limits", "--questions", "3", ok=True)
        self.b("child", "start", OTHERS[0], ok=True)
        with self.within("Q1"):
            self.b("child", "start", OTHERS[1], ok=True)
        self.b("child", "start", OTHERS[2], ok=True)
        shutil.rmtree(self.dir / "child_runs")
        self.ways_out(self.fails("child", "start", OTHERS[3], says="all 3 child questions of this tree are used"))
        self.assertEqual([t["id"] for t in self.state["tree"]], ["Q1", "Q2", "Q3"])

    def test_eight_questions_without_any_setting(self):
        self.fresh()
        for q in OTHERS[:8]:
            self.b("child", "start", q, ok=True)
        self.fails("child", "start", OTHERS[8], says="all 8 child questions")

    def test_two_starts_at_once_cannot_pass_the_limit_together(self):
        self.fresh()
        self.b("child", "limits", "--questions", "2", ok=True)
        self.b("child", "start", QUESTION, ok=True)
        places = [self.dir, self.dir / "child_runs" / "Q1"] * 2
        started = [subprocess.Popen([sys.executable, str(ROOT / "scripts" / "burhan"), "child", "start", q], cwd=d, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL) for d, q in zip(places, OTHERS)]
        self.assertEqual(sorted(p.wait(60) for p in started), [0, 1, 1, 1])
        self.assertEqual(len(self.state["tree"]), 2)

    def test_a_start_deep_in_the_tree_waits_for_the_root(self):
        self.fresh()
        self.b("child", "limits", "--questions", "2", ok=True)
        self.b("child", "start", QUESTION, ok=True)
        lock = FolderLock(self.dir / ".burhan")
        lock.take()
        p = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "burhan"), "child", "start", OTHERS[0]], cwd=self.dir / "child_runs" / "Q1",
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        with self.assertRaises(subprocess.TimeoutExpired):
            p.wait(1.5)
        tree = self.state["tree"]
        self.edit_state(tree=[*tree, {**tree[0], "id": "Q2", "question": OTHERS[1]}])      # the last place is taken meanwhile
        lock.drop()
        self.assertIn("all 2 child questions of this tree are used", p.communicate(timeout=60)[1])

    def test_the_time_is_checked_against_recorded_times(self):
        self.fresh()
        self.b("child", "limits", "--hours", "2", ok=True)
        self.b("child", "start", QUESTION, ok=True)
        tree = self.state["tree"]
        self.edit_state(tree=[{**tree[0], "time": "2026-01-01T00:00:00Z"}])
        self.ways_out(self.fails("child", "start", OTHERS[0], says="the time was up at 2026-01-01T02:00:00Z"))
        self.edit_state(tree=[{**tree[0], "time": "2999-01-01T00:00:00Z"}])
        self.fails("child", "start", OTHERS[0], says="the clock reads earlier than when Q1 was started")

    def test_raising_a_limit_under_way_is_a_deviation_and_lowering_it_is_not(self):
        self.fresh()
        self.b("child", "limits", "--questions", "9", ok=True)      # nothing has begun
        self.b("child", "start", QUESTION, ok=True)
        self.b("child", "limits", "--questions", "1", "--hours", "5", ok=True)
        self.assertEqual(self.state["deviations"], [])
        self.fails("child", "limits", "--questions", "4", says="needs --reason")
        self.b("child", "limits", "--questions", "4", "--reason", "one part is left", ok=True)
        self.assertIn("questions from 1 to 4", self.state["deviations"][0]["text"])
        self.assertIn("deviation D1 is not reported", self.errors())
        for bad in ("0", "-1", "nan", "inf"):
            self.fails("child", "limits", "--hours=" + bad, says="a limit is more than 0")
        with self.within("Q1"):
            self.fails("child", "limits", "--questions", "50", says="the limits belong to the root run")

    def test_a_child_away_from_its_parent_starts_nothing(self):
        self.fresh()
        self.b("child", "start", QUESTION, ok=True)
        shutil.move(self.dir / "child_runs" / "Q1", self.dir / "elsewhere")
        home, self.dir = self.dir, self.dir / "elsewhere"
        self.fails("child", "start", OTHERS[0], says="the run that started it is not in")
        self.dir = home

    def test_a_run_put_into_the_folder_by_hand_shows(self):
        self.fresh()
        with self.within("Q1"):
            self.dir.mkdir(parents=True)
            self.b("init", "--lens", "none", ok=True)
        (self.dir / "child_runs" / "results.json").write_text("{}")
        self.assertIn("child_runs/Q1 was not started with burhan child start", self.errors())
        self.assertIn("child_runs/results.json was not started with burhan child start", self.errors())
        self.fails("child", "start", QUESTION, says="is there already, and this run did not start it")


class Ending(Tree):
    def test_an_answer_is_stored_as_reported_and_changes_nothing_else(self):
        self.tree()
        before = self.state
        r = self.b("child", "close", "Q1", ok=True)
        self.assertIn("Q1 ended: answered. Its statement is stored as I1, reported material.", r.stdout)
        self.assertIn("It passes no test here", r.stdout)
        st = self.state
        self.assertEqual([st["children"][0][k] for k in ("status", "statement")], ["answered", "I1"])
        said = json.loads((self.dir / st["imports"][0]["file"]).read_text())["predicate"]
        self.assertEqual((said["standing"], said["question"], said["data"]["child"]),
                         ("reported", QUESTION, {"id": "Q1", "for": "S1", "outcome": "answered"}))
        for kept in ("verdicts", "hypotheses", "assumptions", "evals"):
            self.assertEqual(st.get(kept), before.get(kept), kept)

    def test_a_child_that_is_not_ready_cannot_end_as_answered(self):
        self.tree()
        with self.within("Q1"):
            self.edit("results.json", "3.0", "1.0")
        self.fails("child", "close", "Q1", says="Q1 cannot end as answered yet")
        self.assertEqual(self.state["children"][0]["status"], "open")
        self.fresh_child_says("its claim is still a draft")

    def fresh_child_says(self, words):
        self.b("child", "start", OTHERS[0], ok=True)
        self.fails("child", "close", "Q2", says=words)

    def test_a_kill_test_that_fired_refutes_and_nobody_chooses_that(self):
        self.tree(worse=True)
        self.assertIn("Q1 ended: refuted", self.b("child", "close", "Q1", ok=True).stdout)
        self.assertIn("child question Q1 was refuted, and claim.md does not say so", self.errors())
        self.claim(status="draft", open_="Q1 was refuted: the noise does not grow.")
        self.assertNotIn("Q1", self.errors())

    def test_an_open_child_keeps_the_claim_a_draft(self):
        self.tree()
        self.claim(status="draft", open_="A1: the noise is flat. Q1 is open.")
        self.fails("promote", "claimed", says="child question Q1 is still open")
        self.b("child", "close", "Q1", ok=True)
        self.b("promote", "claimed", ok=True)

    def test_a_parked_child_needs_a_reason_and_a_line_under_open(self):
        self.tree()
        self.fails("child", "park", "Q1", says="needs --reason")
        self.b("child", "park", "Q1", "--reason", "no sensor until spring", ok=True)
        self.claim(status="draft", open_="A1: the noise is flat.")
        self.fails("promote", "claimed", says="child question Q1 was parked and is not listed under Open")
        self.claim(status="draft", open_="A1: the noise is flat. Q1: no sensor until spring.")
        self.b("promote", "claimed", ok=True)
        self.fails("child", "park", "Q1", "--reason", "again", says="Q1 already ended as parked")
        self.b("child", "close", "Q1", ok=True)     # a parked question may still be answered later

    def test_a_person_who_was_asked_decides_whether_a_child_is_parked(self):
        self.tree()
        with self.within("Q1"):
            self.b("review", "request", "park", "--note", "no sensor until spring", ok=True)
        self.fails("child", "park", "Q1", "--reason", "x", says="a person decides whether Q1 is parked")
        with self.within("Q1"):
            record(self.run_object(), "park", "reject")
        self.fails("child", "park", "Q1", "--reason", "x", says="Amina rejected parking Q1")
        with self.within("Q1"):
            self.b("review", "request", "park", "--note", "the sensor broke", ok=True)
            record(self.run_object(), "park")
        self.assertIn("parked as Amina decided", self.b("child", "park", "Q1", ok=True).stdout)
        self.assertEqual([self.state["children"][0][k] for k in ("by", "reason")], ["Amina", "the sensor broke"])

    def test_with_a_person_at_every_gate_parking_waits_for_one(self):
        self.fresh("--review", "gates")
        self.b("child", "start", QUESTION, ok=True)
        with self.within("Q1"):
            self.assertEqual(self.state["settings"], {"review": "gates"})
            self.edit_state(settings={})        # the parent's setting counts
        self.fails("child", "park", "Q1", "--reason", "x", says="burhan review request park")

    def test_a_child_with_an_open_child_cannot_end(self):
        self.tree()
        with self.within("Q1"):
            self.b("child", "start", OTHERS[0], ok=True)
        self.fails("child", "close", "Q1", says="child question Q2 is still open")

    def test_a_child_that_changed_after_it_ended_has_to_be_taken_again(self):
        self.tree()
        self.b("child", "close", "Q1", ok=True)
        self.fails("child", "close", "Q1", says="it has not changed since")
        with self.within("Q1"):
            self.edit("claim.md", "One data set.", "Every data set.")
        self.assertIn("child question Q1 ended as answered, but it changed after that", self.errors())
        self.b("child", "close", "Q1", ok=True)
        self.assertEqual(self.state["children"][0]["statement"], "I2")
        shutil.rmtree(self.dir / "child_runs" / "Q1")
        self.assertIn("its folder is gone", self.errors())

    def test_ending_after_the_time_was_up_is_a_deviation(self):
        self.tree()
        child = self.state["children"][0]
        self.edit_state(children=[{**child, "until": "2026-01-01T00:00:00Z"}])
        self.b("child", "close", "Q1", ok=True)
        self.assertIn("after its time limit of 2026-01-01T00:00:00Z", self.state["deviations"][-1]["text"])

    def test_a_start_that_was_cut_short_counts_and_can_be_parked(self):
        self.tree()
        shutil.rmtree(self.dir / "child_runs" / "Q1")
        self.fails("child", "close", "Q1", says="Park it")
        self.b("child", "park", "Q1", "--reason", "it never began", ok=True)
        self.b("child", "start", OTHERS[0], ok=True)
        self.assertEqual(self.state["children"][-1]["id"], "Q2")


class NeverTheParentsEvidence(Tree):
    """What a child found is reported to its parent. The parent measures for itself."""

    def test_a_childs_answer_passes_no_test_of_the_parent(self):
        self.tree("M1")     # M1 failed in the parent, and the child was started for it
        self.b("child", "close", "Q1", ok=True)
        self.assertEqual(self.state["verdicts"]["M1"]["result"], "fail")
        self.b("verdict", "M1", "pass", "--evidence", "T3", "--reason", "the child explains it", ok=True)
        self.assertIn("M1 had failed when Q1 was started, and it passes now on the same evaluation", self.errors())
        self.b("eval", "--reason", "after Q1", ok=True)
        self.b("verdict", "M1", "pass", "--evidence", "T3", ok=True)
        self.assertNotIn("M1 had failed", self.errors())

    def test_a_verdict_by_hand_cannot_point_at_a_child(self):
        self.tree()
        self.b("child", "close", "Q1", ok=True)
        v = self.state["verdicts"]
        self.edit_state(verdicts={**v, "S1": {**v["S1"], "manual": "Q1 shows it"}})
        self.assertIn("verdict S1 was judged by pointing at Q1", self.errors())

    def test_a_childs_number_cannot_enter_the_ledger(self):
        self.tree()
        self.b("child", "close", "Q1", ok=True)
        self.b("evidence", "add", "E9", "--source", "child_runs/Q1/results.json#b", ok=True)
        (self.dir / "borrowed.json").symlink_to(Path("child_runs", "Q1", "results.json"))
        self.b("evidence", "add", "E8", "--source", "borrowed.json#b", ok=True)
        self.fails("verdict", "S1", "pass", "--evidence", "E9", says="cannot be judged")
        self.fails("verdict", "S1", "pass", "--evidence", "E8", says="cannot be judged")
        for name in ("E9", "E8"):
            self.assertIn("%s reads" % name, self.errors())

    def test_a_childs_name_stands_only_where_reported_things_stand(self):
        self.tree()
        self.b("child", "close", "Q1", ok=True)
        self.claim(status="draft", open_="A1: the noise is flat.")
        self.edit("claim.md", "S1 passed.", "S1 passed, and Q1 agrees.")
        self.assertIn("Q1 stands under Measured", self.errors())
        self.edit("claim.md", "S1 passed, and Q1 agrees.", "S1 passed.")
        self.edit("claim.md", "### Inference\nnone", "### Inference\nQ1 reports that the noise is flat.")
        self.assertNotIn("Q1", self.errors())

    def test_an_assumption_is_resolved_only_by_the_child_that_was_for_it(self):
        self.tree("A1")
        self.b("child", "close", "Q1", ok=True)
        self.assertEqual(self.state["assumptions"][0]["status"], "open")
        a = self.state["assumptions"][0]
        self.edit_state(assumptions=[{**a, "status": "measured", "evidence": "Q1", "covers": "all"}])
        self.assertIn("A1 says measured and points at Q1", self.errors())
        self.edit_state(assumptions=[{**a, "status": "sourced", "evidence": "Q1"}])
        self.assertNotIn("A1", self.errors())
        self.edit_state(assumptions=[{**a, "status": "sourced", "evidence": "Q1"}], children=[{**self.state["children"][0], "for": "S1"}])
        self.assertIn("A1 was resolved with Q1, which was started for S1", self.errors())

    def test_a_hypothesis_keeps_the_standing_its_own_tests_give_it(self):
        self.tree("H1")
        before = self.b("graph", ok=True).stdout
        self.assertIn("H1 still stands as its own tests", self.b("child", "close", "Q1", ok=True).stdout)
        self.assertEqual(self.b("graph", ok=True).stdout, before)

    def test_no_list_of_the_parents_files_holds_a_childs_file(self):
        self.tree()
        self.assertTrue((self.dir / "child_runs" / "Q1" / "results.json").is_file())
        run = self.run_object()
        for names in ([n for n, _ in run_files(self.dir)], integrity._snapshot(run), [m["file"] for m in integrity._manifest(run)]):
            self.assertFalse([n for n in names if n.startswith("child_runs")])

    def test_what_a_child_writes_during_the_parents_evaluation_is_no_output_of_it(self):
        self.start()
        self.gates()
        with open(self.dir / "evaluate.py", "a") as f:
            f.write("import pathlib\nfor p in pathlib.Path('.').glob('child_*/Q1'): (p / 'late.json').write_text('{\"a\": 1}')\n")
        self.b("seal", "heldout.json", ok=True)
        self.dry()
        self.b("child", "start", QUESTION, ok=True)
        self.b("freeze", ok=True)
        self.b("eval", ok=True)
        self.assertTrue((self.dir / "child_runs" / "Q1" / "late.json").is_file())
        self.assertEqual(list(self.state["evals"][0]["outputs"]), ["results.json"])
        self.assertNotIn("child_runs", (self.dir / ".burhan" / "manifest_freeze.json").read_text())

    def test_a_frozen_script_that_names_the_folder_shows(self):
        self.tree()
        self.b("amend", "evaluate.py", "--reason", "x", ok=True)
        with open(self.dir / "evaluate.py", "a") as f:
            f.write("open('child_runs/Q1/results.json')\n")
        self.assertIn("evaluate.py names child_runs", self.errors())

    def test_a_verifiers_report_is_not_taken_from_a_child(self):
        self.tree()
        with self.within("Q1"):
            (self.dir / "report.md").write_text("CONFIRMED\n")
        self.b("child", "close", "Q1", ok=True)
        self.claim(open_="A1: the noise is flat.")
        self.b("verify", "pack", ok=True)
        self.b("verify", "record", "--by", "v", "--result", "confirmed", "--independent", "--report", "child_runs/Q1/report.md", ok=True)
        self.assertIn("the verification rests on child_runs/Q1/report.md, a file of a child run", self.errors())


class SealedForTheChildToo(Tree):
    def parent(self):
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.b("child", "start", QUESTION, ok=True)

    def test_an_agent_in_the_child_does_not_reach_the_parents_sealed_file(self):
        self.parent()
        home = self.dir
        blob = next((home / ".burhan" / "vault").glob("*.gz"))
        with self.within("Q1"):
            self.assertEqual(find_root(self.dir), self.dir)
            for path in ("../../heldout.json", str(home / "heldout.json"), str(blob)):
                self.assertIn("sealed", self.refuse("Read", file_path=path), path)
            for cmd in ("cat ../../heldout.json", "cat '%s'" % (home / "heldout.json"), "zcat ../../.burhan/vault/*", "zcat '%s'" % blob,
                        "cd ../.. && zcat .burhan/vault/*.gz", "cp -r ../.. /tmp/copy", "zgrep a ../../.burhan/vault/*"):
                self.assertIn("sealed", self.refuse("Bash", command=cmd), cmd)
            self.assertIn("sealed", self.refuse("Grep", pattern="a", path="../../.burhan/vault"))
            self.assertIn("sealed", self.refuse("Glob", pattern="../../.burhan/vault/*"))
            self.assertEqual(self.refuse("Bash", command="cat card.md").strip(), "")

    def test_an_agent_in_the_child_does_not_change_the_parents_record_or_frozen_files(self):
        self.tree()
        with self.within("Q1"):
            for path in ("../../evaluate.py", "../../.burhan/state.json"):
                self.assertNotEqual(self.refuse("Write", file_path=path, content="x").strip(), "", path)

    def test_data_that_the_child_opened_is_not_unseen_for_the_parent(self):
        self.parent()
        with self.within("Q1"):
            self.work()
        self.assertNotIn("not unseen here", self.errors())
        sealed = self.state["sealed"]
        with self.within("Q1"):
            self.edit_state(sealed=sealed)      # the child had sealed the same data
        self.assertIn("the sealed data heldout.json was opened by Q1", self.errors())

    def test_data_that_the_parent_opened_is_not_unseen_for_the_child(self):
        self.tree()
        sealed = self.state["sealed"]
        with self.within("Q1"):
            self.edit_state(sealed=sealed)
            self.assertIn("was opened by the root run", self.errors())


class NextStep(Tree):
    def says(self, words):
        self.assertIn(words, self.b("status", ok=True).stdout)

    def test_the_parent_waits_and_the_child_goes_back(self):
        self.fresh()
        self.b("child", "start", QUESTION, ok=True)
        self.says("this run waits for the child question Q1")
        with self.within("Q1"):
            self.says("burhan gate g1")

    def test_a_child_with_its_answer_or_refuted_says_so(self):
        self.tree()
        with self.within("Q1"):
            self.says("this question has its answer. In the parent run: burhan child close Q1")
        self.b("child", "close", "Q1", ok=True)
        self.assertNotIn("waits for", self.b("status", ok=True).stdout)

    def test_a_refuted_child_and_one_out_of_time_say_so(self):
        self.tree(worse=True)
        with self.within("Q1"):
            self.says("the kill test K1 fired, so this question is refuted")
            self.edit_state(verdicts={}, parent={**self.state["parent"], "until": "2026-01-01T00:00:00Z"})
            self.says("the time for this question was up at 2026-01-01T00:00:00Z")


class Vaults(Tree):
    """A path into a vault can stand inside code, where no command names a file of this run."""

    def test_code_in_the_child_that_names_the_parents_vault_is_refused(self):
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.b("child", "start", QUESTION, ok=True)
        home = self.dir
        blob = next((home / ".burhan" / "vault").glob("*.gz"))
        with self.within("Q1"):
            for cmd in ("python3 -c \"import gzip; print(gzip.open('%s').read())\"" % blob,
                        "python3 -c \"import gzip; print(gzip.open('../../.burhan/vault/%s').read())\"" % blob.name):
                self.assertIn("sealed", self.refuse("Bash", command=cmd), cmd)
            self.assertEqual(self.refuse("Bash", command="python3 evaluate.py").strip(), "")
            (self.dir / "heldout.json").write_text("{}")        # the child's own file of the same name
            self.assertEqual(self.refuse("Bash", command="cat heldout.json").strip(), "")
            self.assertEqual(self.refuse("Read", file_path="heldout.json").strip(), "")

    def test_a_copy_of_an_evaluated_parent_does_not_take_the_childs_vault_along(self):
        self.to_verdicts()
        self.b("child", "start", QUESTION, ok=True)
        with self.within("Q1"):
            (self.dir / "heldout.json").write_text('{"a": 1}')
            self.b("seal", "heldout.json", ok=True)
        for cmd in ("cp -r . /tmp/copy", "tar cf x.tar ."):
            self.assertIn("sealed", self.refuse("Bash", command=cmd), cmd)
        self.assertEqual(self.refuse("Bash", command="cat results.json").strip(), "")
