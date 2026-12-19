"""Owner: C. Pure step-checking logic. Runs ONLY inside the sandboxed worker process.

Safety: SymPy's parse_expr calls eval(). Before parsing, every line is
  1. normalised (unicode math -> ascii),
  2. character-whitelisted (no quotes, underscores, brackets other than (), dots only in numbers ...),
  3. tokenised so the only multi-letter names that survive are the known function names below
     (any other letter run like "xy" becomes "x*y"),
and parse_expr gets a global namespace that contains only SymPy number/symbol classes and those functions.
So no Python builtin (eval, exec, open, chr, __import__ ...) is reachable.
"""

from __future__ import annotations

import random
import re

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

MAX_LINE_LEN = 200
TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)

FUNCS = {
    "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "cot": sp.cot, "sec": sp.sec, "csc": sp.csc,
    "asin": sp.asin, "acos": sp.acos, "atan": sp.atan, "arcsin": sp.asin, "arccos": sp.acos, "arctan": sp.atan,
    "sinh": sp.sinh, "cosh": sp.cosh, "tanh": sp.tanh,
    "exp": sp.exp, "log": sp.log, "ln": sp.log, "sqrt": sp.sqrt, "abs": sp.Abs,
}
CONSTS = {"pi": sp.pi}
NAMES = sorted([*FUNCS, *CONSTS], key=len, reverse=True)

_UNICODE = {
    "−": "-", "–": "-", "—": "-", "×": "*", "·": "*", "⋅": "*", "÷": "/", "∗": "*",
    "²": "^2", "³": "^3", "⁴": "^4", "√": "sqrt", "π": "pi", "≠": "!=",
    "≤": "<=", "≥": ">=", "（": "(", "）": ")", "[": "(", "]": ")", "{": "(", "}": ")",
    ",": ".",  # Turkish decimal comma: 2,5 -> 2.5
}
_ALLOWED = re.compile(r"^[0-9a-zA-Z+\-*/^().= ]*$")
_LETTERS = re.compile(r"[a-zA-Z]+")


class Unparsed(Exception):
    pass


def normalise(line: str) -> str:
    s = line.strip()
    for k, v in _UNICODE.items():
        s = s.replace(k, v)
    s = s.replace("**", "^")
    if len(s) > MAX_LINE_LEN or not _ALLOWED.match(s):
        raise Unparsed("characters")
    if re.search(r"[<>!]", s):
        raise Unparsed("inequality")
    return s


def _split_letters(m: re.Match) -> str:
    """Keep known names, split everything else into single-letter symbols: 'xsinx' -> 'x*sin*x'."""
    run, out, i = m.group(0), [], 0
    while i < len(run):
        for name in NAMES:
            if run.startswith(name, i):
                out.append(name)
                i += len(name)
                break
        else:
            out.append(run[i])
            i += 1
    return " ".join(out)


def _namespace() -> dict:
    ns = {"Integer": sp.Integer, "Float": sp.Float, "Rational": sp.Rational, "Symbol": sp.Symbol}
    ns.update(FUNCS)
    ns.update(CONSTS)
    ns["__builtins__"] = {}
    return ns


def parse_side(s: str) -> sp.Expr:
    s = s.strip()
    if not s:
        raise Unparsed("empty")
    if re.search(r"\d\.\d*\.", s) or re.search(r"(?<!\d)\.|\.(?!\d)", s):
        raise Unparsed("dots")
    tokens = _LETTERS.sub(_split_letters, s)
    local = {}
    for name in set(re.findall(r"[a-zA-Z]+", tokens)):
        if name in FUNCS or name in CONSTS:
            continue
        if len(name) != 1:
            raise Unparsed("name")
        # 'e' is Euler's number; every other single letter is a real symbol (E, I, N, S, Q ... too)
        local[name] = sp.E if name == "e" else sp.Symbol(name, real=True)
    try:
        expr = parse_expr(tokens, local_dict=local, global_dict=_namespace(), transformations=TRANSFORMS,
                          evaluate=True)
    except Exception as exc:
        raise Unparsed("syntax") from exc
    if not isinstance(expr, sp.Expr):
        raise Unparsed("not an expression")
    return expr


def parse_line(line: str, kind: str):
    """expr -> Expr; equation -> (lhs, rhs)."""
    s = normalise(line)
    parts = s.split("=")
    if kind == "expr":
        # "= 2x + 1" continuation lines and "f(x) = ..." both mean: the last side is the expression
        side = parts[-1]
        return parse_side(side)
    if len(parts) != 2:
        raise Unparsed("equation needs exactly one '='")
    return parse_side(parts[0]), parse_side(parts[1])


# ---------------------------------------------------------------- comparisons


def _numeric_equal(a: sp.Expr, b: sp.Expr, n: int = 10) -> bool | None:
    """True/False from n random real points; None if it couldn't evaluate enough points."""
    syms = sorted(a.free_symbols | b.free_symbols, key=str)
    rng = random.Random(1234)
    f = sp.lambdify(syms, a - b, modules=["mpmath"])
    agree, tried = 0, 0
    while agree < n and tried < n * 4:
        tried += 1
        vals = [rng.uniform(0.3, 3.0) * rng.choice([1, -1]) for _ in syms]
        try:
            d = complex(f(*vals))
            scale = max(1.0, abs(complex(sp.lambdify(syms, a, modules=["mpmath"])(*vals))))
        except Exception:
            continue
        if d != d:  # nan
            continue
        if abs(d) > 1e-7 * scale:
            return False
        agree += 1
    return True if agree >= n else None


def compare_expr(a: sp.Expr, b: sp.Expr) -> tuple[str, str]:
    try:
        diff = sp.simplify(a - b)
        if diff == 0:
            return "equivalent", "symbolic"
        if diff.is_number and diff != 0 and diff.is_finite:
            return "not_equivalent", "symbolic"
    except Exception:
        pass
    num = _numeric_equal(a, b)
    if num is True:
        return "equivalent", "numeric"
    if num is False:
        return "not_equivalent", "numeric"
    return "unparsed", "numeric"


def _solution_set(lhs: sp.Expr, rhs: sp.Expr, x: sp.Symbol):
    s = sp.solveset(sp.simplify(lhs - rhs), x, domain=sp.S.Reals)
    if isinstance(s, (sp.ConditionSet, sp.ImageSet)) or s.has(sp.ConditionSet):
        return None
    return s


def compare_equation(prev: tuple, cur: tuple) -> tuple[str, str]:
    f1 = sp.simplify(prev[0] - prev[1])
    f2 = sp.simplify(cur[0] - cur[1])
    # Same equation up to a non-zero constant factor (e.g. both sides x2, or moved terms)
    try:
        if f2 != 0:
            ratio = sp.simplify(f1 / f2)
            if ratio.is_number and ratio != 0 and ratio.is_finite:
                return "equivalent", "symbolic"
    except Exception:
        pass
    syms = f1.free_symbols | f2.free_symbols
    if len(syms) == 1:
        (x,) = syms
        s1, s2 = _solution_set(*prev, x), _solution_set(*cur, x)
        if s1 is None or s2 is None:
            return "unparsed", "symbolic"
        if s1 == s2:
            return "equivalent", "symbolic"
        sub = s1.is_subset(s2)
        if sub is True:
            return "implication_only", "symbolic"  # gained extra solutions, e.g. squaring both sides
        if sub is False:
            return "not_equivalent", "symbolic"  # lost or changed solutions
        return "unparsed", "symbolic"
    if not syms:
        t1, t2 = bool(f1 == 0), bool(f2 == 0)
        return ("equivalent" if t1 == t2 else "not_equivalent"), "symbolic"
    return "unparsed", "symbolic"  # several unknowns and not a constant multiple: don't guess


def compare(prev, cur, kind: str) -> tuple[str, str]:
    return compare_expr(prev, cur) if kind == "expr" else compare_equation(prev, cur)
