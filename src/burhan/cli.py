"""Burhan command line. Standard library only. Tested on Python 3.11 and 3.13.

A run lives in one folder:

  card.md        the problem card, frozen before any test data is opened
  novelty.md     the search log behind gate G1
  evidence.json  the ledger every claimed number is read from
  claim.md       the claim, with {{E1}} placeholders instead of typed numbers
  .burhan/       machine state and logs, written only by this tool
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import operator
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

from . import __version__, guard, stats as _stats

try:
    import fcntl
except ImportError:     # Windows
    fcntl = None
    import msvcrt

STATE_DIR = ".burhan"
TEMPLATES = Path(__file__).parent / "templates"
STATUS_LADDER = ["draft", "claimed", "machine_checked", "independently_checked",
                 "human_explained", "peer_reviewed", "accepted"]
# which test kinds a card must hold, by research type: Success, Kill, Must-not-move
TYPES = {"empirical": "SKM", "analysis": "SKM", "build": "SKM", "math": "SK", "review": "SK"}
TYPE_HINTS = {
    "empirical": "Empirical: S compares against the strongest baseline AND the control that differs only in the claimed factor. K is measured where the mechanism acts. M names a number the change should leave alone.",
    "analysis": "Data analysis: the analysis plan is a frozen file. S and K are stated on held-out data. M names a quantity your method should not change (a placebo outcome, an untouched subgroup).",
    "build": "Engineering: S is a benchmark target against the best existing tool. K is the failure you would accept as proof the design is wrong. M is a behaviour that must not regress.",
    "math": "Mathematics: S is the statement proved, with how the proof is checked (formal checker, or an independent re-derivation). K is a counterexample search over small cases, run by code.",
    "review": "Literature review: the search protocol and inclusion rules are frozen files. S is the question answered with the evidence grade. K is the finding that would overturn your conclusion.",
}
CARD_REQUIRED = ["Question", "In plain words", "Gap measure", "Strongest baseline", "Hypothesis",
                 "Tests", "Data and seeds", "Frozen files", "Given, not learned"]
CLAIM_REQUIRED = ["What failed", "Claim", "Scope", "Established", "Measured", "Inference",
                  "Conjecture", "Open", "Given, not learned"]
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
PH_RE = re.compile(r"\{\{\s*([A-Za-z]\w*)\s*(?::([^}]+))?\}\}")
TEST_RE = re.compile(r"^\s*[-*]\s*\**([SKMP]\d+)\**\s*[:.)]\s*(.+)$")
# every state can be opened with the lens; "stuck" is a stuck point at any state
LENS_STATES = ["S0", "S1", "G1", "G2", "S2", "S3", "S4", "S5", "S6", "D", "A", "R", "Decide",
               "S7", "S8", "G3", "S9", "S10", "stuck"]
# the author's words give +10, +20 and so on, and -10 when wrong; half and jump come from the URA document
STEP_RE = re.compile(r"^([+-][1-9]\d*0)%?$|^(half|jump)$")


# ---------------------------------------------------------------- helpers
def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def die(msg, code=1):
    print("burhan: " + msg, file=sys.stderr)
    sys.exit(code)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_root(start=None):
    p = Path(start or os.getcwd()).resolve()
    for d in [p, *p.parents]:
        if (d / STATE_DIR / "state.json").is_file():
            return d
    return None


def strip_comments(text):
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def sections(text):
    """Heading title -> body text up to the next heading. Headings inside code fences are ignored."""
    out, cur, buf, in_code = {}, None, [], False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
        m = None if in_code else re.match(r"^#{1,4}\s+(.*?)\s*$", line)
        if m:
            if cur is not None:
                out[cur] = "\n".join(buf).strip()
            cur, buf = m.group(1).strip(), []
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        out[cur] = "\n".join(buf).strip()
    return out


class FolderLock:
    """An advisory lock on a folder. The system drops it when its holder dies, so it can never go stale."""

    def __init__(self, path):
        self.path, self.fd = Path(path), None

    def take(self, wait=True):
        """Returns False when another process holds the lock and wait is off."""
        fd = os.open(self.path, os.O_RDONLY) if fcntl else os.open(self.path / ".lock", os.O_RDWR | os.O_CREAT)
        while True:
            try:
                if fcntl:
                    fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
                else:
                    msvcrt.locking(fd, msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
                self.fd = fd
                return True
            except OSError:
                if not wait:
                    os.close(fd)
                    return False

    def drop(self):
        if self.fd is not None:
            if fcntl:
                fcntl.flock(self.fd, fcntl.LOCK_UN)     # also frees it for a child that inherited it
            os.close(self.fd)
            self.fd = None


class Run:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.path = self.root / STATE_DIR / "state.json"
        self.lock = FolderLock(self.root / STATE_DIR)
        self.reload()

    def reload(self):
        self.state = json.loads(self.path.read_text())

    def pause(self):
        """Let other burhan commands write to the run while a long command works."""
        self.lock.drop()

    def resume(self):
        """Take the run back and read what the others wrote."""
        self.lock.take()
        self.reload()

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=1, sort_keys=True) + "\n")
        tmp.replace(self.path)

    def log(self, event, **data):
        with open(self.root / STATE_DIR / "log.jsonl", "a") as f:
            f.write(json.dumps({"time": now(), "event": event, **data}) + "\n")

    def rel(self, p):
        try:
            return Path(p).resolve().relative_to(self.root).as_posix()
        except ValueError:
            return None

    @property
    def pilot(self):
        return self.state.get("mode") == "pilot"

    @property
    def gated(self):
        """Full and light runs pass G1 and G2. A pilot practises on a known result; a validation
        run tests an existing claim under new conditions, so novelty was gated in the parent run."""
        return self.state.get("mode") in ("full", "light")

    def deviation(self, text, posthoc):
        devs = self.state.setdefault("deviations", [])
        d = {"id": "D%d" % (len(devs) + 1), "time": now(), "text": text, "after_eval": bool(posthoc)}
        devs.append(d)
        self.log("deviation", **d)
        return d["id"]


def get_run(args):
    root = find_root(getattr(args, "dir", None))
    if not root:
        die("no run found here. Start one with: burhan init")
    run = Run(root)
    run.resume()    # one command at a time; the lock is dropped when the process ends
    if _held_dir(run).is_dir():
        rehearsal = _rehearsal_lock(run)
        if rehearsal.take(wait=False):     # nobody is rehearsing: a rehearsal died
            for line in _release_sealed(run):
                print("burhan: " + line, file=sys.stderr)
            rehearsal.drop()
    return run


def _held_dir(run):
    return run.root / STATE_DIR / "held"


def _rehearsal_lock(run):
    return FolderLock(_held_dir(run))


def _hold_sealed(run):
    """Move sealed files out of reach for the length of a rehearsal."""
    held = _held_dir(run)
    held.mkdir(parents=True, exist_ok=True)
    for rel in run.state.get("sealed", {}):
        src = run.root / rel
        if src.is_file():
            dst = held / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.rename(dst)


def _spare_name(path):
    """A free name beside a file the rehearsal wrote where sealed data belongs."""
    n, spare = 1, path.with_name(path.name + ".from_rehearsal")
    while spare.exists():
        n += 1
        spare = path.with_name("%s.from_rehearsal%d" % (path.name, n))
    return spare


def _release_sealed(run):
    """Put sealed files back. Whatever now sits in their place is kept under another name, never
    deleted. Returns one line for every problem found."""
    held, problems = _held_dir(run), []
    for src in sorted(held.rglob("*")):
        if not src.is_file() or src.name in (".pid", ".lock"):
            continue
        rel = src.relative_to(held).as_posix()
        dst = run.root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            spare = _spare_name(dst)
            dst.rename(spare)
            problems.append("the rehearsal wrote %s, which is the name of sealed data. Its file is now %s "
                            "and the sealed file is back in place" % (rel, spare.relative_to(run.root).as_posix()))
        src.rename(dst)
        if sha256(dst) != run.state.get("sealed", {}).get(rel):
            problems.append("sealed file %s changed while it was set aside" % rel)
    (held / ".pid").unlink(missing_ok=True)     # written by version 0.1.0
    for d in sorted([held, *held.rglob("*")], reverse=True):
        try:
            d.rmdir()       # only empty folders go; a file that could not be put back stays where it is
        except OSError:
            pass
    return problems


def _manifest(run):
    """Every file in the run folder with its size and time, so a verifier can check what existed when."""
    out = []
    for path in sorted(run.root.rglob("*")):
        rel = path.relative_to(run.root).as_posix()
        if path.is_file() and not rel.startswith((STATE_DIR + "/", ".git/")) and "__pycache__" not in rel:
            stt = path.stat()
            out.append({"file": rel, "bytes": stt.st_size,
                        "modified": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stt.st_mtime))})
    return out


def _frozen_shas(run, files):
    return {f: sha256(run.root / f) for f in files if (run.root / f).is_file()}


def card_tests(card_text):
    body = sections(strip_comments(card_text)).get("Tests", "")
    out = {}
    for line in body.splitlines():
        m = TEST_RE.match(line)
        if m:
            out[m.group(1)] = m.group(2).strip()
    return out


def frozen_list(card_text):
    body = sections(strip_comments(card_text)).get("Frozen files", "")
    out = []
    for line in body.splitlines():
        m = re.match(r"^\s*[-*]\s*`?([^`\s]+)`?", line)
        if m and "TODO" not in line:
            out.append(m.group(1))
    return out


def novelty_rows(run):
    p = run.root / "novelty.md"
    if not p.is_file():
        return []
    rows = [l for l in strip_comments(p.read_text()).splitlines() if l.strip().startswith("|")]
    data = rows[2:] if len(rows) >= 2 else []
    return [r for r in data if len([c for c in r.strip().strip("|").split("|") if c.strip()]) >= 4]


# ---------------------------------------------------------------- evidence ledger
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow}
_FUNCS = {"min": min, "max": max, "abs": abs, "round": round, "sum": sum, "len": len,
          "mean": statistics.fmean, "median": statistics.median, "stdev": statistics.stdev,
          "sqrt": math.sqrt}


def safe_eval(expr, lookup):
    """Arithmetic over ledger ids. No attribute access, no imports, no names beyond the ledger."""
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.Name):
            return lookup(n.id)
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = ev(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, (ast.List, ast.Tuple)):
            return [ev(x) for x in n.elts]
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
            return _FUNCS[n.func.id](*[ev(a) for a in n.args])
        if isinstance(n, ast.Subscript):
            return ev(n.value)[ev(n.slice)]
        raise ValueError("not allowed in an evidence expression: %s" % type(n).__name__)
    return ev(ast.parse(expr, mode="eval"))


def load_ledger(run):
    p = run.root / "evidence.json"
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text())
    except json.JSONDecodeError as e:
        raise ValueError("evidence.json is not valid JSON: %s" % e)


def resolve(run, ledger, key, stack=()):
    if key in stack:
        raise ValueError("%s refers to itself" % key)
    if key not in ledger:
        raise ValueError("%s is not in evidence.json" % key)
    e = ledger[key]
    if "const" in e:
        return e["const"]
    if "source" in e:
        fname, _, path = e["source"].partition("#")
        fp = run.root / fname
        if not fp.is_file():
            raise ValueError("%s: file not found: %s" % (key, fname))
        data = json.loads(fp.read_text())
        for part in [x for x in path.split(".") if x]:
            if isinstance(data, list):
                data = data[int(part)]
            elif isinstance(data, dict) and part in data:
                data = data[part]
            else:
                raise ValueError("%s: no key '%s' in %s" % (key, part, fname))
        return data
    if "expr" in e:
        return safe_eval(e["expr"], lambda name: resolve(run, ledger, name, stack + (key,)))
    raise ValueError("%s needs one of: source, expr, const" % key)


def fmt(value, spec=None):
    if spec:
        return format(value, spec.strip())
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    return str(value) if isinstance(value, int) else format(value, ".4g")


def typed_numbers(text, strict=False):
    """Numbers typed by hand that look measured: decimals and percentages (every number when strict)."""
    t = strip_comments(text)
    t = re.sub(r"```.*?```", "", t, flags=re.S)
    t = re.sub(r"`[^`]*`", "", t)
    t = PH_RE.sub("", t)
    t = re.sub(r"\]\([^)]*\)", "]", t)
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"^Status:.*$", "", t, flags=re.M)
    pat = r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])" if strict else \
        r"(?<![\w.])\d+(?:\.\d+)?\s?(?:%|percent\b)|(?<![\w.])\d+\.\d+(?![\w.])"
    seen, out = set(), []
    for m in re.finditer(pat, t):
        if m.group(0) not in seen:
            seen.add(m.group(0))
            out.append(m.group(0))
    return out


# ---------------------------------------------------------------- checks
def claim_status(text):
    m = re.search(r"^Status:\s*([a-z_]+)", strip_comments(text), re.M)
    return m.group(1) if m else None


def run_checks(run, strict_numbers=False):
    """Every rule the kit can check by machine. Returns (errors, warnings)."""
    E, W = [], []
    st, root = run.state, run.root
    if run.gated:
        for g in ("g1", "g2"):
            if st.get("gates", {}).get(g, {}).get("result") != "pass":
                E.append("gate %s has not passed (burhan gate %s ...)" % (g.upper(), g))
    fz = st.get("freeze")
    verdicts = st.get("verdicts", {})
    if not fz:
        E.append("the problem card is not frozen (burhan freeze)")
    else:
        for f, meta in fz["files"].items():
            p = root / f
            if not p.is_file():
                E.append("frozen file is missing: %s" % f)
            elif sha256(p) != meta["sha"]:
                if meta.get("unlocked"):
                    W.append("%s was amended; it is re-hashed at the next eval" % f)
                else:
                    E.append("frozen file changed after freeze with no amend: %s" % f)
        for tid in fz["tests"]:
            if tid not in verdicts:
                E.append("no verdict recorded for test %s (burhan verdict %s pass|fail)" % (tid, tid))
    for f, sha in st.get("sealed", {}).items():
        p = root / f
        if not p.is_file():
            E.append("sealed file is missing: %s" % f)
        elif sha256(p) != sha:
            E.append("sealed file changed since it was sealed: %s" % f)

    cp = root / "claim.md"
    if not cp.is_file():
        E.append("claim.md is missing")
        return E, W
    text = strip_comments(cp.read_text())
    secs = sections(text)
    status = claim_status(text)
    if status not in STATUS_LADDER:
        E.append("claim.md needs a line 'Status: <level>' with one of: " + ", ".join(STATUS_LADDER))
        status = "draft"
    for s in CLAIM_REQUIRED:
        if not secs.get(s, "").strip():
            E.append("claim section '%s' is missing or empty (write 'none' when there is nothing)" % s)

    failed = sorted(t for t, v in verdicts.items() if v["result"] == "fail")
    wf = secs.get("What failed", "")
    for t in failed:
        if not re.search(r"\b%s\b" % re.escape(t), wf):
            E.append("failed test %s is not reported under 'What failed'" % t)
    if failed and re.search(r"nothing failed", wf, re.I):
        E.append("'What failed' says nothing failed, but these tests failed: " + ", ".join(failed))

    for num in typed_numbers(text, strict_numbers):
        E.append("typed number '%s' in claim.md: a measured number must come from the ledger as a "
                 "{{E..}} placeholder (put design constants in backticks)" % num)
    try:
        ledger = load_ledger(run)
    except ValueError as e:
        ledger = {}
        E.append(str(e))
    for key, spec in sorted(set(PH_RE.findall(text))):
        try:
            fmt(resolve(run, ledger, key), spec or None)
        except Exception as e:  # report every unresolved number, whatever the cause
            E.append("placeholder {{%s}} does not resolve: %s" % (key, e))
    for tid, v in verdicts.items():
        for eid in v.get("evidence", []):
            if eid not in ledger:
                W.append("verdict %s cites %s, which is not in evidence.json" % (tid, eid))

    open_text = secs.get("Open", "") + "\n" + secs.get("Conjecture", "")
    for a in st.get("assumptions", []):
        if a["status"] == "open" and not re.search(r"\b%s\b" % a["id"], open_text):
            E.append("assumption %s is unresolved and not listed under Conjecture or Open: %s"
                     % (a["id"], a["text"][:70]))
    for d in st.get("deviations", []):
        if not re.search(r"\b%s\b" % d["id"], text):
            E.append("deviation %s is not reported in claim.md: %s" % (d["id"], d["text"][:70]))

    known = set(st.get("sources", []))
    nov = (root / "novelty.md").read_text() if (root / "novelty.md").is_file() else ""
    for u in sorted(set(re.findall(r"https?://[^\s)>\]]+", cp.read_text()))):
        u = u.rstrip(".,;")
        if u not in known and u not in nov:
            E.append("source cited but never logged as opened: %s (burhan source add URL)" % u)

    idx = STATUS_LADDER.index(status)
    ver = st.get("verification")
    if idx >= STATUS_LADDER.index("machine_checked"):
        evals = st.get("evals", [])
        if not evals or evals[-1]["exit"] != 0:
            E.append("status %s needs a frozen evaluation that ran and exited cleanly" % status)
    if idx >= STATUS_LADDER.index("independently_checked"):
        if not ver or not ver.get("independent") or ver.get("result") not in ("confirmed", "partly"):
            E.append("status %s needs a recorded verification by a separate verifier "
                     "(burhan verify pack, then burhan verify record)" % status)
    if ver and ver.get("result") == "refuted" and idx > 0:
        E.append("the verifier refuted the claim: set Status back to draft until it is revised")
    E.extend(lens_errors(run, idx))
    if run.pilot:
        if idx > 1:
            E.append("a method pilot cannot rise above 'claimed'")
        if "method pilot" not in text.lower():
            E.append("a method pilot must say 'method pilot' in the claim")
    if st.get("mode") == "validation" and "validation" not in text.lower():
        E.append("a validation run must name the claim it tests (say 'validation of ...')")
    return E, W


# ---------------------------------------------------------------- commands
def cmd_init(args):
    root = Path(args.dir or ".").resolve()
    root.mkdir(parents=True, exist_ok=True)
    sd = root / STATE_DIR
    if (sd / "state.json").exists():
        die("a run already exists in %s" % root)
    sd.mkdir(exist_ok=True)
    state = {"version": __version__, "created": now(), "type": args.type, "mode": args.mode,
             "lens": args.lens, "gates": {}, "loops": 0, "sealed": {}, "assumptions": [],
             "deviations": [], "sources": [], "evals": [], "verdicts": {}}
    (sd / "state.json").write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
    made = []
    card = (TEMPLATES / "card.md").read_text()
    card = card.replace("@TYPE@", args.type).replace("@MODE@", args.mode).replace("@HINT@", TYPE_HINTS[args.type])
    files = {"card.md": card, "novelty.md": (TEMPLATES / "novelty.md").read_text(),
             "claim.md": (TEMPLATES / "claim.md").read_text(), "evidence.json": "{}\n"}
    if args.lens != "none":
        files["lens.md"] = (TEMPLATES / ("lens_%s.md" % args.lens)).read_text()
    rules = (TEMPLATES / "AGENTS.md").read_text()
    files["AGENTS.burhan.md" if (root / "AGENTS.md").exists() else "AGENTS.md"] = rules
    for name, content in files.items():
        if not (root / name).exists():
            (root / name).write_text(content)
            made.append(name)
    run = Run(root)
    run.log("init", type=args.type, mode=args.mode, lens=args.lens)
    print("Run started in %s" % root)
    print("Created: " + ", ".join(made))
    print("Next: fill card.md, log searches in novelty.md, then: burhan gate g1 --verdict ...")


def cmd_status(args):
    run = get_run(args)
    st = run.state
    print("Burhan run: %s   type=%s mode=%s lens=%s" % (run.root, st["type"], st["mode"], st["lens"]))
    for g in ("g1", "g2", "g3"):
        r = st["gates"].get(g)
        extra = ""
        if r and g == "g1":
            extra = " (%s%s, %d searches)" % (r["verdict"], ", provisional" if r.get("provisional") else "", r["rows"])
        if r and g == "g2":
            extra = " (score %d)" % r["total"]
        print("  gate %s: %s%s" % (g.upper(), r["result"] if r else "not run", extra))
    print("  returns to problem choice: %d of 5" % st.get("loops", 0))
    fz = st.get("freeze")
    print("  card: %s" % ("frozen %s, tests %s" % (fz["time"], ", ".join(fz["tests"])) if fz else "not frozen"))
    print("  sealed files: %s" % (", ".join(st["sealed"]) or "none"))
    print("  evaluations run: %d" % len(st.get("evals", [])))
    for tid, v in sorted(st.get("verdicts", {}).items()):
        print("  verdict %s: %s" % (tid, v["result"].upper()))
    opens = [a for a in st.get("assumptions", []) if a["status"] == "open"]
    print("  open assumptions: %s" % (", ".join(a["id"] for a in opens) or "none"))
    print("  deviations: %s" % (", ".join(d["id"] for d in st.get("deviations", [])) or "none"))
    if lens_on(run):
        print("  lens lines: %s" % (", ".join(sorted(lens_done(run))) or "none"))
    print("  step shifts: %s" % (", ".join("%s %s at %s" % (a["id"], a["step"], a["at"])
                                          for a in st.get("attempts", [])) or "none"))
    ver = st.get("verification")
    print("  verification: %s" % ("%s by %s (independent: %s)" % (ver["result"], ver["by"], ver["independent"]) if ver else "none"))
    cp = run.root / "claim.md"
    print("  claim status: %s" % (claim_status(cp.read_text()) if cp.is_file() else "no claim.md"))
    print("Next: " + next_step(run))


def _needs_rehearsal(run):
    """Full and validation runs with an evaluation script rehearse it before the freeze."""
    return run.state.get("mode") in ("full", "validation") and "M" in TYPES[run.state["type"]]


def next_step(run):
    st = run.state
    if run.gated and st["gates"].get("g1", {}).get("result") != "pass":
        return "log at least the required searches in novelty.md, then burhan gate g1 --verdict new|open|variant|known"
    if run.gated and st["gates"].get("g2", {}).get("result") != "pass":
        return "have a critic score the question, then burhan gate g2 --scores N,S,G,M,F --by NAME"
    if not st.get("freeze"):
        if _needs_rehearsal(run) and not any(d["exit"] == 0 for d in st.get("dry", [])):
            return ("finish card.md, seal held-out data (burhan seal FILE), rehearse the evaluation on "
                    "development data (burhan dry -- <command>), then burhan freeze")
        return "finish card.md, seal held-out data (burhan seal FILE), then burhan freeze"
    if not st.get("evals") and not st.get("verdicts"):
        return "run the frozen evaluation once: burhan eval -- <command>"
    missing = [t for t in st["freeze"]["tests"] if t not in st.get("verdicts", {})]
    if missing:
        return "record a verdict for: " + ", ".join(missing)
    errors, _ = run_checks(run)
    if errors:
        return "write claim.md from the ledger, then burhan check (%d problems now)" % len(errors)
    if not st.get("verification"):
        return "burhan verify pack, hand it to a separate verifier, then burhan verify record"
    if st["gates"].get("g3", {}).get("result") != "pass" and not run.pilot:
        return "burhan gate g3"
    return "hand off: the run passes every machine check"


def cmd_gate(args):
    run = get_run(args)
    st = run.state
    gates = st.setdefault("gates", {})
    if run.gated and args.gate in ("g1", "g2") and lens_on(run) \
            and args.gate.upper() not in lens_done(run):
        die("record the lens line for %s first: burhan lens %s --passage ... --source ... --action ..."
            % (args.gate.upper(), args.gate.upper()))
    if not run.gated and args.gate in ("g1", "g2"):
        print("Gates G1 and G2 are skipped in %s mode. A pilot is never presented as research; "
              "a validation run names the claim it tests." % st["mode"])
        return
    if args.gate == "g1":
        if not args.verdict:
            die("g1 needs --verdict new|open|variant|known")
        rows = novelty_rows(run)
        need = args.min_searches or (3 if st["mode"] == "light" else 10)
        if len(rows) < need:
            die("novelty.md logs %d searches; G1 needs at least %d. A search that finds nothing "
                "is not proof of novelty, so log the empty ones too." % (len(rows), need))
        ok = args.verdict in ("new", "open")
        gates["g1"] = {"result": "pass" if ok else "fail", "verdict": args.verdict, "rows": len(rows),
                       "provisional": bool(args.provisional), "note": args.note or "", "time": now()}
    elif args.gate == "g2":
        if gates.get("g1", {}).get("result") != "pass":
            die("G1 has not passed yet")
        if not args.scores or not args.by:
            die("g2 needs --scores N,S,G,M,F (each 0, 1 or 2) and --by NAME (a critic who is not the generator)")
        try:
            s = [int(x) for x in args.scores.split(",")]
        except ValueError:
            s = []
        if len(s) != 5 or any(x not in (0, 1, 2) for x in s):
            die("--scores takes five values of 0, 1 or 2: novelty, significance, generality, mechanism, feasibility")
        ok = sum(s) >= 7 and s[0] > 0 and s[1] > 0
        gates["g2"] = {"result": "pass" if ok else "fail", "total": sum(s), "by": args.by, "time": now(),
                       "scores": dict(zip(["novelty", "significance", "generality", "mechanism", "feasibility"], s)),
                       "standard_needed": args.standard or "", "note": args.note or ""}
    else:
        errors, _ = run_checks(run)
        reasons = list(errors)
        ver = st.get("verification")
        if not ver or not ver.get("independent") or ver.get("result") not in ("confirmed", "partly"):
            reasons.append("no independent verification is recorded")
        g1 = gates.get("g1")
        if g1 and len(novelty_rows(run)) <= g1["rows"]:
            reasons.append("no fresh novelty search since G1: search again and log it in novelty.md")
        if lens_on(run) and "G3" not in lens_done(run):
            reasons.append("no lens line for G3 (burhan lens G3 ...)")
        if not g1 and not novelty_rows(run):
            reasons.append("no search is logged in novelty.md. A run without G1 (validation or pilot) still "
                           "checks, before the claim, whether someone else already tested it")
        ok = not reasons
        gates["g3"] = {"result": "pass" if ok else "fail", "time": now(), "reasons": reasons}
        for r in reasons:
            print("  - " + r)
    res = gates[args.gate]
    if res["result"] == "fail" and args.gate in ("g1", "g2"):
        st["loops"] = st.get("loops", 0) + 1
    run.save()
    run.log("gate", gate=args.gate, **res)
    print("Gate %s: %s" % (args.gate.upper(), res["result"].upper()))
    if res["result"] == "fail" and args.gate in ("g1", "g2"):
        if st["loops"] >= 5:
            print("Five returns used. Report the best candidates and what each lacks, then stop.")
        else:
            print("Back to problem choice (return %d of 5): reframe the question in card.md." % st["loops"])
    if res["result"] == "fail":
        sys.exit(1)


def cmd_assume(args):
    run = get_run(args)
    items = run.state.setdefault("assumptions", [])
    if args.action == "add":
        a = {"id": "A%d" % (len(items) + 1), "text": args.text, "status": "open", "time": now()}
        items.append(a)
        run.save()
        run.log("assume", **a)
        print("%s logged as OPEN. Resolve it by measuring it or sourcing it, or carry it in the claim "
              "under Conjecture or Open." % a["id"])
    elif args.action == "resolve":
        for a in items:
            if a["id"] == args.text:
                if not args.how or not args.evidence:
                    die("resolve needs --how measured|sourced|dropped and --evidence '...'")
                if args.how == "measured" and not args.covers:
                    die("a measurement resolves an assumption only for the cases it covered. Say which: "
                        "--covers 'the cases, range or conditions that were measured'. If the method will "
                        "meet cases outside that, log them as a separate assumption.")
                a.update(status=args.how, evidence=args.evidence, resolved=now())
                if args.covers:
                    a["covers"] = args.covers
                run.save()
                run.log("assume_resolved", **a)
                print("%s resolved: %s" % (a["id"], args.how))
                return
        die("no assumption with id %s" % args.text)
    else:
        for a in items:
            print("%s [%s] %s%s" % (a["id"], a["status"], a["text"],
                                    ("  (covers: %s)" % a["covers"]) if a.get("covers") else ""))
        if not items:
            print("no assumptions logged")


def lens_on(run):
    return run.state.get("lens", "none") != "none"


def lens_done(run):
    """States that have a lens line or a written skip."""
    return {r["state"] for r in run.state.get("lens_log", [])}


def lens_required(run, status_idx):
    """States whose lens line must exist before a claim at this status. Others stay available."""
    need = ["S0", "S1"] + (["G1", "G2"] if run.gated else []) + ["S2", "S3", "S4", "S5", "S6", "S7", "S9"]
    if any(v["result"] == "fail" for v in run.state.get("verdicts", {}).values()):
        need += ["D", "A", "stuck"]
    elif any(a["step"] == "jump" for a in run.state.get("attempts", [])):
        need.append("stuck")    # a planned jump means the small steps were used up
    if status_idx >= STATUS_LADDER.index("independently_checked"):
        need.append("S8")
    return need


def lens_errors(run, status_idx):
    if not lens_on(run):
        return []
    done = lens_done(run)
    return ["no lens line for %s (burhan lens %s --passage ... --source ... --action ..., or --skip REASON%s)"
            % (s, s, "" if s != "stuck" else "; a stuck point cannot be skipped")
            for s in lens_required(run, status_idx) if s not in done]


def cmd_lens(args):
    run = get_run(args)
    if args.state == "stuck" and args.skip:
        die("a stuck point cannot be skipped: write its lens line before the stuck part becomes its own run")
    if not args.skip and not (args.passage and args.source and args.action):
        die("a lens line needs --passage, --source (translation and tafsir, fetched with a source tool) "
            "and --action (the one action it led to), or --skip REASON")
    if args.state == "stuck" and not args.at:
        die("say where the work is stuck: --at STATE")
    if not lens_on(run):    # the lens can be turned on at any state, e.g. the first time the work is stuck
        run.state["lens"] = "quranic"
        lp = run.root / "lens.md"
        if not lp.exists():
            lp.write_text((TEMPLATES / "lens_quranic.md").read_text())
        run.log("lens_enabled", lens="quranic")
        print("Quranic lens turned on for this run; from now on burhan check asks for its lines.")
    row = {"state": args.state, "at": args.at or "", "passage": args.passage or "", "source": args.source or "",
           "action": args.action or "", "skip": args.skip or "", "time": now()}
    run.state.setdefault("lens_log", []).append(row)
    run.save()
    run.log("lens", **row)
    label = "stuck at %s" % args.at if args.state == "stuck" else args.state
    with open(run.root / "lens.md", "a") as f:
        f.write("| %s | %s | %s | %s | %s |\n" % (label, "skipped" if args.skip else "recorded", row["passage"],
                                                 row["source"], row["action"] or "skip: " + row["skip"]))
    print("lens line recorded for %s" % label)


def cmd_adjust(args):
    run = get_run(args)
    if not STEP_RE.match(args.step):
        die("--step is a signed multiple of ten (+10, +20, -10, ...), or half, or jump. A step of 10 turns "
            "the thinking 36 degrees of a full 360; say in --change what shifted")
    row = {"id": "T%d" % (len(run.state.get("attempts", [])) + 1), "at": args.at, "change": args.change,
           "step": args.step, "gap_before": args.before or "", "gap_after": args.after or "",
           "why": args.why or "", "time": now()}
    run.state.setdefault("attempts", []).append(row)
    run.save()
    run.log("adjust", **row)
    print("%s recorded: %s at %s, step %s" % (row["id"], args.change, args.at, args.step))
    if args.step == "jump" and "stuck" not in lens_done(run):
        print("A jump means the small steps are used up: record the stuck point, burhan lens stuck --at %s ..."
              % args.at)


def cmd_source(args):
    run = get_run(args)
    src = run.state.setdefault("sources", [])
    if args.url not in src:
        src.append(args.url)
    run.save()
    run.log("source", url=args.url, title=args.title or "")
    print("logged as opened: %s" % args.url)


def cmd_seal(args):
    run = get_run(args)
    if run.state.get("evals"):
        die("an evaluation has already run: nothing new can be sealed")
    for f in args.files:
        rel = run.rel(f)
        if rel is None or not (run.root / rel).is_file():
            die("not a file inside the run folder: %s" % f)
        run.state["sealed"][rel] = sha256(run.root / rel)
        age = max(0, int(time.time() - (run.root / rel).stat().st_mtime))
        run.state.setdefault("seal_times", {})[rel] = {"sealed": now(), "seconds_unsealed": age}
        print("sealed %s  sha256 %s  (it existed for %d s before sealing; that is on record)"
              % (rel, run.state["sealed"][rel][:12], age))
    run.save()
    run.log("seal", files=args.files)
    print("Sealed data stays closed until `burhan freeze`, and is then opened only by `burhan eval`.")


def cmd_freeze(args):
    run = get_run(args)
    st = run.state
    if st.get("freeze"):
        die("the card is already frozen. To change a frozen file: burhan amend FILE --reason '...'")
    cardp = run.root / "card.md"
    text = strip_comments(cardp.read_text())
    secs = sections(text)
    errs = []
    for s in CARD_REQUIRED:
        if not secs.get(s, "").strip():
            errs.append("card section '%s' is missing or empty" % s)
        elif "TODO" in secs[s]:
            errs.append("card section '%s' still says TODO" % s)
    tests = card_tests(text)
    for kind, name in (("S", "success"), ("K", "kill"), ("M", "must-not-move")):
        if kind in TYPES[st["type"]] and not any(t.startswith(kind) for t in tests):
            errs.append("no %s test: add a line '- %s1: ...' under Tests" % (name, kind))
    files = frozen_list(text)
    if not files:
        errs.append("no frozen files listed: name the evaluation script or analysis plan under 'Frozen files'")
    for f in files:
        if not (run.root / f).is_file():
            errs.append("frozen file not found: %s" % f)
    if run.gated:
        for g in ("g1", "g2"):
            if st["gates"].get(g, {}).get("result") != "pass":
                errs.append("gate %s has not passed" % g.upper())
    if "M" in TYPES[st["type"]] and not st.get("sealed") and not args.no_sealed:
        errs.append("no held-out data is sealed (burhan seal FILE). If this run truly has none, "
                    "pass --no-sealed 'reason'; it is logged as a deviation")
    if _needs_rehearsal(run) and not args.no_dry and not errs:
        cur = _frozen_shas(run, files)
        if not any(d["exit"] == 0 and d.get("files") == cur for d in st.get("dry", [])):
            errs.append("no clean rehearsal of the evaluation as it now stands. Run it on development data: "
                        "burhan dry -- <command>. If a rehearsal is truly impossible, pass --no-dry 'reason'; "
                        "it is logged as a deviation")
    if errs:
        for e in errs:
            print("  - " + e)
        die("the card cannot be frozen yet (%d problems)" % len(errs))
    st["freeze"] = {"time": now(), "tests": tests,
                    "files": {f: {"sha": sha256(run.root / f), "unlocked": False} for f in ["card.md"] + files}}
    if args.no_sealed:
        run.deviation("no sealed held-out data: %s" % args.no_sealed, posthoc=False)
    if args.no_dry and _needs_rehearsal(run):
        run.deviation("evaluation frozen without a rehearsal: %s" % args.no_dry, posthoc=False)
    present = _manifest(run)
    (run.root / STATE_DIR / "manifest_freeze.json").write_text(json.dumps(present, indent=1) + "\n")
    st["freeze"]["files_present"] = len(present)
    run.save()
    run.log("freeze", tests=list(tests), files=["card.md"] + files)
    print("Frozen: card.md and %s" % ", ".join(files))
    print("Tests on record: " + ", ".join(sorted(tests)))
    print("Next: burhan eval -- <the frozen evaluation command>")


def cmd_dry(args):
    """Rehearse the evaluation on development data. Sealed files are out of reach while it runs."""
    run = get_run(args)
    st = run.state
    cmd = list(args.cmd or [])
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        die("usage: burhan dry -- <the evaluation command, pointed at development data>")
    files = [f for f in frozen_list((run.root / "card.md").read_text()) if (run.root / f).is_file()]
    if not files:
        die("name the evaluation script under 'Frozen files' on the card first")
    joined = " ".join(cmd)
    if not any(f in joined or Path(f).name in joined for f in files):
        die("the rehearsal must run a file the card will freeze (%s)" % ", ".join(files))
    shas = _frozen_shas(run, files)
    _held_dir(run).mkdir(exist_ok=True)
    rehearsal = _rehearsal_lock(run)
    if not rehearsal.take(wait=False):
        die("a rehearsal is already running in this run")
    t0 = time.time()
    problems = []
    _hold_sealed(run)
    run.pause()
    try:
        # the child inherits the lock: if this process is killed, the files stay hidden until the child ends
        proc = subprocess.run(cmd, cwd=run.root, capture_output=True, text=True,
                              **({"pass_fds": (rehearsal.fd,)} if fcntl else {}))
    finally:
        run.resume()
        problems = _release_sealed(run)
        rehearsal.drop()
    st = run.state
    code = proc.returncode or (1 if problems else 0)
    dries = st.setdefault("dry", [])
    n = len(dries) + 1
    logp = run.root / STATE_DIR / ("dry_%d.log" % n)
    logp.write_text(proc.stdout + ("\n--- stderr ---\n" + proc.stderr if proc.stderr else ""))
    sys.stdout.write(proc.stdout[-6000:])
    sys.stderr.write(proc.stderr[-3000:])
    entry = {"n": n, "time": now(), "cmd": cmd, "exit": code, "files": shas,
             "seconds": round(time.time() - t0, 1), "log": "%s/dry_%d.log" % (STATE_DIR, n)}
    dries.append(entry)
    run.save()
    run.log("dry", **entry)
    print("\nburhan: rehearsal #%d finished with exit code %d in %.1f s (log: %s)"
          % (n, code, entry["seconds"], entry["log"]))
    for line in problems:
        print("PROBLEM: " + line)
    if st.get("sealed"):
        print("Sealed files were out of reach while it ran. A 'file not found' on one of them means the "
              "rehearsal tried to open held-out data.")
    if code:
        print("Fix it and rehearse again. The freeze needs a clean rehearsal of the script as it stands.")
    else:
        print("Time one unit of the real work the same way before you write the budget on the card.")
    sys.exit(code)


def _accept_unlocked(run):
    """Re-hash files that were unlocked by an amend. Returns frozen files changed with no amend."""
    changed = []
    for f, meta in run.state["freeze"]["files"].items():
        p = run.root / f
        cur = sha256(p) if p.is_file() else None
        if cur != meta["sha"]:
            if meta.get("unlocked"):
                meta["sha"] = cur
            else:
                changed.append(f)
        meta["unlocked"] = False
    return changed


def cmd_eval(args):
    run = get_run(args)
    st = run.state
    if not st.get("freeze"):
        die("freeze the card first (burhan freeze). The test is written before the result.")
    cmd = list(args.cmd or [])
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        die("usage: burhan eval [--reason '...'] -- <command>")
    changed = _accept_unlocked(run)
    if changed:
        die("frozen file changed since freeze: %s. Log it first: burhan amend FILE --reason '...'" % ", ".join(changed))
    for f, sha in st.get("sealed", {}).items():
        if not (run.root / f).is_file() or sha256(run.root / f) != sha:
            die("sealed file is missing or changed: %s" % f)
    frozen = [f for f in st["freeze"]["files"] if f != "card.md"]
    joined = " ".join(cmd)
    if not any(f in joined or Path(f).name in joined for f in frozen):
        die("the evaluation command must run a frozen file (%s)" % ", ".join(frozen))
    evals = st.setdefault("evals", [])
    if evals and not args.reason:
        die("the sealed data was already opened by evaluation #%d. A rerun needs --reason '...' "
            "and is logged as a deviation." % len(evals))
    run.save()      # keeps the hashes accepted above
    t0 = time.time()
    run.pause()
    try:
        proc = subprocess.run(cmd, cwd=run.root, capture_output=True, text=True)
    finally:
        run.resume()
    evals = run.state.setdefault("evals", [])
    n = len(evals) + 1
    logp = run.root / STATE_DIR / ("eval_%d.log" % n)
    logp.write_text(proc.stdout + ("\n--- stderr ---\n" + proc.stderr if proc.stderr else ""))
    sys.stdout.write(proc.stdout[-6000:])
    sys.stderr.write(proc.stderr[-3000:])
    entry = {"n": n, "time": now(), "cmd": cmd, "exit": proc.returncode,
             "seconds": round(time.time() - t0, 1), "log": "%s/eval_%d.log" % (STATE_DIR, n)}
    evals.append(entry)
    if n > 1:
        run.deviation("evaluation rerun #%d: %s" % (n, args.reason), posthoc=True)
    run.save()
    run.log("eval", **entry)
    print("\nburhan: evaluation #%d finished with exit code %d (log: %s)" % (n, proc.returncode, entry["log"]))
    sys.exit(proc.returncode)


def cmd_amend(args):
    run = get_run(args)
    fz = run.state.get("freeze")
    if not fz:
        die("nothing is frozen yet")
    rel = run.rel(args.file)
    if rel not in fz["files"]:
        die("%s is not a frozen file (frozen: %s)" % (args.file, ", ".join(fz["files"])))
    fz["files"][rel]["unlocked"] = True
    did = run.deviation("amended %s: %s" % (rel, args.reason), posthoc=bool(run.state.get("evals")))
    run.save()
    print("%s logged. %s is unlocked for editing and is re-hashed at the next eval." % (did, rel))
    print("The claim must report %s." % did)


def cmd_verdict(args):
    run = get_run(args)
    st = run.state
    fz = st.get("freeze")
    if not fz:
        die("freeze the card first")
    if args.test not in fz["tests"]:
        die("%s is not a test on the frozen card (tests: %s)" % (args.test, ", ".join(sorted(fz["tests"]))))
    if not st.get("evals") and not args.manual:
        die("no evaluation has run. Run `burhan eval -- ...` first, or pass --manual 'how it was judged'.")
    v = st.setdefault("verdicts", {})
    if args.test in v and v[args.test]["result"] != args.result:
        if not args.reason:
            die("%s already has the verdict %s. Changing it needs --reason '...' and is logged as a deviation."
                % (args.test, v[args.test]["result"]))
        run.deviation("verdict for %s changed from %s to %s: %s"
                      % (args.test, v[args.test]["result"], args.result, args.reason), posthoc=True)
    v[args.test] = {"result": args.result, "time": now(), "note": args.note or "",
                    "evidence": [e for e in (args.evidence or "").split(",") if e],
                    "manual": args.manual or ""}
    run.save()
    run.log("verdict", test=args.test, **v[args.test])
    print("%s: %s   (%s)" % (args.test, args.result.upper(), fz["tests"][args.test][:80]))
    if args.result == "fail":
        print("A failed test stands as written. Report %s first, under 'What failed' in claim.md." % args.test)


def cmd_evidence(args):
    run = get_run(args)
    p = run.root / "evidence.json"
    ledger = load_ledger(run)
    if args.action == "add":
        given = [x for x in (args.source, args.expr, args.const) if x is not None]
        if not args.id or len(given) != 1:
            die("usage: burhan evidence add ID (--source file.json#key.path | --expr '100*(1-E1/E2)' | --const 3)")
        entry = {"note": args.note or ""}
        if args.source is not None:
            entry["source"] = args.source
        elif args.expr is not None:
            entry["expr"] = args.expr
        else:
            entry["const"] = json.loads(args.const)
        ledger[args.id] = entry
        try:
            val = resolve(run, ledger, args.id)
        except Exception as e:
            die("%s does not resolve: %s" % (args.id, e))
        p.write_text(json.dumps(ledger, indent=1) + "\n")
        run.log("evidence", id=args.id, **entry)
        print("%s = %s" % (args.id, fmt(val)))
    else:
        for key in ledger:
            try:
                print("%-6s = %-14s %s" % (key, fmt(resolve(run, ledger, key)),
                                           ledger[key].get("source") or ledger[key].get("expr") or "const"))
            except Exception as e:
                print("%-6s ! %s" % (key, e))
        if not ledger:
            print("the ledger is empty")


def render_claim(run):
    text = (run.root / "claim.md").read_text()
    ledger = load_ledger(run)
    used = []

    def sub(m):
        used.append(m.group(1))
        return fmt(resolve(run, ledger, m.group(1)), m.group(2))

    body = PH_RE.sub(sub, text)
    rows = ["", "## Provenance", "", "Every number above was read from these sources by `burhan render`.", "",
            "| Id | Value | Source |", "| --- | --- | --- |"]
    for key in dict.fromkeys(used):
        e = ledger[key]
        src = e.get("source") or ("computed: " + e["expr"] if "expr" in e else "constant")
        if "source" in e:
            fp = run.root / e["source"].partition("#")[0]
            src += " (sha256 %s)" % sha256(fp)[:12]
        rows.append("| %s | %s | %s |" % (key, fmt(resolve(run, ledger, key)), src.replace("|", "\\|")))
    return body.rstrip() + "\n" + "\n".join(rows) + "\n"


def cmd_render(args):
    run = get_run(args)
    try:
        out = render_claim(run)
    except Exception as e:
        die("cannot render: %s" % e)
    (run.root / "claim.rendered.md").write_text(out)
    print("wrote claim.rendered.md")


def cmd_check(args):
    run = get_run(args)
    errors, warnings = run_checks(run, strict_numbers=args.strict_numbers)
    for w in warnings:
        print("warn  " + w)
    for e in errors:
        print("FAIL  " + e)
    if errors:
        print("\n%d problem(s). The claim is not ready." % len(errors))
        sys.exit(1)
    print("PASS  every machine check holds. Status on the claim: %s"
          % claim_status((run.root / "claim.md").read_text()))


def cmd_verify(args):
    run = get_run(args)
    st = run.state
    if args.action == "pack":
        fz = st.get("freeze") or die("freeze and evaluate before asking for verification")
        verdicts = st.get("verdicts", {})
        order = sorted(fz["tests"], key=lambda t: (verdicts.get(t, {}).get("result") != "fail", t))
        L = ["# Verification request", "",
             "You are an independent verifier. You did not build this work. Try hard to show it is wrong.",
             "", "## Rules", "",
             "1. Work on a copy. Never modify the original folder.",
             "2. Recompute the key numbers with code you write yourself.",
             "3. Where it is cheap, rerun from scratch with a new seed, and test on data nobody has used.",
             "4. Audit for leakage: does anything read held-out data, future states or the answer?",
             "5. Check the comparison is fair: equal training, and a control that differs only in the claimed factor.",
             "6. For each claim report CONFIRMED, PARTLY or NOT CONFIRMED, with your numbers beside the claimed ones.",
             "7. Say whether the interpretation follows from the numbers. Fix nothing.", "",
             "## Pre-registered tests and their verdicts (failed first)", ""]
        for t in order:
            v = verdicts.get(t)
            L.append("- %s: %s. %s%s" % (t, (v["result"].upper() if v else "NO VERDICT"), fz["tests"][t],
                                        (" Note: " + v["note"]) if v and v.get("note") else ""))
        L += ["", "## Deviations logged", ""]
        L += ["- %s: %s" % (d["id"], d["text"]) for d in st.get("deviations", [])] or ["- none"]
        L += ["", "## Open assumptions", ""]
        L += ["- %s: %s" % (a["id"], a["text"]) for a in st.get("assumptions", []) if a["status"] == "open"] or ["- none"]
        L += ["", "## Assumptions marked as measured, and what the measurement covered", ""]
        L += ["- %s: %s Covered: %s. Evidence: %s" % (a["id"], a["text"], a.get("covers", "NOT STATED"), a.get("evidence", ""))
              for a in st.get("assumptions", []) if a["status"] == "measured"] or ["- none"]
        L += ["", "## Timeline", "", "- card frozen: %s" % fz["time"]]
        L += ["- %s existed for %d s before it was sealed" % (f, t["seconds_unsealed"])
              for f, t in st.get("seal_times", {}).items()]
        if fz.get("files_present") is not None:
            L.append("- %d files existed at the freeze; they are listed with their times in %s/manifest_freeze.json. "
                     "Check which models and results were made before the tests were fixed." % (fz["files_present"], STATE_DIR))
        L += ["", "## Claimed numbers", "", "| Id | Value | Source |", "| --- | --- | --- |"]
        ledger = load_ledger(run)
        for key in ledger:
            try:
                val = fmt(resolve(run, ledger, key))
            except Exception as e:
                val = "UNRESOLVED: %s" % e
            L.append("| %s | %s | %s |" % (key, val, ledger[key].get("source") or ledger[key].get("expr") or "constant"))
        L += ["", "## Frozen files (sha256)", ""]
        L += ["- %s  %s" % (f, m["sha"][:16]) for f, m in fz["files"].items()]
        L += ["", "## Evaluation runs", ""]
        L += ["- #%d: `%s` exit %d" % (e["n"], " ".join(e["cmd"]), e["exit"]) for e in st.get("evals", [])] or ["- none"]
        L += ["", "The claim itself is in claim.md. Read it after you have formed your own view of the numbers.", ""]
        (run.root / "verification_request.md").write_text("\n".join(L))
        run.log("verify_pack")
        print("wrote verification_request.md. Give it to a verifier with a separate context, or to a person.")
    else:
        if not args.by or not args.result:
            die("usage: burhan verify record --by NAME --result confirmed|partly|refuted [--independent] [--report FILE]")
        st["verification"] = {"by": args.by, "result": args.result, "independent": bool(args.independent),
                              "report": args.report or "", "time": now()}
        run.save()
        run.log("verify_record", **st["verification"])
        print("verification recorded: %s by %s" % (args.result, args.by))
        if not args.independent:
            print("Not marked independent: the status cannot rise above machine_checked.")
        if args.result == "partly":
            print("Partly confirmed: revise the claim to what was confirmed before raising its status.")


def cmd_stats(args):
    if args.action == "holm":
        ps = [float(x) for x in args.p.split(",")]
        out = {"p": ps, "p_holm": _stats.holm(ps)}
    else:
        if not args.a or not args.b:
            die("usage: burhan stats compare --a 1.0,1.2,0.9 --b 1.5,1.6,1.4 [--paired] [--out file.json]")
        a = [float(x) for x in args.a.split(",")]
        b = [float(x) for x in args.b.split(",")]
        out = _stats.compare(a, b, paired=args.paired)
    text = json.dumps(out, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n")
    print(text)


# ---------------------------------------------------------------- agent hooks
def _mentions(cmd, rel):
    name = Path(rel).name
    return rel in cmd or re.search(r"(?<![\w.-])%s(?![\w-])" % re.escape(name), cmd) is not None


def _runs_in_play(data):
    """Every run a tool call can touch: the one it works in, those its paths point into, and those
    below a folder it searches. An agent working in a parent folder is held to the same rules."""
    cwd = Path(data.get("cwd") or os.getcwd())
    tool, ti = data.get("tool_name", ""), data.get("tool_input") or {}
    if tool == "Bash":
        places = guard.named_paths(ti.get("command", ""), cwd)
        tops = [p for p in places if p.is_dir()]
    else:
        given = ti.get("file_path") or ti.get("notebook_path") or ti.get("path")
        places = {cwd, cwd / os.path.expanduser(given)} if given else {cwd}
        tops = [cwd / os.path.expanduser(ti.get("path") or ".")] if tool == "Grep" else []
    roots = {find_root(p) for p in places} - {None}
    for top in tops:
        if top not in roots:
            roots.update(d.resolve() for d in guard.runs_below(top, STATE_DIR))
    return cwd, sorted(roots)


def _deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": "Burhan: " + reason}}))
    return 0


def _pre_tool(data):
    cwd, roots = _runs_in_play(data)
    for root in roots:
        try:
            reason = _refusal(Run(root), cwd, data.get("tool_name", ""), data.get("tool_input") or {})
        except (OSError, ValueError):
            continue
        if reason:
            return _deny(reason)
    return 0


def _refusal(run, cwd, tool, ti):
    """Why this tool call may not go ahead in this run, or None."""
    st = run.state
    sealed, fz, opened = st.get("sealed", {}), st.get("freeze"), bool(st.get("evals"))
    sealed_msg = ("%s is sealed held-out data. It opens once, through `burhan eval -- <frozen evaluation>` "
                  "after `burhan freeze`. Looking at it earlier would let the result shape the test.")
    broad_msg = " This command or search would read it along with other files: name the files or folder you need."
    own_msg = "the run state is written only by the burhan CLI."
    frozen_msg = ("%s is frozen. If it must change, log the deviation first: "
                  "burhan amend %s --reason '...'. The claim will have to report it.")
    frozen = [f for f, m in (fz["files"] if fz else {}).items() if not m.get("unlocked")]
    record = run.root / STATE_DIR
    if tool == "Bash":
        cmd = ti.get("command", "")
        if guard.plain_kit_command(cmd):
            return None
        for rel in sealed:
            if not opened and _mentions(cmd, rel):
                return sealed_msg % rel
            if not opened and guard.reads(cmd, cwd, run.root / rel):
                return sealed_msg % rel + broad_msg
            if guard.writes(cmd, cwd, run.root / rel):
                return "%s is sealed data and must stay as it was sealed." % rel
        if guard.reads(cmd, cwd, record / "held" / "x") and _held_dir(run).is_dir():
            return "sealed data is set aside while a rehearsal runs."
        if guard.writes(cmd, cwd, record, tree=True) \
                or (STATE_DIR + "/" in cmd and re.search(r"\bpython[\d.]*\b.*(write|unlink|remove|rename|['\"][wa]b?\+?['\"])", cmd, re.S)):
            return own_msg
        for f in frozen:
            if guard.writes(cmd, cwd, run.root / f):
                return frozen_msg % (f, f)
        return None
    if tool == "Grep":
        for rel in sealed:
            if not opened and guard.search_reads(ti, cwd, run.root / rel):
                return sealed_msg % rel + broad_msg
        return None
    path = ti.get("file_path") or ti.get("notebook_path") or ""
    rel = run.rel(cwd / os.path.expanduser(path)) if path else None
    if not rel:
        return None
    if rel in sealed and (not opened or tool in WRITE_TOOLS):
        return sealed_msg % rel
    if rel.startswith(STATE_DIR + "/held/"):
        return "sealed data is set aside while a rehearsal runs."
    if tool in WRITE_TOOLS:
        if rel.startswith(STATE_DIR + "/"):
            return own_msg
        if rel in frozen:
            return frozen_msg % (rel, rel)
    return None


def hook(kind):
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    if kind == "pre-tool":
        return _pre_tool(data)
    root = find_root(data.get("cwd"))
    if not root:
        return 0
    try:
        run = Run(root)
    except Exception:
        return 0
    st = run.state

    if kind == "session-start":
        print("This folder holds a Burhan research run. Its rules are in AGENTS.md. Run state: type=%s, mode=%s, "
              "card %s, %d evaluation(s), verdicts: %s. Next step: %s"
              % (st["type"], st["mode"], "frozen" if st.get("freeze") else "not frozen", len(st.get("evals", [])),
                 ", ".join("%s=%s" % kv for kv in sorted((t, v["result"]) for t, v in st.get("verdicts", {}).items())) or "none",
                 next_step(run)))
        if lens_on(run):
            print("Lens: %s. Open every state with its question in lens.md and record it with burhan lens STATE; "
                  "when stuck at any state, burhan lens stuck --at STATE before recursing. Fetch the text with a "
                  "source tool, never from memory. burhan check asks for these lines before a claim. Lines so far: %s"
                  % (st["lens"], ", ".join(sorted(lens_done(run))) or "none"))
        return 0

    if kind == "stop":
        if data.get("stop_hook_active"):
            return 0
        cp = root / "claim.md"
        if not cp.is_file() or claim_status(cp.read_text()) in (None, "draft"):
            return 0
        errors, _ = run_checks(run)
        if not errors:
            return 0
        marker = root / STATE_DIR / "stop_marker"
        sig = sha256(cp) + ":%d" % len(errors)
        if marker.is_file() and marker.read_text() == sig:
            return 0
        marker.write_text(sig)
        print("burhan: claim.md is marked above draft but fails %d check(s):\n- %s\n"
              "Fix them, or set 'Status: draft' and say plainly what is not yet shown."
              % (len(errors), "\n- ".join(errors[:10])), file=sys.stderr)
        return 2
    return 0


# ---------------------------------------------------------------- entry point
def main(argv=None):
    ap = argparse.ArgumentParser(prog="burhan", description="A research kit that will not claim what it has not proved.")
    ap.add_argument("--version", action="version", version="burhan " + __version__)
    sub = ap.add_subparsers(dest="command")

    p = sub.add_parser("init", help="start a run in this folder")
    p.add_argument("dir", nargs="?")
    p.add_argument("--type", choices=sorted(TYPES), default="empirical")
    p.add_argument("--mode", choices=["full", "light", "pilot", "validation"], default="full")
    p.add_argument("--lens", choices=["none"] + sorted(f.stem[5:] for f in TEMPLATES.glob("lens_*.md")), default="quranic",
                   help="the lens is on by default; --lens none turns it off")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("status", help="where the run stands and what comes next")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("gate", help="record a gate: g1 novelty, g2 worth, g3 before the claim")
    p.add_argument("gate", choices=["g1", "g2", "g3"])
    p.add_argument("--verdict", choices=["new", "open", "variant", "known"])
    p.add_argument("--provisional", action="store_true", help="search coverage was limited")
    p.add_argument("--min-searches", type=int)
    p.add_argument("--scores")
    p.add_argument("--by")
    p.add_argument("--standard", help="what evidence a top claim would need")
    p.add_argument("--note")
    p.set_defaults(fn=cmd_gate)

    p = sub.add_parser("lens", help="record the lens line for a state, or for a stuck point (state 'stuck')")
    p.add_argument("state", choices=LENS_STATES)
    p.add_argument("--at", help="for stuck: the state where the work is stuck")
    p.add_argument("--passage")
    p.add_argument("--source", help="translation and tafsir, as fetched")
    p.add_argument("--action", help="the one action the lens led to")
    p.add_argument("--skip", help="why this state has no lens line")
    p.set_defaults(fn=cmd_lens)

    p = sub.add_parser("adjust", help="record a step shift in an approach, at any state")
    p.add_argument("--at", required=True, choices=LENS_STATES[:-1], help="the state where the shift is made")
    p.add_argument("--change", required=True, help="the one thing changed")
    p.add_argument("--step", required=True, help="+10, +20, -10, ... (10 = a 36-degree turn of your thinking), half or jump")
    p.add_argument("--before", help="gap before")
    p.add_argument("--after", help="gap after")
    p.add_argument("--why")
    p.set_defaults(fn=cmd_adjust)

    p = sub.add_parser("assume", help="log an assumption, resolve it, or list them")
    p.add_argument("action", choices=["add", "resolve", "list"])
    p.add_argument("text", nargs="?", help="the assumption (add) or its id (resolve)")
    p.add_argument("--how", choices=["measured", "sourced", "dropped"])
    p.add_argument("--evidence")
    p.add_argument("--covers", help="for --how measured: the cases, range or conditions the measurement covered")
    p.set_defaults(fn=cmd_assume)

    p = sub.add_parser("source", help="log a source you actually opened")
    p.add_argument("action", choices=["add"])
    p.add_argument("url")
    p.add_argument("--title")
    p.set_defaults(fn=cmd_source)

    p = sub.add_parser("seal", help="seal held-out data until the frozen evaluation")
    p.add_argument("files", nargs="+")
    p.set_defaults(fn=cmd_seal)

    p = sub.add_parser("freeze", help="freeze the card and the evaluation before any result")
    p.add_argument("--no-sealed", metavar="REASON")
    p.add_argument("--no-dry", metavar="REASON", help="freeze without a rehearsal; logged as a deviation")
    p.set_defaults(fn=cmd_freeze)

    p = sub.add_parser("dry", help="rehearse the evaluation on development data: burhan dry -- <command>")
    p.add_argument("cmd", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_dry)

    p = sub.add_parser("eval", help="run the frozen evaluation: burhan eval -- <command>")
    p.add_argument("--reason", help="needed for any run after the first")
    p.add_argument("cmd", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_eval)

    p = sub.add_parser("amend", help="unlock a frozen file and log the deviation")
    p.add_argument("file")
    p.add_argument("--reason", required=True)
    p.set_defaults(fn=cmd_amend)

    p = sub.add_parser("verdict", help="record pass or fail for a pre-registered test")
    p.add_argument("test")
    p.add_argument("result", choices=["pass", "fail"])
    p.add_argument("--evidence", help="ledger ids, comma separated")
    p.add_argument("--note")
    p.add_argument("--manual", help="how a test with no evaluation run was judged")
    p.add_argument("--reason", help="needed to change a recorded verdict")
    p.set_defaults(fn=cmd_verdict)

    p = sub.add_parser("evidence", help="the ledger claimed numbers are read from")
    p.add_argument("action", choices=["add", "show"])
    p.add_argument("id", nargs="?")
    p.add_argument("--source", help="file.json#key.path")
    p.add_argument("--expr", help="arithmetic over ledger ids")
    p.add_argument("--const", help="a design constant, as JSON")
    p.add_argument("--note")
    p.set_defaults(fn=cmd_evidence)

    p = sub.add_parser("render", help="fill claim.md placeholders from the ledger")
    p.set_defaults(fn=cmd_render)

    p = sub.add_parser("check", help="run every machine check on the run and its claim")
    p.add_argument("--strict-numbers", action="store_true", help="flag every typed number, not only decimals and percentages")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("verify", help="pack a request for an independent verifier, or record the result")
    p.add_argument("action", choices=["pack", "record"])
    p.add_argument("--by")
    p.add_argument("--result", choices=["confirmed", "partly", "refuted"])
    p.add_argument("--independent", action="store_true", help="the verifier had a separate context and did not build the work")
    p.add_argument("--report")
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("stats", help="small-sample statistics: compare two sets of runs, or Holm correction")
    p.add_argument("action", choices=["compare", "holm"])
    p.add_argument("--a")
    p.add_argument("--b")
    p.add_argument("--paired", action="store_true")
    p.add_argument("--p")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_stats)

    p = sub.add_parser("hook", help="entry point for agent hooks (reads JSON on stdin)")
    p.add_argument("kind", choices=["pre-tool", "stop", "session-start"])
    p.set_defaults(fn=None)

    for sp in sub.choices.values():
        sp.add_argument("--dir", help=argparse.SUPPRESS) if sp.prog.split()[-1] != "init" else None

    argv = list(sys.argv[1:] if argv is None else argv)
    # an expression may start with a minus sign; argparse would read it as a flag
    for i, a in enumerate(argv[:-1]):
        if a == "--":
            break
        if a == "--expr" and argv[i + 1].startswith("-"):
            argv[i:i + 2] = ["--expr=" + argv[i + 1]]
            break
    args = ap.parse_args(argv)
    if not args.command:
        ap.print_help()
        return 0
    if args.command == "hook":
        return hook(args.kind)
    try:
        args.fn(args)
    except BrokenPipeError:  # output was piped into something that stopped reading
        try:
            sys.stdout.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
