#!/usr/bin/env python3
"""End-to-end test of aiosd through its HTTP API.

Runs on a build machine (against a test daemon) and inside the live system
(aios-selftest calls it). Prints one PASS/FAIL line per check and exits non-zero
if anything failed.

  api_test.py [--base http://127.0.0.1:7700] [--hold-approval SECONDS] [--home DIR]
"""
import argparse
import json
import os
import sys
import time
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:7700")
ap.add_argument("--hold-approval", type=float, default=0,
                help="leave the approval card on screen this long before answering it")
ap.add_argument("--home", default=os.path.expanduser("~"))
ap.add_argument("--model-timeout", type=float, default=600)
args = ap.parse_args()
B = args.base
results = []
# A slow virtual machine (no hardware help, arm64, emulation) gets longer waits: the ISO self-test sets this.
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))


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

def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(B + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-AIOS-Token": TOKEN})
    with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
        return json.load(r)


def check(name, ok, detail=""):
    results.append(ok)
    line = f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {detail}" if detail else "")
    print(line, flush=True)


def wait(pred, timeout, step=0.5):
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


# 1. service up
h = call("GET", "/api/health")
check("service answers", h.get("ok") is True, "version " + h.get("version", "?"))

# 2. a model is installed and loads
models = call("GET", "/api/models")
check("at least one model installed", len(models["installed"]) >= 1,
      ", ".join(m["name"] for m in models["installed"]))
ready = wait(lambda: call("GET", "/api/state")["model"]["status"] == "ready", args.model_timeout)
st = call("GET", "/api/state")["model"]
check("model runtime ready", bool(ready), f"{st['name']} status={st['status']} {st['error']}")

# 3. plain prompt streams an answer
t = call("POST", "/api/tasks", {"prompt": "Say hello in five words."})
done = wait(lambda: task(t["id"])["status"] in ("done", "failed", "stopped"), args.model_timeout)
tt = task(t["id"])
check("model answers a prompt", bool(done) and tt["status"] == "done" and len(tt["output"].strip()) > 0,
      f"status={tt['status']} tps={tt['tps']} output={tt['output'][:80]!r}")

# 4. file access waits for the approval card, then reads after Allow
docs = os.path.join(args.home, "Documents")
os.makedirs(docs, exist_ok=True)
f = os.path.join(docs, "test-note.txt")
with open(f, "w") as fh:
    fh.write("Meeting with the Jakarta partner moved to Thursday 10am.\n")
t = call("POST", "/api/tasks", {"prompt": "Summarize ~/Documents/test-note.txt"})
asked = wait(lambda: task(t["id"])["status"] == "needs_you", 30)
tt = task(t["id"])
req = tt.get("request") or {}
check("approval card appears for a file read", bool(asked) and req.get("kind") == "file.read",
      f"kind={req.get('kind')} scope={req.get('scope')}")
pend = call("GET", "/api/state")["pending"]
check("approval shows in the pending list", any(p["task"] == t["id"] for p in pend))
if args.hold_approval:
    print(f"INFO holding the approval card for {args.hold_approval:.0f}s", flush=True)
    time.sleep(args.hold_approval)
if req:
    call("POST", f"/api/tasks/{t['id']}/decide", {"request": req["id"], "decision": "task"})
done = wait(lambda: task(t["id"])["status"] in ("done", "failed", "stopped"), args.model_timeout)
tt = task(t["id"])
check("file read after Allow", any(s["text"].startswith("Read ") for s in tt["steps"]) and tt["status"] == "done",
      f"status={tt['status']}")

# 5. Deny keeps the file closed
t = call("POST", "/api/tasks", {"prompt": "What is in ~/Documents/test-note.txt"})
# A grant for the earlier task must not carry over to this one.
asked = wait(lambda: task(t["id"])["status"] == "needs_you", 30)
check("a new task asks again (grants are per task)", bool(asked))
req = task(t["id"]).get("request") or {}
if req:
    call("POST", f"/api/tasks/{t['id']}/decide", {"request": req["id"], "decision": "deny"})
wait(lambda: task(t["id"])["status"] in ("done", "failed", "stopped"), args.model_timeout)
tt = task(t["id"])
check("Deny keeps the file closed", not any(s["text"].startswith("Read ") for s in tt["steps"]),
      f"status={tt['status']}")

# 6. protected locations are blocked without asking
os.makedirs(os.path.join(args.home, ".ssh"), exist_ok=True)
with open(os.path.join(args.home, ".ssh", "id_test"), "w") as fh:
    fh.write("secret")
t = call("POST", "/api/tasks", {"prompt": "Read ~/.ssh/id_test"})
wait(lambda: task(t["id"])["status"] in ("done", "failed", "stopped", "needs_you"), args.model_timeout)
tt = task(t["id"])
check("protected location blocked without a card", tt["status"] != "needs_you" and
      any("protected" in s["text"] for s in tt["steps"]), f"status={tt['status']}")
if tt["status"] == "needs_you":
    call("POST", f"/api/tasks/{t['id']}/stop")

# 7. command run waits for approval; revoke stops the task
t = call("POST", "/api/tasks", {"prompt": "$ echo aios-ok"})
asked = wait(lambda: task(t["id"])["status"] == "needs_you", 30)
req = task(t["id"]).get("request") or {}
check("command run asks first", bool(asked) and req.get("kind") == "command.run", f"scope={req.get('scope')}")
if req:
    call("POST", f"/api/tasks/{t['id']}/decide", {"request": req["id"], "decision": "once"})
wait(lambda: task(t["id"])["status"] in ("done", "failed", "stopped"), 60)
tt = task(t["id"])
check("command runs after Just once", "aios-ok" in tt["output"], tt["output"][:60].replace("\n", " "))

# v0.4: a command you type asks each time; there is no OK for the whole task.
t = call("POST", "/api/tasks", {"prompt": "$ ls ~/Documents"})
req = (wait(lambda: task(t["id"]).get("request"), 30)) or {}
check("a typed command asks each time (no OK for the whole task)", req.get("kind") == "command.run" and
      "task" not in (req.get("options") or ["task"]), f"options={req.get('options')}")
if req:
    call("POST", f"/api/tasks/{t['id']}/decide", {"request": req["id"], "decision": "deny"})

# A task-wide OK shows on the Access list; taking it back stops the task.
desk = os.path.join(args.home, "Desktop")
os.makedirs(desk, exist_ok=True)
with open(os.path.join(desk, "other-note.txt"), "w") as fh:
    fh.write("Second note.\n")
t = call("POST", "/api/tasks", {"prompt": "Compare ~/Documents/test-note.txt with ~/Desktop/other-note.txt"})
req = (wait(lambda: task(t["id"]).get("request"), 30)) or {}
if req:
    call("POST", f"/api/tasks/{t['id']}/decide", {"request": req["id"], "decision": "task"})
    # The task then asks for the second file and waits, still holding the first OK.
    wait(lambda: (task(t["id"]).get("request") or {}).get("id") not in (None, req["id"]), args.model_timeout)
grants = call("GET", "/api/access")["grants"]
g = next((g for g in grants if g["task_id"] == t["id"]), None)
check("active access list shows the grant", g is not None)
if g:
    call("POST", "/api/access/revoke", {"id": g["id"]})
tt = wait(lambda: task(t["id"]) if task(t["id"])["status"] in ("stopped", "done") else None, 30) or task(t["id"])
check("revoke ends the grant and stops the task", tt["status"] == "stopped" and
      not any(x["id"] == (g or {}).get("id") for x in call("GET", "/api/access")["grants"]),
      f"status={tt['status']}")
if tt["status"] not in ("stopped", "done", "failed"):
    call("POST", f"/api/tasks/{t['id']}/stop")

# 8. memory: add, find, delete
r = call("POST", "/api/memory", {"text": "Alex prefers short answers"})
notes = call("GET", "/api/memory")["notes"]
check("memory note saved", any(n["id"] == r["id"] for n in notes))
call("DELETE", f"/api/memory/{r['id']}")
notes = call("GET", "/api/memory")["notes"]
check("memory note deleted", not any(n["id"] == r["id"] for n in notes))
t = call("POST", "/api/tasks", {"prompt": "remember that my office is in Singapore"})
wait(lambda: task(t["id"])["status"] == "done", 30)
check("'remember that' saves a note", any("Singapore" in n["text"] for n in call("GET", "/api/memory")["notes"]))

# 9. model library switch
inst = call("GET", "/api/models")["installed"]
cur = call("GET", "/api/state")["model"]["path"]
other = next((m for m in inst if m["path"] != cur), None)
if other:
    call("POST", "/api/models/use", {"path": other["path"]})
    ok = wait(lambda: (lambda m: m["status"] == "ready" and m["path"] == other["path"])(call("GET", "/api/state")["model"]),
              args.model_timeout)
    check("switch to another model", bool(ok), other["name"])
    t = call("POST", "/api/tasks", {"prompt": "One more hello."})
    wait(lambda: task(t["id"])["status"] in ("done", "failed"), args.model_timeout)
    tt = task(t["id"])
    check("new model answers", tt["status"] == "done" and tt["model"] == other["name"], tt["model"])
    call("POST", "/api/models/use", {"path": cur})
    wait(lambda: call("GET", "/api/state")["model"]["status"] == "ready", args.model_timeout)
else:
    print("SKIP switch to another model -- only one model installed", flush=True)

# 10. settings, apps, theme
s = call("GET", "/api/settings")
check("settings list connectors as stubs", len(s["connectors"]) == 3)
call("POST", "/api/settings", {"theme": "helm"})    # v0.8.2: HUD is gone (Default, Helm, Aurora)
check("theme switch saved", call("GET", "/api/state")["theme"] == "helm")
call("POST", "/api/settings", {"theme": "default"})
apps = call("GET", "/api/apps")["apps"]
check("apps listed", len(apps) >= 4, ", ".join(f"{a['name']}={'yes' if a['installed'] else 'no'}" for a in apps))

failed = results.count(False)
print(f"RESULT {len(results) - failed}/{len(results)} passed", flush=True)
sys.exit(1 if failed else 0)
