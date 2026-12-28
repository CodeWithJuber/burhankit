"""Checkpoints of a run's own files, putting them back, and what to do after a command was killed.

A checkpoint is a folder of plain files with a manifest of hashes. Restoring puts the card, the claim, the ledger,
the notes and the frozen files back. It never puts the state or the log back: they are the record of what the run
did, so an evaluation, a verdict or the opening of the sealed data cannot be undone. Their copies are there to be
read."""
from __future__ import annotations

import json
import re
import shutil
import sys

from . import integrity, recurse, sealed
from .core import (STATE_DIR, _line_sha, _log_lines, _prev, die, frozen_list, get_run, inside, log_problems, now, patiently,
                   run_files, sha256)
from .status import next_step

FOLDER = "checkpoints"
HASH_LIMIT = 50_000_000     # bytes: an automatic checkpoint hashes no more than this of the files it only lists
OWN = ("card.md", "claim.md", "evidence.json", "lens.md", "novelty.md")
# what a command writes to the state and to the log, under the same id: field -> (log event, id, name)
LOGGED = {"evals": ("eval_started", "n", "evaluation #%s"), "deviations": ("deviation", "id", "deviation %s"),
          "assumptions": ("assume", "id", "assumption %s"), "hypotheses": ("hypothesis", "id", "hypothesis %s"),
          "attempts": ("adjust", "id", "step %s"), "imports": ("import", "id", "import %s"), "receipts": ("receipt", "id", "receipt %s"),
          "children": ("child_started", "id", "child question %s"), "checkpoints": ("checkpoint", "id", "checkpoint %s"),
          "reviews": ("review", "time", "the review of %s"), "promotions": ("promote", "time", "the promotion of %s")}


def _folder(run):
    return run.root / STATE_DIR / FOLDER


# ---- making one ----

def _to_save(run):
    """The run's own small files. Before the freeze, a listed file that looks like data is left out: it may be sealed later."""
    fz, card = run.state.get("freeze"), run.root / "card.md"
    listed = list(fz["files"]) if fz else [f for f in frozen_list(card.read_text(encoding="utf-8")) if not sealed.DATA_SUFFIX.search(f)] if card.is_file() else []
    out = [n for n in dict.fromkeys([*OWN, *listed]) if inside(run.root, n) and (run.root / n).is_file()]
    return [n for n in out if n not in run.state.get("sealed", {}) and (run.root / n).stat().st_size <= integrity.KEEP_LIMIT]


def make(run, note, auto=False, also=()):
    """Save a checkpoint and return its entry. An automatic one is skipped when the last one holds the same files."""
    _tidy(run)
    kept, names = run.state.setdefault("checkpoints", []), sorted({*_to_save(run), *also})
    if auto and kept and not broken(run, kept[-1]):
        if {n: sha256(run.root / n) for n in names} == {n: f["sha"] for n, f in _manifest(run, kept[-1])["files"].items()}:
            return kept[-1]
    name = "CP%d" % (1 + max([0, *_numbers(_folder(run), r"CP(\d+)"), *(int(c["id"][2:]) for c in kept)]))
    tmp = _folder(run) / (name + ".tmp")
    tmp.mkdir(parents=True)
    record = {}
    for n in ("state.json", "log.jsonl"):
        shutil.copyfile(run.root / STATE_DIR / n, tmp / n)
        record[n] = sha256(tmp / n)
    files = {}
    for n in names:
        dst = tmp / "files" / n
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(run.root / n, dst)      # with its mode: a script stays executable
        files[n] = {"sha": sha256(dst), "bytes": dst.stat().st_size}
    left_out, room = {}, HASH_LIMIT if auto else float("inf")
    for n, p in run_files(run.root):
        if n not in files and n not in run.state.get("sealed", {}):
            size = p.stat().st_size
            left_out[n] = {"sha": sha256(p) if size <= room else None, "bytes": size}
            room -= size if size <= room else 0
    (tmp / "manifest.json").write_text(json.dumps({"id": name, "time": now(), "note": note, "record": record, "files": files,
                                                   "not_saved": left_out, "sealed": run.state.get("sealed", {})}, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    entry = {"id": name, "time": now(), "note": note, "auto": auto, "manifest_sha": sha256(tmp / "manifest.json")}
    kept.append(entry)      # on record before the folder has its name: a folder the state does not know was not left by a crash
    run.save()
    run.log("checkpoint", **entry)
    tmp.rename(_folder(run) / name)
    return entry


def _numbers(folder, pattern):
    """The numbers in the names of what a folder holds: 2 for CP2."""
    found = [re.fullmatch(pattern, p.name) for p in folder.iterdir()] if folder.is_dir() else []
    return {int(m.group(1)) for m in found if m}


def _tidy(run):
    """Finish or clear a checkpoint whose command was killed. Returns a line for each."""
    out, known = [], {c["id"]: c["manifest_sha"] for c in run.state.get("checkpoints", [])}
    for tmp in sorted(_folder(run).glob("CP*.tmp")):
        m = tmp / "manifest.json"
        if m.is_file() and known.get(tmp.stem) == sha256(m) and not tmp.with_suffix("").exists():
            tmp.rename(tmp.with_suffix(""))
            out.append("checkpoint %s was complete but for its name. It can be used" % tmp.stem)
        else:
            shutil.rmtree(tmp)
            out.append("a checkpoint was not finished, and its files were removed")
    return out


def _manifest(run, entry):
    """The manifest of a checkpoint, or None when it is missing or not what was recorded."""
    p = _folder(run) / entry["id"] / "manifest.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() and sha256(p) == entry["manifest_sha"] else None


def broken(run, entry):
    """What is wrong with a stored checkpoint, one line each."""
    m, here = _manifest(run, entry), _folder(run) / entry["id"]
    if not m:
        return ["the manifest of %s is missing or was changed" % entry["id"]]
    want = {**m["record"], **{"files/" + n: f["sha"] for n, f in m["files"].items() if n not in entry.get("removed", [])}}
    return ["%s in %s is missing or was changed" % (n, entry["id"]) for n, sha in want.items()
            if not (here / n).is_file() or sha256(here / n) != sha] or _log_problem(run, entry)


def _log_problem(run, entry):
    saved, log = (_folder(run) / entry["id"] / "log.jsonl").read_bytes(), run.root / STATE_DIR / "log.jsonl"
    if log.is_file() and log.read_bytes().startswith(saved):
        return []
    return ["the run log no longer begins with the lines that %s saved. Lines were changed or removed" % entry["id"]]


def _readable_copies(run):
    """(checkpoint, name, sealed name) of every stored file with the content of data that was sealed later and is not open yet."""
    shut = {} if run.state.get("evals") else {sha: rel for rel, sha in run.state.get("sealed", {}).items()}
    return [(c, n, shut[f["sha"]]) for c in run.state.get("checkpoints", []) if shut
            for n, f in (_manifest(run, c) or {"files": {}})["files"].items()
            if f["sha"] in shut and (_folder(run) / c["id"] / "files" / n).is_file()]


def problems(run):
    """What checkpoints show about the run, for `burhan check`."""
    out, st, kept, record = [], run.state, run.state.get("checkpoints", []), run.root / STATE_DIR
    if st.get("restoring"):
        out.append("restoring %(id)s stopped halfway. Finish it: burhan restore %(id)s. Or go back: burhan restore %(undo)s" % st["restoring"])
    unknown = ["checkpoint CP%d" % n for n in sorted(_numbers(_folder(run), r"CP(\d+)") - {int(c["id"][2:]) for c in kept})]
    unknown += ["evaluation #%d" % n for n in sorted(_numbers(record, r"eval_(\d+)\.\w+") - {e["n"] for e in st.get("evals", [])})]
    if unknown:
        out.append("%s holds %s, and the run state does not know it: an older state was put in its place. Only burhan writes "
                   "the state" % (STATE_DIR, ", ".join(unknown)))
    last = next((c for c in reversed(kept) if (_folder(run) / c["id"] / "log.jsonl").is_file() and _manifest(run, c)), None)
    if last and not run.legacy:
        out += _log_problem(run, last)
    return out + ["checkpoint %s holds a readable copy of the sealed data %s. burhan recover removes it" % (c["id"], rel)
                  for c, _, rel in _readable_copies(run)]


# ---- putting one back ----

def cmd_restore(args):
    run = get_run(args)
    st, last = run.state, integrity.last_eval(run)
    if last and last.get("status") == "started":
        die("evaluation #%d is still running. Nothing is restored before it ends" % last["n"])
    if sealed._held_dir(run).is_dir():
        die("a rehearsal is still running. Nothing is restored before it ends")
    _tidy(run)
    entry = next((c for c in st.get("checkpoints", []) if c["id"] == args.id), None)
    if not entry:
        die("no checkpoint %s (recorded: %s)" % (args.id, ", ".join(c["id"] for c in st.get("checkpoints", [])) or "none"))
    bad = log_problems(run) or broken(run, entry)
    files = {} if bad else {n: f for n, f in _manifest(run, entry)["files"].items() if n not in entry.get("removed", [])}
    for n, f in files.items():
        if not inside(run.root, n):
            bad.append("%s now points out of the run folder" % n)
        elif n in st.get("sealed", {}) or (not st.get("evals") and f["sha"] in st.get("sealed", {}).values()):
            bad.append("%s is sealed data now" % n)
    if bad:
        die("nothing was restored:\n  - " + "\n  - ".join(bad))

    def differs(n, sha):
        return not (run.root / n).is_file() or sha256(run.root / n) != sha
    back = [n for n, f in files.items() if differs(n, f["sha"])]
    if not back and not st.get("restoring"):
        print("Nothing to put back: every file in %s is as it was then." % entry["id"])
        return
    saved = make(run, "before restoring %s" % entry["id"], auto=True, also=[n for n in back if (run.root / n).is_file()])["id"]
    undo = st.get("restoring", {}).get("undo", saved)       # after a restore that was cut short: the files before that one
    st["restoring"] = {"id": entry["id"], "undo": undo}
    frozen = (st.get("freeze") or {}).get("files", {})
    reopened = [n for n in back if n in frozen and not frozen[n].get("unlocked") and files[n]["sha"] != frozen[n]["sha"]]
    for n in reopened:      # the same as an amend: on record, and every verdict is stale until the evaluation ran again
        frozen[n]["unlocked"] = True
    if reopened:
        print("%s logged: %s was frozen and is changed by this. The claim must report it." % (run.deviation(
            "restored %s as at checkpoint %s of %s" % (", ".join(reopened), entry["id"], entry["time"]), posthoc=bool(st.get("evals"))),
            ", ".join(reopened)))
    run.save()
    for n in back:
        _put(run, _folder(run) / entry["id"] / "files" / n, n)
    del st["restoring"]
    run.save()
    run.log("restored", checkpoint=entry["id"], undo=undo, files=back)
    print("Put back as at %s (%s): %s" % (entry["id"], entry["time"], ", ".join(back) or "nothing more"))
    other = sorted(n for n, f in _manifest(run, entry)["not_saved"].items() if f["sha"] and differs(n, f["sha"])
                   and n.removesuffix(".sealed") not in st.get("sealed", {}))        # a note goes when its data is opened
    if other:
        print("Not saved in it, and different or missing now: %s" % ", ".join(other[:10] + ["and %d more" % (len(other) - 10)] * (len(other) > 10)))
    print("Everything the run did since stays on record: %d evaluation(s), %d deviation(s), %d verdict(s)." % tuple(
        len(st.get(k, [])) for k in ("evals", "deviations", "verdicts")))
    stale = integrity.stale_verdicts(run)
    if stale:
        print("Stale now: %s" % ", ".join("verdict %s" % t for t in sorted(stale)))
    print("burhan check says what no longer fits (%d problem(s) now). To undo this: burhan restore %s" % (len(integrity.run_checks(run)[0]), undo))


def _put(run, saved, name):
    tmp, dst = run.root / STATE_DIR / "restoring.tmp", run.root / name
    shutil.copy(saved, tmp)
    dst.parent.mkdir(parents=True, exist_ok=True)
    patiently(lambda: shutil.move(tmp, dst))        # in one step, so a file is never half old and half new


def cmd_checkpoint(args):
    run = get_run(args)
    if not args.list:
        if log_problems(run):
            die("no checkpoint was made: %s" % log_problems(run)[0])
        try:
            entry = make(run, " ".join((args.note or "").split()))
        except OSError as e:
            die("no checkpoint was made: %s" % e)
        m = _manifest(run, entry)
        print("%s saved in %s/%s/%s: the state, the log, %s" % (entry["id"], STATE_DIR, FOLDER, entry["id"], ", ".join(m["files"])))
        print("Listed with their hashes and not saved: %d other file(s), %d sealed." % (len(m["not_saved"]), len(m["sealed"])))
        return
    for c in run.state.get("checkpoints", []):
        bad = broken(run, c)
        print("%s  %s  %s%s" % (c["id"], c["time"], c["note"] or "-", "   CANNOT BE USED: " + bad[0] if bad else ""))
    if not run.state.get("checkpoints"):
        print("no checkpoint is stored")


# ---- after a command was killed ----

def _gaps(run):
    """(records the log has no line for, log lines the state has no record for): the two halves of a command that
    was killed between its two writes. A gap that burhan recover has named once is not named again."""
    events = {}
    for line in _log_lines(run.root / STATE_DIR / "log.jsonl"):
        try:
            e = json.loads(line)
            events.setdefault(e["event"], []).append(e)
        except (ValueError, KeyError, TypeError):
            pass        # burhan check says that the log was changed
    named, alone, cut = {n for e in events.get("recovered", []) for n in e["named"]}, [], []
    if run.legacy:
        return [], []

    def missing(name, event, **same):
        if not any(all(e.get(k) == v for k, v in same.items()) for e in events.get(event, [])):
            alone.append(name)
    st = run.state
    for field, (event, key, name) in LOGGED.items():
        there = {r[key] for r in st.get(field, [])}
        for x in sorted(there, key=str):
            missing(name % x, event, **{key: x})
        cut += [name % e[key] for e in events.get(event, []) if e[key] not in there]
    for t, v in st.get("verdicts", {}).items():
        missing("verdict %s" % t, "verdict", test=t, time=v["time"])
    for g, v in st.get("gates", {}).items():
        missing("gate %s" % g.upper(), "gate", gate=g, time=v["time"])
    if st.get("freeze"):
        missing("the freeze", "freeze")
    if st.get("verification"):
        missing("the verification", "verify_record", time=st["verification"]["time"])
    return [n for n in alone if n not in named], [n for n in dict.fromkeys(cut) if n not in named]


def cmd_recover(args):
    run = get_run(args)     # it marks an evaluation whose process is gone, and brings back data a rehearsal held aside
    st, root, record = run.state, run.root, run.root / STATE_DIR
    happened, half, last = [], [], integrity.last_eval(run)
    if last and last.get("status") == "started":
        print("Evaluation #%d is still running since %s. Wait until it ends. Nothing has to be repaired." % (last["n"], last["started"]))
        return
    if last and last.get("status") == "interrupted":
        happened.append("evaluation #%d began at %s and was killed before it ended. It stays on record, it counts as the opening of "
                        "the sealed data, and no verdict can rest on it" % (last["n"], last["started"]))
        half.append("its output up to then is in %s%s" % (last["log"], " and eval_%d.err" % last["n"] if (record / ("eval_%d.err" % last["n"])).is_file() else ""))
        since = recurse._seconds(last["started"])
        wrote = [n for n, p in run_files(root) if p.stat().st_mtime >= since and n not in st.get("sealed", {})]
        half.append("files changed since it began, which may be incomplete: %s" % (", ".join(wrote[:10]) or "none"))
    elif st.get("unsealed") and not last:
        happened.append("the sealed data was opened at %s and no evaluation began. burhan eval goes on from there" % st["unsealed"])
    if st.get("restoring"):
        happened.append(problems(run)[0])
    lines, tip = _log_lines(record / "log.jsonl"), st.get("log")
    if tip and len(lines) == tip["lines"] + 1 and _prev(lines[-1]) == tip["head"]:
        half.append("the last line of the log was written, and the state had not noted it yet. It counts")
        st["log"] = {"head": _line_sha(lines[-1]), "lines": len(lines)}
        run.save()
    alone, cut = _gaps(run)
    if alone:
        half.append("recorded in the state, with no line in the log: %s. The record counts. The log says so from now on" % ", ".join(alone))
    if cut:
        half.append("written to the log, and never to the state: %s. That command did not take effect. Run it again" % ", ".join(cut))
    half += _tidy(run)
    for name in ("state.tmp", "restoring.tmp"):
        if (record / name).is_file():
            (record / name).unlink()
            half.append("%s/%s was not finished and is removed. The file it was to replace is still in force" % (STATE_DIR, name))
    copies = _readable_copies(run)
    for c, n, rel in copies:
        (_folder(run) / c["id"] / "files" / n).unlink()
        c.setdefault("removed", []).append(n)
        half.append("%s in checkpoint %s was a readable copy of the sealed data %s and is removed" % (n, c["id"], rel))
    if copies:
        run.save()
    half += sealed.problems(run)
    half += ["child question %s is on record, and its folder holds no run. Park it and start it again" % c["id"]
             for c in st.get("children", []) if c["status"] == "open" and not recurse.open_child(run, c)]
    if alone or cut or copies:
        run.log("recovered", named=alone + cut, removed=["%s/%s" % (c["id"], n) for c, n, _ in copies])
    for title, found in (("What happened", happened), ("What was half written", half)):
        if found:
            print("%s:\n  - %s" % (title, "\n  - ".join(found)))
    if not happened and not half:
        print("Nothing was cut short.")
    print("Safe to do next: " + ("burhan restore %(id)s, or burhan restore %(undo)s to go back" % st["restoring"] if st.get("restoring") else next_step(run)))


def _checkpoint_first(command, frozen):
    """Freeze and eval, with an automatic checkpoint of the files as they stand just before."""
    def run_it(args):
        run = get_run(args)
        last = integrity.last_eval(run)
        if bool(run.state.get("freeze")) == frozen and not (last and last.get("status") == "started"):
            try:
                make(run, "before evaluation #%d" % (len(run.state.get("evals", [])) + 1) if frozen else "before the freeze", auto=True)
            except OSError as e:
                print("burhan: no checkpoint was made: %s" % e, file=sys.stderr)
        run.pause()
        command(args)
    return run_it


def register(sub):
    p = sub.add_parser("checkpoint", help="save the run's own files, so they can be put back")
    p.add_argument("--note", help="why it is made")
    p.add_argument("--list", action="store_true", help="show every checkpoint, and whether it can be used")
    p.set_defaults(fn=cmd_checkpoint)

    p = sub.add_parser("restore", help="put the files of a checkpoint back; what the run did since stays on record")
    p.add_argument("id")
    p.set_defaults(fn=cmd_restore)

    p = sub.add_parser("recover", help="after a command was killed: what happened, what was half written, what is safe now")
    p.set_defaults(fn=cmd_recover)

    for name in ("freeze", "eval"):     # integrity registers them first
        sub.choices[name].set_defaults(fn=_checkpoint_first(sub.choices[name].get_default("fn"), name == "eval"))
