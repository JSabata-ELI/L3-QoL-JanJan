"""Custom-PV formulas: one checker, one compiler, one evaluator.

A custom PV is a formula over channel letters (``A/(F+H)*100``). Formulas come
from the shared ``custom_pvs.json`` and from view codes other people paste, so
they are checked before they are ever compiled: only numbers, channel letters,
arithmetic, comparisons, ``x if c else y`` and the listed functions are allowed.
No attribute access except ``math.<listed name>``, no dunders, and ``**`` only
with a small constant exponent (``9**9**9`` would freeze the program).

Every place that computes a formula — the Graph columns, the table rows, the
export, the PV Time Plot and the Spectra shot filter — goes through here, so
they all give the same answer for the same formula.
"""
from __future__ import annotations

import ast
import functools
import math

import numpy as np

# Functions a formula may call by name.
FUNCS = ("abs", "min", "max", "round")

# math.<name> a formula may use. Each exists in both ``math`` and numpy (the
# column evaluator maps ``math`` to numpy), except the few the row-by-row
# fallback covers.
MATH_NAMES = frozenset((
    "sqrt", "exp", "log", "log10", "log2", "log1p", "expm1",
    "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
    "sinh", "cosh", "tanh", "hypot", "degrees", "radians",
    "floor", "ceil", "trunc", "fabs", "fmod", "copysign",
    "isnan", "isfinite", "isinf", "pi", "e", "inf", "nan",
))

# Largest constant exponent allowed after ``**``.
MAX_POWER = 100

# Longest formula accepted (characters).
MAX_LEN = 500

SAFE_ENV = {"__builtins__": {}, "abs": abs, "min": min,
            "max": max, "round": round, "math": math}


def np_min(*a):
    return functools.reduce(np.minimum, a)


def np_max(*a):
    return functools.reduce(np.maximum, a)


# The same names over whole columns. The builtins fail on an array, and
# np.minimum's third argument is ``out``, so min(A, B, C) needs the reduce.
NP_ENV = {"__builtins__": {}, "abs": np.abs, "min": np_min,
          "max": np_max, "round": np.round, "math": np}


class FormulaError(ValueError):
    """The formula is not allowed or not valid. The message says why."""


_OK_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare,
    ast.IfExp, ast.Call, ast.Name, ast.Load, ast.Constant, ast.Attribute,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
    ast.USub, ast.UAdd, ast.Not, ast.And, ast.Or,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
)


def _is_letter(name: str) -> bool:
    return name.isascii() and name.isalpha() and name.isupper()


def _small_constant(node) -> bool:
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        node = node.operand
    return (isinstance(node, ast.Constant)
            and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool)
            and abs(node.value) <= MAX_POWER)


def check(expr: str) -> ast.Expression:
    """Parse ``expr`` and refuse anything outside the formula language.

    Returns the parsed tree; raises FormulaError with a short reason."""
    text = (expr or "").strip()
    if not text:
        raise FormulaError("the formula is empty")
    if len(text) > MAX_LEN:
        raise FormulaError(f"the formula is longer than {MAX_LEN} characters")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise FormulaError(f"not a valid formula ({exc.msg})") from None
    for node in ast.walk(tree):
        if not isinstance(node, _OK_NODES):
            raise FormulaError(f"'{type(node).__name__}' is not allowed in a formula")
        if isinstance(node, ast.Constant):
            if not isinstance(node.value, (int, float, bool)) and node.value is not None:
                raise FormulaError("only numbers are allowed as constants")
        elif isinstance(node, ast.Name):
            if not (_is_letter(node.id) or node.id in FUNCS or node.id == "math"
                    or node.id in ("True", "False", "None")):
                raise FormulaError(f"unknown name '{node.id}'")
        elif isinstance(node, ast.Attribute):
            if not (isinstance(node.value, ast.Name) and node.value.id == "math"
                    and node.attr in MATH_NAMES):
                raise FormulaError("only math.<function> may follow a dot")
        elif isinstance(node, ast.Call):
            if node.keywords:
                raise FormulaError("named arguments are not allowed")
            f = node.func
            ok = ((isinstance(f, ast.Name) and f.id in FUNCS)
                  or isinstance(f, ast.Attribute))     # checked above
            if not ok:
                raise FormulaError("only abs, min, max, round and math.<function> "
                                   "can be called")
            if any(isinstance(a, ast.Starred) for a in node.args):
                raise FormulaError("'*' arguments are not allowed")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            if not _small_constant(node.right):
                raise FormulaError(f"'**' needs a plain number of at most "
                                   f"{MAX_POWER} after it")
    return tree


def compile_formula(expr: str):
    """The checked, compiled formula. Raises FormulaError."""
    tree = check(expr)
    return compile(tree, "<cpv>", "eval")


def problem(expr: str) -> str:
    """Why ``expr`` is refused, or "" when it is fine."""
    try:
        check(expr)
    except FormulaError as exc:
        return str(exc)
    return ""


def eval_row(code, ns: dict):
    """One formula on one row of plain numbers. None when it cannot be read."""
    try:
        return eval(code, SAFE_ENV, ns)
    except Exception:
        return None


def eval_columns(code, cols: dict, n: int) -> np.ndarray:
    """Evaluate one compiled formula over whole columns at once.

    ``cols`` maps each letter to a float array of length ``n`` with NaN where
    the source has no number. Returns a float array, NaN where there is no
    result. A formula numpy cannot take as a whole (``A if A > 0 else B``,
    ``math.factorial``) is evaluated element by element with the scalar
    environment instead — the answer is the same, only slower.
    """
    if n == 0:
        return np.empty(0)
    with np.errstate(all="ignore"):
        try:
            res = eval(code, NP_ENV, dict(cols))
            res = np.asarray(res, dtype=np.float64)
            if res.shape != (n,):
                res = np.broadcast_to(res, (n,)).astype(np.float64)
            return np.where(np.isfinite(res), res, np.nan)
        except Exception:
            pass
    out = np.full(n, np.nan)
    letters = list(cols)
    arrs = [cols[k] for k in letters]
    for i in range(n):
        ns = {}
        for k, a in zip(letters, arrs):
            x = a[i]
            ns[k] = None if x != x else float(x)
        try:
            r = eval(code, SAFE_ENV, ns)
        except Exception:
            continue
        if isinstance(r, (int, float)) and math.isfinite(r):
            out[i] = float(r)
    return out
