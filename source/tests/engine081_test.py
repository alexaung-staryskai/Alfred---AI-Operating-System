#!/usr/bin/env python3
"""v0.8.1 tests: the AI engine stopped (bug EN-1), writing asks (RT-1) and the route bar (RB-1, RB-2).

Alex's two cards (16 Dec 2026): "look at my terminal and read the results" and "help me write a 200 words proposal
about the benefits of using svareon" both failed in under a second with "Something went wrong: <urlopen error
[Errno 111] Connection refused>". The chat model was marked ready, but llama-server was no longer listening, and
nothing noticed. The writing ask was also shown as a web search, and the route bar showed green ticks to Done.

  A. pieces on their own (no service): refused errors are seen, plain words, the restart budget, the word rules
  B. llama-server killed after it was ready: the service notices and starts it again, by itself
  C. killed just before an ask: the ask is answered (the engine is started again first), never the raw error
  D. it keeps stopping: after the restart budget, the card says so plainly, the raw error only under Details, the
     route bar shows a red cross where it stopped (not Done), and "Understood as" says the words were used
  E. a writing ask with the engine running: sorted as Writing by the model, no web search, the whole route on the bar

Runs against a throw-away service (tests/run-engine081-test.sh) with tests/fake_llama.py. Nothing reaches the internet.
  engine081_test.py --base URL --src DIR --llama-port N
Licensed under the Apache License, Version 2.0.
"""
import argparse
import json
import os
import signal
import sys
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", required=True)
ap.add_argument("--src", required=True)
ap.add_argument("--llama-port", required=True, type=int)
a = ap.parse_args()
B = a.base
TOKEN = os.environ.get("AIOS_TOKEN", "")
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
sys.path.insert(0, os.path.join(a.src, "aiosd"))
res = []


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
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:700]}" if detail and not ok else ""), flush=True)


def wait(pred, timeout=40, step=0.1):
    t0 = time.time()
    while time.time() - t0 < timeout * SCALE:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def model():
    return call("GET", "/api/state").get("model", {})


def new(prompt):
    return call("POST", "/api/tasks", {"prompt": prompt})["id"]


def finished(tid, timeout=60):
    return wait(lambda: (lambda x: x if x.get("status") in ("done", "failed", "stopped") else None)(
        call("GET", f"/api/tasks/{tid}")), timeout)


def steps(t):
    return " | ".join(s.get("text", s) if isinstance(s, dict) else str(s) for s in (t or {}).get("steps", []))


def output(t):
    return t.get("output") or next((x.get("text", "") for x in reversed(t.get("turns") or [])
                                    if x.get("role") != "user"), "")


def engine_pids():
    """The chat model's llama-server (the fake one), found by its port; never the embedding server."""
    out = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            args = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")
        except OSError:
            continue
        args = [x.decode("utf-8", "replace") for x in args]
        if any(x.endswith("fake_llama.py") for x in args) and "--embedding" not in args and "--port" in args \
                and args[args.index("--port") + 1] == str(a.llama_port):
            out.append(int(pid))
    return out


def kill_engine():
    pids = engine_pids()
    for p in pids:
        try:
            os.kill(p, signal.SIGKILL)
        except ProcessLookupError:
            pass
    wait(lambda: not any(os.path.exists(f"/proc/{p}") and "Z" not in open(f"/proc/{p}/stat").read().split()[2]
                         for p in pids if os.path.exists(f"/proc/{p}")), 5)
    return pids


# ================================================================ A. the pieces
import engine      # noqa: E402
import intent      # noqa: E402
import routes      # noqa: E402

refused = urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
check("A. a refused connection is seen as the engine not running", engine.refused(refused))
check("A. ...a model error with a code (HTTP 500) is not", not engine.refused(
    urllib.error.HTTPError("http://x", 500, "err", {}, None)))
plain, fix, raw = engine.plain_error(refused)
check("A. the card's first line is plain words, with what to do; the raw error is kept for Details",
      plain == engine.DOWN_PLAIN and "urlopen" not in plain and "Try again" in fix and "Errno 111" in raw, (plain, fix, raw))
p2, f2, _ = engine.plain_error(engine.EngineDown("x", gave_up=True))
check("A. after the restart budget, the card says it keeps stopping and what to do",
      p2 == engine.GAVE_UP_PLAIN and "Restart the computer" in f2, p2)
clock = [0.0]
bud = engine.RestartBudget(lambda: clock[0])
took = [bud.take() for _ in range(engine.RESTART_MAX + 1)]
clock[0] += engine.RESTART_WINDOW + 1
check(f"A. at most {engine.RESTART_MAX} automatic restarts in {engine.RESTART_WINDOW // 60} minutes, then room again",
      took == [True] * engine.RESTART_MAX + [False] and bud.take(), took)
ask = "help me write a 200 words proposal about the benefits of using svareon"
check("A. word rules: Alex's writing ask is Writing, not General (web search)", intent.guess_kind(ask) == "write")
check("A. word rules: 'look at my terminal and read the results' is System", intent.guess_kind(
    "look at my terminal and read the results") == "system")
check("A. word rules: an ask that says search stays General", intent.guess_kind(
    "Search the web for publicly accessible RSS feeds") == "general")
check("A. word rules: a writing ask that needs today's facts stays General", intent.guess_kind(
    "write a summary of today's weather forecast") == "general")
check("A. the Writing route is the model's own answer, with no web search",
      routes.route_names("write") == ["an answer the AI writes itself, with no web search"])
check("A. the Writing line on the card", intent.understood_line("write") ==
      "Understood as: Writing · I will write the answer myself, with no web search")
check("A. the model may answer 'write' when it sorts an ask (grammar)", '"write"' in intent.GRAMMAR)


def fake_complete(messages, grammar=None, max_tokens=3):
    raise engine.EngineDown(refused)


check("A. when the model can't be asked, the sorter says the word rules did it",
      intent.sort_ask_how(ask, fake_complete) == ("write", "words"))

# ================================================================ B. killed after it was ready
check("B. fake model ready", wait(lambda: model().get("status") == "ready", 60))
first = engine_pids()
check("B. one chat engine is running on its port", len(first) == 1, first)
kill_engine()
seen = wait(lambda: (lambda m: m if m.get("status") in ("error", "loading") else None)(model()), 10, 0.02)
back = wait(lambda: model().get("status") == "ready" and engine_pids() and engine_pids() != first, 30)
check("B. the service notices the engine stopped by itself and starts it again", bool(back), (seen, model()))
check("B. ...a new llama-server answers on the same port", bool(engine_pids()) and engine_pids() != first)

# ================================================================ C. killed just before an ask
kill_engine()
tid = new(ask)
t = finished(tid, 60) or {}
out = output(t)
check("C. the ask right after the engine stopped is answered once it is back", t.get("status") == "done"
      and "Hello from the fake model" in out, (t.get("status"), out[:300], steps(t)))
check("C. ...never the raw 'urlopen error' on the card", "urlopen" not in out and "Errno 111" not in out, out[:300])

# ================================================================ D. it keeps stopping
for _ in range(engine.RESTART_MAX + 2):
    if not wait(lambda: model().get("status") == "ready" and engine_pids(), 15):
        break
    kill_engine()
gave_up = wait(lambda: (lambda m: m if m.get("status") == "error" and not engine_pids() else None)(model()), 15)
check("D. after the restart budget the engine is left stopped, and says why", bool(gave_up)
      and "keeps stopping" in (gave_up or {}).get("error", ""), model())
tid = new(ask)
t = finished(tid, 60) or {}
out = output(t)
first_line = out.strip().split("\n")[0] if out.strip() else ""
check("D. the task fails with a plain first line, not the raw urlopen text", t.get("status") == "failed"
      and first_line in (engine.DOWN_PLAIN, engine.GAVE_UP_PLAIN) and "urlopen" not in first_line, (t.get("status"), out[:400]))
check("D. ...with what you can do", "What you can do:" in out, out[:400])
pol = t.get("policy") or {}
check("D. the route bar shows the whole v0.8 route", pol.get("steps") == [
    "Policy check", "Injection guard", "Understand", "Plan", "Working", "Check answer", "Done"], pol.get("steps"))
check("D. ...a red cross where it stopped, not green ticks to Done", pol.get("mark") == "fail"
      and pol.get("stage", 9) < len(pol.get("steps") or []) - 1, pol)
th = t.get("think") or {}
check("D. 'Understood as' is Writing, and says the words were used because the AI couldn't be asked",
      th.get("kind") == "write" and th.get("kind_by") == "words", th)
check("D. the writing ask's route is not a web search", "in order: web search" not in steps(t)
      and "search page" not in steps(t), steps(t))

# ================================================================ E. a writing ask with the engine running
# A new ask is a new try: with the budget spent the engine stays off until the window passes, so load it again the
# way Settings > Models does (the person's own action).
path = model().get("path")
r = call("POST", "/api/models/use", {"path": path})
check("E. loading the model again from Models starts the engine", bool(wait(lambda: model().get("status") == "ready", 30)),
      (r, model()))
tid = new("KIND:write " + ask)
t = finished(tid, 60) or {}
th = t.get("think") or {}
pol = t.get("policy") or {}
check("E. the model sorts the writing ask as Writing and answers it", t.get("status") == "done"
      and th.get("kind") == "write" and th.get("kind_by") == "ai", (t.get("status"), th, steps(t)))
check("E. ...its route is the model's own answer, with no web search", "an answer the AI writes itself" in steps(t)
      and "Routes for this ask, in order: web search" not in steps(t), steps(t))
check("E. ...the route bar ends on Done with every step ticked", pol.get("mark") == "done"
      and pol.get("stage") == len(pol.get("steps") or []) - 1, pol)

# ---------------------------------------------------------------- F. the version (v0.8.0 said 0.7.0 in About)
ver = open(os.path.join(a.src, "VERSION")).read().strip()
sv = (call("GET", "/api/settings").get("system") or {}).get("version")
check("F. Settings > About shows the version in the VERSION file", sv == ver, sv)

print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
