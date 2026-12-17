"""v0.8.2 (A7): the calculator tool. Maths and dates worked out exactly on this computer, with no OK needed.

The model is poor at arithmetic in its head, and before this a sum needed run_command (a card and the sandbox). The
calculator reads one short expression and answers with the result, or a plain sentence saying why it can't:

  numbers         (3 + 4) * 2, 2 ** 10, 17 // 5, 17 % 5, 1,299 * 3, round(2/3, 2), sqrt(2), min(4, 9), abs(-3)
  words           17 times 23, 100 divided by 8, 5 plus 6 minus 2, 3 squared
  percentages     15% of 80, 80 + 15%, 200 - 10%, what is 30 as a percentage of 120, 45 / 60 * 100
  dates           days until 2027-01-15, days between 2026-12-01 and 2027-01-15, weeks until 25 Dec,
                  2026-12-17 + 45 days, today - 3 weeks, weekday of 2027-03-01, what day is tomorrow

It is a safe evaluator: the expression is parsed with Python's ast module and only numbers, + - * / // % **,
brackets and a short list of maths functions are walked by hand. Names, attributes, indexing, strings, calls of
anything else and very large numbers are refused; nothing is ever passed to eval or exec, and the expression's
length, the number of parts in it, its depth and the size of powers are all bounded.

Licensed under the Apache License, Version 2.0.
"""
import ast
import datetime
import math
import operator
import re

MAX_LEN = 300           # characters in one expression
MAX_NODES = 120         # parts of the parsed expression
MAX_DEPTH = 30          # brackets inside brackets
MAX_ABS = 1e100         # largest number in or out
MAX_POW = 1000          # largest power
MAX_FACT_DIGITS = 400   # digits of an integer result

TOOL_DESC = ("Work out maths and dates exactly, on this computer: numbers, percentages ('15% of 80', '80 + 15%'), "
             "round, sqrt, min, max, 'days until 2027-01-15', '2026-12-17 + 45 days', 'days between DATE and DATE', "
             "'weekday of DATE'. Use it for every sum instead of working it out yourself.")


class CalcError(ValueError):
    """A plain sentence for the model: why the expression couldn't be worked out."""


_FUNCS = {
    "round": (lambda x, n=0: round(x, int(n)) if n else round(x), (1, 2)),
    "abs": (abs, (1, 1)),
    "sqrt": (math.sqrt, (1, 1)),
    "floor": (math.floor, (1, 1)),
    "ceil": (math.ceil, (1, 1)),
    "min": (min, (1, 20)),
    "max": (max, (1, 20)),
    "log": (lambda x, b=None: math.log(x) if b is None else math.log(x, b), (1, 2)),
    "log10": (math.log10, (1, 1)),
    "exp": (math.exp, (1, 1)),
    "sin": (math.sin, (1, 1)), "cos": (math.cos, (1, 1)), "tan": (math.tan, (1, 1)),
    "pct": (lambda x: x / 100.0, (1, 1)),        # "15%" is written pct(15) before parsing
}
_CONSTS = {"pi": math.pi, "e": math.e}
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}

_WORDS = [  # plain words to symbols (whole words only)
    (r"\bmultiplied\s+by\b|\btimes\b", "*"), (r"\bdivided\s+by\b|\bover\b", "/"), (r"\bplus\b|\band\b", "+"),
    (r"\bminus\b|\bless\b", "-"), (r"\bsquared\b", "**2"), (r"\bcubed\b", "**3"), (r"\bmod(?:ulo)?\b", "%"),
    (r"\bto\s+the\s+power\s+of\b|\braised\s+to\b", "**"), (r"\bsquare\s+root\s+of\b", "sqrt "),
    (r"\bpercent\b|\bper\s+cent\b", "%"),
]
_LEAD = re.compile(r"(?i)^\s*(?:please\s+)?(?:what(?:'s|\s+is)|calculate|compute|work\s+out|how\s+much\s+is|"
                   r"how\s+many\s+is|solve|evaluate)\s+")


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise CalcError("only numbers can be worked out here")
    if isinstance(v, float) and not math.isfinite(v):
        raise CalcError("the result isn't a real number (too big, or not defined)")
    if isinstance(v, int) and v.bit_length() > MAX_FACT_DIGITS * 3.33:
        raise CalcError("the number is too big to work with")
    if abs(v) > MAX_ABS:
        raise CalcError("the number is too big to work with")
    return v


class _Eval:
    def __init__(self):
        self.nodes = 0

    def run(self, node, depth=0):
        self.nodes += 1
        if self.nodes > MAX_NODES:
            raise CalcError("the expression is too long; split it into smaller steps")
        if depth > MAX_DEPTH:
            raise CalcError("too many brackets inside each other")
        if isinstance(node, ast.Expression):
            return self.run(node.body, depth + 1)
        if isinstance(node, ast.Constant):
            return _num(node.value)
        if isinstance(node, ast.Name):
            if node.id in _CONSTS:
                return _CONSTS[node.id]
            raise CalcError(f"'{node.id[:20]}' isn't a number or a function the calculator knows")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            v = self.run(node.operand, depth + 1)
            return _num(-v if isinstance(node.op, ast.USub) else v)
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            # "80 + 15%" means 80 and 15% of it; "15% of 80" was written pct(15) * 80 before parsing.
            if isinstance(node.op, (ast.Add, ast.Sub)) and _is_pct(node.right):
                left = self.run(node.left, depth + 1)
                p = self.run(node.right.args[0], depth + 1) / 100.0
                return _num(left * (1 + p) if isinstance(node.op, ast.Add) else left * (1 - p))
            a = self.run(node.left, depth + 1)
            b = self.run(node.right, depth + 1)
            if isinstance(node.op, ast.Pow):
                if abs(b) > MAX_POW or (abs(a) > 1e6 and abs(b) > 50):
                    raise CalcError("that power is too big to work out")
                if a == 0 and b < 0:
                    raise CalcError("zero can't be raised to a negative power")
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and b == 0:
                raise CalcError("it divides by zero, which has no answer")
            try:
                return _num(_BIN[type(node.op)](a, b))
            except OverflowError:
                raise CalcError("the result is too big to work with") from None
            except (ValueError, TypeError, ArithmeticError) as e:
                raise CalcError(f"it can't be worked out ({e})") from None
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCS or node.keywords:
                raise CalcError("only round, abs, sqrt, floor, ceil, min, max, log, log10, exp, sin, cos and tan "
                                "can be used")
            fn, (lo, hi) = _FUNCS[node.func.id]
            if not lo <= len(node.args) <= hi:
                raise CalcError(f"{node.func.id} was given the wrong number of values")
            args = [self.run(a, depth + 1) for a in node.args]
            try:
                return _num(fn(*args))
            except OverflowError:
                raise CalcError("the result is too big to work with") from None
            except (ValueError, TypeError, ArithmeticError) as e:
                raise CalcError(f"{node.func.id} can't take that value ({e})") from None
        if isinstance(node, (ast.Tuple, ast.List)):
            raise CalcError("give one expression at a time")
        raise CalcError("only numbers, + - * / // % **, brackets and a few maths functions can be used")


def _is_pct(node):
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "pct" and len(node.args) == 1


def _prepare(expr):
    t = expr.strip().rstrip("?.!= ").replace("×", "*").replace("÷", "/").replace("−", "-").replace("^", "**")
    t = _LEAD.sub("", t)
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)              # 1,299 -> 1299 (thousands, not function arguments)
    t = re.sub(r"(?<=\d)\s*[xX]\s*(?=[\d(])", "*", t)          # 3 x 4
    for rx, rep in _WORDS:
        t = re.sub(rx, rep, t, flags=re.I)
    # "30 as a percentage of 120" -> 30 / 120 * 100
    t = re.sub(r"(?i)(.+?)\s+as\s+a\s+percent(?:age)?\s+of\s+(.+)", r"(\1) / (\2) * 100", t)
    # "15% of 80" -> pct(15) * (80); a bare "15%" -> pct(15)
    t = re.sub(r"(?i)(\d+(?:\.\d+)?)\s*%\s*of\b", r"pct(\1) *", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*%(?!\s*[\d(.])", r"pct(\1)", t)      # "17 % 5" stays a remainder
    t = re.sub(r"(?i)\bof\b", "*", t)
    t = re.sub(r"(?i)\bsqrt\s+(\d+(?:\.\d+)?)", r"sqrt(\1)", t)
    return t


def _fmt(v):
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        v = int(v)
    if isinstance(v, int):
        return f"{v:,}" if abs(v) >= 10000 else str(v)
    s = f"{v:.10g}"
    if "e" not in s and abs(v) >= 10000:
        whole, _, frac = s.partition(".")
        s = f"{int(whole):,}" + ("." + frac if frac else "")
    return s


# ---------------------------------------------------------------- dates
_MONTHS = {m.lower(): i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
     "December"], 1)}
_MONTHS.update({k[:3]: v for k, v in list(_MONTHS.items())})
_MONTHS["sept"] = 9
_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_DATE_WORD = (r"(?:today|tomorrow|yesterday|now|\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/\d{4}|"
              r"\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\.?(?:\s+\d{4})?|[A-Za-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?)")
_UNIT = r"(days?|weeks?|months?|years?)"


def parse_date(text, today=None):
    """A date from plain words: 2027-01-15, 15/01/2027 (day first), 15 January 2027, Jan 15, today, tomorrow.
    A day and month with no year means the next such day from today. None when it isn't a date."""
    today = today or datetime.date.today()
    t = (text or "").strip().lower().rstrip(".,")
    if t in ("today", "now"):
        return today
    if t == "tomorrow":
        return today + datetime.timedelta(days=1)
    if t == "yesterday":
        return today - datetime.timedelta(days=1)
    try:
        m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
        if m:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
        if m:
            return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        m = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3,9})\.?(?:\s+(\d{4}))?", t) or None
        if m:
            day, mon, year = int(m.group(1)), m.group(2), m.group(3)
        else:
            m = re.fullmatch(r"([a-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?", t)
            if not m:
                return None
            mon, day, year = m.group(1), int(m.group(2)), m.group(3)
        if mon not in _MONTHS:
            return None
        if year:
            return datetime.date(int(year), _MONTHS[mon], day)
        d = datetime.date(today.year, _MONTHS[mon], day)
        return d if d >= today else datetime.date(today.year + 1, _MONTHS[mon], day)
    except ValueError:
        raise CalcError(f"'{text[:40]}' isn't a real date") from None


def _need_date(text, today):
    d = parse_date(text, today)
    if d is None:
        raise CalcError(f"'{text[:40]}' isn't a date the calculator can read (use a form like 2027-01-15)")
    if not 1900 <= d.year <= 2200:
        raise CalcError("dates must be between the years 1900 and 2200")
    return d


def _add(d, n, unit):
    unit = unit.rstrip("s")
    if abs(n) > 100000:
        raise CalcError("that is too far from today")
    if unit == "day":
        return d + datetime.timedelta(days=n)
    if unit == "week":
        return d + datetime.timedelta(weeks=n)
    months = n * (12 if unit == "year" else 1)
    y, m = divmod(d.month - 1 + months, 12)
    y += d.year
    last = (datetime.date(y + (m + 1) // 12, (m + 1) % 12 + 1, 1) - datetime.timedelta(days=1)).day
    return datetime.date(y, m + 1, min(d.day, last))


def _dword(d):
    return f"{_WEEKDAYS[d.weekday()]} {d.day} {d.strftime('%B')} {d.year} ({d.isoformat()})"


def _span(days):
    n = abs(days)
    w, r = divmod(n, 7)
    extra = f" ({w} week{'s' if w != 1 else ''}" + (f" and {r} day{'s' if r != 1 else ''}" if r else "") + ")" if w else ""
    return f"{n} day{'s' if n != 1 else ''}{extra}"


def dates(expr, today=None):
    """A date question -> the answer as a sentence, or None when the expression isn't about dates."""
    today = today or datetime.date.today()
    t = " ".join(expr.strip().rstrip("?.!").split())
    t = _LEAD.sub("", t)
    m = re.fullmatch(rf"(?i)(?:how\s+many\s+)?(days|weeks)\s+(?:are\s+(?:there\s+|left\s+)?)?(?:until|till|to|before)\s+({_DATE_WORD})", t)
    if m:
        d = _need_date(m.group(2), today)
        n = (d - today).days
        unit = m.group(1).lower()
        if unit == "weeks":
            return f"From today ({today.isoformat()}) to {_dword(d)}: {n / 7:.1f} weeks ({n} days)" if n >= 0 else \
                f"{_dword(d)} was {abs(n) / 7:.1f} weeks ago ({abs(n)} days)"
        return f"From today ({today.isoformat()}) to {_dword(d)}: {_span(n)}" if n >= 0 else \
            f"{_dword(d)} was {_span(n)} ago"
    m = re.fullmatch(rf"(?i)(?:how\s+many\s+)?(days|weeks)\s+(?:between|from)\s+({_DATE_WORD})\s+(?:and|to|until|till)\s+({_DATE_WORD})", t)
    if m:
        a, b = _need_date(m.group(2), today), _need_date(m.group(3), today)
        n = (b - a).days
        if m.group(1).lower() == "weeks":
            return f"From {a.isoformat()} to {b.isoformat()}: {abs(n) / 7:.1f} weeks ({abs(n)} days)"
        return f"From {a.isoformat()} to {b.isoformat()}: {_span(n)}"
    found = None
    m = re.fullmatch(rf"(?i)({_DATE_WORD})\s*([+-]|plus|minus)\s*(\d{{1,6}})\s+{_UNIT}", t)
    if m:
        found = (m.group(1), m.group(2).lower(), int(m.group(3)), m.group(4))
    m = re.fullmatch(rf"(?i)(\d{{1,6}})\s+{_UNIT}\s+(from|after|before)\s+({_DATE_WORD})", t)
    if m:
        found = (m.group(4), m.group(3).lower(), int(m.group(1)), m.group(2))
    if found:
        base, how, n, unit = found
        sign = -1 if how in ("-", "minus", "before") else 1
        d = _need_date(base, today)
        r = _add(d, sign * n, unit.lower())
        return f"{d.isoformat()} {'+' if sign > 0 else '-'} {n} {unit.lower()} = {_dword(r)}"
    m = re.fullmatch(rf"(?i)(?:(?:what\s+)?(?:day|weekday)\s+(?:of(?:\s+the\s+week)?\s+)?(?:is|was|of|on)?\s*)({_DATE_WORD})", t)
    if m and re.match(r"(?i)(what\s+)?(day|weekday)", t):
        d = _need_date(m.group(1), today)
        return f"{d.isoformat()} is a {_WEEKDAYS[d.weekday()]}"
    return None


def calculate(expr, today=None):
    """-> the answer as one line ("15% of 80 = 12"). Raises CalcError with a plain reason."""
    if not isinstance(expr, str) or not expr.strip():
        raise CalcError("give an expression to work out, like 15% of 80 or days until 2027-01-15")
    if len(expr) > MAX_LEN:
        raise CalcError(f"the expression is longer than {MAX_LEN} characters; split it into smaller steps")
    if "__" in expr or re.search(r"[;\[\]{}\"'`\\]|\blambda\b|\bimport\b", expr):
        raise CalcError("only numbers, + - * / // % **, brackets and a few maths functions can be used")
    d = dates(expr, today)
    if d is not None:
        return d
    t = _prepare(expr)
    try:
        tree = ast.parse(t, mode="eval")
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        raise CalcError("that isn't an expression the calculator can read (use numbers and + - * / % and brackets)") \
            from None
    v = _Eval().run(tree)
    return f"{expr.strip().rstrip('?= ')} = {_fmt(v)}"


def tool(task, args):
    """The calculate tool: no card (it only works out numbers), one step on the task card."""
    expr = str((args or {}).get("expression") or "")
    try:
        out = calculate(expr)
    except CalcError as e:
        task.step(f"Calculator: couldn't work out “{expr[:60]}”: {e}")
        return f"The calculator couldn't work that out: {e}."
    except RecursionError:
        task.step("Calculator: the expression was too deep")
        return "The calculator couldn't work that out: too many brackets inside each other."
    task.step(f"Calculator: {out[:160]}")
    return out
