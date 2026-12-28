"""Evidence that travels: statements in the shared contract, material from other tools, ForgeKit receipts.

An imported statement or receipt is stored with its hash and shown. It never sets a verdict, a ledger
entry or a status. docs/evidence-v1.md explains the format."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__, integrity, review
from .core import STATE_DIR, claim_status, die, get_run, now, sections, sha256, strip_comments
from .ledger import fmt, load_ledger, render_claim, resolve
from .review import digest, from_integrity, plain

# ---- the shared contract: this block is the same text in BurhanKit and in Mizan Mind ----

STATEMENT = "https://in-toto.io/Statement/v1"
PREDICATE = "https://github.com/CodeWithJuber/burhankit/blob/main/docs/evidence-v1.md"
KINDS = ("handoff", "replay", "evaluation", "receipt", "review")
STANDINGS = ("reported", "observed", "verified")
MAX_BYTES, MAX_TEXT, MAX_ITEMS = 1_000_000, 4000, 1000
_NAMED = {"sha256": (r"[0-9a-f]{64}", "a lower-case hex sha256"),
          "id": (r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", "an id of letters, digits, '_', '.' or '-'"),
          "producer": (r"[a-z0-9][a-z0-9-]{0,63}", "a lower-case tool name"),
          "version": (r"[0-9A-Za-z][0-9A-Za-z.+-]{0,63}", "a version"),
          "time": (r"[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]Z",
                   "a UTC time like 2026-01-31T09:30:00Z")}
_LINK = re.compile(r"https?://[A-Za-z0-9][!#-;=?-\[\]_a-z~]*")
_CONTROL = re.compile("[\0-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")


def parse(raw):
    """Read a statement as strict JSON: UTF-8, no NaN, no repeated key, a limit on size. ValueError otherwise."""
    def refuse(word):
        raise ValueError("%s is not a JSON number" % word)

    def once(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("an object repeats a key")
        return dict(pairs)

    if len(raw) > MAX_BYTES:
        raise ValueError("the file is larger than %d bytes" % MAX_BYTES)
    try:
        return json.loads(raw.decode("utf-8"), parse_constant=refuse, object_pairs_hook=once)
    except RecursionError:
        raise ValueError("the JSON is nested too deeply") from None


def problems_in(statement):
    """Every way a parsed statement breaks the contract, one line each. An empty list means it holds."""
    out = []

    def shape(x, where, *keys):
        if not isinstance(x, dict):
            out.append("%s must be an object" % where)
            return False
        out.extend("%s has no field '%s'" % (where, k) for k in keys if k not in x)
        out.extend("%s has an unknown field %.60r" % (where, k) for k in x if k not in keys)
        return all(k in x for k in keys)

    def items(x, where, most, least=0):
        if not isinstance(x, list) or not least <= len(x) <= most:
            out.append("%s must be a list of %d to %d entries" % (where, least, most))
            return []
        return [("%s[%d]" % (where, i), v) for i, v in enumerate(x)]

    def named(x, where, kind):
        pattern, meaning = _NAMED[kind]
        if not isinstance(x, str) or not re.fullmatch(pattern, x):
            out.append("%s must be %s" % (where, meaning))

    def text(x, where, words=True):
        if not isinstance(x, str) or len(x) > MAX_TEXT or _CONTROL.search(x):
            out.append("%s must be text of at most %d characters, with no control characters" % (where, MAX_TEXT))
        elif words and not x.strip(" \t\n"):
            out.append("%s is empty" % where)

    def file(x, where):
        ok = isinstance(x, str) and len(x) <= 1000 and not _CONTROL.search(x) and not re.search(r"[\\:\t\n]", x)
        if not ok or x.startswith("~") or any(part in ("", ".", "..") for part in x.split("/")):
            out.append("%s must be a file name below the producer's folder, with no '..', drive or leading '/'" % where)

    def unique(rows, key, where):
        seen = [v.get(key) for _, v in rows if isinstance(v, dict)]
        out.extend("%s uses the %s %.60r more than once" % (where, key, k) for k in {str(k) for k in seen if seen.count(k) > 1})

    def data(x, where, depth):
        if isinstance(x, str):
            text(x, where, words=False)
        elif isinstance(x, (dict, list)):
            if depth == 0 or len(x) > MAX_ITEMS:
                out.append("%s is nested too deeply or holds more than %d entries" % (where, MAX_ITEMS))
                return
            for k in x if isinstance(x, dict) else ():
                text(k, "a key in " + where, words=False)
            for v in x.values() if isinstance(x, dict) else x:
                data(v, where, depth - 1)
        elif isinstance(x, (int, float)) and not -1e300 <= x <= 1e300:
            out.append("%s holds a number that is not finite or too large" % where)

    if not shape(statement, "the statement", "_type", "subject", "predicateType", "predicate"):
        return out
    if statement["_type"] != STATEMENT:
        out.append("_type must be %s" % STATEMENT)
    if statement["predicateType"] != PREDICATE:
        out.append("predicateType must be %s" % PREDICATE)
    subject = items(statement["subject"], "subject", 200, least=1)
    for where, s in subject:
        if shape(s, where, "name", "digest"):
            file(s["name"], where + ".name")
            if shape(s["digest"], where + ".digest", "sha256"):
                named(s["digest"]["sha256"], where + ".digest.sha256", "sha256")
    unique(subject, "name", "subject")

    p = statement["predicate"]
    if not shape(p, "predicate", "producer", "created", "kind", "standing", "question", "claim", "tests", "evidence",
                 "limits", "data"):
        return out
    named(p["created"], "created", "time")
    text(p["question"], "question")
    text(p["claim"], "claim", words=False)
    for field, allowed in (("kind", KINDS), ("standing", STANDINGS)):
        if p[field] not in allowed:
            out.append("%s must be one of: %s" % (field, ", ".join(allowed)))
    if shape(p["producer"], "producer", "name", "version"):
        named(p["producer"]["name"], "producer.name", "producer")
        named(p["producer"]["version"], "producer.version", "version")
        if p["producer"]["name"] != "burhankit" and p["standing"] != "reported":
            out.append("only burhankit runs evaluations: the standing of any other producer is 'reported'")
    if p["kind"] in ("handoff", "replay", "review") and p["standing"] != "reported":
        out.append("the standing of a %s is 'reported'" % p["kind"])
    if p["standing"] == "verified" and p["kind"] != "evaluation":
        out.append("only an evaluation can be 'verified'")
    tests, evidence = items(p["tests"], "tests", 200), items(p["evidence"], "evidence", 500)
    for where, t in tests:
        if shape(t, where, "id", "text", "verdict"):
            named(t["id"], where + ".id", "id")
            text(t["text"], where + ".text")
            if t["verdict"] not in ("pass", "fail", "unknown"):
                out.append("%s.verdict must be pass, fail or unknown" % where)
    for where, e in evidence:
        if shape(e, where, "id", "source", "sha256", "locator", "note"):
            named(e["id"], where + ".id", "id")
            link = isinstance(e["source"], str) and len(e["source"]) <= 2000 and _LINK.fullmatch(e["source"])
            if not link:
                file(e["source"], where + ".source")
            if e["sha256"] is not None:
                named(e["sha256"], where + ".sha256", "sha256")
            for field in ("locator", "note"):
                if e[field] is not None:
                    text(e[field], "%s.%s" % (where, field))
    unique(tests, "id", "tests")
    unique(evidence, "id", "evidence")
    for where, line in items(p["limits"], "limits", 200):
        text(line, where)
    if not isinstance(p["data"], dict):
        out.append("data must be an object")
    else:
        data(p["data"], "data", 4)
    return out

# ---- end of the shared contract ----


# ---- export: this run as one statement ----

IMPORTED = ("handoff", "replay", "evaluation")


def _finished(run):
    """The latest evaluation when it ended cleanly, or None."""
    last = (run.state.get("evals") or [None])[-1]
    return last if last and last.get("status", "finished") == "finished" and last.get("exit") == 0 else None


def _short(text, most=MAX_TEXT):
    text = _CONTROL.sub("?", str(text))
    return text if len(text) <= most else text[:most - 6] + " [...]"


def _claim_words(run):
    """The Claim section with its numbers filled in, or as it was typed when they cannot be."""
    p = run.root / "claim.md"
    if not p.is_file():
        return ""
    try:
        text = render_claim(run)
    except Exception:       # burhan check names the number that does not resolve
        text = p.read_text(encoding="utf-8")
    return sections(strip_comments(text)).get("Claim", "")


def _ledger_evidence(run):
    """The ledger as evidence entries: where each number was read, the hash of that file now, and its value."""
    try:
        ledger = load_ledger(run)
    except ValueError:      # burhan check reports it
        return []
    out = []
    for key, entry in ledger.items():
        name, _, path = entry.get("source", "").partition("#")
        note = "computed: %s" % entry["expr"] if "expr" in entry else "a constant, not a measurement" if "const" in entry else ""
        try:
            value = "value %s" % fmt(resolve(run, ledger, key))
        except Exception as e:
            value = "does not resolve: %s" % e
        p = run.root / (name or "evidence.json")
        out.append({"id": key, "source": name or "evidence.json", "sha256": sha256(p) if p.is_file() else None,
                    "locator": path or (None if name else key),
                    "note": _short("; ".join(x for x in (value, note, entry.get("note")) if x))})
    return out


def evaluation(run):
    """This run as an `evaluation` statement. Limits come from the run itself, failed tests first."""
    st, last = run.state, _finished(run)
    tests, verdicts = (st.get("freeze") or {}).get("tests", {}), st.get("verdicts", {})
    if not last and not verdicts:
        die("no evaluation has finished and no verdict is recorded: there is no result to export")
    found = zip(integrity.run_checks(run), problems(run), (review.problems(run), []))
    errors, warnings = (list(dict.fromkeys(line for part in parts for line in part)) for parts in found)
    stale = from_integrity("stale_verdicts", run, {})
    # integrity knows whether the verification is still about this claim; without its answer it is not counted
    unverified = from_integrity("verification_problems", run, ["the verification cannot be matched to this claim"])
    checked = (st.get("verification") or {}).get("result") == "confirmed"

    def verdict(t):
        return verdicts[t]["result"] if t in verdicts and t not in stale else "unknown"

    limits = ["Test %s failed: %s" % (t, tests[t]) for t in sorted(tests) if verdict(t) == "fail"]
    limits += ["Test %s has %s" % (t, "a verdict that is out of date" if t in stale else "no verdict")
               for t in sorted(tests) if verdict(t) == "unknown"]
    if not last:
        limits.append("The latest evaluation did not finish cleanly" if st.get("evals") else "No evaluation ran: the verdicts were judged by hand")
    limits += ["Deviation %s: %s" % (d["id"], d["text"]) for d in st.get("deviations", [])]
    limits += ["Open assumption %s: %s" % (a["id"], a["text"]) for a in st.get("assumptions", []) if a["status"] == "open"]
    limits += ["burhan check: " + e for e in errors] + ["burhan check warns: " + w for w in warnings]
    evidence = _ledger_evidence(run)
    if last:
        name = last.get("manifest") or last["log"]
        evidence.append({"id": "eval-%d" % last["n"], "source": name, "sha256": sha256(run.root / name) if (run.root / name).is_file() else None,
                         "locator": None, "note": _short("evaluation #%d, exit code 0: %s" % (last["n"], shlex.join(last["cmd"])))})
    evidence += [{"id": r["id"], "source": r["file"], "sha256": r["sha"], "locator": None,
                  "note": "ForgeKit receipt: CONFIRMED, tests PASS"} for r, why in receipts(run) if not why]
    if len(limits) > 200:
        limits = limits[:199] + ["%d more limits: run burhan check in the run folder" % (len(limits) - 199)]
    card, cp = run.root / "card.md", run.root / "claim.md"
    return {"_type": STATEMENT, "predicateType": PREDICATE,
            "subject": [{"name": n, "digest": {"sha256": h}} for n, h in review.claim_files(run).items()],
            "predicate": {
                "producer": {"name": "burhankit", "version": __version__}, "created": now(), "kind": "evaluation",
                "standing": "reported" if not last else "verified" if checked and not unverified and not errors else "observed",
                "question": sections(strip_comments(card.read_text(encoding="utf-8"))).get("Question", "") if card.is_file() else "",
                "claim": _claim_words(run),
                "tests": [{"id": t, "text": tests[t], "verdict": verdict(t)} for t in sorted(tests)],
                "evidence": evidence, "limits": [_short(l) for l in limits],
                "data": {"type": st["type"], "mode": st["mode"],
                         "status": claim_status(cp.read_text(encoding="utf-8")) if cp.is_file() else None,
                         "verification": (st.get("verification") or {}).get("result"),
                         "evaluation": {k: last.get(k) for k in ("n", "time", "exit")} if last else None}}}


def cmd_export(args):
    run = get_run(args)
    statement = evaluation(run)
    bad = problems_in(statement)
    if bad:
        die("this run does not fit the contract:" + "".join("\n  - " + b for b in bad))
    text = json.dumps(statement, indent=1, ensure_ascii=False) + "\n"
    if not args.out:
        sys.stdout.write(text)
        return
    out = Path(args.out)
    if run.rel(out) in run.state.get("sealed", {}):
        die("%s is the name of sealed data" % args.out)
    if out.exists():
        try:
            old = parse(out.read_bytes())
        except (OSError, ValueError):
            old = None
        if not isinstance(old, dict) or old.get("predicateType") != PREDICATE:
            die("%s exists and is not an evidence statement: choose another name" % args.out)
    out.write_text(text, encoding="utf-8")
    p = statement["predicate"]
    print("wrote %s: an evaluation, %s, with %d limit(s)" % (args.out, p["standing"], len(p["limits"])))
    print("Its hash is %s. Give it on a separate path if the reader must know the file was not changed." % sha256(out))


# ---- import: what someone else says ----

def _outside(run, path, most=MAX_BYTES):
    """The bytes of a file handed to the run. Sealed data is never read this way."""
    p = Path(path)
    if not p.is_file():
        die("not a file: %s" % path)
    if p.stat().st_size > most:
        die("%s is larger than %d bytes" % (path, most))
    if run and (run.rel(p) in run.state.get("sealed", {}) or sha256(p) in run.state.get("sealed", {}).values()):
        die("%s is sealed data" % path)
    return p.read_bytes()


def read(path, run=None):
    """(bytes, statement) of a file that keeps to the contract and may be imported. Stops with a reason otherwise."""
    raw = _outside(run, path)
    try:
        statement = parse(raw)
        bad = problems_in(statement)
    except ValueError as e:
        bad = [str(e)]
    if bad:
        die("%s is not a version 1 evidence statement:%s" % (path, "".join("\n  - " + b for b in bad[:20])))
    if statement["predicate"]["kind"] not in IMPORTED:
        die("a %s statement cannot be imported (only %s)" % (statement["predicate"]["kind"], ", ".join(IMPORTED)))
    return raw, statement


def _store(run, folder, rid, raw):
    p = run.root / STATE_DIR / folder / (rid + ".json")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(raw)
    return {"id": rid, "file": p.relative_to(run.root).as_posix(), "sha": sha256(p)}


def keep(run, raw, statement, name=""):
    """Store a statement from `read` in the run as reported material. Returns (entry, whether it is new)."""
    entries, p = run.state.setdefault("imports", []), statement["predicate"]
    sha = hashlib.sha256(raw).hexdigest()
    same = next((e for e in entries if e["sha"] == sha and not _changed(run, e)), None)
    if same:
        return same, False
    entry = {**_store(run, "imports", "I%d" % (len(entries) + 1), raw), "name": plain(Path(name).name), "time": now(), "kind": p["kind"],
             "producer": "%(name)s %(version)s" % p["producer"], "says": p["standing"], "question": p["question"]}
    entries.append(entry)
    run.save()
    run.log("import", **entry)
    return entry, True


def prefill(card, statement):
    """The text of card.md with the question of an imported statement in place of the template's. It stays one
    line, so nothing in it can become a heading, a test or a comment on the card."""
    line = " ".join(statement["predicate"]["question"].replace("<!--", "< !--").split())
    line = line if re.match(r"\w", line) else "> " + line
    return re.sub(r"(^## Question\n).*?(?=^## )", lambda m: m.group(1) + line + "\n\n", card, count=1, flags=re.S | re.M)


def cmd_import(args):
    run = get_run(args)
    raw, statement = read(args.file, run)
    entry, new = keep(run, raw, statement, args.file)
    if not new:
        print("already here as %s" % entry["id"])
        return
    print("%s: %s from %s, stored as reported material" % (entry["id"], entry["kind"], entry["producer"]))
    if entry["says"] != "reported":
        print("It calls itself '%s'. The file is not signed, so here it counts as reported." % entry["says"])
    print("Question: %s" % plain(entry["question"]))
    print("It sets no verdict, no ledger entry and no status. To use a number from it, measure it in this run.")


def _changed(run, entry):
    p = run.root / entry["file"]
    return not p.is_file() or sha256(p) != entry["sha"]


# ---- ForgeKit receipts ----

FORGE_VERDICTS = ("CONFIRMED", "STALE", "REFUTED", "UNVERIFIABLE", "INVALID")
NO_FORGE = ("%s was not found, so the receipt was not checked and nothing is recorded. Install ForgeKit with "
            "`npm install -g @codewithjuber/forgekit` (it needs Node 22 or newer), or name the command: "
            "--forge 'npx --no-install forge'")
# the run's own pages change after a receipt is made, and no test suite rests on them
OWN_PAGES = {"card.md", "claim.md", "claim.rendered.md", "novelty.md", "evidence.json", "lens.md", "verification_request.md"}
_CACHE = re.compile(r"(^|/)(\.forge|__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache)/|\.pyc$")


def code_state(run):
    """One hash over the content of the git repository around the run: every tracked file and every new file
    that git does not ignore. A commit alone does not change it. ValueError when git cannot tell."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_OPTIONAL_LOCKS"] = "0"

    def git(where, *args, stdin=None):
        # fsmonitor would start a program that the repository's settings name
        cmd = ["git", "-c", "core.fsmonitor=false", "-c", "safe.bareRepository=explicit", "-C", str(where), *args]
        try:
            r = subprocess.run(cmd, input=stdin, capture_output=True, env=env)
        except OSError:
            raise ValueError("git is not installed") from None
        if r.returncode:
            raise ValueError("git says: %s" % plain(r.stderr.decode(errors="replace").strip().splitlines()[0] if r.stderr.strip() else args[0]))
        return r.stdout

    def content(top, skip=lambda name: False):
        files = {}
        for row in git(top, "ls-tree", "-r", "-z", "HEAD").split(b"\0")[:-1]:
            meta, _, name = row.partition(b"\t")
            files[name] = tuple(meta.decode().split()[::2])
        look = set(git(top, "diff", "--name-only", "--no-renames", "--no-ext-diff", "-z", "HEAD").split(b"\0"))
        look |= set(git(top, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0"))
        # files git was told not to look at again
        look |= {row[2:] for row in git(top, "ls-files", "-v", "-z").split(b"\0") if row[:1].islower() or row[:1] == b"S"}
        look |= {name for name, (mode, _) in files.items() if mode in ("120000", "160000")}
        plain_files = []
        for name in sorted(look - {b""}):
            p = Path(top) / os.fsdecode(name)
            old = files.pop(name, None)
            if p.is_symlink():
                files[name] = ("120000", digest(os.fsencode(os.readlink(p)).hex()))
            elif (p / ".git").exists():
                files[name.rstrip(b"/")] = ("160000", digest(content(p)))
            elif p.is_file():
                if b"\n" in name or name.startswith(b'"'):
                    raise ValueError("a file name holds a line end or starts with a quote")
                mode = "100755" if p.stat().st_mode & stat.S_IXUSR else "100644"
                files[name] = (old[0] if old and os.name == "nt" else mode, None)
                plain_files.append(name)
            elif old and old[0] == "160000":
                files[name] = old       # a submodule that was not fetched
        ids = git(top, "hash-object", "--stdin-paths", stdin=b"".join(n + b"\n" for n in plain_files)).split()
        files.update({n: (files[n][0], i.decode()) for n, i in zip(plain_files, ids)})
        named = {n.decode("utf-8", "backslashreplace"): v for n, v in files.items()}
        return sorted([n, *v] for n, v in named.items() if not _CACHE.search(n) and not skip(n))

    top = Path(os.fsdecode(git(run.root, "rev-parse", "--show-toplevel").rstrip(b"\r\n")))
    here = run.root.relative_to(top.resolve()).as_posix() + "/" if run.root != top.resolve() else ""
    return digest(content(top, lambda n: n.startswith(here + STATE_DIR + "/") or n[:len(here)] == here and n[len(here):] in OWN_PAGES))


def _ask_forge(command, raw, cwd):
    """What `forge verify --claim` says about these bytes, run without a shell. Stops when there is no answer."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "receipt.json"
        copy.write_bytes(raw)
        try:
            r = subprocess.run([*command, "verify", "--claim", str(copy), "--json"], cwd=cwd, capture_output=True, timeout=300)
        except subprocess.TimeoutExpired:
            die("%s gave no answer in 300 seconds: nothing is recorded" % command[0])
        except OSError as e:
            die("%s cannot be started (%s): nothing is recorded" % (command[0], e.strerror))
    try:
        answer = json.loads(r.stdout)
        claim = answer["claim"] or {}
        out = {"verdict": answer["verdict"], "signature": answer["signature"], "tree": answer["tree"],
               "tests": claim.get("tests"), "reason": answer["reason"]}
        if out["verdict"] not in FORGE_VERDICTS or not all(isinstance(v, str) for v in out.values() if v is not None):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        # its output is not shown: a wrong command could have printed anything
        die("`%s verify --claim` did not answer as ForgeKit does (exit code %d): nothing is recorded. If it is missing: "
            "npm install -g @codewithjuber/forgekit" % (shlex.join(command), r.returncode))
    return {k: v if v is None else plain(v)[:1000] for k, v in out.items()}


def _weak(receipt, answer):
    """Why this answer proves nothing, or None when it is proof."""
    for field, need in (("verdict", "CONFIRMED"), ("signature", "VALID"), ("tree", "MATCHED"), ("tests", "PASS")):
        if answer[field] != need:
            return "%s %s, not %s. ForgeKit says: %s" % (field, answer[field], need, answer["reason"])
    try:
        if receipt["provenance"]["tests"]["status"] != "PASS" or not receipt["provenance"]["codeState"]["dirtyHash"]:
            raise KeyError
    except (KeyError, TypeError):
        return "the receipt itself names no passed tests on a known state of the code"
    return None


def receipts(run):
    """[(entry, why it proves nothing now, or None when it is proof)] for every stored receipt."""
    entries, state = run.state.get("receipts", []), None
    if any(not e["weak"] for e in entries):
        try:
            state = code_state(run)
        except ValueError as e:
            state = e
    out = []
    for e in entries:
        why = e["weak"]
        if _changed(run, e):
            why = "STALE: the stored receipt %s was changed or removed" % e["file"]
        elif not why and isinstance(state, ValueError):
            why = "STALE: the code around the run cannot be read (%s)" % state
        elif not why and state != e["code"]:
            why = "STALE: the code changed after the receipt was added. Run forge verify again and add the new receipt"
        out.append((e, why))
    return out


def cmd_receipt(args):
    run = get_run(args)
    if args.action == "list":
        for line in receipt_lines(run) or ["no receipt is stored"]:
            print(line)
        return
    if not args.file:
        die("usage: burhan receipt add FILE [--forge COMMAND]   (FILE is the output of forge verify --json)")
    command = shlex.split(args.forge, posix=os.name != "nt") if args.forge else ["forge"]
    if len(command) != 1 and command[1:] != ["--no-install", "forge"] or Path(command[0]).stem != ("forge" if len(command) == 1 else "npx"):
        die("--forge names the ForgeKit command: 'forge', a path to it, or 'npx --no-install forge'")
    program = shutil.which(command[0])
    if not program:
        die(NO_FORGE % command[0])
    raw = _outside(run, args.file, 20 * MAX_BYTES)     # a receipt carries the code lines it checked
    try:
        receipt = json.loads(raw)
    except (ValueError, RecursionError) as e:
        die("%s cannot be read as JSON (%s): nothing is recorded" % (args.file, e))
    try:        # before forge looks, so that a change during its check shows later
        code, unbound = code_state(run), None
    except ValueError as e:
        code, unbound = None, "nothing ties it to the code around this run (%s)" % e
    top = next((d for d in (run.root, *run.root.parents) if (d / ".git").exists()), run.root)
    run.pause()     # the check can take minutes
    answer = _ask_forge([os.path.abspath(program), *command[1:]], raw, top)
    run.resume()
    weak = _weak(receipt, answer) or unbound
    entries = run.state.setdefault("receipts", [])
    entry = {**_store(run, "receipts", "RC%d" % (len(entries) + 1), raw), "name": plain(Path(args.file).name), "time": now(),
             **answer, "weak": weak, "code": code, "forge": command}
    entries.append(entry)
    run.save()
    run.log("receipt", **entry)
    print("%s: verdict %s, signature %s, tree %s, tests %s" % (entry["id"], *(answer[k] for k in ("verdict", "signature", "tree", "tests"))))
    if weak:
        print("Stored, but it proves nothing: %s" % weak)
        sys.exit(1)
    print("Proof that the project's own tests passed on the code as it is now. It goes stale when the code changes.")


# ---- for burhan status and burhan check ----

def receipt_lines(run):
    return ["receipt %s: %s%s" % (e["id"], "proves nothing. %s" % why if why else "CONFIRMED, tests PASS, code unchanged",
                                  "" if e["forge"] == ["forge"] else "   (checked with %s)" % plain(shlex.join(e["forge"])))
            for e, why in receipts(run)]


def status_lines(run):
    """Imports and receipts in the words of `burhan status`."""
    out = ["reported material %s: %s from %s%s: %s" % (e["id"], e["kind"], e["producer"], "  CHANGED since it was stored" if _changed(run, e) else "",
                                                       plain(" ".join(e["question"].split()))[:100]) for e in run.state.get("imports", [])]
    return out + receipt_lines(run)


def problems(run):
    """(errors, warnings) for run_checks. A receipt that proves nothing is an error only where the claim leans on it."""
    p = run.root / "claim.md"
    secs = sections(strip_comments(p.read_text(encoding="utf-8"))) if p.is_file() else {}
    leans = " ".join(secs.get(s, "") for s in ("Claim", "Established", "Measured"))
    errors, warnings = [], ["imported file %s was changed or removed" % e["file"] for e in run.state.get("imports", []) if _changed(run, e)]
    for e, why in receipts(run):
        if why:
            cited = re.search(r"\b%s\b" % e["id"], leans)
            (errors if cited else warnings).append("receipt %s %sproves nothing: %s" % (e["id"], "is cited in claim.md and " if cited else "", why))
    return errors, warnings


def register(sub):
    p = sub.add_parser("export", help="write this run as one evidence statement (docs/evidence-v1.md)")
    p.add_argument("--out", metavar="FILE", help="without it, the statement is printed")
    p.set_defaults(fn=cmd_export)

    p = sub.add_parser("import", help="store a handoff, a replay or another run's evaluation as reported material")
    p.add_argument("file")
    p.set_defaults(fn=cmd_import)

    p = sub.add_parser("receipt", help="check a ForgeKit receipt and store the answer")
    p.add_argument("action", choices=["add", "list"])
    p.add_argument("file", nargs="?", help="the output of forge verify --json")
    p.add_argument("--forge", metavar="COMMAND", help="how to start ForgeKit, when it is not 'forge' on the path")
    p.set_defaults(fn=cmd_receipt)
