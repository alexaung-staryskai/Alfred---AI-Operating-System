"""Policies: the user's own rules for prompts and data, checked before the AI reads a prompt.

A policy is  When <condition>  Then <action>  Applies to <scope>:

  When   prompt  the prompt mentions some words ("Falcon, acquisition, term sheet")
         data    the data includes a kind of data (card numbers, ID numbers, bank account numbers, email addresses,
                 phone numbers) or some words; data is the prompt and everything the task reads (files, pages, mail)
         files   the task reads files in a folder ("Documents/Finance")
         send    the task sends data to web search, cloud connections, the phone app or Telegram, or a host
  Then   block   stop the task there: at the prompt, before the AI reads it
         ask     pause the task until the person answers (buttons the AI can't press; a routine waits)
         hide    replace the matching text before the AI reads it ("[hidden: card number]")
         local   keep it on this computer: local model only, no web search or web pages, no answer to the phone or
                 Telegram, and no cloud connection, API or git call that carries the matching data
  Scope  all, web (when the task searches or reads the web), cloud (cloud connections and the cloud model),
         phone (requests from the phone app or Telegram), rout (routines)

Policies only add limits: nothing here can allow what the injection guard, a permission or a card would stop.
They are kept in the protected store (guardstore.py, area "policies"), so only the person at the computer, with the
computer password, can make, change, switch or delete one. Until the user saves any, three starter policies are on.

Checks are plain regular expressions compiled once per saved version: no model is asked, so a check takes well
under a millisecond.

Licensed under the Apache License, Version 2.0.
"""
import os
import re
import time
import uuid

WHENS = ("prompt", "data", "files", "send")
THENS = ("block", "ask", "hide", "local")
SCOPES = ("all", "web", "cloud", "phone", "rout")
WHEN_WORDS = {"prompt": "The prompt mentions", "data": "The data includes", "files": "The task reads files in",
              "send": "The task sends data to"}
THEN_WORDS = {"block": "Block the task", "ask": "Ask me first", "hide": "Hide the matching text",
              "local": "Keep it on this computer"}
THEN_SHORT = {"block": "Block", "ask": "Ask me", "hide": "Hide it", "local": "Local only"}
SCOPE_WORDS = {"all": "Everything", "web": "Web search", "cloud": "Cloud connections", "phone": "Phone app and Telegram",
               "rout": "Routines"}
ORDER = {"block": 0, "ask": 1, "local": 2, "hide": 3}

STARTER = [
    {"id": "starter-customer", "name": "Customer data stays on this computer", "on": True, "when": "data",
     "what": "Customer names, email addresses, phone numbers", "then": "local", "scope": ["all"], "starter": True},
    {"id": "starter-ids", "name": "No ID or card numbers in prompts", "on": True, "when": "data",
     "what": "NRIC, passport, card and bank account numbers", "then": "hide", "scope": ["all"], "starter": True},
    {"id": "starter-finance", "name": "Ask me before reading Finance", "on": True, "when": "files",
     "what": "Documents/Finance", "then": "ask", "scope": ["all"], "starter": True},
]


# ---- kinds of data -----------------------------------------------------------------------------------------------------
def _luhn(digits):
    s, alt = 0, False
    for ch in reversed(digits):
        d = ord(ch) - 48
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        s += d
        alt = not alt
    return s % 10 == 0


KINDS = {
    "card": ("card number", re.compile(r"(?<![\w-])(?:\d[ -]?){12,18}\d(?![\w-])")),
    "id": ("ID number", re.compile(r"\b[STFGM]\d{7}[A-Z]\b|\b\d{6}-\d{2}-\d{4}\b|\b\d{3}-\d{2}-\d{4}\b|"
                                   r"(?i:passport)\s*(?:no\.?|number|#)?\s*[:#]?\s*[A-Z]{1,2}\d{6,8}\b")),
    "bank": ("bank account number", re.compile(r"\b\d{3}-\d{5,6}-\d{1,3}\b|\b\d{3}-\d{1,2}-\d{5,7}\b|"
                                               r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b|"
                                               r"(?i:\b(?:account|acct|a/c)\s*(?:no\.?|number|#)?\s*[:#]?\s*)\d[\d -]{5,18}\d")),
    "email": ("email address", re.compile(r"\b[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}\b")),
    "phone": ("phone number", re.compile(r"(?<![\w+])(?<!\d )(?<!\d-)(?:\+\d{1,3}[ -]?)?(?:\(\d{1,4}\)[ -]?)?\d{3,4}[ -]?\d{3,4}"
                                         r"(?:[ -]?\d{2,4})?(?![\w-])(?! \d)(?!-\d)")),
}
# Words in a policy's "what" that name a kind of data.
KIND_WORDS = [
    ("card", re.compile(r"\b(credit|debit|card)s?\b", re.I)),
    ("id", re.compile(r"\b(nric|fin|ic|mykad|passports?|ssn|id|ids|identity|national id)\b", re.I)),
    ("bank", re.compile(r"\b(bank|iban|account numbers?)\b", re.I)),
    ("email", re.compile(r"\b(e-?mails?|e-?mail address(es)?|mail address(es)?)\b", re.I)),
    ("phone", re.compile(r"\b(phones?|mobiles?|phone numbers?|telephone)\b", re.I)),
]
NAME_WORDS = re.compile(r"\bnames?\b", re.I)
WEB_CUE = re.compile(r"\b(search|look (it |this )?up|google|browse|online|internet|on the web|the web|web search|news|websites?|"
                     r"web ?pages?|latest)\b", re.I)


def _kind_hits(kind, text):
    rx = KINDS[kind][1]
    out = []
    for m in rx.finditer(text):
        if kind == "card":
            digits = re.sub(r"\D", "", m.group(0))
            if not (13 <= len(digits) <= 19 and _luhn(digits)):
                continue
        if kind == "phone":
            digits = re.sub(r"\D", "", m.group(0))
            if len(digits) < 8 or len(digits) > 15 or re.fullmatch(r"(19|20)\d{6}", digits):
                continue
        out.append((m.start(), m.end(), kind))
    return out


def norm_folder(f, home):
    f = (f or "").strip().strip("/").strip() if not (f or "").strip().startswith(("/", "~")) else f.strip()
    if not f:
        return ""
    if f.startswith("~"):
        f = os.path.expanduser(f) if home is None else os.path.join(home, f[1:].lstrip("/"))
    elif not f.startswith("/"):
        f = os.path.join(home or os.path.expanduser("~"), f)
    return os.path.realpath(f)


class Compiled:
    """One policy, ready to check."""

    def __init__(self, p, home):
        self.p = p
        self.id, self.name, self.when, self.then = p["id"], p["name"], p["when"], p["then"]
        self.scope = set(p.get("scope") or ["all"])
        self.kinds, self.words, self.folders, self.targets, self.hosts = [], None, [], set(), set()
        parts = [x.strip() for x in re.split(r"[,;\n]+", p.get("what") or "") if x.strip()]
        if self.when == "files":
            self.folders = [x for x in (norm_folder(f, home) for f in parts) if x]
        elif self.when == "send":
            for x in parts:
                lx = x.lower()
                if "web" in lx or "search" in lx:
                    self.targets.add("web")
                elif "cloud" in lx or "connection" in lx:
                    self.targets.add("cloud")
                elif "phone" in lx or "telegram" in lx:
                    self.targets.add("phone")
                elif re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", lx):
                    self.hosts.add(lx)
        else:
            words = []
            for x in parts:
                k = [kd for kd, rx in KIND_WORDS if rx.search(x)] if self.when == "data" else []
                if k:
                    self.kinds += [kd for kd in k if kd not in self.kinds]
                elif self.when == "data" and NAME_WORDS.search(x):
                    continue        # names can't be found by a pattern: type the names themselves as words
                else:
                    words.append(x)
            if words:
                self.words = re.compile(r"(?<!\w)(" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
                                        + r")(?!\w)", re.I)

    def hits(self, text):
        """[(start, end, label)] of the matching text."""
        if not text:
            return []
        out = []
        for k in self.kinds:
            out += [(a, b, KINDS[k][0]) for a, b, _ in _kind_hits(k, text)]
        if self.words is not None:
            out += [(m.start(), m.end(), "word") for m in self.words.finditer(text)]
        return out

    def under(self, path):
        rp = os.path.realpath(path)
        return any(rp == f or rp.startswith(f.rstrip("/") + "/") for f in self.folders)

    def scope_now(self, ctx, send=None):
        """True when the scope covers this moment, "arm" when it covers a later send (web or cloud), else False."""
        if "all" in self.scope:
            return True
        if "rout" in self.scope and ctx.get("routine"):
            return True
        if "phone" in self.scope and ctx.get("phone"):
            return True
        if send and send in self.scope:
            return True
        if send is None and ("web" in self.scope or "cloud" in self.scope):
            if "web" in self.scope and ctx.get("asks_web"):
                return True
            if "cloud" in self.scope and ctx.get("cloud_model"):
                return True
            return "arm"
        return False


def mask(text, hits):
    """Replace each hit with [hidden: <what>] (overlapping hits are merged)."""
    if not hits:
        return text, 0
    hits = sorted(hits)
    merged = []
    for a, b, lab in hits:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]), merged[-1][2])
        else:
            merged.append((a, b, lab))
    out, last = [], 0
    for a, b, lab in merged:
        out.append(text[last:a])
        out.append(f"[hidden: {lab if lab != 'word' else 'text your policy hides'}]")
        last = b
    out.append(text[last:])
    return "".join(out), len(merged)


def validate(p, home=None):
    """A clean policy from what the editor sent, or ValueError with plain words."""
    if not isinstance(p, dict):
        raise ValueError("A policy must be an object.")
    name = " ".join(str(p.get("name") or "").split())[:80]
    if not name:
        raise ValueError("Give the policy a name.")
    when, then = p.get("when"), p.get("then")
    if when not in WHENS:
        raise ValueError("Pick what the policy looks for (When).")
    if then not in THENS:
        raise ValueError("Pick what the policy does (Then).")
    what = str(p.get("what") or "").strip()[:300]
    if not what:
        raise ValueError("Say what the policy looks for: words, a kind of data, a folder or where data goes.")
    if then == "hide" and when not in ("prompt", "data"):
        raise ValueError("Hiding works on text in the prompt and in data. For files or sending, pick Block, Ask me or Keep it on this computer.")
    scope = [s for s in (p.get("scope") or ["all"]) if s in SCOPES]
    scope = ["all"] if (not scope or "all" in scope) else list(dict.fromkeys(scope))
    out = {"id": str(p.get("id") or "") or "p-" + uuid.uuid4().hex[:8], "name": name, "on": bool(p.get("on", True)),
           "when": when, "what": what, "then": then, "scope": scope, "starter": bool(p.get("starter", False)),
           "updated": time.time()}
    if not re.fullmatch(r"[a-z0-9-]{3,40}", out["id"]):
        out["id"] = "p-" + uuid.uuid4().hex[:8]
    c = Compiled(out, home)
    if when in ("prompt", "data") and not c.kinds and c.words is None:
        raise ValueError("Names can't be found by a pattern. Type the names or words themselves, or a kind of data "
                         "like card numbers, ID numbers, email addresses or phone numbers.")
    if when == "files" and not c.folders:
        raise ValueError("Name a folder, like Documents/Finance.")
    if when == "send" and not (c.targets or c.hosts):
        raise ValueError("Say where: web search, cloud connections, the phone app and Telegram, or a host like example.com.")
    return out


def summary(p):
    return WHEN_WORDS.get(p.get("when"), "") + ": " + str(p.get("what") or "")


class Engine:
    """Policies for every task. `read` gives the saved list (or None before the first save)."""

    def __init__(self, read, home):
        self.read = read
        self.home = home
        self._ver = None
        self._compiled = []

    def policies(self):
        d = self.read()
        if not d or not isinstance(d.get("policies"), list):
            return [dict(x) for x in STARTER], 0
        return [x for x in d["policies"] if isinstance(x, dict)], int(d.get("version") or 0)

    def compiled(self):
        pols, ver = self.policies()
        key = (ver, len(pols), tuple((x.get("id"), x.get("on"), x.get("what"), x.get("then"), x.get("when"),
                                      tuple(x.get("scope") or ())) for x in pols))
        if key != self._ver:
            out = []
            for x in pols:
                if not x.get("on"):
                    continue
                try:
                    out.append(Compiled(x, self.home))
                except (KeyError, re.error, TypeError):
                    continue
            self._compiled, self._ver = out, key
        return self._compiled

    # ---- the checks; each returns a Verdict
    def check_prompt(self, text, ctx, paths=()):
        v = Verdict("prompt")
        ctx = dict(ctx, asks_web=bool(WEB_CUE.search(text or "")))
        for c in self.compiled():
            if c.when == "send":
                hit = ("web" in c.targets and ctx["asks_web"]) or ("cloud" in c.targets and ctx.get("cloud_model")) or \
                      ("phone" in c.targets and ctx.get("phone")) or any(h in (text or "").lower() for h in c.hosts)
                sc = c.scope_now(ctx)
                if hit and sc is True:
                    v.add(c, "the prompt asks to send data to " + ", ".join(sorted(c.targets | c.hosts)), [])
                continue
            if c.when == "files":
                hits = [p for p in paths if c.under(p)]
                if not hits:
                    continue
                why = "the prompt names " + ", ".join(sorted({os.path.basename(p.rstrip('/')) or p for p in hits}))[:120]
            else:
                hits = c.hits(text)
                if not hits:
                    continue
                why = _why(c, hits, "the prompt")
            sc = c.scope_now(ctx)
            if sc == "arm":
                v.arm(c, why)
            elif sc:
                v.add(c, why, hits if c.when in ("prompt", "data") else [])
        v.checked = len(self.compiled())
        return v

    def check_file(self, path, ctx):
        v = Verdict("file")
        for c in self.compiled():
            if c.when != "files" or not c.under(path):
                continue
            sc = c.scope_now(ctx)
            why = "the task wants to read " + _home_words(path, self.home)
            if sc == "arm":
                v.arm(c, why)
            elif sc:
                v.add(c, why, [])
        return v

    def check_data(self, text, ctx, label="what it read"):
        v = Verdict("data")
        for c in self.compiled():
            if c.when != "data":
                continue
            hits = c.hits(text)
            if not hits:
                continue
            sc = c.scope_now(ctx)
            why = _why(c, hits, label)
            if sc == "arm":
                v.arm(c, why)
            elif sc:
                v.add(c, why, hits)
        return v

    def check_send(self, send, host, ctx, payload=""):
        """send: "web" | "cloud" | "phone". Policies that look for sending, and ones armed earlier in the task."""
        v = Verdict("send")
        armed = ctx.get("armed") or {}
        for c in self.compiled():
            if c.when == "send":
                if not (send in c.targets or (host and any(host == h or host.endswith("." + h) for h in c.hosts))):
                    continue
                sc = c.scope_now(ctx, send=send)
                if sc is True or sc == "arm":
                    v.add(c, f"the task wants to send data to {_send_words(send, host)}", [])
                continue
            if c.id in armed and send in c.scope:
                v.add(c, armed[c.id] + f", and the task wants to use {_send_words(send, host)}", [])
        return v

    def try_prompt(self, p, text, ctx=None):
        """The editor's Try a prompt box: would this sample prompt match this (unsaved) policy?"""
        c = Compiled(p, self.home)
        ctx = dict(ctx or {}, asks_web=bool(WEB_CUE.search(text or "")))
        if c.when == "send":
            hit = ("web" in c.targets and ctx["asks_web"]) or any(h in (text or "").lower() for h in c.hosts) or \
                  ("cloud" in c.targets and re.search(r"\b(cloud|gmail|google|drive|outlook|github|gitlab|upload)\b", text or "", re.I)) or \
                  ("phone" in c.targets and re.search(r"\b(phone|telegram|mobile)\b", text or "", re.I))
            hits = []
        elif c.when == "files":
            low = (text or "").lower()
            hit = any(os.path.basename(f).lower() in low or f.lower() in low for f in c.folders)
            hits = []
        else:
            hits = c.hits(text)
            hit = bool(hits)
        if not hit:
            return {"match": False, "head": "No match.", "text": "This prompt would run as normal."}
        scope_note = ""
        if "all" not in c.scope and ("web" in c.scope or "cloud" in c.scope) and not (
                "web" in c.scope and ctx["asks_web"]):
            scope_note = " It acts when the task uses " + " or ".join(SCOPE_WORDS[s].lower() for s in c.scope if s in ("web", "cloud")) + "."
        words = {"block": "The task card would show this policy and stop at this step, before the AI reads the prompt.",
                 "ask": "The task would pause at this step until you answer.",
                 "hide": "The AI would read the prompt with the matching text hidden.",
                 "local": "The task would stay on this computer: no web search, cloud model or phone app."}[c.then]
        shown = mask(text, hits)[0] if c.then == "hide" and hits else ""
        return {"match": True, "head": f"Matches: {THEN_WORDS[c.then]}.", "text": words + scope_note, "masked": shown,
                "found": sorted({lab if lab != "word" else text[a:b] for a, b, lab in hits})[:6]}


def _home_words(path, home):
    if home and path.startswith(home.rstrip("/") + "/"):
        return path[len(home.rstrip("/")) + 1:]
    return path


def _send_words(send, host):
    return {"web": "web search or a web page", "cloud": "a cloud connection", "phone": "the phone app or Telegram"}.get(
        send, "another computer") + (f" ({host})" if host else "")


def _why(c, hits, where):
    labs = [lab for _a, _b, lab in hits]
    words = sum(1 for lab in labs if lab == "word")
    kinds = sorted({lab for lab in labs if lab != "word"})
    parts = []
    if kinds:
        n = len(hits) - words
        parts.append(f"{n} {kinds[0]}{'s' if n != 1 else ''}" if len(kinds) == 1 else f"{n} matches ({', '.join(kinds)})")
    if words:
        parts.append("a word your policy looks for" if words == 1 else f"{words} words your policy looks for")
    return f"{where} {'mentions' if not kinds else 'includes'} " + " and ".join(parts)


class Verdict:
    def __init__(self, event):
        self.event = event
        self.matches = []       # [(compiled, why, hits)]
        self.armed = {}         # id -> why
        self.checked = 0

    def add(self, c, why, hits):
        self.matches.append((c, why, hits))

    def arm(self, c, why):
        self.armed[c.id] = why

    def action(self, allowed=()):
        """The strongest action among the matches not already answered yes for this task."""
        acts = [c.then for c, _w, _h in self.matches if not (c.then == "ask" and c.id in allowed)]
        return min(acts, key=lambda a: ORDER[a]) if acts else None

    def of(self, then, allowed=()):
        return [(c, w, h) for c, w, h in self.matches if c.then == then and not (then == "ask" and c.id in allowed)]

    def hide_hits(self):
        out = []
        for c, _w, h in self.matches:
            if c.then == "hide":
                out += h
        return out
