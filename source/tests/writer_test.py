#!/usr/bin/env python3
"""Request box and Writer tests (v0.6): /api/quick/suggest, and the Writer draft and summary tasks, driven through aiosd
against tests/fake_llama.py with the stand-in Writer (AIOS_WRITER_FAKE, see aiosd/writer.py FakeBridge).

  writer_test.py --base http://127.0.0.1:7980 --home DIR --fake DIR

Covers: what the box offers (an app name opens without the model, Ctrl+Enter just opens Writer, a draft request
becomes a plan with a file name, a summary request reads the window in front, everything else asks the AI, a
"ready to add" app is never opened from the box); the draft is typed as headings and paragraphs with no markdown
left, saved as a new file in Documents and never over one you have, logged; a key you press pauses the AI until
Resume, then it types the rest; Let me type stops the typing and saves; Stop leaves the text unsaved; Undo the draft
moves the file to Trash once; the summary reads only, names the other open windows, inserts only on your press and
only into the document it read, once; Save to Memory; a missing LibreOffice bridge is said plainly; Super+Esc stop
refuses new Writer tasks.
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
ap.add_argument("--base", default="http://127.0.0.1:7980")
ap.add_argument("--home", required=True)
ap.add_argument("--fake", required=True)
a = ap.parse_args()
B, HOME, FAKE = a.base, a.home, a.fake
DOCS = os.path.join(HOME, "Documents")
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


def wait(pred, timeout=30, step=0.15):
    end = time.time() + timeout * SCALE
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def task(tid):
    return call("GET", f"/api/tasks/{tid}")


def done(tid, timeout=40):
    return wait(lambda: (lambda t: t if t["status"] in ("done", "failed", "stopped") else None)(task(tid)), timeout)


def rows(text):
    return call("POST", "/api/quick/suggest", {"text": text}).get("rows", [])


def doc():
    try:
        return json.load(open(os.path.join(FAKE, "doc.json")))
    except (OSError, ValueError):
        return None


def front(d):
    with open(os.path.join(FAKE, "front.json"), "w") as f:
        json.dump(d, f)


def nofront():
    try:
        os.remove(os.path.join(FAKE, "front.json"))
    except OSError:
        pass


def actions(q):
    return call("GET", "/api/actions?q=" + urllib.request.quote(q)).get("actions", [])


wait(lambda: call("GET", "/api/health").get("_code") == 200, 60)

# ---------------------------------------------------------------- 1. what the box offers
r = rows("open calc")
check("'open calc' opens Calc by name, at once", r and r[0]["kind"] == "open" and r[0]["app"] == "calc"
      and r[0]["key"] == "Enter" and "without the AI model" in r[0]["note"], r)
check("... with Ask the AI on Tab", len(r) == 2 and r[1]["kind"] == "ask" and r[1]["key"] == "Tab", r)
r = rows("Writer")
check("a bare app name opens it", r and r[0]["kind"] == "open" and r[0]["app"] == "writer", r)
r = rows("open the spreadsheet")
check("everyday names work (spreadsheet = Calc)", r and r[0].get("app") == "calc", r)
r = rows("Files")
check("Agent-OS's own Files opens by name too", r and r[0]["kind"] == "open" and r[0]["app"] == "files", r)
r = rows("write a calc tip for my team")
check("a sentence that only mentions an app isn't an open", all(x["kind"] != "open" for x in r), r)
r = rows("draft a proposal for Harbor Logistics in Writer")
check("a draft request becomes a plan first (Enter)", r and r[0]["kind"] == "draft" and r[0]["key"] == "Enter", r)
check("... with the 4 steps", r and r[0]["steps"] == ["Open Writer", "New document", "Write a first draft", "Save in Documents"], r)
check("... and a file name from the request", r and r[0].get("file") == "Proposal - Harbor Logistics.odt", r)
check("... Just open Writer on Ctrl+Enter", len(r) > 1 and r[1]["kind"] == "open" and r[1]["app"] == "writer"
      and r[1]["key"] == "Ctrl+Enter", r)
check("... and Ask the AI on Tab", len(r) == 3 and r[2]["kind"] == "ask" and r[2]["key"] == "Tab", r)
r = rows("summarize the document in the writer app")
check("a summary request reads the window in front", r and r[0]["kind"] == "summary" and "doesn't change" in r[0]["note"], r)
r = rows("what's the weather in Yangon tomorrow")
check("anything else goes to the AI", len(r) == 1 and r[0]["kind"] == "ask" and r[0]["key"] == "Enter", r)
check("an empty box offers nothing", rows("   ") == [])
apps = call("GET", "/api/allapps").get("apps", [])
ready = next((x for x in apps if x["kind"] == "ready"), None)
if ready:
    r = rows("open " + ready["name"])
    check("an app that isn't added yet is never opened from the box", all(x["kind"] != "open" for x in r), r)
check("suggest is POST only", call("GET", "/api/quick/suggest")["_code"] == 405)

# ---------------------------------------------------------------- 2. a draft
t = call("POST", "/api/writer/draft", {"text": "draft a proposal for Harbor Logistics in Writer"})
tid = t.get("task")
check("draft starts a task", t["_code"] == 200 and tid, t)
d = done(tid)
check("the draft finishes", d and d["status"] == "done", d and (d["status"], d["output"], d["steps"][-4:]))
w = (d or {}).get("writer") or {}
path = os.path.join(DOCS, "Proposal - Harbor Logistics.odt")
check("saved as a new file in Documents", os.path.isfile(path), os.listdir(DOCS))
check("the task knows the file", w.get("saved") == "Proposal - Harbor Logistics.odt" and w.get("step") == 5, w)
D = doc() or {}
P = D.get("paras", [])
check("the title is a Heading 1", P and P[0]["style"] == "h1" and P[0]["text"] == "Proposal for Harbor Logistics", P[:2])
check("the byline is its own line", len(P) > 1 and P[1]["style"] == "meta" and P[1]["text"].startswith("From Alex"), P[:3])
check("5 section headings", sum(1 for x in P if x["style"] == "h2") == 5 and w.get("sections") == 5, P)
check("no markdown left in the document", not any("**" in x["text"] or x["text"].startswith("#") for x in P), P)
steps = " | ".join(x.get("text", "") if isinstance(x, dict) else x for x in d.get("steps", [])) if d else ""
check("the steps follow the plan", all(k in steps for k in ("Open Writer", "New document", "Save in Documents")), steps)
check("the output names the file and the count", d and "Proposal - Harbor Logistics.odt" in d["output"]
      and "5 sections" in d["output"], d and d["output"])
check("the save is in the action log", any("Proposal - Harbor Logistics.odt" in x["summary"] for x in actions("Harbor")))
t2 = call("POST", "/api/writer/draft", {"text": "draft a proposal for Harbor Logistics in Writer"})
d2 = done(t2["task"])
check("a second draft never writes over the first",
      d2 and os.path.isfile(os.path.join(DOCS, "Proposal - Harbor Logistics (2).odt"))
      and open(path).read().startswith("Proposal for Harbor"), os.listdir(DOCS))

# ---------------------------------------------------------------- 3. Undo the draft
u = call("POST", "/api/writer/undo", {"task": t2["task"]})
check("Undo the draft moves the file to Trash", u["_code"] == 200
      and not os.path.exists(os.path.join(DOCS, "Proposal - Harbor Logistics (2).odt")), u)
trash = os.path.join(HOME, ".local/share/Trash/files")
check("... where you can get it back", os.path.isdir(trash) and any("Harbor" in x for x in os.listdir(trash)),
      os.listdir(trash) if os.path.isdir(trash) else "no trash")
check("... once", call("POST", "/api/writer/undo", {"task": t2["task"]})["_code"] == 409)
check("... and the other draft stays", os.path.isfile(path))

# ---------------------------------------------------------------- 4. you type: the AI pauses
t = call("POST", "/api/writer/draft", {"text": "draft a slowly written report on routes in Writer"})
tid = t["task"]
wait(lambda: (task(tid).get("writer") or {}).get("words", 0) > 3, 20)
open(os.path.join(FAKE, "typed"), "w").close()
p = wait(lambda: (lambda x: x if (x.get("writer") or {}).get("typed_pause") else None)(task(tid)), 20)
check("a key you press pauses the AI", p and p["paused"] and p["status"] == "running", p and p.get("writer"))
check("... and says why", p and "you typed in the document" in json.dumps(p["steps"]), p and p["steps"][-3:])
time.sleep(2.5 * SCALE)
check("... and it stays paused", task(tid)["paused"] and task(tid)["status"] == "running")
acting = call("GET", "/api/safety").get("acting")
check("... with the AI-acting light off while it waits", not acting, acting)
check("Resume", call("POST", "/api/writer/resume", {"task": tid})["_code"] == 200)
d = done(tid)
check("... then it types the rest and saves", d and d["status"] == "done" and (d.get("writer") or {}).get("saved"),
      d and (d["status"], d["output"]))
P = (doc() or {}).get("paras", [])
check("... nothing lost while paused", P and P[-1]["text"].startswith("A call next week") and sum(1 for x in P if x["style"] == "h2") == 5, P[-3:])

# ---------------------------------------------------------------- 5. Let me type
t = call("POST", "/api/writer/draft", {"text": "draft a slowly written memo on depots in Writer"})
tid = t["task"]
wait(lambda: (task(tid).get("writer") or {}).get("words", 0) > 3, 20)
check("Let me type", call("POST", "/api/writer/handover", {"task": tid})["_code"] == 200)
d = done(tid)
check("... stops the typing and saves what's there", d and d["status"] == "done" and (d.get("writer") or {}).get("saved")
      and "You took over" in d["output"], d and (d["status"], d["output"]))
check("... so the draft is shorter", len((doc() or {}).get("paras", [])) < 12)

# ---------------------------------------------------------------- 6. Stop
t = call("POST", "/api/writer/draft", {"text": "draft a slowly written letter to the bank in Writer"})
tid = t["task"]
wait(lambda: (task(tid).get("writer") or {}).get("words", 0) > 3, 20)
call("POST", f"/api/tasks/{tid}/stop")
d = done(tid)
check("Stop stops the typing", d and d["status"] == "stopped", d and d["status"])
check("... and saves nothing", not any(x.startswith("Letter") for x in os.listdir(DOCS)), os.listdir(DOCS))

# ---------------------------------------------------------------- 7. summary
nofront()
t = call("POST", "/api/writer/summary", {"text": "summarize the document in the writer app"})
d = done(t["task"])
check("no document open: says so", d and d["status"] == "done" and "No Writer document is open" in d["output"], d and d["output"])
front({"name": "Quarter notes.odt", "path": os.path.join(DOCS, "Quarter notes.odt"),
       "text": "Quarter notes\nSales rose in October.\nTwo new depots opened.", "others": ["Budget.odt"]})
t = call("POST", "/api/writer/summary", {"text": "summarize the document in the writer app"})
tid = t["task"]
d = done(tid)
w = (d or {}).get("writer") or {}
s = w.get("summary") or {}
check("the summary has 4 points", d and d["status"] == "done" and len(s.get("lines", [])) == 4, d and (d["output"], w))
check("... about the document in front", s.get("name") == "Quarter notes.odt" and "Quarter notes" in s["lines"][0], s)
check("... and names the other open window", s.get("others") == ["Budget.odt"]
      and "Budget.odt" in json.dumps(d["steps"]), d and d["steps"])
check("... the document didn't change", json.load(open(os.path.join(FAKE, "front.json")))["text"].startswith("Quarter notes\n"))
check("... it says nothing changes unless you press Insert", "Nothing in it changes unless you press Insert" in d["output"])
check("Save to Memory", call("POST", "/api/writer/remember", {"task": tid})["_code"] == 200
      and any("Summary of Quarter notes.odt" in n["text"] for n in call("GET", "/api/memory")["notes"]))
f2 = json.load(open(os.path.join(FAKE, "front.json")))
front(dict(f2, name="Something else.odt"))
r = call("POST", "/api/writer/insert", {"task": tid})
check("Insert refuses when another document is in front", r["_code"] == 409 and "Something else.odt" in r.get("error", ""), r)
front(f2)
r = call("POST", "/api/writer/insert", {"task": tid})
fr = json.load(open(os.path.join(FAKE, "front.json")))
check("Insert puts it at the top", r["_code"] == 200 and fr["text"].startswith("Summary\n• "), fr["text"][:80])
check("... once", call("POST", "/api/writer/insert", {"task": tid})["_code"] == 409)
check("... and it's in the action log", any("Quarter notes.odt" in x["summary"] for x in actions("Inserted")))
check("Insert needs a Writer task", call("POST", "/api/writer/insert", {"task": "abc"})["_code"] == 404)
check("Undo is only for a draft", call("POST", "/api/writer/undo", {"task": tid})["_code"] == 400)
check("draft needs words", call("POST", "/api/writer/draft", {"text": "  "})["_code"] == 400)

# ---------------------------------------------------------------- 8. no LibreOffice bridge
open(os.path.join(FAKE, "broken"), "w").close()
t = call("POST", "/api/writer/draft", {"text": "draft a note on the bridge in Writer"})
d = done(t["task"])
check("without python3-uno the draft fails plainly", d and d["status"] == "failed" and "python3-uno" in d["output"],
      d and (d["status"], d["output"]))
os.remove(os.path.join(FAKE, "broken"))

# ---------------------------------------------------------------- 9. Super+Esc
call("POST", "/api/safety/stop", {})
r = call("POST", "/api/writer/draft", {"text": "draft a note in Writer"})
check("after Stop everything, Writer tasks wait for Resume all", r["_code"] == 409, r)
call("POST", "/api/safety/resume", {})

n = sum(res)
print(f"RESULT {n}/{len(res)} passed")
sys.exit(0 if n == len(res) else 1)
