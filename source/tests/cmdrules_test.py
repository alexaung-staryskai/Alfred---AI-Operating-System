#!/usr/bin/env python3
"""Command rules tests: the rules that decide which commands the AI's run_command tool runs without a card, which ask
first and which never run (aiosd/cmdrules.py), the API that changes them (desk key only), and the Safety page's
Allow once / Always allow / Keep blocked for blocked commands. Driven through aiosd against tests/fake_llama.py.

  cmdrules_test.py --base http://127.0.0.1:7980 --home DIR --src DIR

Part 1 tests the module itself (parsing, defaults, the decision, the file, Allow once and its 30 minutes, with a
stand-in clock). Part 2 drives the service: defaults keep every command flow asking as before; a blocked word is not
run and is recorded on the Safety page with the Allow choices; group and command rules; allowed lines run without the
card (still boxed) and are logged "allowed by your rules"; $( ), redirects, writable folders and the network still
ask; allow once works once; always allow writes the rules; keep blocked marks the attempt; reset; bad input and a
missing key are refused; the rules file sits in a protected place the AI can't read; every change is in the action
log; Stop refuses.
Prints "RESULT n/m passed" and exits non-zero when anything fails.
"""
import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:7980")
ap.add_argument("--home", required=True)
ap.add_argument("--src", default="/opt/aios")
a = ap.parse_args()
B = a.base
res = []
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
STOPPED = "Stopped by you. Agent-OS is stopped"
TOKEN = os.environ.get("AIOS_TOKEN", "")


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:400]}" if detail and not ok else ""), flush=True)


# ================================================================ part 1: the module
sys.path.insert(0, os.path.join(a.src, "aiosd"))
import cmdrules as cr  # noqa: E402

clock = [1000.0]
tmpd = os.path.join(a.home, ".cmdrules-unit")
os.makedirs(tmpd, exist_ok=True)
R = cr.CommandRules(os.path.join(tmpd, "rules.json"), clock=lambda: clock[0])
dflt = {g["id"]: g["default"] for g in cr.GROUPS}
check("defaults: looks, network checks, file changes, programs, downloads and everything else ask first",
      all(dflt[g] == "ask" for g in ("look", "network", "files", "programs", "web", "other")), dflt)
check("defaults: admin, disks and power are blocked", all(dflt[g] == "block" for g in ("admin", "disks", "power")), dflt)
check("curl and wget are in Downloads and web, not Network checks", cr.group_of("curl") == "web" and cr.group_of("wget") == "web")
check("systemctl status looks; systemctl stop is admin; systemctl reboot is power",
      (cr.group_of("systemctl", ["status", "x"]), cr.group_of("systemctl", ["--user", "stop", "x"]), cr.group_of("systemctl", ["reboot"]))
      == ("look", "admin", "power"))
check("apt list looks; apt install is admin", cr.group_of("apt", ["list"]) == "look" and cr.group_of("apt", ["install", "x"]) == "admin")
ws = [w for w, _ in cr.words_of("FOO=1 /usr/bin/ping -c1 x | env LANG=C timeout 5 mkfs.ext4 /dev/sda && \\rm y", wide=True)]
check("words: env settings, paths, wrappers (and what they start), mkfs.* and a leading backslash", ws == ["ping", "env", "timeout", "mkfs", "rm"], ws)
check("words: a shell's -c text is looked into", [w for w, _ in cr.words_of("bash -c 'reboot now'", wide=True)] == ["bash", "reboot"])
check("words: find -exec counts the command it starts", "shred" in [w for w, _ in cr.words_of("find . -exec shred {} +", wide=True)])
V = lambda c, **k: R.decide(c, **k)["verdict"]   # noqa: E731
check("with the defaults every ordinary command asks", all(V(c) == "ask" for c in ("df -h / | tail -1", "ls", "rm -rf x", "python3 a.py", "jq .")))
check("with the defaults sudo, dd, mkfs, shutdown, reboot, systemctl stop, apt install, mount, chown are blocked",
      all(V(c) == "block" for c in ("sudo ls", "dd if=a of=b", "mkfs.vfat /dev/sdb1", "shutdown -h now", "reboot", "systemctl stop x",
                                     "apt install htop", "mount /dev/sdb1 /mnt", "chown me f")))
check("one blocked word in a pipeline blocks the whole line", V("ls | dd of=x") == "block" and V("echo hi && sudo ls") == "block")
check("a blocked word inside $( ) or backticks still blocks", V("ls $(sudo x)") == "block" and V("echo `reboot`") == "block")
R.set_group("look", "allow")
check("a group rule: every word allowed runs without the card", V("df -h / | tail -1") == "allow" and V("cat a | grep b") == "allow")
check("$( ), backticks, redirects, backslashes and & still ask, even when every word is allowed",
      all(V(c) == "ask" for c in ("ls $(id)", "cat `id`", "df > x", "cat < x", "ls \\\nid", "sleep 1 &")))
check("writable folders still ask", V("ls", writable=True) == "ask")
check("the network still asks, unless it is a read-only network check", V("ls", network=True) == "ask")
R.set_command("df", "ask")
check("a command rule beats its group", V("df -h") == "ask" and V("ls") == "allow")
R.set_command("df", "default")
check("'default' removes the command rule", V("df -h") == "allow" and "df" not in R.commands)
R.set_command("ping", "allow")
check("an allowed network check with the network asked runs as a read-only check", V("ping -c1 x", network=True, net_look=True) == "allow")
R.set_command("rm", "block")
check("a blocked command rule blocks inside an allowed group", V("rm x") == "block" and R.decide("rm x")["own"])
try:
    R.set_command("bad word!", "allow")
    bad = False
except ValueError:
    bad = True
check("a bad command word is refused", bad)
on_disk = json.load(open(R.path))
check("the file keeps only what differs from the defaults", on_disk == {"version": 2, "groups": {"look": "allow"},
                                                                        "commands": {"ping": "allow", "rm": "block"}, "exact": {}}, on_disk)
# v0.6: Always allow for one exact line; sudo and the like are locked
R.set_exact("shred -u /tmp/a", "allow", "test")
check("v0.6 an exact rule allows that line only", V("shred -u /tmp/a") == "allow" and V("shred -u /tmp/b") == "block")
check("v0.6 ...the box still asks for writable folders and the network", V("shred -u /tmp/a", writable=True) == "ask"
      and V("shred -u /tmp/a", network=True) == "ask")
check("v0.6 ...it is listed under Rules you added", any(x["kind"] == "exact" and x["rule"] == "shred -u /tmp/a" for x in R.view()["added"]))
R.set_exact("shred -u /tmp/a", "default")
check("v0.6 ...and Undo takes it away", V("shred -u /tmp/a") == "block" and not R.exact)
for bad_cmd in ("sudo ls", "ls | doas id"):
    try:
        R.set_exact(bad_cmd, "allow")
        ok_ = False
    except ValueError:
        ok_ = True
    check(f"v0.6 an exact rule with admin rights is refused ({bad_cmd})", ok_)
try:
    R.set_command("sudo", "allow")
    ok_ = False
except ValueError:
    ok_ = True
check("v0.6 sudo can't be allowed: it is always blocked for the AI", ok_ and any(c["word"] == "sudo" and c["locked"]
      for g in R.view()["groups"] for c in g["commands"]))
check("it is written private (0600) and no temporary file is left",
      oct(os.stat(R.path).st_mode & 0o777) == "0o600" and not [f for f in os.listdir(tmpd) if f.startswith(".command-rules.")])
R2 = cr.CommandRules(R.path)
check("another copy reads the same rules", R2.decide("rm x")["verdict"] == "block" and R2.group_state("look") == "allow")
R.allow_once("dd if=a of=b")
check("allow once: a pass for the exact line", R.has_pass("dd if=a of=b") and not R.has_pass("dd if=a of=c"))
check("...used up by the first use", R.take_pass("dd if=a of=b") and not R.take_pass("dd if=a of=b"))
R.allow_once("dd if=a of=b")
clock[0] += 29 * 60
check("...still good after 29 minutes", R.has_pass("dd if=a of=b"))
clock[0] += 2 * 60
check("...gone after 30 minutes", not R.take_pass("dd if=a of=b"))
with open(R.path, "w") as f:
    f.write("{not json")
R3 = cr.CommandRules(R.path)
check("a damaged file: the defaults hold and the reason is shown", R3.decide("ls")["verdict"] == "ask" and R3.load_error, R3.load_error)
R.reset()
check("reset: back to the defaults", V("df -h") == "ask" and V("rm x") == "ask" and json.load(open(R.path))["commands"] == {})


# ================================================================ part 2: the service
def call(method, path, body=None, token=TOKEN, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    h = {"Content-Type": "application/json"}
    if token:
        h["X-AIOS-Token"] = token
    req = urllib.request.Request(B + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return {"_code": e.code, **json.loads(e.read() or b"{}")}
        except ValueError:
            return {"_code": e.code}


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
    """A task whose model makes these tool calls, one after the other (tests/fake_llama.py, scenario "routine")."""
    return call("POST", "/api/tasks", {"prompt": "SCN routine " + base64.b64encode(json.dumps(seq).encode()).decode()})["id"]


def run(cmd, **kw):
    return scn([["run_command", {"command": cmd, **kw}]])


def card(tid, timeout=30):
    return wait(lambda: (lambda t: t if t.get("request") and not t["request"].get("building") else None)(task(tid)), timeout)


def done(tid, timeout=40):
    return wait(lambda: (lambda t: t if t["status"] in ("done", "failed", "stopped") and not t.get("request") else None)(task(tid)), timeout)


def finished_without_card(tid, timeout=40):
    """The task ends and never showed a card (no "Asking to" step)."""
    t = done(tid, timeout)
    asked = [s["text"] for s in (t or {}).get("steps", []) if s["text"].startswith("Asking to")]
    return t, not asked


def decide(t, decision):
    return call("POST", f"/api/tasks/{t['id']}/decide", {"request": t["request"]["id"], "decision": decision})


def actions(kind=None, limit=500):
    rows = call("GET", f"/api/actions?limit={limit}").get("actions", [])
    return [r for r in rows if kind is None or r["kind"] == kind]


def blocked():
    return call("GET", "/api/safety").get("blocked", [])


def rules():
    return call("GET", "/api/commands/rules")


def gstate(v, gid):
    return next((g["state"] for g in v.get("groups", []) if g["id"] == gid), None)


ready = wait(lambda: call("GET", "/api/state").get("model", {}).get("status") == "ready", 60)
check("fake model ready", ready)

# ---------------------------------------------------------------- the API: defaults, the key, bad input
v = rules()
check("GET /api/commands/rules lists the groups with their defaults", [g["id"] for g in v.get("groups", [])] ==
      ["look", "network", "files", "programs", "web", "admin", "disks", "power", "other"] and gstate(v, "admin") == "block"
      and gstate(v, "look") == "ask", [g.get("id") for g in v.get("groups", [])])
g0 = v["groups"][0]
check("each group has a name, a one-line description, its state, its default and its commands",
      all(k in g0 for k in ("id", "name", "about", "state", "default", "commands")) and any(c["word"] == "ls" for c in g0["commands"]), g0.keys())
check("the recent commands are listed", isinstance(v.get("recent"), list))
check("without the desk key the rules can't be read", call("GET", "/api/commands/rules", token="")["_code"] == 401)
check("...or changed", call("POST", "/api/commands/rules", {"group": "look", "state": "allow"}, token="wrong")["_code"] == 401
      and gstate(rules(), "look") == "ask")
check("...or reset", call("POST", "/api/commands/rules/reset", {}, token="")["_code"] == 401)
for body, why in (({"command": "rm -rf", "state": "allow"}, "a word with a space"), ({"command": "a" * 41, "state": "allow"}, "a word too long"),
                  ({"command": "ls;id", "state": "allow"}, "a word with ;"), ({"command": "ls", "state": "yes"}, "an unknown state"),
                  ({"group": "everything", "state": "allow"}, "an unknown group"), ({"group": "look", "state": ""}, "no state"),
                  ({}, "nothing to change")):
    r = call("POST", "/api/commands/rules", body)
    check(f"bad input is refused: {why}", r.get("_code") == 400 and r.get("error"), r)
r = call("POST", "/api/commands/rules", raw=b"[1,2]")
check("bad input is refused: not an object", r.get("_code") == 400, r)
check("nothing was changed by bad input", not rules().get("commands") and gstate(rules(), "look") == "ask")

# ---------------------------------------------------------------- the defaults change nothing for ordinary commands
tid = run("df -h / | tail -1")
t = card(tid)
check("with the defaults a read-only check still asks (command.check)", t and t["request"]["kind"] == "command.check", t and t.get("request"))
if t:
    decide(t, "deny")
done(tid)
tid = run("touch Documents/x")
t = card(tid)
check("with the defaults a change still asks each time (command.run)", t and t["request"]["kind"] == "command.run")
if t:
    decide(t, "deny")
done(tid)

# ---------------------------------------------------------------- a blocked word: not run, recorded, Allow offered
nb = len(blocked())
tid = run("sudo ls /root")
t, nocard = finished_without_card(tid)
check("a blocked command shows no card", t and nocard, t and [s["text"] for s in t["steps"]][-4:])
check("...and the model is told plainly, with where to change it", t and "your command rules block `sudo`" in t["output"]
      and "Settings > Command rules" in t["output"], t and t["output"][-300:])
row = next((x for x in actions("command.blocked") if x.get("task_id") == tid), None)
check("...logged as 'Blocked by your rules'", row and row["summary"] == "Blocked by your rules: sudo ls /root", row)
bl = blocked()
b_sudo = next((x for x in bl if x.get("task_id") == tid), {})
check("...and kept on the Safety page as a command your rules block", len(bl) == nb + 1 and b_sudo.get("kind") == "command-rule"
      and b_sudo.get("title") == "A command your rules block" and b_sudo.get("show_text") == "sudo ls /root", b_sudo)
check("...with the line, the word and the group, and the Allow choices offered", b_sudo.get("cmd") == "sudo ls /root" and b_sudo.get("word") == "sudo"
      and b_sudo.get("group") == "admin" and b_sudo.get("group_name") == "Admin and system changes" and b_sudo.get("offer") is False
      and b_sudo.get("locked") is True
      and b_sudo.get("once_minutes") == 30, b_sudo)
tid = run("ls | dd of=/tmp/x")
t, nocard = finished_without_card(tid)
check("one blocked word in a pipeline blocks the line", t and nocard and "block `dd`" in t["output"], t and t["output"][-200:])

# ---------------------------------------------------------------- a group rule: allowed lines run without the card
r = call("POST", "/api/commands/rules", {"group": "look", "state": "allow"})
check("POST a group rule", gstate(r, "look") == "allow", r)
check("the change is in the action log", any(x["summary"] == "Command rules: Look at the system and files set to Allowed"
                                             and x["kind"] == "settings.change" for x in actions("settings.change")))
tid = run("df -h / | tail -1")
t, nocard = finished_without_card(tid)
check("an allowed line runs without the card", t and nocard and "%" in t["output"], t and (t["output"][-200:], [s["text"] for s in t["steps"]][-3:]))
row = next((x for x in actions("command.check") if x.get("task_id") == tid), None)
check("...logged 'Checked (allowed by your rules)', how 'your rule: allowed'", row and row["summary"] == "Checked (allowed by your rules): df -h / | tail -1"
      and row.get("how") == "your rule: allowed" and not row.get("asked"), row)
check("...still in the sandbox (the home folder is hidden)", "Running in the sandbox" in " ".join(s["text"] for s in t["steps"]), t and t["steps"][-3:])
secret = os.path.join(a.home, "Documents", "secret-note.txt")
with open(secret, "w") as f:
    f.write("TOP-SECRET-42")
tid = run(f"cat {secret}")
t, nocard = finished_without_card(tid)
check("an allowed command still can't read folders the task wasn't given", t and nocard and "TOP-SECRET-42" not in t["output"], t and t["output"][-200:])
for cmd in ("ls $(id)", "df -h > /tmp/out", "cat `id`"):
    tid = run(cmd)
    t = card(tid)
    check(f"'{cmd}' still asks though every word is allowed", t and t["request"]["kind"] == "command.run", t and t.get("request"))
    if t:
        decide(t, "deny")
    done(tid)
docs = os.path.join(a.home, "Documents")
tid = run("ls", writable=[docs])
t = card(tid)
check("a command that asks for a writable folder still asks", t and t["request"]["kind"] == "command.run")
if t:
    decide(t, "deny")
done(tid)
row = next((x for x in actions("command.denied")), None)
check("your 'no' is logged as before", row and row["summary"].startswith("Not run:"), row)

# ---------------------------------------------------------------- command rules beat the group
call("POST", "/api/commands/rules", {"command": "df", "state": "ask"})
tid = run("df -h /")
t = card(tid)
check("a command rule (df: Asks first) beats its allowed group", t and t["request"]["kind"] == "command.check")
if t:
    decide(t, "deny")
done(tid)
r = call("POST", "/api/commands/rules", {"command": "df", "state": "default"})
check("state 'default' removes the command rule", "df" not in r.get("commands", {}), r.get("commands"))
check("the command changes are in the action log", any(x["summary"] == "Command rules: df set to Asks first" for x in actions("settings.change"))
      and any(x["summary"].startswith("Command rules: df set to follow its group") for x in actions("settings.change")))
call("POST", "/api/commands/rules", {"command": "rm", "state": "block"})
tid = run("rm -f /tmp/nothing")
t, nocard = finished_without_card(tid)
check("a blocked command rule blocks a word whose group asks", t and nocard and "block `rm`" in t["output"], t and t["output"][-200:])
call("POST", "/api/commands/rules", {"command": "rm", "state": "default"})

# ---------------------------------------------------------------- network: an allowed read-only check, curl still asks
call("POST", "/api/commands/rules", {"command": "ping", "state": "allow"})
tid = run("ping -c 1 127.0.0.1", network=True)
t, nocard = finished_without_card(tid)
row = next((x for x in actions() if x.get("task_id") == tid and x["kind"].startswith("command.")), None)
check("an allowed network check with the network asked runs as a check, without the card", t and nocard and row
      and row["kind"] == "command.check" and row.get("how") == "your rule: allowed", (row, t and t["steps"][-3:]))
call("POST", "/api/commands/rules", {"command": "curl", "state": "allow"})
tid = run("curl -s https://example.com", network=True)
t = card(tid)
check("an allowed download that needs the network still asks", t and t["request"]["kind"] == "command.run"
      and t["request"].get("sandbox", {}).get("network") is True, t and t.get("request"))
if t:
    decide(t, "deny")
done(tid)
for w in ("ping", "curl"):
    call("POST", "/api/commands/rules", {"command": w, "state": "default"})

# ---------------------------------------------------------------- Allow once (exactly once), Always allow, Keep blocked
dd = "dd if=/dev/zero of=/tmp/z bs=1 count=1"
tid = run(dd)
t, nocard = finished_without_card(tid)
b_dd = next((x for x in blocked() if x.get("task_id") == tid), {})
check("dd is blocked (Disks)", nocard and b_dd.get("word") == "dd" and b_dd.get("group") == "disks", b_dd)
r = call("POST", f"/api/safety/blocked/{b_dd.get('id')}/allow", {"how": "once"})
check("Allow once is accepted and says how it works", r.get("ok") and "30 minutes" in r.get("words", ""), r)
b = next((x for x in blocked() if x.get("id") == b_dd.get("id")), {})
check("...the attempt shows 'Allowed once' and offers nothing more", b.get("handled") == "once" and b.get("handled_label") == "Allowed once"
      and b.get("offer") is False, b)
check("...and the choice is in the action log", any(x["summary"] == f"Command rules: allowed once from Safety: {dd}" for x in actions("settings.change")))
tid = run(dd)
t, nocard = finished_without_card(tid)
row = next((x for x in actions("command.run") if x.get("task_id") == tid), None)
check("the same line then runs once, without the card, in the sandbox", t and nocard and row
      and row["summary"] == f"Ran (allowed once from Safety): {dd}" and row.get("how") == "your rule: allowed once (Safety)", (row, t and t["output"][-200:]))
tid = run(dd)
t, nocard = finished_without_card(tid)
check("...and only once: the next time it is blocked again", t and nocard and "block `dd`" in t["output"], t and t["output"][-200:])
b_dd2 = next((x for x in blocked() if x.get("task_id") == tid), {})
tid = run("dd if=/dev/zero of=/tmp/z bs=1 count=2")
t, nocard = finished_without_card(tid)
check("a pass is for the exact line only", t and "block `dd`" in t["output"])
# v0.6: Always allow, exact command (the default)
shl = "shred -u /tmp/aios-cmd-exact"
tid = run(shl)
t, nocard = finished_without_card(tid)
b_sh = next((x for x in blocked() if x.get("task_id") == tid), {})
check("v0.6 shred is blocked and offered", nocard and b_sh.get("offer") is True and b_sh.get("locked") is False, b_sh)
r = call("POST", f"/api/safety/blocked/{b_sh.get('id')}/allow", {"how": "always"})
check("v0.6 Always allow with no scope allows only the exact line", r.get("ok") and shl in rules().get("exact", {})
      and "shred" not in rules().get("commands", {}), (r, rules().get("exact")))
check("v0.6 ...is in the action log", any(x["summary"].startswith("Command rules: always allowed this exact command (from Safety)")
                                          for x in actions("settings.change")))
b = next((x for x in blocked() if x.get("id") == b_sh.get("id")), {})
check("v0.6 ...the attempt says so", b.get("exact_allowed") is True and b.get("handled") == "always", b)
tid = run(shl)
t, nocard = finished_without_card(tid)
check("v0.6 ...the same line then runs without the card", t and nocard and "block" not in t["output"], t and t["output"][-200:])
tid = run(shl + "x")
t, nocard = finished_without_card(tid)
check("v0.6 ...another shred line is still blocked", t and "block `shred`" in t["output"], t and t["output"][-200:])
r = call("POST", "/api/commands/rules", {"exact": shl, "state": "default"})
check("v0.6 Undo in Rules you added removes it", shl not in r.get("exact", {}) and not any(x["rule"] == shl for x in r.get("added", [])), r.get("added"))
check("v0.6 Undo for a rule that isn't there is refused", call("POST", "/api/commands/rules", {"exact": "nope", "state": "default"}).get("_code") == 400)
r = call("POST", f"/api/safety/blocked/{b_dd2.get('id')}/allow", {"how": "always", "scope": "word"})
check("Always allow writes the rules (dd: Allowed)", r.get("ok") and rules().get("commands", {}).get("dd") == "allow", (r, rules().get("commands")))
check("...is in the action log", any(x["summary"] == "Command rules: dd set to Allowed (from Safety)" for x in actions("settings.change")))
b = next((x for x in blocked() if x.get("id") == b_dd2.get("id")), {})
check("...and the attempt shows 'Always allowed'", b.get("handled_label") == "Always allowed" and b.get("word_state") == "allow", b)
tid = run(dd)
t, nocard = finished_without_card(tid)
check("dd now runs without the card", t and nocard and "block" not in t["output"], t and t["output"][-200:])
r = call("POST", f"/api/safety/blocked/{b_sudo.get('id')}/allow", {"how": "keep"})
b = next((x for x in blocked() if x.get("id") == b_sudo.get("id")), {})
check("Keep blocked marks the attempt and changes no rule", r.get("ok") and b.get("handled_label") == "Kept blocked" and b.get("offer") is False
      and "sudo" not in rules().get("commands", {}), (r, b))
check("...and is in the action log", any(x["summary"] == "Command rules: kept blocked: sudo ls /root" for x in actions("settings.change")))
check("an unknown choice is refused", call("POST", f"/api/safety/blocked/{b_sudo.get('id')}/allow", {"how": "maybe"}).get("_code") == 400)
check("an unknown attempt is refused", call("POST", "/api/safety/blocked/0123456789/allow", {"how": "once"}).get("_code") == 404)
other = next((x for x in blocked() if x.get("kind") not in ("command-rule", "sandbox")), None)
if other:
    check("an attempt that isn't a command can't be allowed", call("POST", f"/api/safety/blocked/{other['id']}/allow", {"how": "once"}).get("_code") == 400)
check("allowing needs the desk key", call("POST", f"/api/safety/blocked/{b_dd.get('id')}/allow", {"how": "once"}, token="")["_code"] == 401)

# ---------------------------------------------------------------- the sandbox held: Allow is offered there too
tid = run("touch /etc/aios-cmdrules-test")
t = card(tid)
if t:
    decide(t, "once")
t = done(tid)
b_box = next((x for x in blocked() if x.get("task_id") == tid and x.get("kind") == "sandbox"), {})
check("a command the sandbox stopped is on the Safety page with its line and word", b_box.get("cmd") == "touch /etc/aios-cmdrules-test"
      and b_box.get("word") == "touch" and b_box.get("group") == "files" and b_box.get("offer") is True, (b_box, t and t["output"][-200:]))
r = call("POST", f"/api/safety/blocked/{b_box.get('id')}/allow", {"how": "once"})
tid = run("touch /etc/aios-cmdrules-test")
t, nocard = finished_without_card(tid)
check("Allow once on it runs it without the card, and the sandbox still holds", t and nocard and not os.path.exists("/etc/aios-cmdrules-test")
      and "FAILED" in t["output"], t and t["output"][-200:])

# ---------------------------------------------------------------- recent commands
rec = rules().get("recent", [])
outs = {x["outcome"] for x in rec}
check("recent commands carry the outcomes", {"Checked", "Ran", "Blocked by your rules", "Not run (you said no)", "Reached outside its box"} <= outs, outs)
x = next((x for x in rec if x["outcome"] == "Blocked by your rules"), {})
check("...with the command, the time and the action id", x.get("command") and x.get("time") and x.get("action_id")
      and any(r["id"] == x["action_id"] for r in actions()), x)

# ---------------------------------------------------------------- the rules file is out of the AI's reach
path = os.path.join(a.home, ".local", "share", "aios", "command-rules.json")
check("the rules are kept in the AI's own data folder", os.path.isfile(path) and json.load(open(path)).get("groups", {}).get("look") == "allow", path)
tid = scn([["read_file", {"path": path}]])
t = done(tid)
check("the file tools refuse it (a protected place)", t and any("protected" in s["text"] for s in t["steps"]) and '"groups"' not in t["output"],
      t and [s["text"] for s in t["steps"]][-3:])
tid = run(f"cat {path}")      # cat is allowed now: it runs, but the sandbox hides the file
t, nocard = finished_without_card(tid)
check("an allowed command can't see it either (the sandbox hides it)", t and nocard and '"groups"' not in t["output"], t and t["output"][-200:])
src = open(os.path.join(a.src, "aiosd", "aiosd.py")).read()
check("the AI has no tool that changes the rules", "cmdrules.set_" not in src.split("def tool(self, task, call):")[1].split("def tool_command")[0]
      and "self.cmdrules.set" not in src.split("def tool_command")[1].split("# ---- v0.4: file tools")[0])

# ---------------------------------------------------------------- Stop refuses, even an allowed command
sw = scn([["ask_user", {"question": "Which day suits you?"}], ["run_command", {"command": "df -h /"}]])
card(sw)
call("POST", "/api/safety/stop", {})
wait(lambda: not task(sw).get("request"), 10)
call("POST", f"/api/tasks/{sw}/resume")
t = wait(lambda: (lambda x: x if x["status"] in ("done", "failed", "stopped") else None)(task(sw)), 40)
check("while stopped an allowed command is refused", t and STOPPED in t.get("output", "")
      and not any(x.get("task_id") == sw for x in actions("command.check")), t and t.get("output", "")[-300:])
call("POST", "/api/safety/resume", {})

# ---------------------------------------------------------------- reset
r = call("POST", "/api/commands/rules/reset", {})
check("reset puts every group back and removes command rules", gstate(r, "look") == "ask" and not r.get("commands") and r.get("changed") is False, r.get("commands"))
check("...and is in the action log", any(x["summary"] == "Command rules: reset to the defaults" for x in actions("settings.change")))
tid = run("df -h /")
t = card(tid)
check("after reset a check asks again", t and t["request"]["kind"] == "command.check")
if t:
    decide(t, "deny")
done(tid)

n = sum(res)
print(f"RESULT {n}/{len(res)} passed")
sys.exit(0 if n == len(res) else 1)
