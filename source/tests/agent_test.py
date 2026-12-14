#!/usr/bin/env python3
"""v0.2 feature tests: drive aiosd against tests/fake_llama.py (scripted answers).

  agent_test.py --base http://127.0.0.1:7720 --home DIR [--args-dir DIR]

Covers: sandboxed AI commands, calendar OK cards, .ics, AI input cards (grammar,
inline, saved slot shapes, secret blocking), charts checked against what the AI read,
Expressive/Plain style, the web reader's private-address guard, memory tiers,
meaning search with an embedding model, consolidation, connectors, GPU and install
endpoints, and draft-model arguments.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:7720")
ap.add_argument("--home", required=True)
ap.add_argument("--args-dir", default="")
a = ap.parse_args()
B = a.base
res = []


def _token():
    import os
    if os.environ.get("AIOS_TOKEN"):
        return os.environ["AIOS_TOKEN"]
    for p in (os.environ.get("AIOS_TOKEN_FILE", ""), os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/nonexistent"), "aios-token"),
              os.path.expanduser("~/.local/share/aios/api-token"), "/var/lib/aios-data/api-token"):
        try:
            return open(p).read().strip()
        except OSError:
            pass
    return ""


TOKEN = _token()

def call(method, path, body=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(B + path, data=data, method=method, headers={"Content-Type": "application/json", "X-AIOS-Token": TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
            b = r.read()
            return b.decode() if raw else json.loads(b)
    except urllib.error.HTTPError as e:
        return {"_code": e.code, **json.loads(e.read() or b"{}")}


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {detail}" if detail else ""), flush=True)


# A slow virtual machine (no hardware help, as in the ISO self-test) gets longer waits.
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))


def wait(pred, timeout=30, step=0.2):
    timeout *= SCALE
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def task(tid):
    return call("GET", f"/api/tasks/{tid}")


def new(prompt):
    return call("POST", "/api/tasks", {"prompt": prompt})["id"]


def card(tid, timeout=30):
    return wait(lambda: (lambda t: t if t["request"] and not t["request"].get("building") else None)(task(tid)), timeout)


def done(tid, timeout=30):
    return wait(lambda: (lambda t: t if t["status"] in ("done", "failed", "stopped") else None)(task(tid)), timeout)


def card_of(tid, kind, timeout=30):
    """Wait for a card of this kind, answering file cards for paths named in the prompt with 'task'."""
    t0 = time.time()
    while time.time() - t0 < timeout * SCALE:
        t = card(tid, timeout)
        if not t:
            return None
        if t["request"]["kind"] == kind:
            return t
        if t["request"]["kind"].startswith("file."):
            decide(t, "task")
            wait(lambda: (task(tid)["request"] or {}).get("id") != t["request"]["id"], 10)
            continue
        return t
    return None


def decide(t, decision, answer=None):
    body = {"request": t["request"]["id"], "decision": decision}
    if answer is not None:
        body["answer"] = answer
    return call("POST", f"/api/tasks/{t['id']}/decide", body)


ready = wait(lambda: call("GET", "/api/state")["model"]["status"] == "ready", 60)
check("fake model ready", ready)

# ---- 1. sandboxed command: only the granted folder is writable, home is empty, no network
work = os.path.join(a.home, "work")
os.makedirs(work, exist_ok=True)
with open(os.path.join(a.home, "secret.txt"), "w") as f:
    f.write("do not show")
tid = new(f"SCN sandbox {work}")
t = card_of(tid, "command.run")
r = t["request"] if t else {}
check("AI command asks with a sandbox card", r.get("kind") == "command.run" and "sandbox" in r.get("preview", ""),
      r.get("preview", "").replace("\n", " | ")[:160])
check("card names the writable folder and network off", work in r.get("preview", "") and "network: off" in r.get("preview", ""))
decide(t, "once")
t = done(tid)
out = t["output"] if t else ""
check("command ran in the sandbox", t and "exit code 0" in out and os.path.exists(os.path.join(work, "out.txt")), out[-120:].replace("\n", " "))
check("sandbox has no network", "NET-OFF" in out)
check("sandbox hides other home files", "secret.txt" not in out)

# ---- 2. calendar: AI adds only after OK
tid = new("SCN calendar 2026-12-15 10:00")
t = card(tid)
r = t["request"] if t else {}
check("calendar add asks first", r.get("kind") == "calendar.add" and "Dentist" in r.get("preview", ""), r.get("scope"))
check("calendar card offers only once or deny", r.get("options") == ["once", "deny"])
evs = call("GET", "/api/calendar?start=2026-12-14&end=2026-12-17")["events"]
check("nothing added before OK", not any(e["title"] == "Dentist" for e in evs))
decide(t, "once")
done(tid)
evs = call("GET", "/api/calendar?start=2026-12-14&end=2026-12-17")["events"]
dent = next((e for e in evs if e["title"] == "Dentist"), None)
check("event added after OK, marked as AI's", dent is not None and dent["kind"] == "ai" and dent["end"] - dent["start"] == 2700)

tid = new("SCN calendar 2026-12-16 09:00")
t = card(tid)
decide(t, "deny")
t = done(tid)
evs = call("GET", "/api/calendar?start=2026-12-14&end=2026-12-17")["events"]
check("Deny adds nothing", sum(e["title"] == "Dentist" for e in evs) == 1 and "did not add" in t["output"], t["output"][-60:])

if dent:
    tid = new(f"SCN move {dent['id']} 2026-12-15 14:00")
    t = card(tid)
    check("move asks first", t and t["request"]["kind"] == "calendar.move")
    decide(t, "once")
    done(tid)
    ev = next(e for e in call("GET", "/api/calendar?start=2026-12-14&end=2026-12-17")["events"] if e["id"] == dent["id"])
    check("event moved after OK", time.strftime("%H:%M", time.localtime(ev["start"])) == "14:00")

mine = call("POST", "/api/calendar", {"title": "Team lunch", "start": "2026-12-17 12:00", "minutes": 60})
check("you can add an event directly", mine.get("kind") == "you")
ics = call("GET", "/api/calendar/export.ics", raw=True)
check(".ics export has the events", "BEGIN:VCALENDAR" in ics and "SUMMARY:Team lunch" in ics and "SUMMARY:Dentist" in ics)
imp = call("POST", "/api/calendar/import", {"text": ics})
check(".ics re-import skips duplicates", imp.get("added") == 0 and imp.get("skipped", 0) >= 2, imp)
outlook = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:abc-1\r\nDTSTART;TZID=Asia/Singapore:20261218T093000\r\n"
           "DTEND;TZID=Asia/Singapore:20261218T100000\r\nSUMMARY:Board\r\n  review\r\nEND:VEVENT\r\n"
           "BEGIN:VEVENT\r\nUID:abc-2\r\nDTSTART;VALUE=DATE:20261224\r\nSUMMARY:Holiday\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
imp = call("POST", "/api/calendar/import", {"text": outlook})
evs = call("GET", "/api/calendar?start=2026-12-18&end=2026-12-26")["events"]
check(".ics import (folded line, all-day)", imp.get("added") == 2 and any(e["title"] == "Board review" for e in evs)
      and any(e["all_day"] and e["title"] == "Holiday" for e in evs), imp)
call("DELETE", f"/api/calendar/{mine['id']}")
check("delete an event", not any(e["id"] == mine["id"] for e in call("GET", "/api/calendar?start=2026-12-17&end=2026-12-18")["events"]))

# ---- 3. AI input cards
tid = new("SCN ask")
t = card(tid)
w = t["request"].get("widgets", []) if t else []
types = [x["type"] for x in w]
check("ask_user card built from grammar lines", types[:2] == ["ask", "pick"] and types[-1] == "ok", types)
check("card has the options", w[1].get("options") == ["Monday", "Tuesday", "Friday"] if len(w) > 1 else False)
bad = call("POST", f"/api/tasks/{tid}/decide", {"request": t["request"]["id"], "decision": "always"})
check("a card can't be answered with Always", bad.get("_code") == 400)
decide(t, "answer", {"1": "Tuesday", "2": "after lunch"})
t = done(tid)
check("answer goes back to the model", t and "Tuesday" in t["output"] and "after lunch" in t["output"], t["output"][-80:])

tid = new("SCN secret")
t = done(tid)
check("card asking for a password is blocked", t and "blocked" in t["output"].lower() and
      any("password" in s["text"].lower() for s in t["steps"]), t["output"][-80:] if t else "")

tid = new("SCN inline")
t = card(tid)
w = t["request"].get("widgets", []) if t else []
check("inline :: card pauses the task", [x["type"] for x in w] == ["ask", "pick", "ok"] and t["status"] == "needs_you")
check(":: lines hidden from the answer text", "::" not in t["output"] and "Let me check" in t["output"])
decide(t, "answer", {"1": "Blue"})
t = done(tid)
check("inline card answer reaches the model", t and "Blue" in t["output"])

tid = new("SCN slots")
t = card(tid)
w = t["request"].get("widgets", []) if t else []
pick = next((x for x in w if x["type"] == "pick"), None)
check("saved slots shape filled from the calendar", pick and len(pick["options"]) >= 3, pick and pick["options"][:3])
decide(t, "answer", {"1": pick["options"][0] if pick else ""})
done(tid)

# ---- 4. charts only from what the AI read; Expressive vs Plain
with open(os.path.join(a.home, "sales.csv"), "w") as f:
    f.write("month,sales\nJan,1200\nFeb,1850\nMar,2400\n")
tid = new(f"SCN chart {os.path.join(a.home, 'sales.csv')}")
t = card(tid)
decide(t, "task")
t = done(tid)
ch = t["charts"] if t else []
check("chart from file data shown with source", len(ch) == 1 and ch[0]["title"] == "Sales by month" and ch[0]["src"] == "sales.csv", ch)
check("chart with made-up numbers dropped", "left out" in t["output"])
check("expressive answer keeps emoji", "📊" in t["output"])
call("POST", "/api/settings", {"style": "plain"})
t = done(new("SCN plain"))
check("plain style strips emoji", "🎉" not in t["output"], t["output"])
call("POST", "/api/settings", {"style": "expressive"})
bad = call("POST", "/api/settings", {"style": "loud"})
check("bad style refused", bad.get("_code") == 400)

# ---- 5. the AI's web pages (v0.7: a Firefox tab) never open this computer or the local network: no card, no tab
tid = new("SCN web http://127.0.0.1:7700/api/state")
t = done(tid, 60)
check("a private address is refused before anything is asked", t and not t.get("request") and
      ("local network" in t["output"] or "settings" in t["output"].lower()), t["output"][-160:] if t else "")

# ---- 6. memory tiers, meaning search, consolidation
n1 = call("POST", "/api/memory", {"text": "My automobile is a blue Honda Jazz"})["id"]
n2 = call("POST", "/api/memory", {"text": "I prefer meetings after 10 am", "pinned": True})["id"]
n3 = call("POST", "/api/memory", {"text": "My automobile is a blue Honda Jazz"})["id"]
mem = call("GET", "/api/memory")
check("pinned note is hot", next(n for n in mem["notes"] if n["id"] == n2)["tier"] == "hot")
meaning = wait(lambda: call("GET", "/api/memory")["meaning"], 30)
check("embedding model running (meaning search on)", meaning)
hits = wait(lambda: call("GET", "/api/memory/search?q=what+car+do+I+drive")["notes"], 15)
check("meaning search finds a note with no shared keyword", hits and any("automobile" in h["text"] for h in hits),
      [h["text"] for h in hits or []])
rep = call("POST", "/api/memory/consolidate")
mem = call("GET", "/api/memory")
check("consolidation merges duplicates", rep.get("merged", 0) >= 1 and sum("Honda" in n["text"] for n in mem["notes"]) == 1, rep)
call("POST", f"/api/memory/{n2}", {"pinned": False, "tier": "cold"})
check("tier can be changed", next(n for n in call("GET", "/api/memory")["notes"] if n["id"] == n2)["tier"] == "cold")

# ---- 7. connectors, GPU, install, skills, settings
c = call("GET", "/api/connectors")["connectors"]
check("three connectors listed", [x["id"] for x in c] == ["google", "microsoft", "zoom"] and all(x["status"] == "Needs a sign-in app" for x in c))
bad = call("POST", "/api/connectors/google/sheets/connect")
check("connect refused without a sign-in app", bad.get("_code") == 400)
call("POST", "/api/connectors/google/client", {"client_id": "test-id.apps.googleusercontent.com", "client_secret": "test-secret"})
url = call("POST", "/api/connectors/google/sheets/connect").get("url", "")
check("connect builds a PKCE sign-in link", "code_challenge=" in url and "readonly" in url and "127.0.0.1" in urllib.request.unquote(url))
page = urllib.request.urlopen(B + "/oauth/google?code=x&state=wrong").read().decode()
check("sign-in callback with a wrong state is refused", "Not connected" in page)
g = call("GET", "/api/gpu")
check("GPU status answers", "cards" in g and "driver" in g)
bad = call("POST", "/api/gpu/install", {"what": "driver"})
check("GPU install refused with no NVIDIA card", bad.get("_code") == 400)
i = call("GET", "/api/install")
check("install endpoint answers", "live" in i)
s = call("GET", "/api/settings")
check("settings show sandbox, style, draft, memory", s.get("sandbox") is True and s["style"] == "expressive"
      and s["draft"] == "auto" and "counts" in s["memory"])
sk = call("GET", "/api/skills")
check("skills catalogue lists sources", sk["skills"] and all(x.get("source") in ("OS", "yours") for x in sk["skills"]))

if a.args_dir:
    m = call("GET", "/api/state")["model"]
    args = json.load(open(os.path.join(a.args_dir, f"{os.environ.get('LPORT', '7721')}.json")))
    check("draft model passed to llama-server", "-md" in args and "--spec-draft-n-max" in args and m["draft"], m.get("draft"))
    eargs = json.load(open(os.path.join(a.args_dir, f"{os.environ.get('EPORT', '7722')}.json")))
    check("embedder started with --embedding", "--embedding" in eargs)

print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
