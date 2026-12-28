"""Shared fixtures: a small run (card, sealed data, evaluation script) and the commands that drive it."""
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

CARD = """# Problem card

Type: empirical
Mode: full

## Question
Does B beat A?

## In plain words
We compare two things.

## Intention
A test.

## Gap measure
Error on held-out data.

## Strongest baseline
A, which differs from B in one setting.

## Hypothesis
B is better.

## Tests
- S1: B error at least 10% below A
- K1: we are wrong if B is worse than A
- M1: runtime within 5%
- P1: the gain is under 50%

## Data and seeds
heldout.json is sealed.

## Frozen files
- evaluate.py

## Evaluation command
@PY@ evaluate.py

## Given, not learned
none

## Budget
small
""".replace("@PY@", shlex.quote(sys.executable))

CLAIM = """# Claim

Status: {status}

## What failed
{failed}

## Claim
B had {number} lower error than A. [tests: S1, K1]

## Scope
One data set.

## Layers
### Established
none
### Measured
S1 passed. [tests: S1]
### Inference
none
### Conjecture
none
### Open
{open}

## Given, not learned
none

## Deviations and reruns
{devs}
"""


class RunCase(unittest.TestCase):
    """Base class. It holds no tests of its own, so any test file may import it."""
    judged = {}     # finished runs to copy, one per schema a test class is pinned to

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name).resolve()

    def tearDown(self):
        self.tmp.cleanup()

    def b(self, *args, stdin=None, ok=None):
        # a file read or written in the encoding of the machine breaks Arabic and Urdu text on Windows
        r = subprocess.run([sys.executable, "-X", "warn_default_encoding", "-W", "error::EncodingWarning",
                            str(ROOT / "scripts" / "burhan"), *args], cwd=self.dir, capture_output=True, text=True, input=stdin)
        if ok is True:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        if ok is False:
            self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def hook(self, kind, **data):
        data.setdefault("cwd", str(self.dir))
        return self.b("hook", kind, stdin=json.dumps(data))

    def claim(self, status="claimed", failed="M1: FAIL. runtime within 5%", number="{{E3:.1f}}%", open_="none", devs="none",
              more=""):
        """Write the claim and ask the kit to promote it. When the kit refuses, the status is typed by hand."""
        text = CLAIM.format(status="draft", failed=failed, number=number, open=open_, devs=devs) + more
        (self.dir / "claim.md").write_text(text)
        if status != "draft" and self.b("promote", status).returncode:
            (self.dir / "claim.md").write_text(text.replace("Status: draft", "Status: " + status))

    def start(self):
        self.b("init", "--lens", "none", ok=True)    # these tests exercise the checks without a lens
        (self.dir / "card.md").write_text(CARD)
        (self.dir / "heldout.json").write_text(json.dumps({"a": 2.0, "b": 1.5, "ta": 10.0, "tb": 11.0}))
        (self.dir / "dev.json").write_text(json.dumps({"a": 3.0, "b": 2.5, "ta": 10.0, "tb": 10.5}))
        (self.dir / "evaluate.py").write_text(
            "import json, sys\nsrc = sys.argv[1] if len(sys.argv) > 1 else 'heldout.json'\nd = json.load(open(src))\n"
            "out = 'results.json' if src == 'heldout.json' else 'results_dev.json'\n"
            "json.dump({'a': d['a'], 'b': d['b'], 'ta': d['ta'], 'tb': d['tb']}, open(out, 'w'))\nprint('done')\n")

    def dry(self, ok=True):
        return self.b("dry", "--", sys.executable, "evaluate.py", "dev.json", ok=ok)

    def gates(self):
        rows = "".join("| %d | 2026-01-01 | web | query %d | nothing found | open |\n" % (i, i) for i in range(10))
        with open(self.dir / "novelty.md", "a") as f:
            f.write(rows)
        self.b("gate", "g1", "--verdict", "open", ok=True)
        self.b("gate", "g2", "--scores", "1,2,1,2,2", "--by", "critic", ok=True)

    def to_verdicts(self):
        """A run with a verdict for every test. It is built once and then copied."""
        kept = RunCase.judged.get(getattr(self, "schema", None))
        if kept:
            shutil.rmtree(self.dir / ".burhan", ignore_errors=True)     # vault files are read-only
            shutil.copytree(kept.name, self.dir, dirs_exist_ok=True)
            return
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.dry()
        self.b("freeze", ok=True)
        self.b("eval", ok=True)
        self.b("evidence", "add", "E1", "--source", "results.json#a", ok=True)
        self.b("evidence", "add", "E2", "--source", "results.json#b", ok=True)
        self.b("evidence", "add", "E3", "--expr", "100 * (1 - E2 / E1)", ok=True)
        self.b("evidence", "add", "T1", "--source", "results.json#ta", ok=True)
        self.b("evidence", "add", "T2", "--source", "results.json#tb", ok=True)
        self.b("evidence", "add", "T3", "--expr", "100 * (T2 / T1 - 1)", ok=True)
        self.judge()
        kept = RunCase.judged[getattr(self, "schema", None)] = tempfile.TemporaryDirectory()
        shutil.copytree(self.dir, kept.name, dirs_exist_ok=True)

    def judge(self):
        """Record a verdict for every test on the card, from the numbers of the evaluation."""
        for t, v, e in (("S1", "pass", "E3"), ("K1", "pass", "E1,E2"), ("M1", "fail", "T3"), ("P1", "pass", "E3")):
            self.b("verdict", t, v, "--evidence", e, ok=True)

    def verify(self, result="confirmed", report="report.md", text="CONFIRMED: the numbers hold.\n"):
        """Pack the request, write the verifier's report and record it."""
        self.b("verify", "pack", ok=True)
        (self.dir / report).write_text(text)
        self.b("verify", "record", "--by", "v", "--result", result, "--independent", "--report", report, ok=True)

    def g3(self):
        """A fresh search after the verification, and the last gate."""
        with open(self.dir / "novelty.md", "a") as f:
            f.write("| 11 | 2026-02-01 | web | fresh search | nothing found | open |\n")
        self.b("gate", "g3", ok=True)

    @property
    def state(self):
        return json.loads((self.dir / ".burhan" / "state.json").read_text())
