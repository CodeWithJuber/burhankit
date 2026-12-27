"""Shared fixtures: a small run (card, sealed data, evaluation script) and the commands that drive it."""
import json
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

## Given, not learned
none

## Budget
small
"""

CLAIM = """# Claim

Status: {status}

## What failed
{failed}

## Claim
B had {number} lower error than A.

## Scope
One data set.

## Layers
### Established
none
### Measured
S1 passed.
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

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name).resolve()

    def tearDown(self):
        self.tmp.cleanup()

    def b(self, *args, stdin=None, ok=None):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "burhan"), *args], cwd=self.dir,
                           capture_output=True, text=True, input=stdin)
        if ok is True:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        if ok is False:
            self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def hook(self, kind, **data):
        data.setdefault("cwd", str(self.dir))
        return self.b("hook", kind, stdin=json.dumps(data))

    def claim(self, status="claimed", failed="M1 failed.", number="{{E3:.1f}}%", open_="none", devs="none"):
        (self.dir / "claim.md").write_text(CLAIM.format(status=status, failed=failed, number=number, open=open_, devs=devs))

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
        self.start()
        self.gates()
        self.b("seal", "heldout.json", ok=True)
        self.dry()
        self.b("freeze", ok=True)
        self.b("eval", "--", sys.executable, "evaluate.py", ok=True)
        self.b("evidence", "add", "E1", "--source", "results.json#a", ok=True)
        self.b("evidence", "add", "E2", "--source", "results.json#b", ok=True)
        self.b("evidence", "add", "E3", "--expr", "100 * (1 - E2 / E1)", ok=True)
        for t, v in (("S1", "pass"), ("K1", "pass"), ("M1", "fail"), ("P1", "pass")):
            self.b("verdict", t, v, ok=True)

    @property
    def state(self):
        return json.loads((self.dir / ".burhan" / "state.json").read_text())
