"""The evidence ledger: every number in a claim is read from here."""
from __future__ import annotations

import ast
import json
import math
import operator
import re
import statistics

from .core import die, get_run, sha256, strip_comments

PH_RE = re.compile(r"\{\{\s*([A-Za-z]\w*)\s*(?::([^}]+))?\}\}")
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


def register(sub):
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
