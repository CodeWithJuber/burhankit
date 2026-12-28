"""Held-out data: sealing it, and keeping it out of reach while an evaluation is rehearsed.

A sealed file is moved, compressed, into .burhan/vault until the evaluation opens it. That stops
accidents and shortcuts: listing, searching or copying the folder finds no readable copy. It is not
a lock. Anyone with a shell can still unpack the vault.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import zlib
from pathlib import Path

from . import core
from .core import STATE_DIR, FolderLock, _frozen_shas, die, frozen_list, get_run, now, sha256

NOTE = "This is a note from burhan. The data that was here is sealed."
CHUNK = 1 << 20
OPEN = "open to other users"


# ---- the vault ----

def _vault(run):
    return run.root / STATE_DIR / "vault"


def _sync(path):
    """Ask the system to write a file or folder to disk, so a power cut cannot undo it."""
    if os.name == "nt":     # it cannot sync a file that is open for reading only
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _left_open(run):
    """Unpacked copies that an interrupted opening left behind."""
    return sorted(_vault(run).glob("*.open"))


def _set_mode(path, mode):
    """Not every file system has permissions. _copy_problem says when one that has them does not keep others out."""
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _shut(blob):
    if os.name != "nt":     # there a read-only file could not be renamed
        _set_mode(blob, 0o400)


def _modes_work(folder):
    """False where permissions have no effect: on Windows, and on a drive that ignores chmod."""
    if os.name == "nt":
        return False
    probe = folder / ("mode.%d.tmp" % os.getpid())
    try:
        probe.touch()
        _shut(probe)
        return not probe.stat().st_mode & 0o077
    except OSError:
        return True
    finally:
        probe.unlink(missing_ok=True)


def _copy_problem(blob, sha):
    """What is wrong with a vault copy, or None when it unpacks to the sealed content."""
    if not blob.is_file():
        return "missing"
    if blob.stat().st_mode & 0o077 and _modes_work(blob.parent):
        return OPEN
    h = hashlib.sha256()
    try:
        with gzip.open(blob) as f:
            for chunk in iter(lambda: f.read(CHUNK), b""):
                h.update(chunk)
    except (OSError, EOFError, zlib.error) as e:
        return "damaged (%s)" % e
    return None if h.hexdigest() == sha else "damaged (its content is not what was sealed)"


def _store(run, path):
    """Put a compressed copy of a file in the vault and check it. Returns the hash and the vault entry."""
    vault = _vault(run)
    vault.mkdir(mode=0o700, exist_ok=True)
    (vault / ".gitignore").write_text("*\n", encoding="utf-8")     # data you keep out of git must not get in through its sealed copy
    new, before, h = vault / "new.tmp", path.stat(), hashlib.sha256()
    new.unlink(missing_ok=True)
    try:
        with open(path, "rb") as src, open(new, "xb") as raw:
            with gzip.GzipFile(path.name, "wb", 1, raw, before.st_mtime) as dst:    # level 1: large files must not take hours
                for chunk in iter(lambda: src.read(CHUNK), b""):
                    h.update(chunk)
                    dst.write(chunk)
            raw.flush()
            os.fsync(raw.fileno())
        _shut(new)
        sha = h.hexdigest()
        bad = _copy_problem(new, sha)
        if bad:
            raise ValueError("its copy in the vault is %s" % bad)
        after = path.stat()
        if (after.st_ino, after.st_size, after.st_mtime_ns) != (before.st_ino, before.st_size, before.st_mtime_ns):
            raise ValueError("it changed while it was being sealed")
        os.replace(new, vault / (sha + ".gz"))
        _sync(vault)
    finally:
        new.unlink(missing_ok=True)
    return sha, {"blob": sha + ".gz", "size": before.st_size, "mode": before.st_mode & 0o777, "mtime_ns": before.st_mtime_ns}


def _unpack(run, rel):
    """Unpack a vault copy beside it and check it. Returns the unpacked file; raises ValueError."""
    entry, h = run.state["vault"][rel], hashlib.sha256()
    out = _vault(run) / ("%s.%d.open" % (entry["blob"], list(run.state["vault"]).index(rel)))    # two files may share a copy
    out.unlink(missing_ok=True)
    try:
        with gzip.open(_vault(run) / entry["blob"]) as src, open(out, "xb") as dst:
            _set_mode(out, 0o600)
            for chunk in iter(lambda: src.read(CHUNK), b""):
                h.update(chunk)
                dst.write(chunk)
            dst.flush()
            os.fsync(dst.fileno())
        if h.hexdigest() != run.state["sealed"][rel]:
            raise ValueError("its content is not what was sealed")
        os.utime(out, ns=(entry["mtime_ns"], entry["mtime_ns"]))
        _set_mode(out, entry["mode"])
    except FileNotFoundError:
        raise ValueError("the vault copy of %s is missing" % rel) from None
    except (OSError, EOFError, ValueError, zlib.error) as e:
        out.unlink(missing_ok=True)
        raise ValueError("the vault copy of %s does not unpack: %s" % (rel, e)) from None
    return out


def _put(run, rel, unpacked):
    dst = run.root / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(unpacked, dst)
    _drop_note(run, rel)


def _note(run, rel):
    return run.root / (rel + ".sealed")


def _is_note(path):
    """True for a note of ours. An empty file is one whose writing was cut short."""
    if not path.is_file():
        return False
    with open(path, "rb") as f:
        return f.read(len(NOTE)) in (b"", NOTE.encode())


def _drop_note(run, rel):
    if _is_note(_note(run, rel)):
        _note(run, rel).unlink()


def _write_note(run, rel):
    note = _note(run, rel)
    if note.exists() and not _is_note(note):
        print("Note: %s is a file of yours, so no note about the sealed data was left there" % note.relative_to(run.root))
        return
    note.write_text("%s\n\nFile: %s\nSize: %d bytes\nsha256: %s\nSealed: %s\n\n"
                    "`burhan eval` puts it back here just before the frozen evaluation runs, and it stays.\n"
                    "Until then nobody should look at it: a test shaped by its own answers shows nothing.\n"
                    % (NOTE, rel, run.state["vault"][rel]["size"], run.state["sealed"][rel],
                       run.state["seal_times"][rel]["sealed"]), encoding="utf-8")


def _problem(run, rel):
    """What is wrong with one sealed file now, or None."""
    p, sha, entry = run.root / rel, run.state["sealed"][rel], run.state.get("vault", {}).get(rel)
    there, evaluated = os.path.lexists(p), bool(run.state.get("evals"))
    same = p.is_file() and sha256(p) == sha
    if entry is None or evaluated:      # it belongs in its place
        again = ". Get the sealed copy back: burhan unseal --restore %s" % rel if entry else ""
        if same:
            return None
        return ("sealed file changed since it was sealed: %s" if there else "sealed file is missing: %s") % rel + again
    if not there:
        bad = _copy_problem(_vault(run) / entry["blob"], sha)
        close = ". Close it: burhan seal %s" % shlex.quote(rel) if bad == OPEN else ""
        return "the vault copy of %s is %s%s" % (rel, bad, close) if bad else None
    if not same:
        return ("another file sits where the sealed data %s belongs. Move it away, or seal it as the new version: "
                "burhan seal %s" % (rel, rel))
    if "unsealed" not in run.state:
        return "sealed data can be read in its place before the evaluation: %s. Close it: burhan seal %s" % (rel, rel)
    return None


def absent(run):
    """Sealed files that are neither in their place nor in the vault, as in a checkout without the data."""
    vault = run.state.get("vault", {})
    return [rel for rel in run.state.get("sealed", {}) if not os.path.lexists(run.root / rel)
            and not (rel in vault and os.path.lexists(_vault(run) / vault[rel]["blob"]))]


def problems(run, without_data=False):
    """What is wrong with the sealed data now, one line each. `without_data` passes over what is not here at all."""
    skip = absent(run) if without_data else []
    out = [bad for rel in run.state.get("sealed", {}) if rel not in skip and (bad := _problem(run, rel))]
    if _left_open(run) and not run.state.get("evals"):
        out.append("an interrupted opening left a readable copy in the vault. burhan seal with the same files removes it")
    return out


def restore(run):
    """Put sealed files where the evaluation expects them, all or none. Returns the problems found."""
    vault, ready, bad = run.state.get("vault", {}), {}, []
    try:
        for rel in vault:
            if os.path.lexists(run.root / rel):
                bad += filter(None, [_problem(run, rel)])
            else:
                ready[rel] = _unpack(run, rel)
    except ValueError as e:
        bad.append(str(e))
    if bad:
        for unpacked in ready.values():
            unpacked.unlink()
        return bad
    if ready:
        run.state.setdefault("unsealed", now())     # on record before the first file can be read
        run.save()
        run.log("unsealed", files=sorted(ready))
    for rel, unpacked in ready.items():
        _put(run, rel, unpacked)
    for rel in vault:       # a note that an interrupted opening left
        _drop_note(run, rel)
    return []


# ---- rehearsals: sealed files that are in their place are held aside ----

def _held_dir(run):
    return run.root / STATE_DIR / "held"


def _rehearsal_lock(run):
    """The lock lies outside the held folder: Windows does not remove a folder that has an open file in it,
    and a lock that goes away with its folder leaves a moment in which a second rehearsal can slip in."""
    path = run.root / STATE_DIR / "rehearsal"
    path.mkdir(exist_ok=True)
    return FolderLock(path)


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


def _set_aside(path, why):
    """Rename a file that sits where sealed data belongs. Returns its new name; nothing is overwritten."""
    n, spare = 1, path.with_name("%s.%s" % (path.name, why))
    while os.path.lexists(spare):
        n += 1
        spare = path.with_name("%s.%s%d" % (path.name, why, n))
    path.rename(spare)
    return spare


def _release_sealed(run):
    """Put sealed files back. Whatever now sits in their place is kept under another name, never
    deleted. Returns one line for every problem found."""
    held, problems, back = _held_dir(run), [], set()
    for src in sorted(held.rglob("*")):
        if not src.is_file() or src.name in (".pid", ".lock"):
            continue
        rel = src.relative_to(held).as_posix()
        dst = run.root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(dst):
            spare = _set_aside(dst, "from_rehearsal")
            problems.append("the rehearsal wrote %s, which is the name of sealed data. Its file is now %s "
                            "and the sealed file is back in place" % (rel, spare.relative_to(run.root).as_posix()))
        src.rename(dst)
        back.add(rel)
        if sha256(dst) != run.state.get("sealed", {}).get(rel):
            problems.append("sealed file %s changed while it was set aside" % rel)
    for rel in run.state.get("vault", {}):
        if rel not in back and os.path.lexists(run.root / rel):
            spare = _set_aside(run.root / rel, "from_rehearsal")
            problems.append("the rehearsal wrote %s, which is the name of sealed data. Its file is now %s"
                            % (rel, spare.relative_to(run.root).as_posix()))
    try:
        for old in (".pid", ".lock"):       # written by older versions
            (held / old).unlink(missing_ok=True)
        for d in sorted([held, *held.rglob("*")], reverse=True):
            d.rmdir()
    except OSError as e:        # the data is back; an empty folder is no reason to fail the rehearsal
        print("burhan: could not remove %s/held: %s" % (STATE_DIR, e), file=sys.stderr)
    return problems


# ---- commands ----

def _to_seal(run, given):
    """The file to seal, as a path inside the run folder."""
    rel = run.rel(given)
    if rel and rel.endswith(".sealed") and rel[:-7] in run.state.get("vault", {}) and _is_note(run.root / rel):
        rel = rel[:-7]          # `burhan seal data/*` after an earlier seal: the note stands for its file
    if rel is None or not ((run.root / rel).is_file() or rel in run.state.get("vault", {})):
        die("not a file inside the run folder: %s" % given)
    try:
        rel.encode("utf-8")
    except UnicodeEncodeError:
        die("this file name is not valid UTF-8, so the record cannot hold it: %s. Nothing was sealed. Rename the file first" % ascii(rel))
    card = run.root / "card.md"
    plan = ["card.md", *(run.state.get("freeze") or {}).get("files", {}), *(frozen_list(card.read_text(encoding="utf-8")) if card.is_file() else [])]
    if rel.startswith(STATE_DIR + "/") or rel in plan:
        die("%s belongs to the run's plan or record, so it cannot be sealed as data" % rel)
    return rel


def cmd_seal(args):
    run = get_run(args)
    st = run.state
    if st.get("evals"):
        die("an evaluation has already run: nothing new can be sealed")
    try:
        todo = {rel: sha256(run.root / rel) if (run.root / rel).is_file() else st["sealed"][rel]
                for rel in dict.fromkeys(_to_seal(run, f) for f in args.files)}
    except OSError as e:
        die("nothing was sealed: %s" % e)
    fresh = [rel for rel, sha in todo.items() if st["sealed"].get(rel) != sha]
    if fresh and st.get("freeze"):
        if run.legacy:
            print("warning: the card is already frozen, and %s was not sealed as it is now" % ", ".join(fresh))
        elif not args.reason:
            die("the card is already frozen, so sealing %s changes the plan. It needs --reason '...' and is logged as a "
                "deviation" % ", ".join(fresh))
    for rel, sha in todo.items():
        p, old = run.root / rel, st["sealed"].get(rel)
        if not run.legacy and p.is_file():
            try:
                stored, entry = _store(run, p)
            except (OSError, ValueError) as e:
                die("%s was not sealed and is untouched: %s" % (rel, e))
            if stored != sha:
                die("%s was not sealed and is untouched: it changed while it was being sealed" % rel)
            st.setdefault("vault", {})[rel] = entry
        if rel in fresh:
            if st.get("freeze") and not run.legacy:
                did = run.deviation("sealed %s after the freeze%s: %s" % (rel, " in place of %s" % old[:12] if old else "", args.reason),
                                    posthoc=False)
                print("%s logged. The claim must report it." % did)
            age = max(0, int(time.time() - p.stat().st_mtime))
            st["sealed"][rel] = sha
            st.setdefault("seal_times", {})[rel] = {"sealed": now(), "seconds_unsealed": age}
            print("sealed %s  sha256 %s  (it existed for %d s before sealing; that is on record)" % (rel, sha[:12], age))
        else:
            if rel in st.get("vault", {}):
                _shut(_vault(run) / st["vault"][rel]["blob"])
            print("%s is already sealed%s" % (rel, ", and is closed again" if p.is_file() and not run.legacy else ""))
        run.save()
        if not run.legacy:
            try:
                _close(run, rel)
            except OSError as e:
                die("%s is in the vault, but the original could not be removed, so it can still be read: %s" % (rel, e))
    for left in _left_open(run):
        left.unlink()
    if "unsealed" in st and not any(os.path.lexists(run.root / rel) for rel in st["vault"]):
        del st["unsealed"]
        run.save()
    run.log("seal", files=sorted(todo), new=fresh)
    print("Sealed data stays closed until `burhan freeze`, and is then opened only by `burhan eval`.")
    if not run.legacy:
        print("It is now in %s/vault. Copies elsewhere, or in git history, are not touched." % STATE_DIR)
        print("Until the evaluation that is the only copy here, and git does not hold it. Keep a copy of your own outside this folder.")
        blobs = [_vault(run) / st["vault"][rel]["blob"] for rel in todo]
        if any(b.is_file() and b.stat().st_mode & 0o077 for b in blobs):        # they were just closed, and it had no effect
            print("Note: file permissions have no effect here, so they do not keep anyone out of the vault.")


def _close(run, rel):
    """Remove the original. The vault copy is checked and on record by now."""
    p = run.root / rel
    _write_note(run, rel)
    if p.is_file():
        _sync(run.path)
        _sync(run.path.parent)
        if p.stat().st_nlink > 1:
            print("Note: %s has %d other name(s) on this disk (hard links). They still hold the data"
                  % (rel, p.stat().st_nlink - 1))
        p.unlink()


def cmd_unseal(args):
    run = get_run(args)
    rel = run.rel(args.restore)
    if rel not in run.state.get("vault", {}):
        die("%s is not in the vault" % args.restore)
    if not run.state.get("evals"):
        die("%s is still sealed. It opens with the frozen evaluation: burhan eval" % rel)
    if _problem(run, rel) is None:
        print("%s is already in its place, as it was sealed" % rel)
        return
    try:
        unpacked = _unpack(run, rel)
    except ValueError as e:
        die(str(e))
    if os.path.lexists(run.root / rel):
        print("The file that was there is now %s" % _set_aside(run.root / rel, "replaced").relative_to(run.root))
    _put(run, rel, unpacked)
    run.log("restored", file=rel, sha=run.state["sealed"][rel])
    print("%s is back as it was sealed. If a script overwrote it, results made after that rest on other data." % rel)


# ---- the rehearsal command against the frozen one ----

DATA_OPTIONS = {"data", "dataset", "datasets", "split", "set", "fold", "file", "files", "path", "dir", "folder", "in", "input",
                "inputs", "out", "output", "outputs", "src", "source", "corpus", "results", "report", "i", "o", "d", "f"}
SETTINGS = {"model", "config", "cfg", "checkpoint", "ckpt", "weights", "params", "prompt", "settings"}
DATA_SUFFIX = re.compile(r"\.(jsonl?|csv|tsv|txt|parquet|npz|npy|h5|hdf5|arrow|feather|pkl|db|sqlite|xml|gz|zip|zst|png|jpe?g|wav)$", re.I)
NUMBER = re.compile(r"^[-+]?\.?\d[\d._eE+-]*%?$")


def _settings(words):
    """The words of a command that are not about which data it reads or where it writes."""
    out, name = [], None
    for w in words:
        if re.match(r"^--?[A-Za-z]", w):
            if name:
                out.append((name, None))
            name, eq, value = w.partition("=")
            if not eq:
                continue
        elif name is None and re.match(r"^[A-Za-z_][\w.]*=", w):
            name, _, value = w.partition("=")
        else:
            value = w
        parts = set(re.split(r"[-_.]+", (name or "").lower()))
        if name is None:
            data = not NUMBER.match(value)
        elif parts & DATA_OPTIONS and not parts & SETTINGS:
            data = "=" not in value and (not NUMBER.match(value) or bool(parts & {"split", "fold"}))
        else:
            data = bool(DATA_SUFFIX.search(value)) and not parts & SETTINGS
            if data:
                out.append((name, None))
        if not data:
            out.append((name, value))
        name = None
    return out + ([(name, None)] if name else [])


def differs_only_in_data(frozen, given, root, files):
    """True when a rehearsal is the frozen evaluation command with, at most, other data arguments."""
    root = Path(root).resolve()

    def tidy(w):
        p = Path(os.path.normpath(root / w))
        return p.relative_to(root).as_posix() if p.is_file() and p.is_relative_to(root) else w
    frozen, given = [tidy(w) for w in frozen], [tidy(w) for w in given]
    script = next((n for n, w in enumerate(frozen) if w in files), 0) + 1
    return frozen[:script] == given[:script] and _settings(frozen[script:]) == _settings(given[script:])


def cmd_dry(args):
    """Rehearse the evaluation on development data. Sealed files are out of reach while it runs."""
    run = get_run(args)
    st = run.state
    cmd = list(args.cmd or [])
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        die("usage: burhan dry -- <the evaluation command, pointed at development data>")
    card = (run.root / "card.md").read_text(encoding="utf-8")
    files = [f for f in frozen_list(card) if (run.root / f).is_file()]
    if not files:
        die("name the evaluation script under 'Frozen files' on the card first")
    if not core.frozen_script(cmd, run.root, files):
        die("the rehearsal must run a file the card will freeze (%s), not only mention it" % ", ".join(files))
    if not run.legacy:
        try:
            frozen = core.eval_command(card)
        except ValueError as e:
            die(str(e))
        if frozen and not differs_only_in_data(frozen, cmd, run.root, files):
            die("the rehearsal may differ from the evaluation command on the card only in its data arguments: which file "
                "it reads or writes, or which split. The card says: %s" % shlex.join(frozen))
        bad = problems(run)
        if bad:
            die("put the sealed data in order first.\n  - " + "\n  - ".join(bad))
    shas = _frozen_shas(run, files)
    rehearsal = _rehearsal_lock(run)
    if not rehearsal.take(wait=False):
        die("a rehearsal is already running in this run")
    t0 = time.time()
    _hold_sealed(run)
    run.pause()
    try:
        # the child inherits the lock: if this process is killed, the files stay hidden until the child ends
        proc = subprocess.run(cmd, cwd=run.root, capture_output=True, encoding="utf-8", errors="replace",
                              **rehearsal.for_child())
    finally:
        run.resume()
        found = _release_sealed(run)
        rehearsal.drop()
    st = run.state
    code = proc.returncode or (1 if found else 0)
    dries = st.setdefault("dry", [])
    n = len(dries) + 1
    logp = run.root / STATE_DIR / ("dry_%d.log" % n)
    logp.write_text(proc.stdout + ("\n--- stderr ---\n" + proc.stderr if proc.stderr else ""), encoding="utf-8")
    sys.stdout.write(proc.stdout[-6000:])
    sys.stderr.write(proc.stderr[-3000:])
    entry = {"n": n, "time": now(), "cmd": cmd, "exit": code, "files": shas,
             "seconds": round(time.time() - t0, 1), "log": "%s/dry_%d.log" % (STATE_DIR, n)}
    dries.append(entry)
    run.save()
    run.log("dry", **entry)
    print("\nburhan: rehearsal #%d finished with exit code %d in %.1f s (log: %s)"
          % (n, code, entry["seconds"], entry["log"]))
    for line in found:
        print("PROBLEM: " + line)
    if st.get("sealed"):
        print("Sealed files were out of reach while it ran. A 'file not found' on one of them means the "
              "rehearsal tried to open held-out data.")
    if code:
        print("Fix it and rehearse again. The freeze needs a clean rehearsal of the script as it stands.")
    else:
        print("Time one unit of the real work the same way before you write the budget on the card.")
    sys.exit(code)


def register(sub):
    p = sub.add_parser("seal", help="seal held-out data until the frozen evaluation")
    p.add_argument("files", nargs="+")
    p.add_argument("--reason", help="why data is sealed, or sealed again, after the freeze (logged as a deviation)")
    p.set_defaults(fn=cmd_seal)

    p = sub.add_parser("unseal", help="after the evaluation: bring back sealed data that a script changed or deleted")
    p.add_argument("--restore", metavar="FILE", required=True, help="the file to bring back from the vault")
    p.set_defaults(fn=cmd_unseal)

    p = sub.add_parser("dry", help="rehearse the evaluation on development data: burhan dry -- <command>")
    p.add_argument("cmd", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_dry)
