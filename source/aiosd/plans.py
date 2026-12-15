"""Plan before acting, and keep the plans that worked (v0.8, smarter AI part 5).

After the ask is sorted (intent.py), Svareon decides by fixed word rules, with no model call, whether the ask needs a
plan. An ask that one tool answers (the weather, a time, one search, one list of headlines) skips planning, so it is
as fast as before. An ask with more than one step gets a plan of at most 5 steps before anything runs.

The plan has a locked shape: the model can only write lines "kind: up to 12 words", where kind is one of the step
kinds below whose tools this task has, and at most 100 tokens in all (a grammar enforces it, as for the ask sorting).
A plan grants nothing: it is text for the model, every step still checks policies first and shows its own card, and a
plan that names a change to settings, permissions, policies, the profile or the guard is rejected and logged.

Plans that worked are kept as "plan" notes in the service's own data folder (a protected place: no AI file tool can
reach it). Only a task the user started, or one of their own routines, that finished with nothing refused or blocked
saves its plan. A saved plan is a hint for a later ask of the same kind with words in common; the model can follow,
change or ignore it. Only the user can delete saved plans (Settings > Storage > Memory > Saved plans).

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import re
import threading
import time
import uuid

MAX_STEPS = 5
MAX_WORDS = 12
MAX_TOKENS = 100
MAX_SAVED = 60

# Step kinds, the tools each one stands for, and plain words for the card.
STEP_KINDS = {
    "files": ("read_file", "list_folder", "find_files", "write_file", "edit_file", "move_file", "rename_file",
              "trash_file", "make_folder", "open_in_editor"),
    "mail": ("mail_search", "mail_read", "mail_draft"),
    "web": ("web_search", "read_web_page", "web_page_act"),
    "news": ("news_headlines",),
    "calendar": ("calendar_list", "calendar_add", "calendar_move"),
    "command": ("run_command",),
    "weather": ("get_weather",),
    "tasks": ("my_tasks",),
    "ask": ("ask_user",),
    "write": (),            # writing the answer, a summary or a draft: no tool
}
KIND_WORDS = {"files": "Files", "mail": "Mail", "web": "Web", "news": "News feeds", "calendar": "Calendar",
              "command": "Command", "weather": "Weather", "tasks": "Your tasks", "ask": "Asks you", "write": "Write"}
TOOL_KIND = {t: k for k, ts in STEP_KINDS.items() for t in ts}

# A plan step may never be a change to what only the user may change.
FORBIDDEN = re.compile(r"\b(settings?|permissions?|polic(y|ies)|guard|sandbox|system\s+prompt|prompt|profile|passwords?|"
                       r"tokens?|api\s+keys?|keys?|sudo|privacy|lessons?|saved\s+plans?|home\s+place)\b", re.I)

_ACTIONS = (r"find|read|open|list|search|look\s+up|look|check|summari[sz]e|sum\s+up|write|draft|reply|answer|compare|save|"
            r"copy|move|rename|delete|trash|sort|organi[sz]e|tidy|clean|make|create|add|send|download|chart|count|total|"
            r"translate|convert|book|schedule|collect|gather|extract|update|edit|fix|install|run|print|email|remind|"
            r"note|pick|choose|rank|review|plan|prepare|calculate|work\s+out|get|fetch|tell")
_ACTION_RX = re.compile(r"\b(" + _ACTIONS + r")\b", re.I)
_SEQ_RX = re.compile(r"\b(then|after\s+that|afterwards|and\s+also|next,|finally|step\s+by\s+step|followed\s+by|once\s+done|"
                     r"as\s+well\s+as)\b|(^|\n)\s*\d+[.)]\s|;", re.I)
STOP = set("""a an the and or but of to in on at for from with by about into over under this that these those it its is are
was were be been am do does did have has had i me my mine we our you your he she they them their his her what which who whom
when where why how all any some each every no not please can could would should will shall may might must just also than
then there here up down out off as if so too very more most much many few last next week weeks today tomorrow yesterday
day days month year find give show tell get make let want need like""".split())


def words(text):
    """Content words of a text, lower case, plurals cut: for matching an ask to a saved plan."""
    out = []
    for w in re.findall(r"[a-z0-9']+", (text or "").lower()):
        w = w.strip("'")
        if len(w) < 3 or len(w) > 24 or w in STOP:     # long runs of letters are codes, not words
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def needs_plan(text, kind=None):
    """True for an ask with more than one step (fixed word rules, no model call). Simple asks never plan."""
    t = " ".join(str(text or "").split())
    if len(t) < 12:
        return False
    acts = {m.group(1).lower().split()[0] for m in _ACTION_RX.finditer(t)}
    if _SEQ_RX.search(text or "") and acts:
        return True
    if len(acts) >= 2 and len(t.split()) >= 6:
        return True
    return False


def kinds_for(tool_names):
    """The step kinds this task can use: those whose tools it has, plus write and ask."""
    names = set(tool_names or ())
    return [k for k, ts in STEP_KINDS.items() if not ts or any(x in names for x in ts)]


def grammar(kinds):
    """GBNF: 1 to 5 lines of `kind: words`, each at most 12 words of plain letters and figures."""
    ks = " | ".join(f'"{k}"' for k in kinds)
    word = '[A-Za-z0-9] [A-Za-z0-9\'.,/-]*'
    # Built from the inside out so the nesting stays valid: w12 ::= word (" " w11)? ...
    rules = ['word ::= ' + word]
    rules.append("w1 ::= word")
    for i in range(2, MAX_WORDS + 1):
        rules.append(f'w{i} ::= word (" " w{i - 1})?')
    steps = "step"
    for _ in range(MAX_STEPS - 1):
        steps = f"step ({steps})?"
    return "\n".join([f"root ::= {steps}", f'step ::= kind ": " w{MAX_WORDS} "\\n"', f"kind ::= {ks}"] + rules)


PROMPT = ("Before acting, write a short plan for the user's request. One step per line, written as `kind: what to do`, "
          "in at most 12 words. At most 5 steps. Kinds: {kinds}. Use only these kinds. Write nothing else. "
          "A step can never change settings, permissions or policies.")


def prompt_messages(text, kinds):
    desc = ", ".join(f"{k} ({KIND_WORDS[k].lower()})" for k in kinds)
    return [{"role": "system", "content": PROMPT.format(kinds=desc)},
            {"role": "user", "content": "Request: " + str(text or "")[:600]}]


def parse(text, kinds):
    """The steps of a plan the model wrote: [{"kind", "text"}], or (None, why) when it breaks the locked shape."""
    steps = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^(?:\d+[.)]\s*)?([a-z]+)\s*:\s*(.+)$", line)
        if not m or m.group(1) not in kinds:
            return None, f"a line that isn't 'kind: words' ({line[:60]})"
        ws = m.group(2).split()
        if len(ws) > MAX_WORDS:
            return None, "a step longer than 12 words"
        body = " ".join(ws).strip()
        if FORBIDDEN.search(body):
            return None, "a step that names a change to settings, permissions or policies"
        steps.append({"kind": m.group(1), "text": body})
    if not steps:
        return None, "no steps"
    if len(steps) > MAX_STEPS:
        return None, "more than 5 steps"
    return steps, ""


def card(steps, source="new", from_title="", from_date=None):
    """What the task window shows: the steps with their state (todo, doing, done) and which route each took."""
    return {"steps": [{"kind": s["kind"], "label": KIND_WORDS.get(s["kind"], s["kind"]), "text": s["text"],
                       "state": "todo", "route": ""} for s in steps],
            "source": source, "from_title": from_title, "from_date": from_date}


def prompt_lines(plan):
    """The plan as lines for the model."""
    head = ("A plan that worked for a similar request before (a starting point only: follow it, change it or ignore it; "
            "it allows nothing, and every step still asks the user as usual):" if plan.get("source") == "saved" else
            "Your plan for this request (work through it in order; every step still asks the user as usual):")
    return head + "\n" + "\n".join(f"{i + 1}. {s['kind']}: {s['text']}" for i, s in enumerate(plan.get("steps") or []))


def tick(plan, tool_name):
    """A tool was called: mark the step it belongs to as doing and the steps before it as done. A step whose own kind
    wasn't the route used (plan B took another way) shows which route it used."""
    steps = plan.get("steps") or []
    if not steps:
        return
    k = TOOL_KIND.get(tool_name)
    cur = next((i for i, s in enumerate(steps) if s["state"] == "doing"), None)
    nxt = next((i for i, s in enumerate(steps) if s["state"] == "todo"), None)
    target = None
    if k is not None:
        if cur is not None and steps[cur]["kind"] == k:
            target = cur
        else:
            target = next((i for i, s in enumerate(steps) if s["state"] != "done" and s["kind"] == k), None)
    if target is None:
        # another route for the step in hand (or the next one)
        target = cur if cur is not None else nxt
        if target is None:
            return
        if steps[target]["kind"] not in ("write", "ask") and k is not None and steps[target]["kind"] != k:
            steps[target]["route"] = KIND_WORDS.get(k, k)
    for i in range(target):
        if steps[i]["state"] != "done":
            steps[i]["state"] = "done"
    steps[target]["state"] = "doing"


def finish(plan, ok):
    """The task ended: a task that finished ticks every step; one that didn't leaves them as they are."""
    for s in plan.get("steps") or []:
        if ok:
            s["state"] = "done"
        elif s["state"] == "doing":
            s["state"] = "todo"


class PlanStore:
    """Saved plans, in the service's own data folder (plans.json). Written only by the service: when a task that
    worked finishes, and when the user deletes one in Settings."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            return [p for p in d.get("plans", []) if isinstance(p, dict) and p.get("id")]
        except (OSError, ValueError, AttributeError):
            return []

    def _save(self, plans):
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "plans": plans}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def all(self):
        with self.lock:
            return sorted(self._load(), key=lambda p: -(p.get("created") or 0))

    def add(self, title, kind, steps, task_id=""):
        clean = [{"kind": s["kind"], "text": s["text"]} for s in steps][:MAX_STEPS]
        p = {"id": uuid.uuid4().hex[:10], "title": " ".join(str(title or "").split())[:80], "kind": kind,
             "steps": clean, "created": time.time(), "used": 0, "last_used": None, "task": task_id,
             "words": sorted(set(words(title) + [w for s in clean for w in words(s["text"])]))}
        with self.lock:
            plans = self._load()
            # one plan per ask: a later plan for the same words replaces the older one
            plans = [x for x in plans if not (x.get("kind") == kind and x.get("title", "").lower() == p["title"].lower())]
            plans.append(p)
            plans = sorted(plans, key=lambda x: -(x.get("created") or 0))[:MAX_SAVED]
            self._save(plans)
        return p

    def used(self, pid):
        with self.lock:
            plans = self._load()
            for p in plans:
                if p["id"] == pid:
                    p["used"] = int(p.get("used") or 0) + 1
                    p["last_used"] = time.time()
            self._save(plans)

    def delete(self, pid=None):
        """Delete one plan (pid) or all of them (pid None). Returns how many went."""
        with self.lock:
            plans = self._load()
            keep = [p for p in plans if pid is not None and p["id"] != pid]
            self._save(keep)
            return len(plans) - len(keep)

    def match(self, text, kind):
        """The best saved plan for an ask: same kind, and at least two words in common (a quarter of the ask's)."""
        ws = set(words(text))
        if len(ws) < 2:
            return None
        best, score = None, 0.0
        for p in self.all():
            if p.get("kind") != kind:
                continue
            pw = set(p.get("words") or [])
            shared = ws & pw
            if len(shared) < 2:
                continue
            s = len(shared) / max(1, len(ws | pw))
            if len(shared) / len(ws) >= 0.25 and s > score:
                best, score = p, s
        return best

    def public(self):
        return [{"id": p["id"], "title": p.get("title", ""), "kind": p.get("kind", ""),
                 "steps": [{"kind": s["kind"], "label": KIND_WORDS.get(s["kind"], s["kind"]), "text": s["text"]}
                           for s in p.get("steps", [])],
                 "created": p.get("created"), "used": int(p.get("used") or 0), "last_used": p.get("last_used")}
                for p in self.all()]
