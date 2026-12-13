"""AI input cards and charts written as short lines.

Input cards: when the AI needs something from you it writes a few short lines instead
of HTML; Agent-OS turns each line into a native widget as it arrives.

    ask Which time suits you for the dentist?
    slots 30                      <- saved shape: the app fills in free times
    pick Morning|Afternoon|Evening
    many Email|SMS|Call           <- pick several
    date Day                      <- date picker
    text Anything else?           <- one line of text (never a password box)
    files ~/Documents             <- saved shape: the app lists files from a granted folder
    ok Book it

Inside an ordinary answer the same lines start with "::". Charts work the same way:

    ::chart bar "Sales by month" Jan 12 Feb 18 Mar 9 src "sales.csv"

Rules kept here, not left to the model:
  * no scripts, links or HTML; only the widgets above exist
  * a card that asks for a password, PIN, code or key is refused
  * a chart is drawn only when every number in it appears in what the AI read for
    this task, and it is labelled with that source

Licensed under the Apache License, Version 2.0.
"""
import re
import shlex

# Grammar for llama.cpp: locks a card to the line format above (no "::" needed, the
# app writes the fixed parts itself).
CARD_GRAMMAR = r'''
root  ::= ask line{0,6} ok
ask   ::= "ask " txt "\n"
line  ::= ("pick " opts | "many " opts | "date" lbl | "time" lbl | "text " txt | "slots " [1-9] [0-9]{0,2} | "files " path) "\n"
ok    ::= "ok " opt "\n"
txt   ::= [^\n|]{1,120}
opts  ::= opt ("|" opt){1,7}
opt   ::= [^\n|]{1,40}
lbl   ::= (" " txt)?
path  ::= [~/] [^\n|]{0,120}
'''

KIT = """When you need an answer from the user, write a card with these lines, nothing else:
ask <the question>
pick <a>|<b>|<c>    (one choice)   many <a>|<b>   (several)
date <label>   time <label>   text <label>
slots <minutes>     (the app fills in free times from the calendar)
files <folder>      (the app lists files from a folder you may read)
ok <button label>
Never ask for passwords, PINs, codes or keys."""

SECRET_RE = re.compile(r"\b(pass(?:word|code|phrase)?s?|pin|pins|secret|otp|2fa|one[- ]time (?:code|password)|"
                       r"verification code|cvv|cvc|card number|api key|private key|seed phrase|recovery phrase|token)\b", re.I)
KINDS = ("ask", "pick", "many", "date", "time", "text", "slots", "files", "ok")


def parse_card_line(line):
    """One card line -> widget dict, or None if it is not a valid card line."""
    line = line.strip()
    if line.startswith("::"):
        line = line[2:].strip()
    if not line:
        return None
    word, _, rest = line.partition(" ")
    word, rest = word.lower(), rest.strip()
    if word not in KINDS:
        return None
    if word == "ask":
        return {"type": "ask", "text": rest[:200]} if rest else None
    if word in ("pick", "many"):
        opts = [o.strip()[:60] for o in rest.split("|") if o.strip()][:8]
        return {"type": "pick", "multi": word == "many", "options": opts} if len(opts) >= 2 else None
    if word in ("date", "time"):
        return {"type": word, "label": rest[:80]}
    if word == "text":
        return {"type": "text", "label": rest[:120] or "Your answer"}
    if word == "slots":
        m = re.match(r"(\d{1,3})", rest)
        return {"type": "slots", "minutes": int(m.group(1)) if m else 30}
    if word == "files":
        return {"type": "files", "folder": rest[:200] or "~"}
    if word == "ok":
        return {"type": "ok", "label": rest[:40] or "OK"}
    return None


def asks_for_secret(widgets):
    for w in widgets:
        for key in ("text", "label"):
            if SECRET_RE.search(w.get(key) or ""):
                return True
        for o in w.get("options") or []:
            if SECRET_RE.search(o):
                return True
    return False


def answer_text(widgets, answer):
    """Turn the user's answers into one plain line for the model."""
    parts = []
    for i, w in enumerate(widgets):
        v = answer.get(str(i))
        if v in (None, "", []):
            continue
        if isinstance(v, list):
            v = ", ".join(str(x) for x in v)
        label = w.get("label") or w.get("text") or w["type"]
        parts.append(f"{label}: {v}")
    return "; ".join(parts) or "(no answer)"


# ---------------------------------------------------------------- charts
NUM_RE = re.compile(r"^-?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?$|^-?\d+(?:\.\d+)?%?$")


def parse_chart(line):
    """'::chart bar "Title" Jan 12 Feb 18 src "x.csv"' -> dict, or None."""
    s = line.strip()
    if s.startswith("::"):
        s = s[2:].strip()
    if not s.lower().startswith("chart "):
        return None
    try:
        toks = shlex.split(s[6:])
    except ValueError:
        return None
    if len(toks) < 4:
        return None
    kind = toks[0].lower()
    if kind not in ("bar", "line", "pie"):
        return None
    title, rest = toks[1][:80], toks[2:]
    src = ""
    if len(rest) >= 2 and rest[-2].lower() == "src":
        src, rest = rest[-1][:80], rest[:-2]
    labels, values, raw = [], [], []
    i = 0
    while i + 1 < len(rest) and len(labels) < 24:
        lab, val = rest[i], rest[i + 1]
        if not NUM_RE.match(val):
            return None
        labels.append(lab[:24])
        raw.append(val)
        values.append(float(val.replace(",", "").rstrip("%")))
        i += 2
    if len(labels) < 2:
        return None
    return {"kind": kind, "title": title, "labels": labels, "values": values, "raw": raw, "src": src}


def _num_forms(raw):
    v = raw.rstrip("%")
    plain = v.replace(",", "")
    forms = {v, plain}
    try:
        f = float(plain)
        if f == int(f):
            forms.add(str(int(f)))
            forms.add(f"{int(f):,}")
    except ValueError:
        pass
    return forms


def check_chart(chart, evidence):
    """evidence: list of (source label, text the AI read). Returns (ok, source label)."""
    for src_label, text in evidence:
        hay = text
        if all(any(re.search(r"(?<![\d.])" + re.escape(f) + r"(?![\d])", hay) for f in _num_forms(r))
               for r in chart["raw"]):
            return True, src_label
    return False, ""


def split_answer(text):
    """Split streamed answer text into (prose, card widgets, chart lines)."""
    prose, widgets, charts = [], [], []
    for line in text.split("\n"):
        st = line.strip()
        if st.startswith("::"):
            if st[2:].strip().lower().startswith("chart "):
                c = parse_chart(st)
                if c:
                    charts.append(c)
                    continue
            w = parse_card_line(st)
            if w:
                widgets.append(w)
                continue
        prose.append(line)
    return "\n".join(prose).strip("\n"), widgets, charts
