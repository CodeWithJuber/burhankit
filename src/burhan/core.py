"""The run folder: its state, its lock, its log, and how the card and the claim are read."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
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
RULES_HEADING = "# Research rules for AI agents (Burhan)"
CHILD_DIR = "child_runs"    # runs of their own: no list of the parent's files holds a child's file
SKIP = {STATE_DIR, CHILD_DIR, ".git", "__pycache__"}      # never counted as files of the research itself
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


def canonical(x):
    """The one way JSON is written before it is hashed."""
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def digest(x):
    return hashlib.sha256(canonical(x)).hexdigest()


def inside(root, rel):
    """The path a name in the run stands for, or None when it leaves the run folder: an absolute
    path, one with '..', or a link that points out."""
    if Path(rel).is_absolute() or ".." in Path(rel).parts:
        return None
    try:
        (Path(root) / rel).resolve().relative_to(Path(root).resolve())
    except (ValueError, OSError, RuntimeError):     # outside, or a link that loops
        return None
    return Path(root) / rel


def run_files(root):
    """Every file of the research in a folder, as (name, path)."""
    for here, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        for name in sorted(set(files) - SKIP):
            path = Path(here) / name
            if path.is_file():
                yield path.relative_to(root).as_posix(), path


def holds_run(folder):
    """True when this folder is a run. A folder the user may not open is not one of theirs."""
    try:
        return (folder / STATE_DIR / "state.json").is_file()
    except OSError:
        return False


def find_root(start=None):
    p = Path(start or os.getcwd()).resolve()
    return next((d for d in [p, *p.parents] if holds_run(d)), None)


def strip_comments(text):
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def sections(text):
    """Heading title -> body text up to the next heading. Headings inside code fences are ignored.
    A heading used twice keeps both bodies; only the document title gives way to a section of its name."""
    out, titles, cur, buf, in_code = {}, set(), None, [], False

    def close():
        if cur is not None:
            body = "\n".join(buf).strip()
            out[cur] = (out[cur] + "\n\n" + body).strip() if cur in out and cur not in titles else body
            (titles.add if level == 1 else titles.discard)(cur)

    level = 0
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
        m = None if in_code else re.match(r"^(#{1,4})\s+(.*?)\s*$", line)
        if m:
            close()
            level, cur, buf = len(m.group(1)), m.group(2).strip(), []
        elif cur is not None:
            buf.append(line)
    close()
    return out


def patiently(action):
    """Windows refuses to swap or open a file at the moment another command has it open. That passes, so try again."""
    for _ in range(100):
        try:
            return action()
        except PermissionError:
            if os.name != "nt":
                raise
            time.sleep(0.05)
    return action()


class FolderLock:
    """An advisory lock on a folder. The system drops it when its holder dies, so it can never go stale."""

    held = set()

    def __init__(self, path):
        self.path, self.fd = Path(path), None

    @classmethod
    def drop_all(cls):
        """For a caller that goes on after a command, such as a test: Windows cannot delete a file that is open."""
        for lock in list(cls.held):
            lock.drop()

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
                self.held.add(self)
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
            self.held.discard(self)


class Run:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.path = self.root / STATE_DIR / "state.json"
        self.lock = FolderLock(self.root / STATE_DIR)
        self.reload()

    def reload(self):
        self.state = json.loads(patiently(lambda: self.path.read_text(encoding="utf-8")))

    def pause(self):
        """Let other burhan commands write to the run while a long command works."""
        self.lock.drop()

    def resume(self):
        """Take the run back and read what the others wrote."""
        self.lock.take()
        self.reload()

    def save(self):
        self._write(self.state)

    def _write(self, state):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        patiently(lambda: tmp.replace(self.path))

    def log(self, event, **data):
        """Add a line that carries the hash of the line before it. The state keeps the last hash, so
        a changed, missing or moved line shows. A log from before the chain is hashed as one piece."""
        path = self.root / STATE_DIR / "log.jsonl"
        lines, tip = _log_lines(path), self.state.get("log")
        if tip:
            prev, n = tip["head"], tip["lines"]
            if len(lines) == n + 1 and _prev(lines[-1]) == prev:    # the last writer died before it saved the hash
                prev, n = _line_sha(lines[-1]), n + 1
        else:
            prev, n = _before_chain(lines), len(lines)
        line = json.dumps({"time": now(), "event": event, **data, "prev": prev})
        with open(path, "a", newline="\n", encoding="utf-8") as f:
            f.write(line + "\n")
        self.state["log"] = {"head": _line_sha(line.encode()), "lines": n + 1}
        self._write({**json.loads(self.path.read_text(encoding="utf-8")), "log": self.state["log"]})    # only the hash: the rest is the caller's to save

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


def _log_lines(path):
    return path.read_bytes().splitlines() if path.is_file() else []


def _line_sha(line):
    return hashlib.sha256(line).hexdigest()


def _prev(line):
    try:
        return json.loads(line).get("prev")
    except (ValueError, AttributeError):
        return None


def _before_chain(lines):
    """What the first chained line points at: nothing in a new log, else everything already in it."""
    return hashlib.sha256(b"\n".join(lines)).hexdigest() if lines else ""


def log_problems(run):
    """Whether .burhan/log.jsonl is still what this tool wrote. One line, or none."""
    tip = run.state.get("log")
    if not tip:
        return [] if run.legacy else ["the run state no longer knows the end of its log"]
    lines = _log_lines(run.root / STATE_DIR / "log.jsonl")
    if len(lines) < tip["lines"]:
        return ["the run log was cut: log.jsonl holds %d of %d lines" % (len(lines), tip["lines"])]
    chained = False
    for i, line in enumerate(lines):
        prev = _prev(line)
        if prev is None and not chained:
            continue        # written before the log was a chain; the first chained line covers it
        if prev != (_line_sha(lines[i - 1]) if chained else _before_chain(lines[:i])):
            return ["the run log was changed: line %d of log.jsonl does not follow from the lines above it" % (i + 1)]
        chained = True
    if _line_sha(lines[tip["lines"] - 1]) != tip["head"]:
        return ["the run log was changed: line %d of log.jsonl is not the line that was written" % tip["lines"]]
    if len(lines) > tip["lines"] + 1:
        return ["the run log holds lines this tool did not write"]
    return []


def rules_file(run):
    """The file that really holds the research rules: a project may have had its own AGENTS.md."""
    for name in ("AGENTS.burhan.md", "AGENTS.md"):
        p = run.root / name
        if p.is_file() and RULES_HEADING in p.read_text(encoding="utf-8", errors="replace"):
            return name
    return str(TEMPLATES / "AGENTS.md")


def get_run(args):
    from . import integrity, sealed    # they read runs too, so they cannot be imported at the top
    root = find_root(getattr(args, "dir", None))
    if not root:
        die("no run found here. Start one with: burhan init")
    try:
        run = Run(root)
    except ValueError as e:
        die("%s cannot be read: %s" % (root / STATE_DIR / "state.json", e))
    run.resume()    # one command at a time; the lock is dropped when the command ends
    if sealed._held_dir(run).is_dir():
        rehearsal = sealed._rehearsal_lock(run)
        if rehearsal.take(wait=False):     # nobody is rehearsing: a rehearsal died
            for line in sealed._release_sealed(run):
                print("burhan: " + line, file=sys.stderr)
            rehearsal.drop()
    integrity.settle_evals(run)
    return run


def _manifest(run):
    """Every file in the run folder with its size and time, so a verifier can check what existed when."""
    out = []
    for rel, path in run_files(run.root):
        stt = path.stat()
        out.append({"file": rel, "bytes": stt.st_size,
                    "modified": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stt.st_mtime))})
    return out


def _frozen_shas(run, files):
    return {f: sha256(run.root / f) for f in files if (run.root / f).is_file()}


def card_test_lines(card_text):
    """Every test on the card as (id, text), in order. An indented line continues the test above it."""
    out = []
    for line in sections(strip_comments(card_text)).get("Tests", "").splitlines():
        m = TEST_RE.match(line)
        if m:
            out.append((m.group(1), m.group(2).strip()))
        elif out and re.match(r"^\s+[^\s*-]", line):
            out[-1] = (out[-1][0], out[-1][1] + " " + line.strip())
    return out


def card_tests(card_text):
    return dict(card_test_lines(card_text))


def frozen_list(card_text):
    body = sections(strip_comments(card_text)).get("Frozen files", "")
    out = []
    for line in body.splitlines():
        m = re.match(r"^\s*[-*]\s*(?:`([^`]+)`|([^`\s]+))", line)      # a name with a space needs the backticks
        if m and "TODO" not in line:
            out.append((m.group(1) or m.group(2)).strip())
    return out


def eval_command(card_text):
    """The evaluation command on the card as a list of arguments, or [] when it has none.
    ValueError when the text under the heading is not one plain command."""
    body = sections(strip_comments(card_text)).get("Evaluation command", "").replace("\\\n", " ")
    lines = [l.strip() for l in body.splitlines() if l.strip() and not l.strip().startswith("```")]
    if len(lines) > 1:
        raise ValueError("write one command on one line under 'Evaluation command'")
    line = re.sub(r"^[-*]\s+", "", lines[0]) if lines else ""
    line = re.sub(r"^`+([^`]+)`+$", r"\1", line).strip()
    if line.lower().rstrip(".") in ("", "none"):
        return []
    argv = shlex.split(line)
    if any(re.fullmatch(r"[|&;]+|\d*[<>].*|.*;", a) for a in argv):
        raise ValueError("the evaluation command runs without a shell, so it cannot hold | & ; < or >. "
                         "Put them in a script and freeze the script")
    return argv


# interpreter -> its options that run code from the command line, or run nothing
_INTERPRETERS = [(re.compile(r"(python|pypy|py|pytest)[\d.]*"), "chV"),
                 (re.compile(r"(ba|z|da|k)?sh"), "cn"),
                 (re.compile(r"(rscript|julia|node|deno|bun|ruby|perl|php|octave|lua|lean|sage|pwsh)[\d.]*"), "cehnpEV")]
_LAUNCHERS = {"env", "time", "nice", "nohup", "timeout", "stdbuf", "uv", "poetry", "pipenv", "pdm", "hatch", "pixi",
              "conda", "mamba", "micromamba", "torchrun", "accelerate", "deepspeed", "srun", "mpirun", "mpiexec"}


def script_run(argv, root):
    """The file in the run folder that a command runs, or None when that cannot be seen. A file that is
    only named, as in `echo evaluate.py`, is not run. A command this does not know can go in a shell
    script, which is then the frozen file."""
    root = Path(root).resolve()

    def file(arg):
        try:
            p = (root / arg).resolve()
            return p if p.is_file() and root in p.parents else None
        except (OSError, ValueError, RuntimeError):     # not a name a file can have
            return None

    def name(arg):
        return re.sub(r"\.exe$", "", os.path.basename(arg).lower())

    after_option = False
    for i, a in enumerate(argv):
        for known, no_script in _INTERPRETERS:
            if known.fullmatch(name(a)):
                return _script_argument(argv[i + 1:], file, no_script)
        if i == 0 and name(a) not in _LAUNCHERS:
            return file(a) if "/" in a else None        # ./evaluate.sh; a bare name is looked up on PATH
        if i and a.startswith("-"):
            after_option = True
            continue
        if i and not (name(a) in _LAUNCHERS or re.fullmatch(r"run|launch|exec|\w+=.*|\d+[smhd]?", a)):
            if file(a) or not after_option:
                return file(a)
        after_option = False
    return None


def frozen_script(argv, root, files):
    """Which of these files the command runs, or None."""
    ran = script_run(argv, root)
    return next((f for f in files if ran and (Path(root) / f).resolve() == ran), None)


def _script_argument(args, file, no_script):
    """The script among an interpreter's arguments."""
    before = ""
    for i, a in enumerate(args):
        if re.fullmatch(r"-[A-Za-z]*m", a) and "V" in no_script:
            mod = (args[i + 1:] or [""])[0].replace(".", "/")
            return file(mod + ".py") or file(mod + "/__main__.py")
        if re.fullmatch(r"-[A-Za-z]*[%s]|--(version|help|eval|print|check)(=.*)?" % no_script, a):
            return None
        if a.startswith("-"):
            before = a
        elif before in ("-X", "-W", "-O", "-o", "--rcfile", "--init-file") or (before and not file(a)):
            before = ""         # the value of the option before it
        else:
            return file(a)
    return None


def novelty_rows(run):
    p = run.root / "novelty.md"
    if not p.is_file():
        return []
    rows = [l for l in strip_comments(p.read_text(encoding="utf-8")).splitlines() if l.strip().startswith("|")]
    data = rows[2:] if len(rows) >= 2 else []
    return [r for r in data if len([c for c in r.strip().strip("|").split("|") if c.strip()]) >= 4]


def _status_lines(text):
    """(line number, level or None) for every line that states a status, however it is marked up."""
    out = []
    plain = re.sub(r"<!--.*?-->", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    for n, line in enumerate(plain.split("\n")):
        line = re.sub(r"[*_`>#]", " ", re.sub(r"<[^>]*>", "", line)).replace("|", ":")
        m = re.match(r"^[\W\d]*status\s*[:=]\s*(.*?)[\s:.]*$", line, re.I)
        if m:
            level = "_".join(m.group(1).lower().replace("-", " ").split())
            out.append((n, level if level in STATUS_LADDER else None))
    return out


def claim_status(text):
    """The status a claim states, or None when it states none, more than one, or one not on the ladder."""
    levels = {level for _, level in _status_lines(text)}
    return levels.pop() if len(levels) == 1 else None


def with_status(text, level):
    """The claim with its one status line set, added under the title when there is none."""
    lines = text.split("\n")
    at = [n for n, _ in _status_lines(text)]
    if at:
        lines[at[0]] = "Status: " + level
    else:
        n = next((i + 1 for i, l in enumerate(lines) if l.startswith("#")), 0)
        lines[n:n] = ["", "Status: " + level]
    return "\n".join(lines)


def claim_body(text):
    """What a verifier or a person approves: the claim without its status line, comments and spacing."""
    drop = {n for n, _ in _status_lines(text)}
    body = "\n".join("" if n in drop else l for n, l in enumerate(text.split("\n")))
    return re.sub(r"\s*\n\s*\n\s*", "\n\n", strip_comments(body)).strip()
