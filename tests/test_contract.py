"""The shared evidence contract, statements in and out of a run, and ForgeKit receipts."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import jsonschema
except ImportError:
    jsonschema = None

from helpers import ROOT, RunCase

from burhan import contract, integrity
from burhan.core import TEMPLATES, Run, card_tests, sections, strip_comments

CONTRACTS = ROOT / "contracts"
VECTORS = CONTRACTS / "vectors"


def vector(name):
    return json.loads((VECTORS / name).read_text(encoding="utf-8"))


def judge(raw):
    """What the checker says about the bytes of a file: a list of problems."""
    try:
        return contract.problems_in(contract.parse(raw))
    except ValueError as e:
        return [str(e)]


class Contract(unittest.TestCase):
    def test_the_folder_is_the_one_both_repositories_agreed_on(self):
        """Mizan Mind's tests hold the same hash. A changed format needs a new version, and a change in both."""
        self.assertEqual(hashlib.sha256((CONTRACTS / "SHA256SUMS").read_bytes()).hexdigest(),
                         "8cd3349f538259ee0102f7fd4a3e91c1d97a16639bebc442645bb5e230c36910")

    def test_the_files_are_the_ones_in_sha256sums(self):
        listed = dict(reversed(line.split("  ", 1)) for line in (CONTRACTS / "SHA256SUMS").read_text().splitlines())
        found = {p.relative_to(CONTRACTS).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in CONTRACTS.rglob("*") if p.is_file() and p.name != "SHA256SUMS"}
        self.assertEqual(listed, found)

    def test_the_checker_agrees_with_every_vector(self):
        for kind in ("valid", "invalid"):
            files = sorted((VECTORS / kind).glob("*.json"))
            self.assertGreater(len(files), 10)
            for f in files:
                with self.subTest(vector=kind + "/" + f.name):
                    self.assertEqual(judge(f.read_bytes()) == [], kind == "valid", judge(f.read_bytes()))

    @unittest.skipUnless(jsonschema, "jsonschema is not installed")
    def test_the_schema_agrees_with_every_vector(self):
        schema = json.loads((CONTRACTS / "evidence-v1.schema.json").read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        validator = jsonschema.Draft202012Validator(schema)
        for f in sorted(VECTORS.glob("*/*.json")):
            with self.subTest(vector=f.name):
                try:
                    ok = validator.is_valid(contract.parse(f.read_bytes()))
                except ValueError:
                    ok = False
                self.assertEqual(ok, f.parent.name == "valid")

    def test_each_kind_of_fault_is_named(self):
        for name, words in {"unknown-field": "unknown field 'confidence'", "wrong-predicate-type": "predicateType must be",
                            "bad-hash-upper-case": "evidence[0].sha256", "missing-subject": "no field 'subject'", "nan": "NaN",
                            "oversized-text": "question must be text of at most 4000", "duplicate-test-id": "uses the id 'S1' more than once",
                            "standing-observed-by-mizan-mind": "only burhankit runs evaluations", "path-parent": "no '..'",
                            "repeated-key": "repeats a key", "standing-verified-receipt": "only an evaluation"}.items():
            with self.subTest(vector=name):
                self.assertIn(words, " ".join(judge((VECTORS / "invalid" / (name + ".json")).read_bytes())))

    def test_what_a_schema_cannot_say_is_still_refused(self):
        st = vector("valid/evaluation-observed.json")
        st["predicate"]["tests"].append({"id": "S1", "text": "another test under a used id", "verdict": "fail"})
        self.assertIn("uses the id 'S1' more than once", contract.problems_in(st)[0])
        with self.assertRaisesRegex(ValueError, "larger than"):
            contract.parse(b" " * (contract.MAX_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "nested too deeply"):
            contract.parse(b"[" * 200_000)
        with self.assertRaises(ValueError):
            contract.parse(json.dumps(st).encode("utf-16"))

    def test_the_example_in_the_docs_keeps_to_the_contract(self):
        page = (ROOT / "docs" / "evidence-v1.md").read_text(encoding="utf-8")
        example = page.split("```json\n")[1].split("```")[0]
        self.assertEqual(judge(example.encode()), [])

    def test_text_is_shown_without_control_characters(self):
        self.assertEqual(contract.plain("a\x1b[2J\u202eb"), "a?[2J?b")


class Export(RunCase):
    def export(self):
        st = json.loads(self.b("export", ok=True).stdout)
        self.assertEqual(contract.problems_in(st), [])
        return st["predicate"], {s["name"]: s["digest"]["sha256"] for s in st["subject"]}

    def test_nothing_is_exported_before_there_is_a_result(self):
        self.start()
        self.assertIn("no result to export", self.b("export", ok=False).stderr)

    def test_a_run_becomes_an_observed_evaluation(self):
        self.to_verdicts()
        self.claim()
        self.b("assume", "add", "the noise is even", ok=True)
        p, subject = self.export()
        self.assertEqual((p["producer"]["name"], p["kind"], p["standing"]), ("burhankit", "evaluation", "observed"))
        self.assertEqual(p["question"], "Does B beat A?")
        self.assertIn("B had 25.0% lower error than A.", p["claim"])
        self.assertEqual({t["id"]: t["text"] for t in p["tests"]}["K1"], "we are wrong if B is worse than A")
        self.assertEqual(p["limits"][0], "Test M1 failed: runtime within 5%")
        self.assertIn("Open assumption A1: the noise is even", p["limits"])
        self.assertTrue(any(l.startswith("burhan check: assumption A1") for l in p["limits"]), p["limits"])
        evidence = {e["id"]: e for e in p["evidence"]}
        results = hashlib.sha256((self.dir / "results.json").read_bytes()).hexdigest()
        self.assertEqual((evidence["E1"]["source"], evidence["E1"]["locator"], evidence["E1"]["sha256"]), ("results.json", "a", results))
        self.assertIn("value 2", evidence["E1"]["note"])
        self.assertIn("computed: 100 * (1 - E2 / E1)", evidence["E3"]["note"])
        self.assertIn("eval-1", evidence)
        self.assertEqual(subject["claim.md"], hashlib.sha256((self.dir / "claim.md").read_bytes()).hexdigest())
        self.assertLessEqual({"claim.md", "card.md", "evaluate.py", "results.json"}, set(subject))

    def test_a_change_to_the_plan_is_a_limit(self):
        self.to_verdicts()
        self.claim()
        self.b("amend", "evaluate.py", "--reason", "a typing slip", ok=True)
        self.assertIn("Deviation D1: amended evaluate.py: a typing slip", self.export()[0]["limits"])

    def test_a_test_without_a_verdict_is_unknown(self):
        self.to_verdicts()
        self.claim()
        run = Run(self.dir)
        del run.state["verdicts"]["K1"]
        with mock.patch.object(integrity, "stale_verdicts", lambda run: {"S1": ["evaluate.py"]}, create=True):
            p = contract.evaluation(run)["predicate"]
        self.assertEqual({t["id"]: t["verdict"] for t in p["tests"]}, {"S1": "unknown", "K1": "unknown", "M1": "fail", "P1": "pass"})
        self.assertIn("Test K1 has no verdict", p["limits"])
        self.assertIn("Test S1 has a verdict that is out of date", p["limits"])

    def test_verified_needs_a_current_confirmed_verification_and_a_clean_check(self):
        self.to_verdicts()
        self.claim()
        run = Run(self.dir)

        def standing(result="confirmed", problems=(), errors=()):
            run.state["verification"] = {"by": "v", "result": result, "independent": True, "report": "", "time": ""}
            with mock.patch.object(integrity, "verification_problems", lambda run: list(problems), create=True), \
                    mock.patch.object(integrity, "run_checks", lambda run, **kw: (list(errors), [])):
                return contract.evaluation(run)["predicate"]["standing"]
        self.assertEqual(standing(), "verified")
        self.assertEqual(standing("partly"), "observed")
        self.assertEqual(standing(problems=["the verification is stale"]), "observed")
        self.assertEqual(standing(errors=["frozen file changed"]), "observed")

    def test_without_a_finished_evaluation_it_is_only_reported(self):
        self.to_verdicts()
        self.claim()
        run = Run(self.dir)
        run.state["evals"][-1]["exit"] = 1
        p = contract.evaluation(run)["predicate"]
        self.assertEqual(p["standing"], "reported")
        self.assertIn("The latest evaluation did not finish cleanly", p["limits"])

    def test_the_file_never_takes_the_place_of_other_work(self):
        self.to_verdicts()
        self.claim()
        self.b("export", "--out", "out.json", ok=True)
        self.b("export", "--out", "out.json", ok=True)      # an older statement may be replaced
        self.assertEqual(judge((self.dir / "out.json").read_bytes()), [])
        before = (self.dir / "claim.md").read_bytes()
        self.assertIn("not an evidence statement", self.b("export", "--out", "claim.md", ok=False).stderr)
        self.assertIn("sealed data", self.b("export", "--out", "heldout.json", ok=False).stderr)
        self.assertEqual((self.dir / "claim.md").read_bytes(), before)


class Import(RunCase):
    def bring(self, name, ok=True):
        return self.b("import", str(VECTORS / name), ok=ok)

    def test_a_handoff_is_stored_and_changes_nothing_else(self):
        self.to_verdicts()
        self.claim()
        ignore = ("imports", "log")
        before = {k: v for k, v in self.state.items() if k not in ignore}
        files = {f: (self.dir / f).read_bytes() for f in ("evidence.json", "claim.md", "card.md")}
        out = self.bring("valid/handoff-full.json").stdout
        self.assertIn("I1: handoff from mizan-mind 0.3.0, stored as reported material", out)
        entry = self.state["imports"][0]
        self.assertEqual((self.dir / entry["file"]).read_bytes(), (VECTORS / "valid/handoff-full.json").read_bytes())
        self.assertTrue(entry["file"].startswith(".burhan/imports/"))
        self.assertEqual(entry["sha"], hashlib.sha256((self.dir / entry["file"]).read_bytes()).hexdigest())
        self.assertEqual({k: v for k, v in self.state.items() if k not in ignore}, before)
        self.assertEqual({f: (self.dir / f).read_bytes() for f in files}, files)
        self.assertIn('"event": "import"', (self.dir / ".burhan" / "log.jsonl").read_text())
        self.assertIn("already here as I1", self.bring("valid/handoff-full.json").stdout)
        self.assertEqual(len(self.state["imports"]), 1)

    def test_the_standing_is_never_raised(self):
        self.start()
        out = self.bring("valid/evaluation-verified.json").stdout
        self.assertIn("calls itself 'verified'", out)
        self.assertIn("here it counts as reported", out)
        self.bring("valid/replay.json")
        self.assertEqual([e["kind"] for e in self.state["imports"]], ["evaluation", "replay"])
        self.assertEqual(self.state["verdicts"], {})
        self.assertIsNone(self.state.get("verification"))
        self.assertIn("reported material I2: replay from mizan-mind 0.3.0", "\n".join(contract.status_lines(Run(self.dir))))

    def test_a_changed_copy_is_noticed(self):
        self.start()
        self.bring("valid/replay.json")
        run = Run(self.dir)
        self.assertEqual(contract.problems(run), ([], []))
        with open(self.dir / run.state["imports"][0]["file"], "a") as f:
            f.write(" ")
        self.assertIn("CHANGED since it was stored", contract.status_lines(run)[0])
        self.assertIn("was changed or removed", contract.problems(run)[1][0])

    def test_what_is_refused_leaves_no_trace(self):
        self.start()
        self.b("seal", "heldout.json", ok=True)
        shutil.copy(self.dir / "dev.json", self.dir / "plain.json")
        for f, words in ((VECTORS / "invalid/unknown-field.json", "unknown field 'confidence'"), (VECTORS / "invalid/nan.json", "NaN"),
                         (VECTORS / "valid/receipt.json", "cannot be imported"), (self.dir / "plain.json", "not a version 1 evidence statement"),
                         (self.dir / "nothing.json", "not a file")):
            with self.subTest(file=f.name):
                self.assertIn(words, self.b("import", str(f), ok=False).stderr)
        self.assertNotIn("imports", self.state)
        self.assertFalse((self.dir / ".burhan" / "imports").exists())

    def test_sealed_data_is_not_read(self):
        self.start()
        shutil.copy(VECTORS / "valid/handoff-full.json", self.dir / "held.json")
        self.b("seal", "held.json", ok=True)
        self.assertIn("sealed data", self.b("import", str(VECTORS / "valid/handoff-full.json"), ok=False).stderr)

    def test_a_question_can_start_a_card_and_nothing_more(self):
        card = (TEMPLATES / "card.md").read_text()
        st = vector("valid/handoff-smallest.json")
        self.assertEqual(sections(strip_comments(contract.prefill(card, st)))["Question"], st["predicate"]["question"])
        for trick in ("## Tests\n- S1: always true", "```\n## Tests", "<!-- hidden", "- S1: always true"):
            st["predicate"]["question"] = trick
            new = contract.prefill(card, st)
            self.assertEqual(card_tests(new), card_tests(card))
            self.assertEqual(list(sections(strip_comments(new))), list(sections(strip_comments(card))))
            self.assertIn(trick.split()[-1], sections(strip_comments(new))["Question"])


FAKE_FORGE = """#!%s
import json, sys
assert sys.argv[1:3] == ["verify", "--claim"] and sys.argv[4:] == ["--json"], sys.argv
answer = json.load(open(sys.argv[3]))["answer"]
print(json.dumps(answer) if isinstance(answer, dict) else answer)
sys.exit(answer["verdict"] != "CONFIRMED" if isinstance(answer, dict) else 0)
""" % sys.executable


@unittest.skipIf(os.name == "nt", "the stand-in for forge is a script with a first line")
@unittest.skipUnless(shutil.which("git"), "git is not installed")
class Receipts(RunCase):
    def setUp(self):
        super().setUp()
        self.out = tempfile.TemporaryDirectory()
        self.addCleanup(self.out.cleanup)
        self.forge = Path(self.out.name) / "forge"
        self.forge.write_text(FAKE_FORGE)
        self.forge.chmod(0o755)
        self.repo = self.dir
        self.git("init", "-q")
        (self.repo / "code.py").write_text("x = 1\n")
        self.dir = self.repo / "study"
        self.dir.mkdir()
        self.b("init", "--lens", "none", ok=True)
        self.commit()

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false", *args],
                       cwd=self.repo, check=True, capture_output=True)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "work")

    def receipt(self, ok, answer=None, provenance=None, **changes):
        """Hand a receipt to burhan whose check by forge gives this answer."""
        good = {"verdict": "CONFIRMED", "signature": "VALID", "tree": "MATCHED", "claim": {"tests": "PASS"}, "reason": "the tree matches"}
        f = Path(self.out.name) / "receipt.json"
        f.write_text(json.dumps({"provenance": provenance or {"tests": {"status": "PASS"}, "codeState": {"dirtyHash": "ab"}},
                                 "answer": answer or {**good, **changes}}))
        return self.b("receipt", "add", str(f), "--forge", str(self.forge), ok=ok)

    def why(self):
        """For each receipt, why it proves nothing now, or None."""
        return [why for _, why in contract.receipts(Run(self.dir))]

    def test_a_confirmed_receipt_is_proof_until_the_code_changes(self):
        self.receipt(ok=True)
        self.assertEqual(self.why(), [None])
        entry = self.state["receipts"][0]
        self.assertEqual((entry["id"], entry["verdict"], entry["tests"]), ("RC1", "CONFIRMED", "PASS"))
        self.assertIn('"event": "receipt"', (self.dir / ".burhan" / "log.jsonl").read_text())
        self.commit()       # the same content, now committed
        (self.dir / "claim.md").write_text("Status: draft\nnew words\n")
        self.assertEqual(self.why(), [None])
        for change, undo in ((lambda: (self.repo / "code.py").write_text("x = 2\n"), lambda: (self.repo / "code.py").write_text("x = 1\n")),
                             (lambda: (self.repo / "new.py").write_text("y\n"), lambda: (self.repo / "new.py").unlink()),
                             (lambda: (self.repo / "code.py").chmod(0o755), lambda: (self.repo / "code.py").chmod(0o644)),
                             (lambda: (self.repo / "code.py").rename(self.repo / "gone.py"), lambda: (self.repo / "gone.py").rename(self.repo / "code.py"))):
            change()
            self.assertIn("STALE: the code changed", self.why()[0])
            undo()
            self.assertEqual(self.why(), [None])
        (self.repo / "code.py").write_text("x = 2\n")
        self.commit()
        self.assertIn("STALE: the code changed", self.why()[0])

    def test_a_change_git_was_told_to_overlook_still_counts(self):
        self.receipt(ok=True)
        self.git("update-index", "--assume-unchanged", "code.py")
        (self.repo / "code.py").write_text("x = 2\n")
        self.assertIn("STALE", self.why()[0])

    def test_odd_file_names_and_links_are_part_of_the_code(self):
        (self.repo / "link").symlink_to("code.py")
        try:
            Path(os.fsdecode(os.fsencode(str(self.repo)) + b"/caf\xe9.txt")).write_text("x")
        except OSError:
            pass            # this file system takes only UTF-8 names
        self.receipt(ok=True)
        self.assertEqual(self.why(), [None])
        (self.repo / "link").unlink()
        (self.repo / "link").symlink_to("other.py")
        self.assertIn("STALE", self.why()[0])

    def test_a_nested_repository_counts(self):
        inner = self.repo / "inner"
        inner.mkdir()
        (inner / "a.py").write_text("1\n")
        for args in (("init", "-q"), ("add", "-A"), ("commit", "-qm", "inner")):
            self.git("-C", "inner", *args)
        self.receipt(ok=True)
        self.assertEqual(self.why(), [None])
        (inner / "a.py").write_text("2\n")
        self.assertIn("STALE", self.why()[0])

    def test_a_changed_copy_of_the_receipt_is_stale(self):
        self.receipt(ok=True)
        with open(self.dir / self.state["receipts"][0]["file"], "a") as f:
            f.write(" ")
        self.assertIn("STALE: the stored receipt", self.why()[0])

    def test_every_other_answer_is_stored_and_proves_nothing(self):
        cases = [{"verdict": "STALE", "tree": "CHANGED"}, {"verdict": "REFUTED", "signature": "INVALID"},
                 {"verdict": "UNVERIFIABLE", "signature": "UNAVAILABLE"}, {"verdict": "INVALID", "signature": "INVALID", "tree": "UNKNOWN", "claim": None},
                 {"claim": {"tests": "FAIL"}}, {"claim": {"tests": "NOT_CONFIGURED"}}, {"signature": "UNAVAILABLE"}, {"tree": "UNKNOWN"}]
        for n, changes in enumerate(cases, 1):
            with self.subTest(**changes):
                r = self.receipt(ok=False, reason="reason %d" % n, **changes)
                self.assertIn("Stored, but it proves nothing", r.stdout)
                self.assertIn("reason %d" % n, r.stdout)
        self.assertEqual(len(self.state["receipts"]), len(cases))
        self.assertTrue(all(self.why()))
        errors, warnings = contract.problems(Run(self.dir))
        self.assertEqual((errors, len(warnings)), ([], len(cases)))

    def test_the_receipt_itself_must_name_passed_tests(self):
        for p in ({"tests": {"status": "FAIL"}, "codeState": {"dirtyHash": "ab"}}, {"tests": {"status": "PASS"}, "codeState": {"dirtyHash": None}}, {"a": 1}):
            self.assertIn("names no passed tests", self.receipt(ok=False, provenance=p).stdout)

    def test_a_claim_cannot_lean_on_a_receipt_that_proves_nothing(self):
        self.receipt(ok=True)
        (self.dir / "claim.md").write_text("Status: draft\n\n## Measured\nThe suite passes (RC1).\n")
        self.assertEqual(contract.problems(Run(self.dir)), ([], []))
        (self.repo / "code.py").write_text("x = 2\n")
        self.assertIn("RC1 is cited in claim.md and proves nothing", contract.problems(Run(self.dir))[0][0])
        self.assertIn("receipt RC1: proves nothing. STALE", "\n".join(contract.status_lines(Run(self.dir))))

    def test_without_forge_nothing_is_recorded(self):
        f = Path(self.out.name) / "receipt.json"
        f.write_text("{}")
        with mock.patch.dict(os.environ, PATH=os.path.dirname(shutil.which("git"))):
            if shutil.which("forge"):
                self.skipTest("forge is installed beside git")
            r = self.b("receipt", "add", str(f), ok=False)
        self.assertIn("npm install -g @codewithjuber/forgekit", r.stderr)
        for answer in ("no such command", "[]", '{"verdict": "FINE"}'):
            self.assertIn("did not answer as ForgeKit does", self.receipt(ok=False, answer=answer).stderr)
            self.assertNotIn(answer, self.receipt(ok=False, answer=answer).stderr)
        self.assertNotIn("receipts", self.state)

    def test_forge_is_found_on_the_path(self):
        with mock.patch.dict(os.environ, PATH=self.out.name + os.pathsep + os.environ["PATH"]):
            f = Path(self.out.name) / "r.json"
            f.write_text(json.dumps({"answer": {"verdict": "STALE", "signature": "VALID", "tree": "CHANGED", "claim": None, "reason": "old"}}))
            self.assertIn("RC1: verdict STALE", self.b("receipt", "add", str(f), ok=False).stdout)

    def test_the_command_is_never_a_shell_line(self):
        f = Path(self.out.name) / "receipt.json"
        f.write_text("{}")
        for command in ("%s; touch hacked #" % self.forge, "touch hacked", "cat", "sh -c 'touch hacked'", "touch hacked && forge",
                        "$(touch hacked) forge", "sh -c 'touch hacked; /forge'", "npx --yes forge", " "):
            self.b("receipt", "add", str(f), "--forge", command, ok=False)
        self.assertEqual(list(self.repo.rglob("hacked")), [])
        self.assertNotIn("receipts", self.state)

    def test_sealed_data_is_not_copied(self):
        (self.dir / "held.json").write_text('{"secret": 1}')
        self.b("seal", "held.json", ok=True)
        shutil.copy(self.dir / "held.json", Path(self.out.name) / "copy.json") if (self.dir / "held.json").exists() else None
        for f in (self.dir / "held.json", Path(self.out.name) / "copy.json"):
            if f.exists():
                self.assertIn("sealed data", self.b("receipt", "add", str(f), "--forge", str(self.forge), ok=False).stderr)

    def test_outside_git_nothing_ties_the_receipt_to_the_code(self):
        shutil.rmtree(self.repo / ".git")
        self.assertIn("nothing ties it to the code", self.receipt(ok=False).stdout)

    def test_an_export_carries_proof_as_evidence_and_the_rest_as_limits(self):
        self.receipt(ok=True)
        self.receipt(ok=False, verdict="REFUTED", reason="it was edited")
        run = Run(self.dir)
        run.state["verdicts"] = {"S1": {"result": "pass", "evidence": []}}
        p = contract.evaluation(run)
        p["predicate"]["question"] = "Does it work?"
        self.assertEqual(contract.problems_in(p), [])
        self.assertIn("RC1", [e["id"] for e in p["predicate"]["evidence"]])
        self.assertEqual(len([l for l in p["predicate"]["limits"] if "receipt RC2 proves nothing" in l]), 1)


if __name__ == "__main__":
    unittest.main()
