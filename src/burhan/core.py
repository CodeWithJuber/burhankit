"""The run folder: its state, its lock, its log, and how the card and the claim are read."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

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
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
TEST_RE = re.compile(r"^\s*[-*]\s*\**([SKMP]\d+)\**\s*[:.)]\s*(.+)$")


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

    def for_child(self):
        """Arguments for subprocess.run that let a child keep the lock when this process is killed."""
        return {"pass_fds": (self.fd,)} if fcntl else {}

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
    def legacy(self):
        """A run started before schema 2. It still opens, but its record is too thin to rise above 'claimed'."""
        return self.state.get("schema", 1) < 2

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
    from . import sealed    # it reads runs too, so it cannot be imported at the top
    root = find_root(getattr(args, "dir", None))
    if not root:
        die("no run found here. Start one with: burhan init")
    run = Run(root)
    run.resume()    # one command at a time; the lock is dropped when the process ends
    if sealed._held_dir(run).is_dir():
        rehearsal = sealed._rehearsal_lock(run)
        if rehearsal.take(wait=False):     # nobody is rehearsing: a rehearsal died
            for line in sealed._release_sealed(run):
                print("burhan: " + line, file=sys.stderr)
            rehearsal.drop()
    return run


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


def claim_status(text):
    m = re.search(r"^Status:\s*([a-z_]+)", strip_comments(text), re.M)
    return m.group(1) if m else None
