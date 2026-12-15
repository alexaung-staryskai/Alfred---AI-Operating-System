"""Svareon v0.8: linking two tasks by asking in plain English (the Map tab is gone).

  "Use the result of Mail summary in Weekly plan"      "Link Mail summary to Weekly plan"
  "Weekly plan should use Mail summary"                "Run Weekly plan again when Mail summary changes"

A card asks first: "Link Mail summary to Weekly plan?" with two choices, Use its latest result (default) or Run again
when it changes, and Link them / Cancel. Nothing is linked until you press Link them. Then the task window's This task
tab shows "Uses: Mail summary · its latest result" with a Remove link button, and the Home circle draws an arrow from
Mail summary to Weekly plan ("Uses the result of Mail summary").

Rules: only your own asks make links (never a scheduled or triggered run, and the AI has no tool for it); both ends
must be your own tasks that are still open; a task can't link itself; a link that would make a loop is refused.

Licensed under the Apache License, Version 2.0.
"""
import re

MAX_USES = 6

# (start of the ask, what splits the two names, which side is used, reruns). The text after the start is split at each
# place the splitter fits ("Budget review for the shop in Mail summary" splits at "for" and at "in"), and the first
# split that names two of your tasks wins.
_PATTERNS = (
    (r"^(?:please\s+)?(?:run|redo|rerun|re-run|update)\s+", r"\s+(?:again\s+)?(?:when|whenever|each time|every time)\s+",
     "right", True),
    (r"^(?:please\s+)?(?:use|feed|pass|give)\s+(?:the\s+(?:latest\s+)?results?\s+(?:of|from)\s+)?",
     r"(?:'s\s+(?:latest\s+)?results?)?\s+(?:in|into|to|for|with)\s+", "left", False),
    (r"^(?:please\s+)?(?:link|connect)\s+", r"\s+(?:to|with|into)\s+", "left", False),
    (r"^(?:please\s+)?(?:let\s+|make\s+)?", r"\s+(?:should\s+)?(?:use|uses|take|takes)\s+(?:the\s+(?:latest\s+)?results?\s+(?:of|from)\s+)?",
     "right", False),
)
_RERUN_END = re.compile(r"\s+(?:changes|finishes|is done|updates|has a new result|gets a new result)$", re.I)
_RESULT_END = re.compile(r"'s\s+(?:latest\s+)?results?$", re.I)
_LINK_WORDS = re.compile(r"\b(link|connect|results?|use|uses|feed|rerun|re-run|again when)\b", re.I)
_STRONG = re.compile(r"\b(link|connect|results?|rerun|re-run|again when|whenever)\b", re.I)


def _clean(phrase):
    w = (phrase or "").strip().strip("\"'“”‘’ .?!")
    w = re.sub(r"^(?:the\s+|my\s+|our\s+)", "", w, flags=re.I)
    w = re.sub(r"\s+(?:task|one)$", "", w, flags=re.I)
    return w.strip().strip("\"'“”‘’ ")


def parse_all(text):
    """Every way to read a plain-English link ask: [(source phrase, target phrase, reruns, strong)], likeliest first.
    strong: the ask says link, result or "again when", so it is about tasks even if a name doesn't match."""
    t = " ".join((text or "").split()).strip().rstrip(".?!").replace("\u2019", "'")
    if not t or len(t) > 240 or not _LINK_WORDS.search(t):
        return []
    strong = bool(_STRONG.search(t))
    out = []
    for head, sep, used, reruns in _PATTERNS:
        m = re.match(head, t, re.I)
        if not m:
            continue
        rest = t[m.end():]
        if reruns:
            e = _RERUN_END.search(rest)
            if not e:
                continue
            rest = rest[:e.start()]
        for sm in re.finditer(sep, rest, re.I):
            left, right = rest[:sm.start()], rest[sm.end():]
            if used == "right":
                right = _RESULT_END.sub("", right)
            src, dst = (_clean(left), _clean(right)) if used == "left" else (_clean(right), _clean(left))
            if src and dst and (src, dst, reruns, strong) not in out:
                out.append((src, dst, reruns, strong))
        if out:
            break
    return out


def parse(text):
    """The likeliest reading of a link ask (see parse_all), or None."""
    got = parse_all(text)
    return got[0] if got else None


def own(t):
    """A task of yours that can be linked: one you asked for, still open (not a reminder, and not a link ask itself)."""
    m = t.meta or {} if t is not None else {}
    return t is not None and t.kind == "ask" and not t.closed and not m.get("reminder") and not m.get("link_ask")


def _words(s):
    return [w for w in re.findall(r"[^\W_]+", (s or "").lower()) if w not in ("the", "my", "a", "an", "task")]


def find(svc, phrase, skip=None):
    """The one open task of yours whose title the phrase names. (task, None) or (None, why)."""
    want = _words(phrase)
    if not want:
        return None, "no name"
    exact, part = [], []
    for t in list(svc.tasks.values()):
        if skip is not None and t is skip or not own(t):
            continue
        have = _words(t.title)
        if have == want:
            exact.append(t)
        elif have and set(want) <= set(have):
            part.append(t)
    got = exact or part
    if len(got) == 1:
        return got[0], None
    if not got:
        return None, f"I couldn't find an open task of yours called “{phrase}”."
    names = ", ".join("“" + t.title + "”" for t in got[:4])
    return None, f"More than one task fits “{phrase}”: {names}. Say which one, with more of its name."


def handle(agent, task):
    """Agent._run hook: a first, typed ask that links two tasks. True when it handled the ask, else None."""
    svc = agent.svc
    if task.kind != "ask" or task.unattended() or sum(1 for x in task.turns if x.get("role") == "user") > 1:
        return None
    if task.schedule or task.trigger or (task.meta or {}).get("made_by"):
        return None
    reads = parse_all(task.prompt)
    if not reads:
        return None
    pick = None
    for sp, dp, reruns, strong in reads:
        src, why_s = find(svc, sp, skip=task)
        dst, why_d = find(svc, dp, skip=task)
        if src and dst:
            pick = (src, dst, reruns, "", "")
            break
        if pick is None and strong and (src or dst):
            pick = (src, dst, reruns, why_s, why_d)
    if pick is None:
        return None     # not about your tasks: an ordinary ask ("use metric units for the recipe")
    src, dst, reruns, why_s, why_d = pick
    task._quiet = True
    task.meta["link_ask"] = True
    if not src or not dst:
        task.output = (why_s or why_d) + " Nothing was linked."
        return _done(agent, task)
    msg = check(svc, src, dst)
    if msg:
        task.output = msg + " Nothing was linked."
        return _done(agent, task)
    card = {"type": "link", "from": src.title, "to": dst.title, "from_id": src.id, "to_id": dst.id, "reruns": bool(reruns),
            "choices": [{"id": "latest", "label": "Use its latest result"},
                        {"id": "reruns", "label": "Run again when it changes"}]}
    preview = (f"Link “{src.title}” to “{dst.title}”?\n“{dst.title}” will use the latest result of "
               f"“{src.title}”" + (", and run again when it changes." if reruns else "."))
    task.step(f"Asking to link {src.title} to {dst.title}")
    ok = svc.broker.ask(task, "task.link", f"{src.title} -> {dst.title.rstrip('?')}"[:200], "Link these two tasks?", preview=preview,
                        by_user=True, extra={"options": ["once", "deny"], "card": card})
    if not ok:
        task.output = "Not linked. Nothing changed."
        return _done(agent, task)
    ans = task._answer if isinstance(task._answer, dict) else {}
    if "reruns" in ans:
        reruns = bool(ans["reruns"])
    msg = check(svc, src, dst)       # things may have changed while the card waited
    if msg:
        task.output = msg + " Nothing was linked."
        return _done(agent, task)
    link(svc, src, dst, reruns, task)
    task.output = (f"Linked. “{dst.title}” now uses the latest result of “{src.title}”" +
                   (" and runs again when it changes." if reruns else ".") +
                   " Remove the link in its task window, on the This task tab.")
    return _done(agent, task)


def _done(agent, task):
    agent.finish(task, "done")
    return True


def check(svc, src, dst):
    """Why these two can't be linked, or ''."""
    if src is dst or src.id == dst.id:
        return "A task can't use its own result."
    if not own(src) or not own(dst):
        return "Only your own open tasks can be linked."
    if any(u.get("id") == src.id for u in dst.uses):
        return f"“{dst.title}” already uses “{src.title}”."
    if reaches(svc, src.id, dst.id):
        return "That would make a loop: “" + src.title + "” already uses “" + dst.title + "”."
    if len(dst.uses) >= MAX_USES:
        return f"“{dst.title}” already uses {MAX_USES} tasks, the most it can."
    return ""


def reaches(svc, start, goal, seen=None):
    """Does task start (directly or through others) use the result of task goal? (as aiosd.reaches)"""
    seen = seen if seen is not None else set()
    if start == goal:
        return True
    t = svc.tasks.get(start)
    if t is None or start in seen:
        return False
    seen.add(start)
    return any(reaches(svc, u.get("id"), goal, seen) for u in t.uses or [])


def link(svc, src, dst, reruns, by_task=None):
    dst.uses = [u for u in dst.uses if u.get("id") != src.id] + [{"id": src.id, "reruns": bool(reruns)}]
    svc.save_conv(dst)
    svc.actions.add(by_task, "task.link", f"Linked: {dst.title} uses the result of {src.title}"[:300] +
                    (" (runs again when it changes)" if reruns else ""), "", how="you (on the card)")


def uses_public(svc, t):
    """For the task window: [{id, title, reruns, words}] ("Uses: Mail summary · its latest result")."""
    out = []
    for u in t.uses or []:
        o = svc.tasks.get(u.get("id"))
        if o is None:
            continue
        out.append({"id": o.id, "title": o.title, "reruns": bool(u.get("reruns")),
                    "words": "runs again when it changes" if u.get("reruns") else "its latest result"})
    return out
