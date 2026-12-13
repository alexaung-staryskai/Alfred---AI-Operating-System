#!/usr/bin/env python3
"""Routines tests: the Routines skill and its three tools (routine_list, routine_create, routine_change), driven
through aiosd against tests/fake_llama.py (scripted tool calls).

  routines_test.py --base http://127.0.0.1:7970 --home DIR --src DIR

Covers: the save card shows the schedule in plain words, the next run and what each run does; nothing is saved
before OK and nothing after No; a time that can't be read saves nothing; the list; pause and resume (at once, and in
the action log); edit and delete behind cards; a task that isn't a routine is refused; Stop refuses all three tools;
no OK given to the asking task is copied to the routine; a file trigger; a run that started on its own still waits
for the card; the skill is in the signed catalogue and reached by "every weekday at 8 summarize my mail".
Prints "RESULT n/m passed" and exits non-zero when anything fails.
"""
import argparse
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:7970")
ap.add_argument("--home", required=True)
ap.add_argument("--src", default="/opt/aios")
a = ap.parse_args()
B = a.base
res = []
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
STOPPED = "Stopped by you. Agent-OS is stopped"
TOKEN = os.environ.get("AIOS_TOKEN", "")


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(B + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-AIOS-Token": TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"_code": e.code, **json.loads(e.read() or b"{}")}


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:300]}" if detail and not ok else ""), flush=True)


def wait(pred, timeout=30, step=0.2):
    end = time.time() + timeout * SCALE
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def task(tid):
    return call("GET", f"/api/tasks/{tid}")


def scn(seq):
    """A task whose model makes these tool calls, one after the other."""
    return call("POST", "/api/tasks", {"prompt": "SCN routine " + base64.b64encode(json.dumps(seq).encode()).decode()})["id"]


def card(tid, timeout=30):
    return wait(lambda: (lambda t: t if t.get("request") and not t["request"].get("building") else None)(task(tid)), timeout)


def done(tid, timeout=30):
    return wait(lambda: (lambda t: t if t["status"] in ("done", "failed", "stopped") and not t.get("request") else None)(task(tid)),
                timeout)


def decide(t, decision):
    return call("POST", f"/api/tasks/{t['id']}/decide", {"request": t["request"]["id"], "decision": decision})


def actions(kind=None):
    rows = call("GET", "/api/actions?limit=400").get("actions", [])
    return [r for r in rows if kind is None or r["kind"] == kind]


def grants_of(tid):
    return [g for g in call("GET", "/api/access").get("grants", []) if g.get("task_id") == tid]


def all_tasks():
    return call("GET", "/api/state").get("tasks", [])


def routine_ids():
    return {t["id"] for t in all_tasks() if not t.get("closed") and (t.get("trigger") or (t.get("schedule") or {}).get("every") not in (None, "once"))}


def rid_in(text):
    m = re.search(r"\(id ([0-9a-f]{10})\)", text or "")
    return m.group(1) if m else ""


ready = wait(lambda: call("GET", "/api/state").get("model", {}).get("status") == "ready", 60)
check("fake model ready", ready)

# ---------------------------------------------------------------- 1. the skill: signed, default, and reached
skills = {x["id"]: x for x in call("GET", "/api/skills").get("skills", [])}
sk = skills.get("routines") or {}
check("the Routines skill is in the catalogue as a signed OS skill", sk.get("source") == "OS" and sk.get("signature") == "signed"
      and not sk.get("blocked"), sk)
man = open(os.path.join(a.src, "skills", "MANIFEST")).read()
check("it is listed in the signed MANIFEST", " routines/SKILL.md" in man)
check("it says what it may use", "routine_create" in (sk.get("permissions") or ""), sk.get("permissions"))
for text in ("every weekday at 8 summarize my mail", "pause my routine", "when a file arrives in Downloads, sort it"):
    c = call("POST", "/api/skills/try", {"text": text}).get("candidates", [])
    check(f"'{text}' reaches the Routines skill first", c and c[0]["id"] == "routines", c[:3])
c = call("POST", "/api/skills/try", {"text": "draft an email to my boss"}).get("candidates", [])
check("an everyday request doesn't reach it", not c or c[0]["id"] != "routines", c[:2])

# ---------------------------------------------------------------- 2. create: the card first, nothing before OK
with open(os.path.join(a.home, "Documents", "notes.txt"), "w") as f:
    f.write("my notes")
before = routine_ids()
tid = scn([["read_file", {"path": "~/Documents/notes.txt"}],
           ["routine_create", {"what": "Summarize my new mail", "when": "every weekday at 8"}]])
t = card(tid)
check("the file read asks first (to give the asking task an OK)", t and t["request"]["kind"] == "file.read", t and t["request"])
if t and t["request"]["kind"] == "file.read":
    decide(t, "task")
    wait(lambda: (task(tid).get("request") or {}).get("kind") != "file.read", 10)
t = card(tid)
r = (t or {}).get("request") or {}
cd = r.get("card") or {}
rows = {x.get("label"): x for x in cd.get("rows") or []}
check("routine_create shows a routine card", r.get("kind") == "routine.save" and cd.get("type") == "routine"
      and cd.get("action") == "create", r)
check("the card offers only Save once or No", r.get("options") == ["once", "deny"], r.get("options"))
check("the card shows the schedule in plain words", (rows.get("When") or {}).get("to") == "Every weekday at 08:00", rows)
nxt = (rows.get("Next run") or {}).get("to", "")
check("the card shows the next run (a weekday, at 08:00)", re.match(r"^(Mon|Tue|Wed|Thu|Fri) \d{1,2} \w{3} \d{4}, 08:00$", nxt), nxt)
check("the card shows exactly what each run does", cd.get("what") == "Summarize my new mail" and "Summarize my new mail" in r.get("preview", ""))
check("the card says each run still asks, and it can be paused or deleted",
      "still asks" in cd.get("note", "") and "Access" in cd.get("note", "") and "pause, change or delete" in cd.get("note", ""), cd.get("note"))
check("the card says no time was missing (none was)", "No time was named" not in cd.get("warning", ""), cd.get("warning"))
check("the card notes what the asking task read", "notes.txt" in cd.get("warning", ""), cd.get("warning"))
check("nothing is saved before OK", routine_ids() == before, routine_ids() - before)
decide(t, "once")
t = done(tid)
out = (t or {}).get("output", "")
rid = rid_in(out)
check("saved after OK, and the model is told the id", t and "Saved the routine" in out and rid, out[-300:])
rt = task(rid) if rid else {}
sc = rt.get("schedule") or {}
check("the routine has the right schedule", sc.get("every") == "weekdays" and sc.get("at") == "08:00"
      and sc.get("prompt") == "Summarize my new mail", sc)
nr = rt.get("next_run") or 0
lt = time.localtime(nr) if nr else None
check("its next run is set: a weekday at 08:00, in the future", lt and lt.tm_wday < 5 and (lt.tm_hour, lt.tm_min) == (8, 0)
      and nr > time.time(), nr)
rt = wait(lambda: (lambda x: x if x.get("status") == "done" else None)(task(rid)), 15) or rt
check("nothing ran now: the first turn only says it's saved", rt.get("status") == "done" and "Nothing runs now" in rt.get("output", "")
      and rt.get("runs") == 0, (rt.get("status"), rt.get("output", "")[:200], rt.get("runs")))
check("it tells you each result (the same default as a repeating task)", rt.get("notify") == "always", rt.get("notify"))
check("its title is the job", rt.get("title") == "Summarize my new mail", rt.get("title"))
check("no OK is copied from the asking task to the routine", grants_of(rid) == [], grants_of(rid))
check("...and the asking task keeps its own OK", any(g["kind"] == "file.read" for g in grants_of(tid)), grants_of(tid))
mk = [x for x in actions("routine.create") if x.get("task_id") == rid]
check("the new routine is in the action log", mk and "Every weekday" not in mk[0]["summary"] and "every weekday at 08:00" in mk[0]["summary"]
      and "you" in (mk[0].get("how") or ""), mk[:1])

# ---------------------------------------------------------------- 3. No saves nothing; an unclear time saves nothing
before = routine_ids()
tid = scn([["routine_create", {"what": "Tidy my Downloads", "when": "every Friday at 17:00"}]])
t = card(tid)
check("a second card waits", t and t["request"]["kind"] == "routine.save")
decide(t, "deny")
t = done(tid)
check("No saves nothing", t and "did not save" in t["output"] and routine_ids() == before, t and t["output"][-200:])
check("your No is in the action log", any("routine.save" in x["summary"] for x in actions("access.denied")))
for when in ("sometime soonish", "every 2 weeks", "whenever you like"):
    tid = scn([["routine_create", {"what": "Back up my notes", "when": when}]])
    t = done(tid)
    check(f"an unclear time ({when!r}) shows no card and saves nothing",
          t and "nothing was saved" in t["output"].lower() and not any(s["text"].startswith("Suggesting a routine") for s in t["steps"])
          and routine_ids() == before, t and t["output"][-200:])
tid = scn([["routine_create", {"what": "Sort it", "when": "when a file lands in ~/NoSuchFolder"}]])
t = done(tid)
check("a folder that doesn't exist saves nothing", t and "no folder" in t["output"] and routine_ids() == before, t and t["output"][-200:])
tid = scn([["routine_create", {"what": "Summarize my new mail", "when": "every weekday at 8:00"}]])
t = done(tid)
check("the same routine twice is not saved again", t and "already has this routine" in t["output"] and not t.get("request"),
      t and t["output"][-200:])

# ---------------------------------------------------------------- 4. list, pause, resume
tid = scn([["routine_list", {}]])
t = done(tid)
out = (t or {}).get("output", "")
line = next((l for l in out.split("\n") if rid in l), "")
check("routine_list shows it: id, title, when, on, next run", rid and "Summarize my new mail" in line and "every weekday at 08:00" in line
      and "| on" in line and "next run" in line, out[-400:])
check("routine_list needs no card", t and not any(s["text"].startswith("Asking") for s in t["steps"]))
tid = scn([["routine_change", {"id": rid, "action": "pause"}]])
t = done(tid)
rt = task(rid)
check("pause happens at once, with no card", t and "Paused" in t["output"] and rt.get("routine_paused") is True
      and not rt.get("next_run"), (t and t["output"][-200:], rt.get("routine_paused"), rt.get("next_run")))
check("pause is in the action log", any(x.get("task_id") == rid for x in actions("routine.pause")))
tid = scn([["routine_list", {}]])
t = done(tid)
check("the list says it's paused", t and any(rid in l and "| paused" in l for l in t["output"].split("\n")), t and t["output"][-300:])
tid = scn([["routine_change", {"id": rid, "action": "pause"}]])
check("pausing twice says so", "already paused" in (done(tid) or {}).get("output", ""))
tid = scn([["routine_change", {"id": rid, "action": "resume"}]])
t = done(tid)
rt = task(rid)
check("resume happens at once and sets the next run again", t and "back on" in t["output"] and rt.get("routine_paused") is False
      and (rt.get("next_run") or 0) > time.time(), (t and t["output"][-200:], rt.get("routine_paused")))
check("resume is in the action log", any(x.get("task_id") == rid for x in actions("routine.resume")))

# ---------------------------------------------------------------- 5. edit behind a card
tid = scn([["routine_change", {"id": rid, "action": "edit", "when": "every Monday at 9:30",
                               "what": "Summarize my new mail and list the replies I owe"}]])
t = card(tid)
r = (t or {}).get("request") or {}
cd = r.get("card") or {}
rows = {x.get("label"): x for x in cd.get("rows") or []}
check("edit shows a card", r.get("kind") == "routine.change" and cd.get("action") == "edit" and r.get("options") == ["once", "deny"], r)
check("the edit card shows the old and the new schedule", (rows.get("When") or {}).get("from") == "Every weekday at 08:00"
      and rows["When"].get("to") == "Every Monday at 09:30", rows)
check("the edit card shows the old and the new instruction", (rows.get("Each run") or {}).get("from") == "Summarize my new mail"
      and rows["Each run"].get("to") == "Summarize my new mail and list the replies I owe", rows)
check("nothing changes before OK", (task(rid).get("schedule") or {}).get("every") == "weekdays")
decide(t, "once")
t = done(tid)
rt = task(rid)
sc = rt.get("schedule") or {}
check("edit applies after OK", sc.get("every") == "week" and sc.get("weekday") == 0 and sc.get("at") == "09:30"
      and sc.get("prompt") == "Summarize my new mail and list the replies I owe", sc)
lt = time.localtime(rt.get("next_run") or 0)
check("...and the next run follows the new schedule", lt.tm_wday == 0 and (lt.tm_hour, lt.tm_min) == (9, 30))
check("the edit is in the action log", any(x.get("task_id") == rid and "09:30" in x.get("detail", "") for x in actions("routine.change")))
tid = scn([["routine_change", {"id": rid, "action": "edit", "when": "every day at 7:00"}]])
t = card(tid)
decide(t, "deny")
t = done(tid)
check("No on an edit changes nothing", t and "did not change" in t["output"] and (task(rid).get("schedule") or {}).get("every") == "week")

# ---------------------------------------------------------------- 6. only routines; unknown ids
plain = call("POST", "/api/tasks", {"prompt": "SCN plain"})["id"]
done(plain)
tid = scn([["routine_change", {"id": plain, "action": "pause"}], ["routine_change", {"id": "0000000000", "action": "delete"}]])
t = done(tid)
out = (t or {}).get("output", "")
check("a task that isn't a routine is refused in a plain sentence", "isn't a routine" in out and not task(plain).get("routine_paused"), out[-300:])
check("an unknown id is refused", "no routine with that id" in out, out[-300:])

# ---------------------------------------------------------------- 7. a file trigger
dl = os.path.join(a.home, "Downloads")
tid = scn([["routine_create", {"what": "Sort the new file into the right folder", "when": "when a file lands in ~/Downloads",
                               "title": "Sort my downloads"}]])
t = card(tid)
cd = ((t or {}).get("request") or {}).get("card") or {}
rows = {x.get("label"): x for x in cd.get("rows") or []}
check("a trigger card says when in plain words", (rows.get("When") or {}).get("to") == "Each time a new file lands in ~/Downloads", rows)
check("...and that it may look in that folder", "~/Downloads" in cd.get("warning", ""), cd.get("warning"))
decide(t, "once")
t = done(tid)
trid = rid_in((t or {}).get("output", ""))
tr = task(trid).get("trigger") or {} if trid else {}
check("the trigger routine is saved", tr.get("type") == "file" and tr.get("folder") == "~/Downloads" and task(trid).get("title") == "Sort my downloads", tr)
gs = grants_of(trid)
check("its only OK is to read new files in that folder", len(gs) == 1 and gs[0]["kind"] == "file.read"
      and gs[0]["scope"] == os.path.realpath(dl) and gs[0]["level"] == "task", gs)

# ---------------------------------------------------------------- 8. delete behind a card
tid = scn([["routine_change", {"id": trid, "action": "delete"}]])
t = card(tid)
r = (t or {}).get("request") or {}
check("delete shows a card", r.get("kind") == "routine.change" and (r.get("card") or {}).get("action") == "delete", r)
check("the delete card says how to bring it back", "Reopen" in (r.get("card") or {}).get("note", ""))
check("nothing is deleted before OK", trid in routine_ids())
decide(t, "once")
t = done(tid)
d = task(trid)
check("delete closes it after OK", t and "Deleted" in t["output"] and d.get("closed") is True and not d.get("next_run"), t and t["output"][-200:])
check("its OKs end with it", grants_of(trid) == [], grants_of(trid))
check("delete is in the action log", any(x.get("task_id") == trid for x in actions("routine.delete")))
tid = scn([["routine_list", {}]])
check("a deleted routine is no longer listed", trid not in (done(tid) or {}).get("output", "x" + trid))

# ---------------------------------------------------------------- 9. Stop refuses all three tools
before = routine_ids()
paused_before = task(rid).get("routine_paused")
sw = scn([["ask_user", {"question": "Which day suits you?"}], ["routine_list", {}],
          ["routine_create", {"what": "Water the plants reminder", "when": "every day at 7:00"}],
          ["routine_change", {"id": rid, "action": "pause"}]])
c = card(sw)
check("a task waits on a card before Stop", c is not None)
call("POST", "/api/safety/stop", {})
wait(lambda: not task(sw).get("request"), 10)
call("POST", f"/api/tasks/{sw}/resume")      # let it go by hand: its next tool calls are refused
t = wait(lambda: (lambda x: x if x["status"] in ("done", "failed", "stopped") else None)(task(sw)), 40)
out = (t or {}).get("output", "")
check("while stopped, routine_list, routine_create and routine_change are refused", out.count(STOPPED) >= 3, out[-500:])
check("...and nothing was saved or paused", routine_ids() == before and task(rid).get("routine_paused") == paused_before)
check("the refusals are in the action log", sum(1 for x in actions("safety.refused") if "Routines" in x["summary"]) >= 3)
call("POST", "/api/safety/resume", {})
call("POST", f"/api/tasks/{sw}/stop")

# ---------------------------------------------------------------- 10. a run that started on its own still waits for the card
watch = os.path.join(a.home, "Inbox-drop")
os.makedirs(watch, exist_ok=True)
seq = [["routine_create", {"what": "Check the weather", "when": "every day at 6:30"}]]
first = call("POST", "/api/tasks", {"prompt": "SCN routine " + base64.b64encode(json.dumps(seq).encode()).decode(),
                                    "trigger": {"type": "file", "folder": watch}})
uid = first.get("id", "")
t = card(uid)
if t:
    decide(t, "deny")        # its first run is now, with you there
done(uid)
time.sleep(25)               # the first look at the folder: what is there already is not new
with open(os.path.join(watch, "drop.txt"), "w") as f:
    f.write("hello")
t = wait(lambda: (lambda x: x if x.get("request") and x["request"].get("kind") == "routine.save" else None)(task(uid)), 70)
check("a run that started on its own shows the card too", t is not None and (t.get("run_label") or "").startswith("Run "),
      t and t.get("run_label"))
check("...and it waits for you (nothing saved, no auto-OK)", t and t["status"] == "needs_you"
      and not any(x.get("schedule", {}) and (x.get("schedule") or {}).get("prompt") == "Check the weather" for x in all_tasks()))
check("...the card says a run that started on its own asked", t and "started on its own" in ((t["request"].get("card") or {}).get("warning", "")))
nap_end = time.time() + 3
while time.time() < nap_end:
    time.sleep(0.5)
check("...still waiting a moment later", task(uid).get("status") == "needs_you")
if t:
    decide(t, "deny")
done(uid, 20)
call("POST", f"/api/tasks/{uid}/done")

# ---------------------------------------------------------------- 11. v0.6: the card's Change, and the Routines page
tid = scn([["routine_create", {"what": "List what I finished this week", "when": "every Friday at 17:00"}]])
t = card(tid)
cd = ((t or {}).get("request") or {}).get("card") or {}
check("v0.6 card says what you asked", "SCN routine" in cd.get("asked", ""), cd.get("asked"))
check("v0.6 card says what it won't do", "without asking you first" in cd.get("wont", ""), cd.get("wont"))
check("v0.6 card says what it runs as", "aios" in cd.get("runs_as", "") and "next start it" in cd.get("runs_as", ""), cd.get("runs_as"))
before = routine_ids()
if t:
    call("POST", f"/api/tasks/{tid}/decide", {"request": t["request"]["id"], "decision": "deny", "answer": {"change": "make it 16:30"}})
t = done(tid)
steps = " ".join(x["text"] for x in (t or {}).get("steps", []))
check("Change saves nothing and tells the AI what to change", t and routine_ids() == before and "asked for a change" in steps, steps[-300:])
tid = scn([["routine_create", {"what": "List what I finished this week", "when": "every Friday at 16:30"}]])
t = card(tid)
if t:
    decide(t, "once")
t = done(tid)
pid = rid_in((t or {}).get("output", ""))
check("the changed routine saves after OK", pid, (t or {}).get("output", "")[-200:])
lst = call("GET", "/api/routines").get("routines", [])
row = next((x for x in lst if x["id"] == pid), {})
check("GET /api/routines lists it with when and next run", row.get("when") == "every Friday at 16:30" and row.get("next_run")
      and row.get("what") == "List what I finished this week" and row.get("paused") is False, row)
r = call("POST", f"/api/routines/{pid}", {"action": "pause"})
check("Pause on the page pauses it at once", r.get("paused") is True and r.get("next_run") is None, r)
check("...and is in the action log as yours", any(x.get("task_id") == pid and x.get("how") == "you" for x in actions("routine.pause")))
r = call("POST", f"/api/routines/{pid}", {"action": "resume"})
check("Turn on works at once", r.get("paused") is False and r.get("next_run"), r)
r = call("POST", f"/api/tasks/{pid}/run", {})
check("Run now starts a run", r.get("status") in ("queued", "thinking", "running", "done"), r)
done(pid, 30)
row = next((x for x in call("GET", "/api/routines").get("routines", []) if x["id"] == pid), {})
check("...and it is in Last runs", row.get("last_runs") and "by you" in row["last_runs"][0]["label"], row.get("last_runs"))
r = call("POST", f"/api/routines/{pid}", {"action": "nonsense"})
check("an unknown action is refused", r.get("_code") == 400, r)
r = call("POST", f"/api/routines/{pid}", {"action": "delete"})
check("Delete on the page deletes it", r.get("ok") and pid not in routine_ids(), r)
check("...it is no longer on the page", not any(x["id"] == pid for x in call("GET", "/api/routines").get("routines", [])))
check("...and is in the action log", any(x.get("task_id") == pid for x in actions("routine.delete")))
r = call("POST", f"/api/routines/{pid}", {"action": "pause"})
check("a deleted routine can't be paused", r.get("_code") == 404, r)

print(f"RESULT {sum(res)}/{len(res)} passed", flush=True)
sys.exit(0 if all(res) else 1)
