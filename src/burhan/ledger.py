"""The evidence ledger: every number in a claim is read from here."""
from __future__ import annotations

import ast
import hashlib
import json
import math
import operator
import re
import statistics
from pathlib import Path

from .core import _status_lines, die, get_run, patiently, sections, sha256, strip_comments

PH_RE = re.compile(r"\{\{\s*([A-Za-z]\w*)\s*(?::([^}]+))?\}\}")
ID_RE = re.compile(r"[A-Za-z]\w*")
SPEC_RE = re.compile(r"[<>^=]?[-+ ]?0?\d{0,2}[,_]?(?:\.\d{1,2})?[eEfFgGdn%s]?")
# limits on one expression: far above any real one, far below what would hang the tool
MAX_CHARS, MAX_DEPTH, MAX_BITS, MAX_ITEMS, MAX_DIGITS = 500, 100, 4096, 100_000, 100
PLAIN = {0, 1, 2, 100}      # typed into an expression, these scale or compare; they are no result


def _number(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError("an expression works on numbers only, not on %s" % type(v).__name__)
    if isinstance(v, float) and not math.isfinite(v):
        raise ValueError("the result is not a finite number")
    if isinstance(v, int) and v.bit_length() > MAX_BITS:
        raise ValueError("the number is too large")
    return v


def _operand(v):
    """A number, or a list of them."""
    if not isinstance(v, (list, tuple)):
        return _number(v)
    if len(v) > MAX_ITEMS:
        raise ValueError("a list may hold at most %d numbers" % MAX_ITEMS)
    return [_operand(x) for x in v]


def _power(a, b):
    if isinstance(a, int) and isinstance(b, int) and a.bit_length() * abs(b) > MAX_BITS:
        raise ValueError("the power is too large")
    return a ** b


def _round(x, digits=None):
    if digits is not None and abs(digits) > MAX_DIGITS:
        raise ValueError("round takes at most %d digits" % MAX_DIGITS)
    return round(x, digits)


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: _power}
_FUNCS = {"min": min, "max": max, "abs": abs, "round": _round, "sum": sum, "len": len,
          "mean": statistics.fmean, "median": statistics.median, "stdev": statistics.stdev,
          "sqrt": math.sqrt}


def _parse(expr):
    if len(expr) > MAX_CHARS:
        raise ValueError("an expression may be at most %d characters: split it into ledger entries" % MAX_CHARS)
    try:
        return ast.parse(expr, mode="eval")
    except (SyntaxError, RecursionError, MemoryError) as e:
        raise ValueError("not an expression: %s" % e)


def _names(expr):
    """The ledger ids an expression reads."""
    tree = _parse(expr)
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    return sorted({n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and id(n) not in called})


def typed_in(expr):
    """The numbers typed into an expression, as text. 0, 1, 2, 100 and an exponent only scale or compare; any other
    number may be a result that nobody measured. A piece that reads no entry counts as the one number it makes."""
    out = []

    def reads(n):
        called = {id(x.func) for x in ast.walk(n) if isinstance(x, ast.Call)}
        return any(isinstance(x, ast.Name) and id(x) not in called for x in ast.walk(n))

    def walk(n):
        if isinstance(n, (ast.List, ast.Tuple)):
            parts = n.elts
        elif not reads(n):
            text = ast.unparse(n)
            if abs(safe_eval(text, None)) not in PLAIN:
                out.append(text)
            return
        elif isinstance(n, ast.BinOp):
            parts = [n.left] if isinstance(n.op, ast.Pow) and not reads(n.right) else [n.left, n.right]
        elif isinstance(n, ast.Call):
            parts = n.args[:1] if n.func.id == "round" else n.args
        else:       # the index of a list is not a number of the result
            parts = [n.operand] if isinstance(n, ast.UnaryOp) else [n.value] if isinstance(n, ast.Subscript) else []
        for x in parts:
            walk(x)
    walk(_parse(expr).body)
    return list(dict.fromkeys(out))


def safe_eval(expr, lookup):
    """Arithmetic over ledger ids. No attribute access, no imports, no names beyond the ledger, no text,
    and nothing that takes long: sizes and nesting are limited before a value is computed."""
    def ev(n, depth=0):
        if depth > MAX_DEPTH:
            raise ValueError("the expression is nested too deeply")
        d = depth + 1
        if isinstance(n, ast.Expression):
            return ev(n.body, d)
        if isinstance(n, ast.Constant):
            return _number(n.value)
        if isinstance(n, ast.Name):
            return _operand(lookup(n.id))
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _number(_OPS[type(n.op)](_number(ev(n.left, d)), _number(ev(n.right, d))))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = _number(ev(n.operand, d))
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, (ast.List, ast.Tuple)):
            return [ev(x, d) for x in n.elts]
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
            return _operand(_FUNCS[n.func.id](*[ev(a, d) for a in n.args]))
        if isinstance(n, ast.Subscript):
            return ev(n.value, d)[ev(n.slice, d)]
        raise ValueError("not allowed in an evidence expression: %s" % type(n).__name__)
    try:
        return ev(_parse(expr))
    except (ArithmeticError, TypeError, IndexError, RecursionError) as e:
        raise ValueError("%s: %s" % (type(e).__name__, e))


def load_ledger(run):
    p = run.root / "evidence.json"
    if not p.is_file():
        return {}
    try:
        ledger = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ValueError("evidence.json is not valid JSON: %s" % e)
    if not isinstance(ledger, dict):
        raise ValueError("evidence.json must map ids to entries")
    return ledger


def _finite(v):
    if isinstance(v, (list, dict)):
        return all(map(_finite, v.values() if isinstance(v, dict) else v))
    return not isinstance(v, float) or math.isfinite(v)


def _schema(run):
    """Which rules a run was started under. Rules that came with schema 3 warn in an older run and refuse in a new one."""
    return run.state.get("schema", 1)


def _complain(run, soft, msg, since=2):
    """Refuse in a new run. In an old one, note it and go on as before."""
    if _schema(run) >= since:
        raise ValueError(msg)
    if soft is not None:
        soft.append(msg)


def _not_a_number(key, value):
    """Why a value from a file is no evidence, or None. Only a number or true/false is."""
    if isinstance(value, (bool, int, float)):
        return None
    kind = {type(None): "null", str: "text", list: "a list"}.get(type(value), "an object")
    return ("%s is %s, not a number or true/false. Give the path of one value, such as results.json#seeds.0, or let the "
            "evaluation write the number you need" % (key, kind))


def _open_source(run, key, source, soft=None):
    """(name inside the run, path inside the JSON, hash, content) of an entry's file."""
    fname, _, path = source.partition("#")
    fp = run.root / fname
    rel = None if Path(fname).is_absolute() or ".." in Path(fname).parts else run.rel(fp)
    if rel is None:
        _complain(run, soft, "%s: a source must be a file inside the run folder, not %s" % (key, fname))
    if not fp.is_file():
        raise ValueError("%s: file not found: %s" % (key, fname))
    raw = fp.read_bytes()
    try:
        return rel or fname, path, hashlib.sha256(raw).hexdigest(), json.loads(raw)
    except ValueError as e:
        raise ValueError("%s: %s is not valid JSON: %s" % (key, fname, e))


def file_origin(run, rel, sha, data):
    """Where a file came from, by the hashes that evaluations and `burhan stats` left: "eval:N", "stats" or "other"."""
    by_stats = run.state.get("stats_outputs", {}).get(rel)
    if by_stats == sha:
        return "stats"
    for e in reversed(run.state.get("evals", [])):
        written = (e.get("outputs") or {}).get(rel)
        if written and written != sha:
            raise ValueError("%s was written by evaluation #%d and has been changed since. A result is not edited "
                             "by hand: put the file back, or rerun the evaluation with a reason" % (rel, e["n"]))
        if written:
            clean = e.get("status", "finished") == "finished" and e.get("exit") == 0
            return "eval:%d" % e["n"] if clean else "other"
    if by_stats:
        raise ValueError("%s was written by burhan stats and has been changed since. Run burhan stats again" % rel)
    return "stats" if isinstance(data, dict) and {"p_permutation", "p_holm"} & set(data) else "other"


def _kinds(run, rel, sha, data):
    """What the numbers in a file are: measured, earlier (not from the latest evaluation), typed or exploratory, and
    unnamed when it changed during an evaluation whose frozen files do not name it."""
    origin = file_origin(run, rel, sha, data)
    if origin == "other":
        return {"exploratory"}
    if origin.startswith("eval:"):
        e = next(e for e in run.state["evals"] if origin == "eval:%d" % e["n"])
        return {"measured" if e is run.state["evals"][-1] else "earlier"} | ({"unnamed"} if rel in e.get("unnamed", []) else set())
    provenance = data.get("provenance") if isinstance(data, dict) else None
    out = set()
    for given in (provenance or {}).get("inputs", {}).values():     # statistics are no better than what went in
        if given.get("origin") != "file":
            out.add("typed")
            continue
        name, _, now, content = _open_source(run, rel, given["file"])
        if now != given["sha256"]:
            raise ValueError("%s was worked out from %s, which has changed since. Run burhan stats again" % (rel, name))
        out |= _kinds(run, name, now, content)
    return out or {"typed"}


def _source(run, key, e, soft):
    rel, path, sha, data = _open_source(run, key, e["source"], soft)
    if not run.legacy:
        again = "Record it again: burhan evidence add %s --source %s" % (key, e["source"])
        if "sha" not in e or "origin" not in e:
            raise ValueError("%s has no recorded hash. %s" % (key, again))
        if sha != e["sha"]:
            raise ValueError("%s: %s changed after this entry was recorded. %s" % (key, rel, again))
        origin = file_origin(run, rel, sha, data)
        if str(e["origin"]).startswith("eval:") and not origin.startswith("eval:"):
            raise ValueError("%s says %s, but %s is not an output of that evaluation" % (key, e["origin"], rel))
        _kinds(run, rel, sha, data)     # raises when a statistic rests on results that changed
    for part in [x for x in path.split(".") if x]:
        if isinstance(data, list) and re.fullmatch(r"-?\d{1,9}", part) and -len(data) <= int(part) < len(data):
            data = data[int(part)]
        elif isinstance(data, dict) and part in data:
            data = data[part]
        else:
            raise ValueError("%s: no key '%s' in %s" % (key, part, rel))
    return data


def resolve(run, ledger, key, stack=(), soft=None, _known=None):
    """The value of an entry. `soft` collects what a new run would refuse and an old run only warns about."""
    known = {} if _known is None else _known
    if key in known:
        return known[key]
    if key in stack:
        raise ValueError("%s refers to itself" % key)
    if key not in ledger:
        raise ValueError("%s is not in evidence.json" % key)
    e = ledger[key]
    if isinstance(e, dict) and "const" in e:
        value = e["const"]
    elif isinstance(e, dict) and "source" in e:
        value = _source(run, key, e, soft)
    elif isinstance(e, dict) and "expr" in e:
        value = safe_eval(e["expr"], lambda name: resolve(run, ledger, name, stack + (key,), soft, known))
    else:
        raise ValueError("%s needs one of: source, expr, const" % key)
    if not _finite(value):
        _complain(run, soft, "%s is not a finite number (%s)" % (key, value))
    if "source" in e and _not_a_number(key, value):
        _complain(run, soft, _not_a_number(key, value), since=3)
    known[key] = value
    return value


def rests_on(run, ledger, key, seen=None):
    """What an entry is made from, as {kind: ids}. Kinds: measured, earlier, exploratory, typed, constant, unnamed, and
    number, which holds the numbers typed into an expression."""
    seen = {} if seen is None else seen
    if key in seen:
        return {}
    seen[key] = True
    e = ledger[key]
    if "source" in e:
        rel, _, sha, data = _open_source(run, key, e["source"])
        return {kind: [key] for kind in _kinds(run, rel, sha, data)}
    names = _names(e["expr"]) if "expr" in e else []
    if not names:
        return {"constant": [key]}
    out = {}
    for name in names:
        for kind, ids in rests_on(run, ledger, name, seen).items():
            out.setdefault(kind, []).extend(ids)
    typed = typed_in(e["expr"]) if _schema(run) >= 3 else []
    if typed:
        out.setdefault("number", []).extend(typed)
    return out


def label(run, ledger, key):
    """The words that stand beside a number that was not simply measured by the evaluation."""
    if run.legacy:
        return ""
    on = rests_on(run, ledger, key)
    if set(on) <= {"constant", "number"}:
        return "constant"
    words = [w for kind, w in (("exploratory", "exploratory"), ("typed", "from typed numbers"),
                               ("earlier", "from an earlier evaluation"),
                               ("unnamed", "written by nothing in the frozen files, as far as the kit can see")) if kind in on]
    if "constant" in on:
        words.append("uses constant " + ", ".join(on["constant"]))
    if "number" in on:
        typed = list(dict.fromkeys(on["number"]))
        words.append("uses the typed number%s %s" % ("s" * (len(typed) > 1), ", ".join(typed)))
    return "; ".join(words)


def _not_on_card(run, ledger, on):
    """The chosen numbers an entry uses that the problem card does not name, as text."""
    card = run.root / "card.md"
    text = strip_comments(card.read_text(encoding="utf-8")) if card.is_file() else ""
    named = {float(x.replace(",", "")) for x in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][-+]?\d+)?|\.\d+", text)}

    def unnamed(value):
        return any(map(unnamed, value)) if isinstance(value, list) else abs(value) not in PLAIN | named
    out = [x for x in on.get("number", []) if unnamed(safe_eval(x, None))]
    out += [x for x in on.get("constant", []) if unnamed(resolve(run, ledger, x))]
    return list(dict.fromkeys(out))


def support_problem(run, ledger, key):
    """Why an entry cannot support a verdict, or None when it can."""
    try:
        resolve(run, ledger, key)
        on = rests_on(run, ledger, key)
        chosen = _not_on_card(run, ledger, on) if _schema(run) >= 3 else []
    except ValueError as e:
        return str(e)
    if "exploratory" in on:
        return "%s is exploratory: %s did not come from a finished evaluation" % (key, ", ".join(on["exploratory"]))
    if "typed" in on:
        return "%s was worked out from typed numbers (%s)" % (key, ", ".join(on["typed"]))
    if "earlier" in on:
        return "%s is from an earlier evaluation: the latest one did not write %s" % (key, ", ".join(on["earlier"]))
    if "measured" not in on:
        return "%s is a constant, not a measurement" % key
    if chosen:
        return ("%s uses %s, which nobody measured and the card does not name. Let the evaluation write that number, or name it "
                "on the card" % (key, ", ".join(chosen)))
    return None


def fmt(value, spec=None):
    if spec:
        if not SPEC_RE.fullmatch(spec.strip()):
            raise ValueError("'%s' is not a number format such as .2f" % spec.strip())
        return format(value, spec.strip())
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    return str(value) if isinstance(value, int) else format(value, ".4g")


GONE = "\0"     # stands where a name or a placeholder was: not a word, not a space
_N = r"(?:(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+(?:_\d+)*)(?:\.\d+)?|\.\d+|[\u00bc-\u00be\u2150-\u215e])(?:[eE][-+\u2212]?\d+)?"
_UNIT = (r"(?:\s?(?:%|\u066a|\u2030)|\s(?:percent|[mun\u00b5]?s|min|h|[KMGT]i?B|[cmk]?m|k?g|[kMG]?Hz|x)\b"
         r"|[^\W\d_]\w*(?:/[^\W\d]\w*)?)?")
_QTY = r"(?:(?<![\w)\]])[-+\u2212\u00b1])?" + _N + _UNIT
QUANTITY_RE = re.compile(r"(?<![\w.])%s(?:(?:\s?[-\u2013\u2014/\u00d7\u00b1]\s?|\s(?:to|of|out of)\s)%s)*" % (_QTY, _QTY))
ARXIV = r"\barxiv(?:\.org/(?:abs|pdf|html)/|:\s?)(\d{4}\.\d{4,5}|[a-z][a-z.-]*/\d{7})(?:v\d+)?"
DOI = r"\b10\.\d{4,9}/[^\s\"<>|\[\]]+"


def _patterns(*found):
    return [re.compile(p, re.M) for p in found]


# written the same way in every report, and never a result
_LAYOUT = _patterns(
    r"(?<=\])\([^)\n]*\)", r"https?://\S+",
    r"\b\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[-+]\d\d:?\d\d)?)?\b",
    r"(?<![^\W_])_+|_+(?![^\W_])|\.{2,}", r"\[\^\d{1,3}\]", r"#\d+\b", r"\b(?:[^\W\d_a-z][\w'-]*|al)\.?,? \(?(?:19|20)\d\d[a-z]?(?=\))",
    r"(?i)\b(?:fig(?:ure)?s?|tables?|sec(?:tion)?s?|eq(?:uation)?s?|appendix|theorem|lemma)\.? \d+(?:\.\d+)*[a-z]?\b",
    r"-[A-Z]/(?:8|14|16|32)\b")        # ViT-B/16
_IDS = _patterns("(?i)" + ARXIV, r"(?i)(?:\bdoi:\s?)?" + DOI)
_IN_SCHEMA_2 = _patterns(r"^\W*Status\W.*$", r"(?i)\b(?:arxiv|doi):\s?\S+", r"\[\d{1,3}\]")

# A year that dates a source: after "et al.", or after a name when a bracket, a comma or a verb shows that it is a
# citation. "Llama 2000 prompts" and "Of 2000, most" hold a count. The first group stays.
_YEAR = r"(?:1[5-9]|20)\d\d[a-z]?"
_NAME = (r"\b(?!(?:In|Of|On|At|By|For|From|With|Over|After|Before|Since|Until|All|The|These|About|Around|Nearly|Only|Some|Total|Overall"
         r"|Than|Under|To|And|Or|But|If|When|While|As|Then|We|It)\b)[^\W\d_a-z][^\W\d_]+(?:['\u2019-][^\W\d_]+){0,3}[*_]*")
_CITED = _patterns(
    r"(\bet al\b\.?[*_]*,? [(\[]?)%s(?:, %s)*(?![\w%%]|[.,]\d)" % (_YEAR, _YEAR),
    r"(%s,? [(\[]?)%s(?=[)\]]|;[^()\[\]\n]{0,500}[)\]]| (?:show(?:s|ed)?|finds?|found|report(?:s|ed)?|suggest(?:s|ed)?"
    r"|(?:propos|introduc|argu|us|describ|prov|observ|defin|demonstrat)(?:e|es|ed)|gives?|gave|is|was|has|had|did)\b)" % (_NAME, _YEAR),
    r"(%s(?:, | [(\[]))%s(?=,\s[^\W\d]|\.(?!\S))" % (_NAME, _YEAR),
    r"(\b(?:and|&) %s )%s(?=\.(?!\S))" % (_NAME, _YEAR))

# Words for a result. A number written against one is that result (ACC93.4, gain-25). With a single digit, or a whole
# number after "_", it is more often a name (loss1, acc_95).
_RESULT = re.compile(
    r"(?i)(?:^|[^a-z])(?:acc(?:uracy)?|err(?:or)?|loss|score|au(?:ro|pr)?c|r?mse|mape|mae|bleu|rouge|[wc]er|perplexity|precision|recall"
    r"|f1(?=[-_])|gain|speed-?up|latency|runtime|throughput|improvement|increase|decrease|reduction|drop|delta|diff(?:erence)?|ratio"
    r"|rate|mean|median|average|avg|cost|time|approx)(?:-?(?=\d\d|\d*\.\d)|_(?=\d*\.\d))")
_TIMES = re.compile(r"(?i)x\d+(?:\.\d+)?(?:-x?\d+(?:\.\d+)?)*")        # x10, x2-x4
_X_NAMES = re.compile(r"(?i)x(?:86(?:-\d+)?|64|32|264|265|509)")
_COMPARED = re.compile(r"\s(?:times\s)?(?:fast|slow|bett|wors|larg|small|high|low|more|less|few|cheap|long|short|quick|speed|improve|gain"
                       r"|increas|decreas|reduc)")


def _drop_name(m, newer, features):
    """Blank a word when it is a name that holds digits (S1, v2.3, fold_3.json, ResNet-50), not a quantity.
    `features`: the text has an x0 or an x1, so x2 is a name too."""
    word, after = m.group(0).rstrip("./-"), m.string[m.end():m.end() + 20]
    tail = m.group(0)[len(word):]
    if re.search(r"\.[a-z]\w{0,9}$", word) and re.search(r"[^\W\d]", word.rsplit(".", 1)[0]) \
            or re.fullmatch(r"\d+(?:\.\d+){2,}(?:[-+]\w+)*", word):
        return GONE + tail

    def part(p):
        first = p.lstrip("_.-")[:1]
        if first and not first.isdigit() and re.search(r"\d", p):
            if after.lstrip().startswith("%") and p == word or re.fullmatch(r"x\d+\.\d+", p):
                return GONE + re.search(r"\d.*", p).group(0)
            if newer and _TIMES.fullmatch(p) and not _X_NAMES.fullmatch(p) \
                    and (_COMPARED.match(after) or p[0] == "x" and not features):
                return re.sub(r"(?i)x", GONE, p)
            result = newer and _RESULT.search(p)
            return GONE + p[result.end():] if result else GONE
        code = re.fullmatch(r"\d+(?:st|nd|rd|th)|\d-?D|\d+_\w*[^\W\d]\w*", p) or (
            re.fullmatch(r"(?=.*[a-f])(?=.*\d)[0-9a-f]{7,64}", p) and not re.fullmatch(r"\d+e\d+", p))
        return GONE if code else p
    return "/".join(map(part, word.split("/"))) + tail


def _without_numbering(text, newer):
    """Drop list numbers and heading numbers. A heading may also number what it names, as in 'Claim 2'."""
    out, open_ = [], True       # open_: a numbered line here starts or continues a list
    for line in text.splitlines():
        if re.match(r"#{1,6}\s", line):
            if newer:
                line = re.sub(r"^(#+\s+)\d+(?:\.\d+)*(?:[.)](?=\s)|(?=\s+[^\W\d_a-z]))", r"\1", line)
                line = re.sub(r"(?i)\b(?:claim|run|part|step|study|experiment|trial|phase|stage|round|case|test|question|hypothesis|problem"
                              r"|version|draft|attempt) \d{1,3}(?![\w%]|[.,]\d|\s%)", GONE, line)
                line = re.sub(r"(?<=[^\W\d] )1?\d(?=\s*(?:[:.)(\u2013\u2014]|- |$))(?!\.\d)", GONE, line)
            else:
                line = re.sub(r"^(#+\s+)\d+(?:\.\d+)*[.)]?(?=\s)", r"\1", line)
                line = re.sub(r"(?<![\w.,])\d+(?![\w%]|[.,]\d|\s%)", GONE, line)
            open_ = True
        elif re.match(r"\s*(?:>\s*)*(?:[-*+]\s|\d{1,9}[.)]\s+\S)", line) and (open_ or re.match(r"\s*(?:[-*+]|1[.)])", line)):
            line = re.sub(r"^((?:\s*[>*+-])*\s*)\d{1,9}[.)](?=\s)", r"\1", line)
            open_ = True
        elif not line.strip():
            open_ = True
        elif not line[:1].isspace():
            open_ = False
        out.append(line)
    return "\n".join(out)


def _without_references(text):
    """Drop [3] when it points at a source: the text defines [3]: or holds [1] and [2] too. A lone [95] is a number."""
    seen = set(re.findall(r"\[(\d{1,3})\]", text))
    defined = set(re.findall(r"^ {0,3}\[(\d{1,3})\]:\s*\S", text, re.M))
    return re.sub(r"\[(\d{1,3})\]", lambda m: GONE if m.group(1) in defined or seen.issuperset(
        map(str, range(1, int(m.group(1)) + 1))) else m.group(0), text)


def typed_numbers(text, strict=False, schema=3):
    """Numbers typed by hand. Strict finds every one: counts, units, ranges, code spans. Otherwise only
    decimals and percentages in plain text, which is what runs from before schema 2 are held to.
    Numbers written as words are not looked for: "one", "two" and "half" are mostly ordinary prose."""
    t = strip_comments(text)
    if strict:
        newer = schema >= 3
        t = PH_RE.sub(GONE, _without_numbering(t, newer))
        if newer:
            t = _without_references(t)
        for pat in _CITED:
            t = pat.sub(r"\1" + GONE, t)
        for pat in (_IDS if newer else _IN_SCHEMA_2) + _LAYOUT:
            t = pat.sub(GONE, t)
        features = re.search(r"\bx[01]\b", t)
        found = QUANTITY_RE.findall(re.sub(r"[\w./-]+", lambda m: _drop_name(m, newer, features), t))
        return list(dict.fromkeys(x.strip() for x in found))
    t = re.sub(r"```.*?```", "", t, flags=re.S)
    t = re.sub(r"`[^`]*`", "", t)
    t = PH_RE.sub("", t)
    t = re.sub(r"\]\([^)]*\)", "]", t)
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"^Status:.*$", "", t, flags=re.M)
    pat = r"(?<![\w.])\d+(?:\.\d+)?\s?(?:%|percent\b)|(?<![\w.])\d+\.\d+(?![\w.])"
    return list(dict.fromkeys(m.group(0) for m in re.finditer(pat, t)))


def leftovers(text):
    """Pieces of a placeholder that `burhan render` would not fill."""
    return re.findall(r"\{\{[^{}\n]{0,40}\}{0,2}|\{?[^\s{}]{0,40}\}\}", PH_RE.sub(GONE, strip_comments(text)))


def _free(ledger, letter):
    n = 1
    while "%s%d" % (letter, n) in ledger:
        n += 1
    return "%s%d" % (letter, n)


def claim_checks(run, text, strict_numbers=False):
    """Everything wrong with the numbers in the claim, as (errors, warnings). What only a new run is held
    to comes back as warnings for an old one."""
    E, W, soft = [], [], []
    try:
        ledger = load_ledger(run)
    except ValueError as e:
        ledger = {}
        E.append(str(e))
    strict = strict_numbers or not run.legacy
    if strict:
        e, c = _free(ledger, "E"), _free(ledger, "C")
        refused = typed_numbers(text, True, _schema(run))
        E += ["typed number '%s' in claim.md. If it is a result: burhan evidence add %s --source FILE.json#key, and "
              "write {{%s}}. If it was chosen (a seed count, a size, a limit): burhan evidence add %s --const N, and "
              "write {{%s}}" % (num, e, e, c, c) for num in refused]
    else:
        refused = typed_numbers(text)
        E += ["typed number '%s' in claim.md: a measured number must come from the ledger as a "
              "{{E..}} placeholder (put design constants in backticks)" % num for num in refused]
    more = [n for n in typed_numbers(text, True) if n not in refused]
    if more:
        W.append("a new run would also refuse these typed numbers: " + ", ".join(more))
    (W if run.legacy else E).extend(
        "'%s' in claim.md is not a placeholder the tool can fill: write {{E1}} or {{E1:.2f}}" % x for x in leftovers(text))
    for key, spec in sorted(set(PH_RE.findall(strip_comments(text)))):
        try:
            fmt(resolve(run, ledger, key, soft=soft), spec or None)
        except Exception as e:  # report every unresolved number, whatever the cause
            E.append("placeholder {{%s}} does not resolve: %s" % (key, e))
    return E, W + list(dict.fromkeys(soft)) + _not_measured(run, ledger, text)


def _not_measured(run, ledger, text):
    """One line for Claim and one for Measured that name the numbers there which this evaluation did not measure."""
    out, secs = [], sections(strip_comments(text))
    for name in ("Claim", "Measured"):
        said = []
        for key in dict.fromkeys(k for k, _ in PH_RE.findall(secs.get(name, ""))):
            try:
                words = label(run, ledger, key)
            except (ValueError, KeyError, TypeError):       # it does not resolve, and claim_checks says so
                continue
            if words:
                said.append("%s (%s)" % (key, words))
        if said:
            out.append("under %s, not simply measured: %s. burhan render writes these words beside each number"
                       % (name, ", ".join(said)))
    return out


def _headings(lines, status):
    """{line number: heading} for every heading a reader would see: with #, underlined, or as an HTML tag."""
    out, in_code = {}, False
    for n, line in enumerate(lines):
        if line.strip().startswith("```"):
            in_code = not in_code
        elif not in_code:
            m = re.match(r" {0,3}#{1,6}\s+(.*?)[\s#]*$", line) or re.search(r"<h[1-6]\b[^>]*>(.*?)(?:</h|$)", line, re.I)
            if m:
                out[n] = m.group(1)
            elif n and n - 1 not in status and re.match(r" {0,3}(?:=+|-+)\s*$", line) \
                    and re.match(r"[^\W_].{0,60}(?<![.,:;\]])$", lines[n - 1].strip()):
                out[n - 1] = lines[n - 1].strip()
    return out


def outside_sections(text, known):
    """What stands in the claim where nothing checks it: text above the first section or directly under Layers, and
    sections the kit does not know. The status line, comments and images may stand anywhere."""
    status = {n for n, level in _status_lines(text) if level}
    lines = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S).split("\n")
    heads, here, out = _headings(lines, status), "", {}
    first = min(heads, default=None)
    if first is not None and not lines[first].lstrip().startswith("##") \
            and (heads[first] not in known or list(heads.values()).count(heads[first]) > 1):
        heads[first] = ""       # the title of the page
    for n, line in enumerate(lines):
        if n in heads:
            here = heads[n]
            if here and here not in known:
                out[here] = ("section '%s' is not one of the claim's sections, so nothing checks it. Move its text to one that is: %s"
                             % (here[:60], ", ".join(known)))
            continue
        words = re.sub(r"!\[[^\]]*\](?:\([^)]*\)|\[[^\]]*\])|<[^<>]*>", "", line)
        words = re.sub(r"\[\s*\]\([^)]*\)", "", words)       # the link around an image
        if here in ("", "Layers") and here not in out and n not in status and re.search(r"\w", words):
            out[here] = ("text %s stands in no section, so nothing checks it: '%s'. Move it to one, for example to Scope"
                         % ("directly under Layers" if here else "above the first section", " ".join(words.split())[:60]))
    return list(out.values())


def cited_ids(text):
    """arXiv numbers and DOIs in a text, written one way: 'arXiv:2401.12345', 'doi:10.1000/182'."""
    out = ["arXiv:" + x.lower() for x in re.findall("(?i)" + ARXIV, text)]
    for doi in re.findall(DOI, text):
        doi = doi.rstrip(".,;:!?*_'`")
        while doi.endswith(")") and doi.count(")") > doi.count("("):
            doi = doi[:-1].rstrip(".,;:!?*_'`")
        out.append("doi:" + doi.lower())
    return list(dict.fromkeys(out))


def unlogged_ids(text, opened):
    """The arXiv numbers and DOIs a claim cites without a web address, which the sources that were opened do not hold."""
    known = set(cited_ids(opened))
    return [x for x in cited_ids(re.sub(r"https?://[^\s)>\]]+", " ", text)) if x not in known]


def _constant(text):
    """A design constant from the command line: a finite number, or a list of them."""
    try:
        value = json.loads(text)
    except ValueError:
        value = None

    def ok(v):
        return all(map(ok, v)) if isinstance(v, list) else isinstance(v, (int, float)) and not isinstance(v, bool)
    if not ok(value) or value == []:
        die("--const takes a number, or a list of them such as [1, 2, 3]")
    return value


def _write_ledger(run, ledger):
    p = run.root / "evidence.json"
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(ledger, indent=1) + "\n", encoding="utf-8")
    patiently(lambda: tmp.replace(p))


def cmd_evidence(args):
    run = get_run(args)
    try:
        ledger = load_ledger(run)
    except ValueError as e:
        die(str(e))
    if args.action == "add":
        given = [x for x in (args.source, args.expr, args.const) if x is not None]
        if not args.id or len(given) != 1:
            die("usage: burhan evidence add ID (--source file.json#key.path | --expr '100*(1-E1/E2)' | --const 3)")
        if not ID_RE.fullmatch(args.id):
            die("an id is a letter followed by letters, digits or _, such as E1; '%s' could not be used in {{...}}" % args.id)
        entry, soft = {"note": args.note or ""}, []
        try:
            if args.source is not None:
                entry["source"] = args.source
                if not run.legacy:
                    rel, path, sha, data = _open_source(run, args.id, args.source)
                    entry.update(source="%s#%s" % (rel, path), sha=sha, origin=file_origin(run, rel, sha, data))
            elif args.expr is not None:
                entry["expr"] = args.expr
            else:
                entry["const"] = _constant(args.const) if not run.legacy else json.loads(args.const)
            ledger[args.id] = entry
            val = resolve(run, ledger, args.id, soft=soft)
            if args.source is not None and _not_a_number(args.id, val):
                _complain(run, None, _not_a_number(args.id, val))
            said = label(run, ledger, args.id)
        except Exception as e:
            die("%s does not resolve: %s" % (args.id, e))
        for line in soft:
            print("warn  " + line)
        _write_ledger(run, ledger)
        run.log("evidence", id=args.id, **entry)
        print("%s = %s%s" % (args.id, fmt(val), " (%s)" % said if said else ""))
        if "exploratory" in said:
            print("Not from the evaluation: the claim will say 'exploratory' beside it, and it cannot support a verdict.")
    else:
        for key in ledger:
            try:
                val, said = fmt(resolve(run, ledger, key)), label(run, ledger, key)
                print("%-6s = %-14s %s%s" % (key, val, ledger[key].get("source") or ledger[key].get("expr") or "const",
                                             "  (%s)" % said if said else ""))
            except Exception as e:
                print("%-6s ! %s" % (key, e))
        if not ledger:
            print("the ledger is empty")


def _fill(run, ledger, text):
    """The claim with its numbers in place, each followed by the words that say what it rests on."""
    used = []

    def number(m):
        used.append(m.group(1))
        return fmt(resolve(run, ledger, m.group(1)), m.group(2))

    def beside(keys):
        said = list(dict.fromkeys(filter(None, (label(run, ledger, k) for k in keys))))
        return " (%s)" % "; ".join(said) if said else ""

    def code_span(m):       # the words go after the span, so a command in it stays a command
        return PH_RE.sub(number, m.group(0)) + beside(k for k, _ in PH_RE.findall(m.group(0)))

    def plain(m):           # the words go after a unit written against the number: 25%, 3ms
        return number(m) + m.group(3) + beside([m.group(1)])
    text = re.sub(r"(?<!`)`[^`\n]*\{\{[^`\n]*`(?!`)", code_span, text)
    return re.sub(PH_RE.pattern + r"([%\w\u00b0\u00b5/]*)", plain, text), used


def render_claim(run):
    text = strip_comments((run.root / "claim.md").read_text(encoding="utf-8"))
    ledger = load_ledger(run)
    bad = [] if run.legacy else leftovers(text)
    if bad:
        raise ValueError("'%s' is not a placeholder the tool can fill" % bad[0])
    body, used = _fill(run, ledger, text)
    if not run.legacy and re.search(r"\{\{|\}\}", body):
        raise ValueError("a value in the ledger holds {{ or }}; give the path of one number")
    kind = not run.legacy
    rows = ["", "## Provenance", "", "Every number above was read from these sources by `burhan render`.", "",
            "| Id | Value | Source |" + (" What it is |" if kind else ""), "| --- | --- | --- |" + (" --- |" if kind else "")]
    for key in dict.fromkeys(used):
        e = ledger[key]
        src = e.get("source") or ("computed: " + e["expr"] if "expr" in e else "constant")
        if "source" in e:
            fp = run.root / e["source"].partition("#")[0]
            src += " (sha256 %s)" % sha256(fp)[:12]
        what = label(run, ledger, key) or ("evaluation " + e["origin"][5:] if e.get("origin", "").startswith("eval:")
                                             else "burhan stats on evaluation results" if "source" in e else "computed from evaluation results")
        rows.append("| %s | %s | %s |" % (key, fmt(resolve(run, ledger, key)), src.replace("|", "\\|"))
                    + (" %s |" % what if kind else ""))
    return body.rstrip() + "\n" + "\n".join(rows) + "\n"


def rendered_problem(run):
    """What is wrong with claim.rendered.md, which is the page people read, or None."""
    page = run.root / "claim.rendered.md"
    if not page.is_file():
        return None
    try:
        same = page.read_text(encoding="utf-8", errors="replace") == render_claim(run)
    except Exception:       # the claim cannot be filled in, and the check says why
        return None
    return None if same else "claim.rendered.md does not show the claim and its numbers as they are now. Write it again: burhan render"


def cmd_render(args):
    run = get_run(args)
    try:
        out = render_claim(run)
    except Exception as e:
        die("cannot render: %s" % e)
    (run.root / "claim.rendered.md").write_text(out, encoding="utf-8")
    print("wrote claim.rendered.md")


def register(sub):
    p = sub.add_parser("evidence", help="the ledger claimed numbers are read from")
    p.add_argument("action", choices=["add", "show"])
    p.add_argument("id", nargs="?")
    p.add_argument("--source", help="file.json#key.path, inside the run folder")
    p.add_argument("--expr", help="arithmetic over ledger ids")
    p.add_argument("--const", help="a number that was chosen, not measured; the claim says 'constant' beside it")
    p.add_argument("--note")
    p.set_defaults(fn=cmd_evidence)

    p = sub.add_parser("render", help="fill claim.md placeholders from the ledger")
    p.set_defaults(fn=cmd_render)
