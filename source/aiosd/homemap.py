"""Svareon v0.6: the map on Home, and the card that asks whether to remember a finished task.

GET /api/homemap gives what the map draws, ring by ring from the centre: the model, the tools, the skills, the tasks
(one-time and routines told apart), the memory notes, and the apps. A task joins to the skills it used and to the
notes it read or saved, so the map can draw lines skill -> task -> memory.

When a one-time task finishes, nothing goes to Memory by itself. The task waits with "Remember this?", and the card
on Home shows up to three short lines that would be saved. You press Remember or Not this time, and either can be
undone. "Next time" sets what happens after later one-time tasks: Ask me (the default), Always or Never.
Routines are not asked: they were set up once, with a card, and what they find goes in their own results.

Safety: the lines go through the same secret check as every memory note (passwords, codes, keys, card and ID numbers
are dropped), and lines that try to give orders are dropped too. A task that read text from outside (web pages, mail,
files from someone else) is never remembered without asking, even with Always.
"""
import re
import threading
import time

import taskclose

PREFS = ("ask", "always", "never")
TOOL_WORDS = [{}]      # aiosd sets this to its tool names in plain words
RING_ORDER = ("model", "tools", "skills", "tasks", "memory", "apps")
HIDE_TOOLS = {"Questions", "Your tasks"}
OS_ON_RING = ("agentfiles", "calendar", "memory", "settings")     # Svareon pages that also sit on the apps ring
MAX_TASKS = 14
# v0.7 (Settings > Home): how long finished tasks stay on the circle, and how many tasks it shows at once. Running,
# waiting and repeating tasks always show; only finished ones drop off, the oldest first.
DAY_CHOICES = (1, 2, 3, 7, 30)
MAX_CHOICES = (8, 14, 20)
DAYS = 3
MAX_LOOSE = 6
REMEMBER_SYSTEM = ("You pick what is worth remembering from a finished task. Write at most three short lines, each a "
                   "fact or preference the user would want next time (a name, a place, a way they like things done). "
                   "Each line starts with \"- \". No passwords, codes, numbers of accounts or cards. If nothing is "
                   "worth keeping, write \"- nothing\".")


def _pref(svc):
    p = svc.store.setting("remember_next", "ask")
    return p if p in PREFS else "ask"


def eligible(task):
    """A one-time task you asked for: not a routine, a reminder, a Writer task or a run that started on its own."""
    return (task.kind == "ask" and not task.schedule and not task.trigger and not task.meta.get("reminder")
            and not task.unattended() and not task.meta.get("link_ask"))    # v0.8: a link ask learns nothing to keep


def note_read(task, notes, why=None):
    """The notes a turn was given from search (warm or cold). Hot notes go to every task, so they make no line, unless
    search found one (v0.8: "Always in mind" notes past the setting's count are searched like any other).
    why (v0.8): {note id: why it matched}, kept for the ring's hover."""
    got = task.meta.setdefault("mem_read", [])
    why = why or {}
    whys = task.meta.setdefault("mem_why", {})
    for n in notes:
        looked_up = str(n["id"]) in why
        if ((n.get("tier") or "warm") != "hot" or looked_up) and n["id"] not in got:
            got.append(n["id"])
        if looked_up:
            whys[str(n["id"])] = str(why[str(n["id"])])[:200]
    del got[:-20]
    keep = {str(x) for x in got}
    for k in [k for k in whys if k not in keep]:
        whys.pop(k, None)


def note_saved(task, nid):
    if nid:
        got = task.meta.setdefault("mem_saved", [])
        if nid not in got:
            got.append(nid)


def skill_used(task, name):
    got = task.meta.setdefault("skills_used", [])
    if name and name not in got:
        got.append(name)


# ---------------------------------------------------------------- after a turn
def after_turn(svc, task, complete=None):
    """Called once a turn ends. A finished one-time task waits for your word on Memory (or is saved, with Always)."""
    if task.status != "done" or not eligible(task):
        return
    r = task.meta.get("remember") or {}
    if r.get("state") in ("yes", "no"):
        return      # already decided for this task; a later turn doesn't ask again
    if task.meta.get("mem_saved"):
        task.meta["remember"] = {"state": "saved_by_task"}
        return      # it saved its own note (you said "remember ..."): nothing more to ask
    pref = _pref(svc)
    if pref == "never":
        task.meta["remember"] = {"state": "off"}
        return
    # One question at a time: an older task still waiting lapses (nothing is saved from it), so the card never queues up.
    for other in list(svc.tasks.values()):
        if other is not task and (other.meta.get("remember") or {}).get("state") == "ask":
            other.meta["remember"] = dict(other.meta["remember"], state="lapsed")
            try:
                svc.save_conv(other)
            except Exception:  # noqa: BLE001
                pass
    task.meta["remember"] = {"state": "ask", "at": time.time()}
    if pref == "always" and not task.tainted:
        def run():
            try:
                lines = propose(svc, task, complete)
                if lines:
                    save(svc, task, lines, how="Always (your setting)")
                else:
                    task.meta["remember"] = {"state": "no", "why": "nothing to keep"}
            except Exception:  # noqa: BLE001
                pass
        threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- what would be saved
def _clean_lines(svc, text):
    import guard
    out = []
    for raw in (text or "").splitlines():
        ln = re.sub(r"^\s*([-*•]|\d+[.)])\s*", "", raw).strip().strip("*_`").strip()
        if not ln or ln.lower().rstrip(".") in ("nothing", "none", "nothing worth keeping"):
            continue
        if len(ln) > 160:
            ln = ln[:157].rstrip() + "…"
        if svc.memory.secret_kind(ln) or svc.memory.has_account_number(ln):
            continue
        try:
            if any(f["kind"] not in guard.WARN_ONLY for f in guard.scan(ln)):
                continue
        except Exception:  # noqa: BLE001
            pass
        if ln not in out:
            out.append(ln)
        if len(out) == 3:
            break
    return out


def propose(svc, task, complete=None):
    """Up to three lines for Memory, from the model, or (no model) the request and the first line of the answer."""
    r = task.meta.get("remember") or {}
    if r.get("lines") is not None:
        return r["lines"]
    asked = (task.turns[0]["text"] if task.turns else task.prompt)[:1500]
    answer = (task.last_result or task.display()[0] or "")[:3000]
    lines = None
    if complete:
        try:
            out = complete([{"role": "system", "content": REMEMBER_SYSTEM},
                            {"role": "user", "content": f"The request:\n{asked}\n\nThe answer:\n{answer}"}], max_tokens=160)
            lines = _clean_lines(svc, out)
        except Exception:  # noqa: BLE001
            lines = None
    if lines is None:
        first = next((x for x in answer.splitlines() if x.strip()), "")
        lines = _clean_lines(svc, "- " + first) if first else []
    r = dict(task.meta.get("remember") or {})
    r["lines"] = lines
    task.meta["remember"] = r
    return lines


def save(svc, task, lines, how="you"):
    lines = _clean_lines(svc, "\n".join("- " + x for x in lines))
    if not lines:
        return None
    name = re.sub(r"\s+", " ", task.title or "Task")[:50]
    text = "\n".join("- " + x for x in lines)
    # v0.8.2: what a task that read outside text learned is never moved to Always in mind by itself
    nid = svc.memory.add(text, "ai-outside" if task.tainted else ("you" if how == "you" else "assistant"), name=name)
    task.meta["remember"] = {"state": "yes", "note": nid, "lines": lines, "how": how}
    note_saved(task, nid)
    svc.actions.add(task, "memory.remember", f"Saved what '{task.title}' learned to Memory", text[:400],
                    asked=how == "you", how=how)
    svc.save_conv(task)
    return nid


# ---------------------------------------------------------------- the map
ASK_HOURS = 24      # a Remember this? question nobody answered lapses after this (nothing is saved)


def asking(task):
    r = task.meta.get("remember") or {}
    return r.get("state") == "ask" and time.time() - (r.get("at") or 0) < ASK_HOURS * 3600


def _st(task):
    s = task.state()
    if s == "needs_you":
        return "need"
    if s in ("working", "queued"):
        return "run"
    if s == "scheduled":
        return "sched"
    # A "Remember this?" question isn't counted as needing you: the count stays the same as the top bar's.
    return "done"


def _status(task, st):
    rem = (task.meta.get("remember") or {}).get("state")
    if st == "run":
        return "Paused" if task.paused else "Waiting for its turn" if task.status == "queued" else "Running"
    if task.state() == "needs_you":
        return "Needs your OK"
    if asking(task):
        return "Done · asks to remember"
    if st == "sched":
        return ("Next " + time.strftime("%a %H:%M", time.localtime(task.next_run))) if task.next_run else "Paused routine"
    if rem == "yes":
        return "Done · remembered"
    if rem in ("no", "lapsed", "ask"):
        return "Done · not remembered"
    return "Done"


def _note_why(t, n):
    """Why a task has this note (Home ring hover): saved by it, or how the search found it."""
    if n in (t.meta.get("mem_saved") or []):
        return "Saved by this task"
    return (t.meta.get("mem_why") or {}).get(str(n)) or "Always in mind (hot)"


def days(svc):
    """v0.7's Show finished tasks from (kept for old readers; v0.8 uses taskclose.days)."""
    try:
        d = int(svc.store.setting("home_days", DAYS))
    except (TypeError, ValueError):
        d = DAYS
    return d if d in DAY_CHOICES else DAYS


def most(svc):
    try:
        n = int(svc.store.setting("home_max", MAX_TASKS))
    except (TypeError, ValueError):
        n = MAX_TASKS
    return n if n in MAX_CHOICES else MAX_TASKS


def window_words(d, n):
    """v0.8: d is Close finished tasks after (days; 0 is Never)."""
    if not d:
        return f"Finished tasks stay until you close them, up to {n} tasks at once"
    return f"Finished tasks close after {taskclose.WORDS.get(d, f'{d} days')} with no activity, up to {n} tasks at once"


def _always(t):
    """Running, waiting and repeating tasks show however old they are."""
    return bool(t.schedule or t.trigger) or t.state() in ("needs_you", "working", "queued")


def graph(svc, apps_rows=()):
    tasks = [t for t in list(svc.tasks.values()) if t.kind == "ask" and not t.meta.get("reminder")]
    # v0.8: one choice, Close finished tasks after (taskclose.py). A closed task is in History, not on the circle; a
    # finished one stays until it closes (Never: until the circle is full and it is the oldest).
    win_days, win_max = taskclose.days(svc.store), most(svc)
    cut = time.time() - win_days * 86400 if win_days else 0

    def keep(t):
        if t.closed:
            return False
        return _always(t) or taskclose.last_activity(t) >= cut
    tasks = [t for t in tasks if keep(t)]
    # v0.8: a task that didn't finish is left off the ring; the top line links to it (Didn't finish in the task list)
    failed = [t.id for t in tasks if t.state() == "failed"]
    tasks = [t for t in tasks if t.state() != "failed"]
    tasks.sort(key=lambda t: (0 if t.state() in ("needs_you", "working", "queued") else 1 if _always(t) else 2,
                              -(t.finished or t.started or t.created or 0)))
    fixed = [t for t in tasks if _always(t)]
    done = [t for t in tasks if not _always(t)]
    room = max(0, win_max - len(fixed))
    left_off = max(0, len(done) - room)
    tasks = fixed + done[:room]
    note_rows = {r["id"]: r for r in svc.memory.all()}

    def note_name(r):
        if r.get("file"):
            return r["file"][:-3]
        return (r.get("text") or "Note").split("\n")[0][:40]
    out_tasks, used_notes = [], {}
    for t in tasks:
        st = _st(t)
        rem = t.meta.get("remember") or {}
        mems = [n for n in (t.meta.get("mem_read", []) + t.meta.get("mem_saved", [])) if n in note_rows]
        mems = list(dict.fromkeys(mems))
        for n in mems:
            used_notes.setdefault(n, []).append(t.id)
        skills = list(dict.fromkeys(t.meta.get("skills_used", []) + sorted(t.used.get("skills", set()))))
        out_tasks.append({"id": t.id, "title": t.title, "kind": "rout" if (t.schedule or t.trigger) else "one",
                          "st": st, "status": _status(t, st), "skills": skills, "mems": mems,
                          "pend": asking(t), "paused": bool(t.paused),
                          # v0.8: why each note is there (hover), the tasks this one uses (arrows), when it closes
                          "mem_why": {str(n): _note_why(t, n) for n in mems},
                          "uses": [{"id": u.get("id"), "reruns": bool(u.get("reruns"))} for u in (getattr(t, "uses", None) or [])],
                          "closes": taskclose.closes_words(svc.store, t) if hasattr(t, "finished") else ""})
    shown = {t["id"] for t in out_tasks}
    titles = {t.id: t.title for t in tasks}
    links = [{"from": u["id"], "to": t["id"], "reruns": u["reruns"], "why": "Uses the result of " + titles[u["id"]]
              + (" · runs again when it changes" if u["reruns"] else "")}
             for t in out_tasks for u in t["uses"] if u["id"] in shown]
    mems = [{"id": n, "name": note_name(note_rows[n]), "tasks": ts,
             "why": next((x["mem_why"][str(n)] for x in out_tasks if str(n) in x["mem_why"]), "")}
            for n, ts in used_notes.items()]
    loose = [r for r in note_rows.values() if r["id"] not in used_notes][:MAX_LOOSE]
    mems += [{"id": r["id"], "name": note_name(r), "tasks": [],
              "why": "Always in mind (hot)" if r.get("tier") == "hot" else "Not used by a task on the circle"} for r in loose]
    skills = []
    for sk in svc.skills.public():
        if sk.get("blocked"):
            continue
        skills.append({"id": str(sk.get("id") or sk.get("name")), "name": sk.get("name", "")})
    names = {s["name"] for s in skills}
    for t in out_tasks:      # a skill a task used that is no longer installed still shows, so its line has an end
        for n in t["skills"]:
            if n not in names:
                skills.append({"id": n, "name": n, "gone": True})
                names.add(n)
    tools = []
    words = TOOL_WORDS[0] or {}
    for td in svc.agent.tool_list():
        nm = td["function"]["name"]
        w = words.get(nm, "Connected tools" if nm.startswith("mcp__") else None)
        if w and w not in HIDE_TOOLS and w not in tools:
            tools.append(w)
    apps = []
    for a in apps_rows:
        if a.get("kind") == "mine" or (a.get("kind") == "os" and a["id"] in OS_ON_RING):
            apps.append({"id": a["id"], "name": a["name"], "icon": a.get("icon") or "apps",
                         "running": bool(a.get("running")), "page": a.get("page") or ""})
    apps = apps[:14]
    ask = None
    pend = [t for t in tasks if asking(t)]
    if pend:
        t = max(pend, key=lambda x: x.finished or 0)
        ask = {"task": t.id, "title": t.title, "lines": (t.meta.get("remember") or {}).get("lines"),
               "tainted": bool(t.tainted)}
    last = None
    recent = [t for t in tasks if (t.meta.get("remember") or {}).get("state") in ("yes", "no")
              and time.time() - (t.meta["remember"].get("at2") or 0) < 120]
    if recent:
        t = max(recent, key=lambda x: x.meta["remember"].get("at2") or 0)
        last = {"task": t.id, "state": t.meta["remember"]["state"], "name": note_name(note_rows[t.meta["remember"]["note"]])
                if t.meta["remember"].get("note") in note_rows else t.title}
    return {"rings": list(RING_ORDER), "model": "", "tools": tools, "skills": skills, "tasks": out_tasks,
            "mems": mems, "apps": apps, "links": links, "remember": {"pref": _pref(svc), "ask": ask, "last": last},
            "window": {"days": win_days, "max": win_max, "words": window_words(win_days, win_max), "left_off": left_off,
                       "always": len(fixed), "finished": min(len(done), room), "failed": len(failed),
                       "failed_ids": failed[:20]}}


# ---------------------------------------------------------------- the API
def handle(svc, method, path, body, apps_rows=(), complete=None):
    b = body or {}
    if path == "/api/homemap" and method == "GET":
        return 200, graph(svc, apps_rows)
    if method != "POST":
        return 405, {"error": "use POST"}
    if path == "/api/homemap/remember-pref":
        p = str(b.get("pref", ""))
        if p not in PREFS:
            return 400, {"error": "pref is ask, always or never"}
        old = svc.store.setting("remember_next", "ask")
        svc.store.set_setting("remember_next", p)
        if old != p:
            words = {"ask": "Ask each time", "always": "Always keep", "never": "Never ask"}
            svc.actions.add(None, "settings.change", f"Remember this?: set to {words.get(p, p)}", f"Was {words.get(old, old)}",
                            how="you (Home)")
        return 200, {"pref": p}
    tid = str(b.get("task", ""))
    task = svc.tasks.get(tid)
    if not task or not eligible(task):
        return 404, {"error": "no such one-time task"}
    r = task.meta.get("remember") or {}
    if path == "/api/homemap/remember/preview":
        if r.get("state") != "ask":
            return 409, {"error": "this task isn't asking to be remembered"}
        return 200, {"lines": propose(svc, task, complete), "tainted": bool(task.tainted)}
    if path == "/api/homemap/remember":
        if svc.safety.frozen:
            return 409, {"error": "Svareon is stopped. Press Resume all first."}
        if r.get("state") != "ask":
            return 409, {"error": "already decided"}
        lines = b.get("lines")
        lines = [str(x) for x in lines][:3] if isinstance(lines, list) else propose(svc, task, complete)
        nid = save(svc, task, lines)
        if not nid:
            return 400, {"error": "nothing to save"}
        task.meta["remember"]["at2"] = time.time()
        return 200, {"note": nid}
    if path == "/api/homemap/remember/skip":
        if r.get("state") != "ask":
            return 409, {"error": "already decided"}
        task.meta["remember"] = {"state": "no", "lines": r.get("lines"), "at2": time.time()}
        svc.save_conv(task)
        return 200, {"ok": True}
    if path == "/api/homemap/remember/undo":
        if r.get("state") == "yes":
            if r.get("note"):
                svc.memory.delete(r["note"])
                saved = task.meta.get("mem_saved", [])
                if r["note"] in saved:
                    saved.remove(r["note"])
            svc.actions.add(task, "memory.forget", f"Took '{task.title}' back out of Memory", "", asked=True, how="you (Undo)")
        elif r.get("state") != "no":
            return 409, {"error": "nothing to undo"}
        task.meta["remember"] = {"state": "ask", "lines": r.get("lines"), "at": time.time()}
        svc.save_conv(task)
        return 200, {"ok": True}
    return 404, {"error": "not found"}

