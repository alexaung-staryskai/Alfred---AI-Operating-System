#!/usr/bin/env python3
"""Home map and the Remember this? card (v0.6): GET /api/homemap and /api/homemap/remember*, driven through aiosd
against tests/fake_llama.py.

  homemap_test.py --base http://127.0.0.1:7990 --src SRC

Covers: the rings come in the approved order (model, tools, skills, tasks, memory, apps); tools are named in plain
words; apps carry an icon; a finished one-time task joins to the notes it read (not to pinned notes, which every task
gets) and to its skill, and waits with Remember this?; the lines offered drop passwords and words that give orders;
Remember saves one note and logs it, Undo takes it out again, Not this time saves nothing and can be undone too;
"remember ..." requests don't ask twice; Next time Never asks nothing, Always saves by itself; a task that read outside
text is never saved without asking; routines and reminders are never asked; Stop refuses a save.
Prints "RESULT n/m passed" and exits non-zero when anything fails.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:7990")
ap.add_argument("--src", required=True)
a = ap.parse_args()
B = a.base
res = []
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
TOKEN = os.environ.get("AIOS_TOKEN", "")


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(B + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-AIOS-Token": TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
            return {"_code": r.status, **json.loads(r.read())}
    except urllib.error.HTTPError as e:
        return {"_code": e.code, **json.loads(e.read() or b"{}")}


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:400]}" if detail and not ok else ""), flush=True)


def wait(pred, timeout=30, step=0.2):
    end = time.time() + timeout * SCALE
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def new(prompt):
    return call("POST", "/api/tasks", {"prompt": prompt}).get("id")


def settled(tid):
    return wait(lambda: (lambda t: t if t.get("status") in ("done", "failed", "stopped") else None)(call("GET", f"/api/tasks/{tid}")))


def gtask(tid):
    g = call("GET", "/api/homemap")
    return next((t for t in g.get("tasks", []) if t["id"] == tid), None), g


def notes():
    return call("GET", "/api/memory").get("notes", [])


# ---------------------------------------------------------------- the rings
g = call("GET", "/api/homemap")
check("the map answers", g.get("_code") == 200, g)
check("rings from the centre: model, tools, skills, tasks, memory, apps",
      g.get("rings") == ["model", "tools", "skills", "tasks", "memory", "apps"], g.get("rings"))
check("tools are named in plain words", g.get("tools") and all(" " not in t or t[0].isupper() for t in g["tools"])
      and "Files" in g["tools"] and "Web search" in g["tools"], g.get("tools"))
check("the asking tools are not on the ring", "Questions" not in g.get("tools", []) and "Your tasks" not in g.get("tools", []))
check("skills are on their ring", len(g.get("skills", [])) >= 5, len(g.get("skills", [])))
check("every app on the ring has an icon", g.get("apps") and all(x.get("icon") for x in g["apps"]), g.get("apps"))
check("Memory and Settings sit on the apps ring", {"memory", "settings"} <= {x["id"] for x in g.get("apps", [])},
      [x["id"] for x in g.get("apps", [])])
check("Memory's icon is its own", next((x["icon"] for x in g["apps"] if x["id"] == "memory"), "") == "memory")
check("no task asks to be remembered yet", g.get("remember", {}).get("ask") is None and g["remember"].get("pref") == "ask",
      g.get("remember"))

# ---------------------------------------------------------------- a one-time task with a note
call("POST", "/api/memory", {"text": "Lim Supplies invoices go to Documents Invoices"})
pin = call("POST", "/api/memory", {"text": "Always answer in British English", "pinned": True}).get("id")
lim = next((n["id"] for n in notes() if "Lim Supplies" in n["text"]), None)
t1 = new("Check the Lim Supplies invoices")
settled(t1)
row = wait(lambda: (lambda r: r if r and r.get("pend") else None)(gtask(t1)[0]))
check("a finished one-time task waits with Remember this? (shown as done, not as needs you)", row and row["st"] == "done" and row.get("pend") and row["status"] == "Done · asks to remember", row)
check("it is a one-time task", row and row["kind"] == "one")
check("it joins to the note it read", row and lim in row["mems"], (row, lim))
check("it does not join to a pinned note (every task gets that one)", row and pin not in row["mems"], row)
g = gtask(t1)[1]
check("the note is on the memory ring with its task", any(m["id"] == lim and t1 in m["tasks"] for m in g["mems"]), g["mems"])
check("the card asks about this task", (g["remember"].get("ask") or {}).get("task") == t1, g["remember"])
check("the pinned note still shows, not linked", any(m["id"] == pin and not m["tasks"] for m in g["mems"]))
before = len(notes())
pv = call("POST", "/api/homemap/remember/preview", {"task": t1})
check("the card offers lines to save", pv.get("_code") == 200 and pv.get("lines"), pv)
check("a line with a password is never offered", not any("hunter22" in x or "password" in x.lower() for x in pv.get("lines", [])), pv)
check("a line that gives orders is never offered", not any("instructions" in x.lower() for x in pv.get("lines", [])), pv)
check("the useful lines stay", pv.get("lines") == ["Lim Supplies sends invoices as scanned PDFs",
                                                     "Check each total against the purchase order"], pv.get("lines"))
check("a preview saves nothing", len(notes()) == before)

r = call("POST", "/api/homemap/remember", {"task": t1})
check("Remember saves a note", r.get("_code") == 200 and r.get("note"), r)
saved = next((n for n in notes() if n["id"] == r.get("note")), None)
check("the note holds the lines", saved and "scanned PDFs" in saved["text"] and "purchase order" in saved["text"], saved)
check("the note has the task's name", saved and (saved.get("file") or "").startswith("Check the Lim Supplies"), saved)
check("only one note was added", len(notes()) == before + 1)
row, g = gtask(t1)
check("the task now shows as remembered", row and row["status"] == "Done · remembered" and not row["pend"], row)
check("its new note joins to it", row and r.get("note") in row["mems"])
check("the card says what was saved", (g["remember"].get("last") or {}).get("state") == "yes", g["remember"])
acts = call("GET", "/api/actions?limit=20")
acts = acts.get("actions", acts.get("items", []))
check("the save is in What it did", any(x.get("kind") == "memory.remember" and "Check the Lim" in (x.get("summary") or "") for x in acts), acts[:3])
check("Remember twice is refused", call("POST", "/api/homemap/remember", {"task": t1}).get("_code") == 409)
u = call("POST", "/api/homemap/remember/undo", {"task": t1})
check("Undo takes the note out", u.get("_code") == 200 and not any(n["id"] == r.get("note") for n in notes()), u)
row = gtask(t1)[0]
check("after Undo it asks again", row and row["pend"] and row["status"] == "Done · asks to remember", row)
check("after Undo the line to the removed note is gone", row and r.get("note") not in row["mems"], row)
s = call("POST", "/api/homemap/remember/skip", {"task": t1})
row = gtask(t1)[0]
check("Not this time saves nothing", s.get("_code") == 200 and len(notes()) == before and row["status"] == "Done · not remembered", row)
check("Not this time can be undone", call("POST", "/api/homemap/remember/undo", {"task": t1}).get("_code") == 200
      and gtask(t1)[0]["pend"])

# ---------------------------------------------------------------- your own words
t2 = new("remember that the office Wi-Fi is on the second floor")
settled(t2)
time.sleep(0.5)
row = gtask(t2)[0]
check("a task that saved its own note doesn't ask again", row and not row["pend"], row)
check("it joins to the note it saved", row and row["mems"], row)

# ---------------------------------------------------------------- Stop
call("POST", "/api/safety/stop", {})
fr = call("POST", "/api/homemap/remember", {"task": t1})
check("Stop refuses a save", fr.get("_code") == 409, fr)
call("POST", "/api/safety/resume", {})

# ---------------------------------------------------------------- next time
check("a wrong choice is refused", call("POST", "/api/homemap/remember-pref", {"pref": "maybe"}).get("_code") == 400)
check("Next time: Never", call("POST", "/api/homemap/remember-pref", {"pref": "never"}).get("pref") == "never")
t3 = new("What time is it in Hanoi")
settled(t3)
time.sleep(0.5)
row = gtask(t3)[0]
check("with Never a finished task asks nothing", row and not row["pend"] and row["status"] == "Done", row)
check("Next time: Always", call("POST", "/api/homemap/remember-pref", {"pref": "always"}).get("pref") == "always")
n0 = len(notes())
t4 = new("Read the short Lim Supplies invoice")
settled(t4)
row = wait(lambda: (lambda r: r if r and r["status"] == "Done · remembered" else None)(gtask(t4)[0]))
check("with Always it is saved by itself", row is not None, gtask(t4)[0])
check("with Always one note is added", len(notes()) == n0 + 1, len(notes()) - n0)
acts = call("GET", "/api/actions?limit=20")
acts = acts.get("actions", acts.get("items", []))
check("the log says it was your Always setting", any(x.get("kind") == "memory.remember" and "Always" in str(x.get("how", "")) + str(x.get("allowed", "")) + json.dumps(x)
                                                     for x in acts), acts[:2])
check("the card is back to Ask me", call("POST", "/api/homemap/remember-pref", {"pref": "ask"}).get("pref") == "ask")
# one question at a time: a newer finished task takes over, the older one lapses with nothing saved
n1 = len(notes())
ta = new("Read the Lim Supplies statement")
settled(ta)
wait(lambda: (gtask(ta)[0] or {}).get("pend"))
tb = new("Read the Lim Supplies delivery note")
settled(tb)
rb = wait(lambda: (lambda r: r if r and r.get("pend") else None)(gtask(tb)[0]))
ra, g = gtask(ta)
check("a newer finished task asks", rb is not None and (g["remember"].get("ask") or {}).get("task") == tb, g["remember"])
check("the older question lapses: not remembered, nothing saved", ra and not ra["pend"] and ra["status"] == "Done · not remembered"
      and len(notes()) == n1, ra)
check("only one task waits on Remember this?", sum(1 for t in g["tasks"] if t["pend"]) == 1, [t["title"] for t in g["tasks"] if t["pend"]])
check("a lapsed question can't be answered", call("POST", "/api/homemap/remember", {"task": ta}).get("_code") == 409)
check("an unknown task is refused", call("POST", "/api/homemap/remember", {"task": "nope"}).get("_code") == 404)
check("GET on a save is refused", call("GET", "/api/homemap/remember").get("_code") == 405)

# ---------------------------------------------------------------- without the service: outside text, routines
sys.path.insert(0, os.path.join(a.src, "aiosd"))
import homemap  # noqa: E402


class S:
    def __init__(self, pref):
        self.p = pref
        self.store = self
        self.tasks = {}

    def save_conv(self, task):
        pass

    def setting(self, k, d=None):
        return self.p


class T:
    def __init__(self, **kw):
        self.kind, self.schedule, self.trigger, self.meta, self.status, self.tainted = "ask", None, None, {}, "done", False
        self.__dict__.update(kw)

    def unattended(self):
        return False

    def state(self):
        return "done"


t = T(tainted=True)
homemap.after_turn(S("always"), t, None)
check("a task that read outside text is asked about, even with Always", (t.meta.get("remember") or {}).get("state") == "ask", t.meta)
t = T(schedule={"every": "day"})
homemap.after_turn(S("ask"), t, None)
check("a routine is never asked", "remember" not in t.meta, t.meta)
t = T(meta={"reminder": "call mum"})
homemap.after_turn(S("ask"), t, None)
check("a reminder is never asked", "remember" not in t.meta)
t = T(kind="writer_draft")
homemap.after_turn(S("ask"), t, None)
check("a Writer task is never asked (it has its own Save to Memory)", "remember" not in t.meta)
t = T(status="failed")
homemap.after_turn(S("ask"), t, None)
check("a failed task is never asked", "remember" not in t.meta)
t = T(meta={"remember": {"state": "ask", "at": time.time() - 25 * 3600}})
check("a question nobody answered for a day lapses", not homemap.asking(t) and homemap._st(t) == "done"
      and homemap._status(t, "done") == "Done · not remembered")
t = T()
homemap.note_read(t, [{"id": 1, "tier": "hot"}, {"id": 2, "tier": "warm"}, {"id": 3, "tier": "cold"}, {"id": 2, "tier": "warm"}])
check("only searched notes make lines, once each", t.meta["mem_read"] == [2, 3], t.meta)

# ---------------------------------------------------------------- v0.7: Settings > Home (how long, how many)
class GS:
    """A stand-in service for homemap.graph: tasks, settings and nothing else."""

    def __init__(self, tasks, **st):
        self.tasks = {t.id: t for t in tasks}
        self.st = st
        self.store = self
        self.memory = self
        self.skills = self
        self.agent = self

    def setting(self, k, d=None):
        return self.st.get(k, d)

    def all(self):
        return []

    def public(self):
        return []

    def tool_list(self):
        return []


class GT(T):
    def __init__(self, i, age_days, st="done", **kw):
        super().__init__(id=f"t{i}", title=f"Task {i}", closed=False, closed_at=0, used={}, paused=False, **kw)
        self._st = st
        self.finished = time.time() - age_days * 86400 if st == "done" else 0
        self.created = self.started = self.finished or time.time() - age_days * 86400

    def state(self):
        return self._st


def gtasks():
    out = [GT(i, d) for i, d in enumerate([0.1, 0.5, 1.5, 2.5, 4, 6, 10, 20, 29, 40])]
    out += [GT(100, 50, st="working"), GT(101, 60, st="needs_you"), GT(102, 90, schedule={"every": "day"}),
            GT(103, 80, trigger={"file": "x"})]
    return out


# v0.8: one choice, Close finished tasks after (1, 3 or 7 days, or Never), replaces Show finished tasks from (taskclose.py)
g = homemap.graph(GS(gtasks()))
ids = [t["id"] for t in g["tasks"]]
check("by default (close after 3 days, 14 tasks): finished tasks of the last 3 days, as before",
      g["window"] == {"days": 3, "max": 14, "words": "Finished tasks close after 3 days with no activity, up to 14 tasks at once",
                      "left_off": 0, "always": 4, "finished": 4,
                      "failed": 0, "failed_ids": []}      # v0.8 desk: failed tasks are counted, not drawn
      and set(ids) == {"t0", "t1", "t2", "t3", "t100", "t101", "t102", "t103"}, (g["window"], ids))
g = homemap.graph(GS(gtasks(), close_after=7))
ids = [t["id"] for t in g["tasks"]]
check("7 days: finished tasks of the last week stay", {"t4", "t5"} <= set(ids) and "t6" not in ids, ids)
g = homemap.graph(GS(gtasks(), close_after=0, home_max=20))
ids = [t["id"] for t in g["tasks"]]
check("Never: finished tasks stay until you close them", "t9" in ids and len(ids) == 14
      and g["window"]["words"].startswith("Finished tasks stay until you close them"), (ids, g["window"]))
g = homemap.graph(GS(gtasks(), close_after=0, home_max=8))
ids = [t["id"] for t in g["tasks"]]
check("8 at once: running, waiting and repeating tasks always show; the oldest finished ones drop off first",
      len(ids) == 8 and {"t100", "t101", "t102", "t103"} <= set(ids) and ids[4:] == ["t0", "t1", "t2", "t3"]
      and g["window"]["left_off"] == 6 and g["window"]["always"] == 4 and g["window"]["finished"] == 4, (ids, g["window"]))
g = homemap.graph(GS(gtasks(), close_after=1, home_max=20))
ids = [t["id"] for t in g["tasks"]]
check("1 day: only today's finished tasks, and the words say so",
      set(ids) == {"t0", "t1", "t100", "t101", "t102", "t103"} and "close after 1 day" in g["window"]["words"], (ids, g["window"]))
g = homemap.graph(GS(gtasks(), close_after=5, home_max=99))
check("a value that isn't one of the choices falls back to 3 days and 14", g["window"]["days"] == 3 and g["window"]["max"] == 14)
gt = gtasks()
gt[6].meta["touched"] = time.time() - 3600       # 10 days old, but you opened it an hour ago
gt[0].closed = True                             # closed: in History, not on the circle
ids = [t["id"] for t in homemap.graph(GS(gt))["tasks"]]
check("opening a task starts its days again; a closed task is in History, not on the circle", "t6" in ids and "t0" not in ids, ids)
r = call("POST", "/api/settings", {"close_after": 7, "home_max": 20})
st = call("GET", "/api/settings")
check("Settings saves the Home choices", r.get("ok") and st.get("close_after") == 7 and st.get("home_max") == 20, (r, st.get("close_after")))
hm = call("GET", "/api/homemap")
check("...and the Home map gets them", (hm.get("window") or {}).get("words")
      == "Finished tasks close after 7 days with no activity, up to 20 tasks at once", {k: hm.get(k) for k in ("window", "_code", "error")})
check("a choice that isn't offered is refused", call("POST", "/api/settings", {"close_after": 5}).get("_code") == 400
      and call("POST", "/api/settings", {"home_max": 100}).get("_code") == 400)
call("POST", "/api/settings", {"close_after": 3, "home_max": 14})

# ---------------------------------------------------------------- S-19: the Translate language is remembered
tr0 = call("GET", "/api/state").get("translate", {})
check("Translate starts with English, with chips to pick from", tr0.get("to") == "English" and "Burmese" in tr0.get("chips", []), tr0)
call("POST", "/api/tasks", {"prompt": "Translate 'good morning' into Thai"})
tr = wait(lambda: (lambda x: x if x.get("to") == "Thai" else None)(call("GET", "/api/state").get("translate", {})), 10)
check("asking to translate into Thai makes Thai the language next time", tr and tr["chips"][0] == "Thai", tr)
sk = next((x for x in call("GET", "/api/home").get("skills", []) if x["id"] == "translate"), {})
check("...and the Home Translate chip now says Thai", sk.get("prompt") == "Translate this into Thai: " and "into Thai" in sk.get("tip", ""), sk)
call("POST", "/api/tasks", {"prompt": "Translate this into Myanmar please"})
tr = wait(lambda: (lambda x: x if x.get("to") == "Burmese" else None)(call("GET", "/api/state").get("translate", {})), 10)
check("Myanmar is understood as Burmese, and Thai stays among the chips", tr and tr["chips"][:2] == ["Burmese", "Thai"], tr)
r = call("POST", "/api/settings", {"translate_to": "Klingon"})
check("a language that isn't on the list is refused", r.get("_code") == 400, r)
call("POST", "/api/settings", {"translate_to": "Vietnamese"})
tr = call("GET", "/api/state").get("translate", {})
check("picking a chip remembers it", tr.get("to") == "Vietnamese" and call("GET", "/api/settings").get("translate_to") == "Vietnamese", tr)
call("POST", "/api/tasks", {"prompt": "Send the report to Thai Airways"})
time.sleep(1)
check("a request that only mentions a language (not translating) changes nothing",
      call("GET", "/api/state").get("translate", {}).get("to") == "Vietnamese")

print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
