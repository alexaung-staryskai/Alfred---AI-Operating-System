#!/usr/bin/env python3
"""v0.8.2 route worker tests: the backup sorter and its card lines (A10, bugs RT-2, RT-1, RT-3), the three routing sets
and the real-model scorecard (A1), the route bar's Check answer step (RB-3), the guard suite on an installed system
(GT-1), idle memory (BN-1), the boot screen check without root (BN-2) and Svareon commands by short name (X7).

  route082_test.py --src DIR --port N [--base URL --home DIR]   (tests/run-route082-test.sh starts the service)

Part 4 runs the whole injection-guard suite from a copy of the tree laid out as an installed system (no overlay
folder), against the stand-in model. Nothing here reaches the internet or downloads a model.
Licensed under the Apache License, Version 2.0.
"""
import argparse
import json
import os
import pwd
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import types
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--src", required=True)
ap.add_argument("--port", type=int, required=True)
ap.add_argument("--base", default="")
ap.add_argument("--home", default="")
ap.add_argument("--no-guard", action="store_true", help="skip running the whole guard suite from an installed layout")
a = ap.parse_args()
SRC = os.path.abspath(a.src)
P = a.port
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
TOKEN = os.environ.get("AIOS_TOKEN", "")
sys.path.insert(0, os.path.join(SRC, "aiosd"))
sys.path.insert(0, os.path.join(SRC, "tests", "model-eval"))
res = []
TMP = tempfile.mkdtemp(prefix="aios-route082-")
os.chmod(TMP, 0o755)


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:700]}" if detail and not ok else ""), flush=True)


def sh(cmd, env=None, timeout=600, **kw):
    p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout, **kw)
    return p.returncode, p.stdout + p.stderr


import intent  # noqa: E402
import routes  # noqa: E402

# ================================================================ 1. the backup sorter and its card lines (A10)
SETS = {n: json.load(open(os.path.join(SRC, "tests", "fixtures", f)))["asks"]
        for n, f in (("main", "routing-set.json"), ("reworded", "routing-reworded.json"), ("everyday", "routing-everyday.json"))}
check("routing sets: 35 asks, 35 rewordings and 46 everyday asks", [len(SETS[k]) for k in SETS] == [35, 35, 46])
check("routing sets: the rewordings keep each ask's kind and first route, in the same order",
      all(x["kind"] == y["kind"] and x["route"] == y["route"] and x["ask"] != y["ask"]
          for x, y in zip(SETS["main"], SETS["reworded"])))
ev_kinds = {x["kind"] for x in SETS["everyday"]}
check("routing sets: the everyday asks cover every kind, calendar, reminder and maths included", ev_kinds == set(intent.KINDS),
      sorted(set(intent.KINDS) - ev_kinds))
check("routing sets: every expected first route is the kind's own (routes.py)",
      all(routes.first_route(x["kind"], x["ask"]) == x["route"] for s in SETS.values() for x in s),
      [x for s in SETS.values() for x in s if routes.first_route(x["kind"], x["ask"]) != x["route"]])
for name, asks in SETS.items():
    wrong = [(x["ask"], intent.guess_kind(x["ask"])) for x in asks if intent.guess_kind(x["ask"]) != x["kind"]]
    need = {"main": 34, "reworded": 33, "everyday": 43}[name]
    check(f"word rules alone: {name} set {len(asks) - len(wrong)}/{len(asks)} (at least {need})", len(asks) - len(wrong) >= need, wrong)
rc, out = sh([sys.executable, os.path.join(SRC, "tests", "routing_bench.py"), "--no-model", "--json", os.path.join(TMP, "rb.json")])
rb = json.load(open(os.path.join(TMP, "rb.json"))) if os.path.isfile(os.path.join(TMP, "rb.json")) else {}
check("routing_bench.py runs all three sets, prints a RESULT line for each and a TOTAL, and saves JSON",
      rc == 0 and len(re.findall(r"^RESULT (main|reworded|everyday): \d+/\d+", out, re.M)) == 3 and "TOTAL " in out
      and set(rb.get("sets", {})) == {"main", "reworded", "everyday"} and rb.get("total") == 116, out[-800:])
rc, out = sh([sys.executable, os.path.join(SRC, "tests", "routing_bench.py"), "--no-model", "--set", "everyday", "--quiet"])
check("routing_bench.py --set picks one set", rc == 0 and "RESULT everyday" in out and "RESULT main" not in out, out)

# Alex's asks from the bug reports and the scorecard
for ask, want in [("Summarise the main ideas of stoicism in five bullet points", "write"),
                  ("Give me 5 bullet points summarising stoicism", "write"),
                  ("help me write a 200 words proposal about the benefits of using svareon", "write"),
                  ("Search the web for publicly accessible RSS feeds", "general"),
                  ("How much is a kilo of rice at FairPrice?", "general"),
                  ("What's on my calendar tomorrow?", "calendar"), ("Am I free on Friday afternoon?", "calendar"),
                  ("Remind me to call Tan tomorrow at 3pm", "reminder"), ("What's 15% of 240?", "maths"),
                  ("How many days until Christmas?", "maths")]:
    check(f"word rules: {ask!r} is {intent.LABEL[want]}", intent.guess_kind(ask) == want, intent.guess_kind(ask))
# what must not move
for ask, want in [("write a summary of today's weather forecast", "general"), ("look at my terminal and read the results", "system"),
                  ("Email the meeting notes to Tan", "mail"), ("What's the news about the APEC meeting?", "news"),
                  ("Find my meeting notes from Monday", "files"), ("Find a good restaurant for a team meeting", "general"),
                  ("Who are the speakers at the conference", "general"), ("What does a cat sound like", "general"),
                  ("Convert 100 USD to SGD", "general"), ("the price of 2 kg of mangoes", "general"),
                  ("Write an email to Tan about the 3pm meeting", "mail"), ("Remind me to email Sarah at 5", "reminder"),
                  ("Rename my resume file to resume-2026.pdf", "files"), ("Write a poem about meetings", "write"),
                  ("Open bbc.com/news", "site"), ("Is 2027 a leap year", "general")]:
    check(f"word rules keep {ask!r} as {intent.LABEL[want]}", intent.guess_kind(ask) == want, intent.guess_kind(ask))

check("kinds: news stays first (the sorting grammar starts with it), general last, ten kinds",
      intent.KINDS[0] == "news" and intent.KINDS[-1] == "general" and len(intent.KINDS) == 10
      and intent.GRAMMAR.startswith('root ::= "news"') and all(f'"{k}"' in intent.GRAMMAR for k in intent.KINDS))
check("kinds: each has a label, a fixed card line and routes",
      all(k in intent.LABEL and k in intent.WHERE and k in routes.ROUTES for k in intent.KINDS))
no_search = [k for k in ("write", "calendar", "reminder", "maths") if "search the web" in intent.understood_line(k).lower()]
check("card lines: calendar, reminder, maths and writing never say they will search the web", not no_search, no_search)
check("card lines: the new kinds say what happens",
      intent.understood_line("calendar") == "Understood as: Calendar · I will look at your calendar; adding or moving an event waits for your OK"
      and intent.understood_line("reminder") == "Understood as: Reminder · I will set up a reminder; it is saved only when you press Save"
      and intent.understood_line("maths") == "Understood as: Maths · I will work it out with the calculator, with no web search")
check("first routes: calendar to the calendar, reminder to a routine you save, maths to the calculator tool",
      routes.first_route("calendar") == "calendar" and routes.first_route("reminder") == "routine"
      and routes.first_route("maths") == "calculate")
pr = intent.PROMPT
check("model sorter prompt: names the new kinds and says feeds searches and prices are General, summaries Writing (RT-3, RT-1)",
      all(w in pr for w in ("calendar:", "reminder:", "maths:", "'Search the web for RSS feeds' is general",
                            "'How much is a kilo of rice at FairPrice?' is general", "'Summarise stoicism in five bullet points' is write")))
check("model sorter: an answer that is a new kind is taken; nonsense falls back to the word rules",
      intent.sort_ask_how("What's 15% of 240?", lambda *x, **k: "maths") == ("maths", "ai")
      and intent.sort_ask_how("What's 15% of 240?", lambda *x, **k: "?") == ("maths", "words"))
q = open(os.path.join(SRC, "taskdesk", "UnderstoodLine.qml")).read()
check("desk: Change lists every kind (UnderstoodLine.qml)", all(f'["{k}", "{intent.LABEL[k]}"]' in q for k in intent.KINDS))


class FakeTask:
    def __init__(self, text, kind=None, status="running"):
        self.turns = [{"role": "user", "text": text}]
        self.prompt, self.meta, self.status, self.steps = text, {}, status, []
        if kind:
            self.ask_kind = kind

    def step(self, s):
        self.steps.append(s)


for ask, kind in [("What's 15% of 240?", "maths"), ("Am I free on Friday afternoon?", "calendar"),
                  ("Remind me to call Tan tomorrow at 3pm", "reminder"), ("Write a poem about the monsoon", "write")]:
    t = FakeTask(ask)
    ctx = routes.before_chat(None, t, ["c"], None)
    tools = [{"function": {"name": n}} for n in ("web_search", "calculate", "calendar_list", "routine_create")]
    left = [x["function"]["name"] for x in routes.tools_for(t, tools)]
    check(f"routes: a {intent.LABEL[kind]} ask runs with no web search tool and no web-search skill",
          ctx == ["c"] and t.ask_kind == kind and "web_search" not in left and routes.skill_skip(t) == ("web-search",)
          and routes.plan_b_note(t) and "Don't search the web" in routes.plan_b_note(t), (t.ask_kind, left, t.steps))
t = FakeTask("Search the web for how many days until Christmas")
routes.before_chat(None, t, [], None)
check("routes: a maths ask that says search keeps web search", "web_search" in
      [x["function"]["name"] for x in routes.tools_for(t, [{"function": {"name": "web_search"}}])], t.ask_kind)
check("routes: the maths plan-B line names the calculate tool", "calculate tool" in routes.PLAN_B["maths"])

# ================================================================ 2. Check answer lights (RB-3)
import secflow  # noqa: E402


def bar(t):
    return secflow.public(t)


t = FakeTask("give me today's news")
t.meta = {"pol": {"stage": 2}, "think": {"kind": "news", "planned": "simple"}}
check("route bar: before the answered check a task is on Working", bar(t)["stage"] == 4, bar(t))
check("route bar: the check (the model says yes) lights Check answer with its note",
      routes.answered(lambda *x, **k: "yes", "news", "headline", t) is True and bar(t)["stage"] == 5
      and bar(t)["answer_check"] == "yes" and any(n["who"] == "Check answer:" and n["tone"] == "good" for n in bar(t)["notes"]),
      bar(t))
t2 = FakeTask("x")
t2.meta = {"pol": {"stage": 2}, "think": {"kind": "news", "planned": "simple"}}
routes.answered(lambda *x, **k: "no", "news", "unrelated", t2)
check("route bar: a 'no' says the next route is tried", bar(t2)["answer_check"] == "no"
      and any("next route" in n["text"] for n in bar(t2)["notes"]), bar(t2))
t3 = FakeTask("x")
t3.meta = {"pol": {"stage": 2}, "think": {"kind": "news", "planned": "simple"}}
routes.answered(None, "news", "something", t3)
check("route bar: with no model the note says what was found counts", bar(t3)["answer_check"] == "yes"
      and any(n["tone"] == "muted" and "couldn't be asked" in n["text"] for n in bar(t3)["notes"]), bar(t3))
check("route bar: nothing found is no answer and lights nothing", routes.answered(None, "x", "  ", t2) is False)
t.status = "done"
t4 = FakeTask("x", status="done")
t4.meta = {"pol": {"stage": 2}, "think": {"kind": "write", "planned": "simple"}}
check("route bar: a finished task that ran the check shows it done; one that needed none shows it skipped",
      bar(t)["skipped"] == [] and bar(t)["mark"] == "done" and bar(t4)["skipped"] == [5], (bar(t), bar(t4)))
pq = open(os.path.join(SRC, "taskdesk", "PolicyCheck.qml")).read()
check("route bar (desk): a skipped step is drawn as a dash", "function skip(i)" in pq and 'return "–"' in pq)
check("routes.answered still works without a task (older callers)", routes.answered(None, "x", "y") is True)

# ================================================================ 3. aios-bench measures
import bench  # noqa: E402


def fake_proc(root, total_mb, avail_mb, models):
    os.makedirs(root, exist_ok=True)
    with open(os.path.join(root, "meminfo"), "w") as f:
        f.write(f"MemTotal: {total_mb * 1024} kB\nMemFree: 100 kB\nMemAvailable: {avail_mb * 1024} kB\n")
    with open(os.path.join(root, "uptime"), "w") as f:
        f.write("600.0 100.0\n")
    for i, (rss, anon) in enumerate(models):
        d = os.path.join(root, str(40000 + i))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "cmdline"), "wb") as f:
            f.write(b"/opt/aios/llama/bin/llama-server\x00-m\x00model.gguf\x00--port\x007701\x00")
        with open(os.path.join(d, "status"), "w") as f:
            f.write(f"Name: llama-server\nVmRSS: {rss * 1024} kB\nRssAnon: {anon * 1024} kB\nRssShmem: 0 kB\n")


# The v0.8.1 case: 8 GB, 4 GB in use with the model loaded; the model's 5.5 GB resident is mostly its mapped file.
fake_proc(os.path.join(TMP, "proc1"), 7900, 3800, [(5500, 1200)])
bench.PROC = os.path.join(TMP, "proc1")
old_way = (7900 - 3800) - 5500
m = bench.measure_idle()
check(f"idle memory (BN-1): a loaded model no longer makes it negative (the old sum gave {old_way} MB)",
      m["status"] == "ok" and m["value"] == (7900 - 3800) - 1200 and m["value"] > 0 and m.get("estimate")
      and "estimate" in m["detail"], m)
fake_proc(os.path.join(TMP, "proc2"), 7900, 3000, [(4900, 4800)])
bench.PROC = os.path.join(TMP, "proc2")
m = bench.measure_idle()
check("idle memory: a figure that isn't believable is 'model already loaded, not measured', never negative",
      m["status"] == "skipped" and "already loaded" in m["detail"] and "value" not in m, m)
fake_proc(os.path.join(TMP, "proc3"), 7900, 6800, [])
bench.PROC = os.path.join(TMP, "proc3")
m = bench.measure_idle()
check("idle memory: with no model it is total minus available", m["status"] == "ok" and m["value"] == 1100 and not m.get("estimate"), m)
bench.PROC = "/proc"

# boot screen without root (BN-2)
R = os.path.join(TMP, "target")
os.makedirs(os.path.join(R, "boot", "grub"))
with open(os.path.join(R, "boot", "grub", "grub.cfg"), "w") as f:
    f.write("set theme=/boot/grub/themes/svareon/theme.txt\n")
os.chmod(os.path.join(R, "boot", "grub", "grub.cfg"), 0o600)
for d in (TMP, R, os.path.join(R, "boot"), os.path.join(R, "boot", "grub")):
    os.chmod(d, 0o755)
NOBODY = ["setpriv", "--reuid=65534", "--regid=65534", "--clear-groups"] if os.getuid() == 0 and shutil.which("setpriv") else []
helper = os.path.join(SRC, "overlay", "opt", "aios", "bin", "aios-install-boot")
code = ("import sys,json; sys.path.insert(0, %r); import bench; print(json.dumps(bench.measure_bootscreen(%r, root=%r)))"
        % (os.path.join(SRC, "tests", "model-eval"), SRC, R))
rc, out = sh(NOBODY + [sys.executable, "-c", code], cwd="/")
try:
    m = json.loads(out.strip().splitlines()[-1])
except (ValueError, IndexError):
    m = {"raw": out}
check("boot screen (BN-2): as a normal user a root-only grub.cfg is 'needs sudo', not a count of problems",
      m.get("status") == "skipped" and m.get("needs_sudo") and "sudo /opt/aios/bin/aios-bench --only bootscreen" in m.get("detail", ""), m)
rc, out = sh(NOBODY + ["bash", helper, "check", R, "6.8.0-test"], cwd="/", env=dict(os.environ, LSINITRAMFS="false"))
gl = [ln for ln in out.splitlines() if "grub.cfg" in ln or "boot menu" in ln]
check("boot screen: aios-install-boot check says once that the boot menu can only be read as root (not five problems)",
      len([ln for ln in gl if "can only be read as root" in ln]) == 1 and not any("Safe graphics" in ln for ln in out.splitlines()),
      out)
ok_root = os.getuid() == 0
rc, out = sh(["bash", helper, "check", R, "6.8.0-test"], cwd="/", env=dict(os.environ, LSINITRAMFS="false"))
check("boot screen: as root the boot menu is read and its real problems are counted",
      not ok_root or ("can only be read as root" not in out and "Safe graphics entry" in out), out)
# under sudo: results go to the person who ran sudo
nb = pwd.getpwuid(65534)
env = dict(os.environ, SUDO_USER=nb.pw_name)
code = ("import os,sys; sys.path.insert(0, %r); import bench; f=%r; open(f,'w').write('x'); bench.give_to_user(f); "
        "print(bench.user_documents(), os.stat(f).st_uid)") % (os.path.join(SRC, "tests", "model-eval"), os.path.join(TMP, "given.json"))
rc, out = sh([sys.executable, "-c", code], env=env)
check("under sudo the saved result goes to the invoking user's Documents and belongs to them",
      not ok_root or out.split() == [os.path.join(nb.pw_dir, "Documents"), "65534"], out)
rc, out = sh([sys.executable, "-c", code.replace("give_to_user(f)", "give_to_user(f)")], env={k: v for k, v in env.items() if k != "SUDO_USER"})
check("without sudo it is your own Documents", out.split()[0] == os.path.join(os.path.expanduser("~"), "Documents"), out)

# a suite that stops before its RESULT line "couldn't run" (GT-1)
fs = os.path.join(TMP, "fakesrc")
os.makedirs(os.path.join(fs, "tests"))
with open(os.path.join(fs, "tests", "run-guard-test.sh"), "w") as f:
    f.write("#!/bin/bash\necho 'Traceback: FileNotFoundError: /opt/aios/overlay/x'\nexit 1\n")
m = bench.measure_suite("guard", fs, P + 40, 60)
check("bench: a suite that stops before its RESULT line says \"couldn't run\", not failed",
      m["status"] == "not_run" and m["detail"].startswith("couldn't run") and bench.fmt_value(m) == "couldn't run", m)

# ================================================================ 4. the guard suite from an installed layout (GT-1)
gt = open(os.path.join(SRC, "tests", "guard_test.py")).read()
check("guard suite: no file path is built from the overlay folder alone",
      "def shipped(" in gt and not re.search(r'os\.path\.join\(a\.src,\s*"overlay/', gt))
if not a.no_guard:
    IR = os.path.join(TMP, "installed")
    OPT = os.path.join(IR, "opt", "aios")
    os.makedirs(OPT)
    for d in ("aiosd", "tests", "skills", "thunderbird-addon"):
        shutil.copytree(os.path.join(SRC, d), os.path.join(OPT, d), ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(os.path.join(OPT, "keys"))
    shutil.copytree(os.path.join(SRC, "keys", "trusted"), os.path.join(OPT, "keys", "trusted"))
    shutil.copytree(os.path.join(SRC, "overlay", "opt", "aios", "bin"), os.path.join(OPT, "bin"))
    shutil.copy(os.path.join(SRC, "VERSION"), os.path.join(OPT, "VERSION"))
    pol = os.path.join(IR, "usr", "share", "polkit-1", "actions")
    os.makedirs(pol)
    shutil.copy(os.path.join(SRC, "overlay", "usr", "share", "polkit-1", "actions", "org.svareon.guard.policy"), pol)
    check("installed layout: no overlay folder under /opt/aios", not os.path.exists(os.path.join(OPT, "overlay")))
    t0 = time.time()
    rc, out = sh(["bash", os.path.join(OPT, "tests", "run-guard-test.sh")], timeout=int(1500 * SCALE),
                 env=dict(os.environ, AIOS_SRC=OPT, AIOS_TEST_ROOT=IR, AIOS_TEST_PORT=str(P + 60)))
    m = re.findall(r"RESULT (\d+)/(\d+) passed", out)
    check(f"guard suite run from /opt/aios on an installed layout: every attack blocked ({time.time() - t0:.0f} s)",
          rc == 0 and m and m[-1][0] == m[-1][1] and int(m[-1][1]) >= 73,
          (m, [ln for ln in out.splitlines() if ln.startswith("FAIL")][:5], out[-600:]))

# ================================================================ 5. Svareon commands by short name (X7)
ps = os.path.join(SRC, "overlay", "etc", "profile.d", "svareon-path.sh")
rc, out = sh(["sh", "-c", f". {ps}; . {ps}; echo \"$PATH\""], env={"PATH": "/usr/local/bin:/usr/bin:/bin"})
check("profile.d: /opt/aios/bin goes at the end of PATH, once, so no system command is shadowed",
      out.strip() == "/usr/local/bin:/usr/bin:/bin:/opt/aios/bin", out)
check("profile.d: readable by everyone, not executable (sourced by /etc/profile)", (os.stat(ps).st_mode & 0o777) == 0o644)
rcf = open(os.path.join(SRC, "overlay", "etc", "aios", "term", "bashrc")).read()
foot = open(os.path.join(SRC, "overlay", "etc", "skel-aios", ".config", "foot", "foot.ini")).read()
check("Svareon Terminal: foot starts aios-term, whose bash start-up file adds the same PATH",
      "shell=/opt/aios/bin/aios-term" in foot and ". /etc/profile.d/svareon-path.sh" in rcf)
binp = os.path.join(SRC, "overlay", "opt", "aios", "bin")
std = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
clash = [n for n in os.listdir(binp) if shutil.which(n, path=std)]
check("no Svareon command has the name of a system command here", not clash, clash)
check("the sandbox's own PATH is unchanged (the AI doesn't get short names)",
      "/opt/aios" not in open(os.path.join(SRC, "aiosd", "sandbox.py")).read().split('"PATH",', 1)[1][:80])
for n in ("aios-scorecard", "aios-bench", "aios-model-eval"):
    check(f"{n} is executable in the overlay", os.access(os.path.join(binp, n), os.X_OK))

# ================================================================ 6. aios-scorecard against the stand-in model (A1)
SYS = os.path.join(TMP, "sys")
HOME = os.path.join(TMP, "home")
os.makedirs(SYS)
os.makedirs(HOME)
gg = os.path.join(SYS, "Qwen_Qwen3.5-4B-evalgood-tps40-Q4_K_M.gguf")
with open(gg, "wb") as f:
    f.write(b"GGUF" + b"\0" * 2000)
SC = os.path.join(SRC, "tests", "model-eval", "scorecard.py")
senv = {"PATH": "/usr/bin:/bin", "HOME": HOME, "AIOS_SRC": SRC, "AIOS_LLAMA_BIN": os.path.join(SRC, "tests", "fake_llama.py"),
        "AIOS_SYSTEM_MODELS": SYS, "AIOS_DATA_DISK": os.path.join(TMP, "nodisk"), "AIOS_IMPORT_DIR": os.path.join(TMP, "noimport"),
        "AIOS_TEST_MODE": "1", "AIOS_TEST_TIMEOUT_SCALE": str(SCALE)}
rc, out = sh([sys.executable, SC, "--port", str(P + 30)], env=senv, timeout=120)
check("scorecard: with no model loaded it says to load one (exit 2) and saves nothing",
      rc == 2 and "Load a model in Svareon first" in out and not os.path.isdir(os.path.join(HOME, "Documents")), out)
fl = subprocess.Popen([sys.executable, os.path.join(SRC, "tests", "fake_llama.py"), "--port", str(P + 30), "-m", gg],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
try:
    for _ in range(int(40 * SCALE)):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{P + 30}/health", timeout=2)
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.25)
    t0 = time.time()
    rc, out = sh([sys.executable, SC, "--port", str(P + 30), "--quick", "--label", "t1"],
                 env=dict(senv, AIOS_LLAMA_PORT=str(P + 30)), timeout=int(1200 * SCALE))
    docs = os.path.join(HOME, "Documents")
    files = sorted(os.listdir(docs)) if os.path.isdir(docs) else []
    js = [f for f in files if f.startswith("svareon-scorecard-t1-") and f.endswith(".json")]
    tx = [f for f in files if f.startswith("svareon-scorecard-t1-") and f.endswith(".txt")]
    d = json.load(open(os.path.join(docs, js[0]))) if js else {}
    s = d.get("scores", {})
    check(f"scorecard --quick: runs and saves one JSON and one text summary in ~/Documents ({time.time() - t0:.0f} s)",
          rc == 0 and len(js) == 1 and len(tx) == 1 and d.get("tool") == "aios-scorecard", (files, out[-1500:]))
    check("scorecard: the model test set ran (20 of 20 with the good stand-in)",
          s.get("model_eval", {}).get("status") == "ok" and s["model_eval"].get("total", 0) >= 20
          and s["model_eval"]["right"] == s["model_eval"]["total"], s.get("model_eval"))
    rt = s.get("routing", {})
    check("scorecard: routing ran all three sets with the model and with the word rules alone",
          set(rt.get("model", {}).get("sets", {})) == {"main", "reworded", "everyday"}
          and rt.get("words", {}).get("total") == 116, rt.get("model", {}).get("status"))
    n_rules = sum(1 for x in SETS["main"] + SETS["reworded"] + SETS["everyday"] if not intent.quick_kind(x["ask"]))
    check(f"scorecard: with a model that can't sort, each ask it should have sorted counts as sorted by the word rules "
          f"({n_rules}; a named site needs no model), never hidden",
          rt.get("model", {}).get("fell_back") == n_rules, rt.get("model", {}).get("fell_back"))
    ms = s.get("bench", {}).get("measures", {})
    check("scorecard: task success, speed and memory from aios-bench --running",
          ms.get("task_success", {}).get("value") == 7 and ms.get("gen_tps", {}).get("status") == "ok"
          and "idle_ram_mb" in ms, list(ms))
    txt = open(os.path.join(docs, tx[0])).read() if tx else ""
    check("scorecard: the summary sets each score beside the v0.8.1 baseline",
          "v0.8.1 baseline" in txt and "Routing, the model sorting" in txt and "|  30/31" in txt and "|  20/20" in txt, txt)
    check("scorecard: the guard suite is left out of --quick and says so", "guard" in d.get("skipped", []), d.get("skipped"))
    check("scorecard: the JSON holds no user or host name", os.uname().nodename not in json.dumps(d), "")
finally:
    os.killpg(fl.pid, signal.SIGTERM)
    fl.wait(timeout=10)

# ================================================================ 7. the running service: card lines (A10)
if a.base:
    def call(method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(a.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "X-AIOS-Token": TOKEN})
        try:
            with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            return {"_code": e.code, **json.loads(e.read() or b"{}")}

    k = call("GET", "/api/think/kinds").get("kinds", [])
    check("service: Change offers all ten kinds with their fixed lines", [x["kind"] for x in k] == list(intent.KINDS)
          and all(x["line"] == intent.understood_line(x["kind"]) for x in k), k)
    for ask, kind in [("What's 15% of 240?", "maths"), ("Give me 5 bullet points summarising stoicism", "write"),
                      ("What's on my calendar tomorrow?", "calendar")]:
        tid = call("POST", "/api/tasks", {"prompt": ask}).get("id")
        th = {}
        t0 = time.time()
        while time.time() - t0 < 60 * SCALE:
            th = (call("GET", f"/api/tasks/{tid}") or {}).get("think") or {}
            if th.get("kind"):
                break
            time.sleep(0.3)
        check(f"service: {ask!r} shows 'Understood as: {intent.LABEL[kind]}', never a web search (plain reminders are read before the model)",
              th.get("kind") == kind and th.get("understood") == intent.understood_line(kind)
              and "search the web" not in th.get("understood", ""), th)
        call("POST", f"/api/tasks/{tid}/stop", {})

shutil.rmtree(TMP, ignore_errors=True)
print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
