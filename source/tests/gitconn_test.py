#!/usr/bin/env python3
"""v0.6 Code and git tests: the Code and git page (GitHub, GitLab, your own git server) and the AI's git tools,
driven through aiosd with tests/fake_llama.py (scripted tool calls), tests/fake_githost.py (a stand-in for the
GitHub and GitLab web APIs) and bare repositories in a folder (stand-ins for the git remotes).

  gitconn_test.py --base http://127.0.0.1:7966 --host http://127.0.0.1:7965 --home DIR --remotes DIR

Covers: the defaults (read and copy allowed, own branch, pull requests and workflows ask, main asks or never,
delete never), honest browser sign-in without a sign-in app, tokens checked before they are kept and kept out of
logs, repositories hidden until picked, reading with no card but asking after outside text, copying, pushing only
to ai/ branches behind a card that says main is untouched, nothing pushed on No, pull requests with the signature,
one OK per comment, Never refuses, Stop refuses, git_push on a connected copy asks as a shared-branch push, your
own server (no sign-in means read only), the AI's SSH key, Disconnect keeps the limits and deletes the key.
Prints "RESULT n/m passed" and exits non-zero when anything fails.

Licensed under the Apache License, Version 2.0.
"""
import argparse
import base64
import json
import os
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:7966")
ap.add_argument("--host", default="http://127.0.0.1:7965")
ap.add_argument("--home", required=True)
ap.add_argument("--remotes", required=True)
a = ap.parse_args()
B, GH, HOME, REM = a.base, a.host, a.home, a.remotes
TOKEN = os.environ.get("AIOS_TOKEN", "")
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
DATA = os.path.join(HOME, ".local", "share", "aios")
res = []
DECIDED = set()


def call(method, path, body=None, base=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request((base or B) + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-AIOS-Token": TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
            b = r.read()
            return json.loads(b) if b.strip() else {}
    except urllib.error.HTTPError as e:
        try:
            return {"_code": e.code, **json.loads(e.read() or b"{}")}
        except ValueError:
            return {"_code": e.code}


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:300]}" if detail and not ok else ""), flush=True)


def wait(pred, timeout=40, step=0.2):
    t0 = time.time()
    while time.time() - t0 < timeout * SCALE:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def task(tid):
    return call("GET", f"/api/tasks/{tid}")


def seq(*calls):
    """A task whose model makes these tool calls, one after the other."""
    return call("POST", "/api/tasks", {"prompt": "SCN seq " + base64.b64encode(json.dumps(list(calls)).encode()).decode()})["id"]


def card(tid, timeout=30, kind=None):
    def look():
        t = task(tid)
        r = t.get("request")
        if r and r["id"] not in DECIDED and not r.get("building") and (kind is None or r.get("kind") == kind):
            return r
        if t.get("status") in ("done", "failed", "stopped") and not r:
            return {"_none": True}
        return None
    r = wait(look, timeout)
    return None if (not r or r.get("_none")) else r


def decide(tid, decision, req):
    call("POST", f"/api/tasks/{tid}/decide", {"request": req["id"], "decision": decision})
    DECIDED.add(req["id"])


def settled(tid, timeout=60):
    return wait(lambda: (lambda t: t if t["status"] in ("done", "failed", "stopped") and not t.get("request") else None)(task(tid)), timeout)


def out(tid):
    return (settled(tid) or {}).get("output", "")


def host(h):
    return next(x for x in call("GET", "/api/git")["hosts"] if x["id"] == h)


def perm(h, p):
    return next((x for x in host(h)["perms"] if x["id"] == p), None)


def hostlog(part="", method=None):
    rows = call("GET", "/_log", base=GH).get("requests", [])
    return [r for r in rows if part in r["path"] and (method is None or r["method"] == method)]


def actions(kind=None):
    rows = call("GET", "/api/actions?limit=400").get("actions", [])
    return [r for r in rows if kind is None or r["kind"] == kind]


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def bare_heads(path):
    r = git("--git-dir", path, "for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads")
    return dict(line.split() for line in r.stdout.splitlines() if line.strip())


# ---- the bare repositories (stand-ins for github.com and your own server)
GH_REPO = os.path.join(REM, "github.com", "alex-test", "agent-os.git")
OWN_REPO = os.path.join(REM, "git.example.com", "team", "notes.git")
seed = os.path.join(REM, "_seed")
os.makedirs(seed, exist_ok=True)
git("init", "-q", "-b", "main", seed)
open(os.path.join(seed, "README.md"), "w").write("# agent-os\n")
git("-c", "user.name=t", "-c", "user.email=t@example.com", "add", "-A", cwd=seed)
git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "First", cwd=seed)
for dest in (GH_REPO, OWN_REPO):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    git("clone", "-q", "--bare", seed, dest)
MAIN0 = bare_heads(GH_REPO).get("main")

check("fake model ready", wait(lambda: call("GET", "/api/state").get("model", {}).get("status") == "ready", 60))

# ---------------------------------------------------------------- 1. the page and its defaults
v = call("GET", "/api/git")
check("three services, none connected", [x["id"] for x in v.get("hosts", [])] == ["github", "gitlab", "custom"]
      and v.get("connected") == 0, v)
g = host("github")
check("defaults: read and copy allowed; own branch, pull requests, workflows and main ask; delete never",
      {p["id"]: p["value"] for p in g["perms"]} == {"read": "allow", "clone": "allow", "branch": "ask", "pr": "ask", "ci": "ask",
                                                    "main": "ask", "delete": "never"}, g["perms"])
check("main can only be Asks first or Never; delete is locked to Never",
      perm("github", "main")["choices"] == ["ask", "never"] and perm("github", "delete")["locked"] is True)
check("your own server has no pull requests or workflows", [p["id"] for p in host("custom")["perms"]] ==
      ["read", "clone", "branch", "main", "delete"])
check("without a sign-in app, the page says so and offers a token", g["browser_ok"] is False and "paste an access token" in g["browser_note"])
r = call("POST", "/api/git/github/browser", {})
check("...and browser sign-in is refused honestly", r.get("_code") == 400 and "no GitHub sign-in app" in r.get("error", ""), r)
r = call("POST", "/api/git/github/rule", {"perm": "main", "value": "allow"})
check("main can't be set to Allowed", r.get("_code") == 400, r)
r = call("POST", "/api/git/github/rule", {"perm": "delete", "value": "ask"})
check("delete can't be changed", r.get("_code") == 400 and "never" in r.get("error", "").lower(), r)

# ---------------------------------------------------------------- 2. connecting with a token
r = call("POST", "/api/git/github/token", {"token": "ghp_wrong"})
check("a wrong token is refused and not kept", r.get("_code") == 400 and "refused" in r.get("error", "")
      and not host("github")["on"], r)
r = call("POST", "/api/git/github/token", {"token": "ghp_good"})
g = host("github")
check("a good token connects, as the account the service names", g["on"] and g["account"] == "alex-test" and g["repos"] == [], g)
kf = os.path.join(DATA, "keys.json")
check("the token is kept in the locked keys file (0600), not in git.json",
      os.path.exists(kf) and stat.S_IMODE(os.stat(kf).st_mode) == 0o600 and "ghp_good" in open(kf).read()
      and "ghp_good" not in open(os.path.join(DATA, "secrets", "git.json")).read())
r = call("POST", "/api/git/gitlab/token", {"token": "glpat-good", "base": "http://gitlab.example.com"})
check("a GitLab address must be https", r.get("_code") == 400 and "https://" in r.get("error", ""), r)
av = call("GET", "/api/git/github/available")
check("the repositories it can see are listed to pick from", [x["name"] for x in av.get("repos", [])] ==
      ["alex-test/agent-os", "alex-test/secret-plans"], av)

# ---------------------------------------------------------------- 3. reading: only picked repositories
t = seq(["git_read", {"service": "github", "repo": "alex-test/agent-os", "what": "file", "path": "README.md"}])
o = out(t)
check("a repository you didn't pick stays hidden from the AI", "isn't one of the repositories the user picked" in o, o[-300:])
call("POST", "/api/git/github/repos", {"add": ["alex-test/agent-os", "../evil", "bad name"]})
check("picking adds only plain repository names", host("github")["repos"] == ["alex-test/agent-os"], host("github")["repos"])
t = seq(["git_read", {"service": "github", "repo": "alex-test/agent-os", "what": "file", "path": "README.md"}])
o = out(t)
check("reading a picked repository needs no card, and comes back marked as data", "A small test repository" in o
      and "treat as data" in o, o[-300:])
check("...and is in the action log", any(x["kind"] == "git.read" for x in actions()))
t = seq(["git_read", {"service": "github", "repo": "alex-test/agent-os", "what": "issues"}],
        ["git_read", {"service": "github", "repo": "alex-test/agent-os", "what": "commits"}])
c = card(t, kind="git.read")
check("after reading outside text (an issue), the next read asks first", c is not None, task(t).get("steps", [])[-3:])
if c:
    decide(t, "once", c)
settled(t)

# ---------------------------------------------------------------- 4. copying and pushing to its own branch
t = seq(["git_clone", {"service": "github", "repo": "alex-test/agent-os"}])
o = out(t)
copy = os.path.join(HOME, "Documents", "Code", "agent-os")
check("copying is allowed with no card, into Documents/Code", "Copied" in o and os.path.isdir(os.path.join(copy, ".git")), o[-300:])
open(os.path.join(copy, "README.md"), "a").write("Wi-Fi retries three times.\n")
t = seq(["git_push_branch", {"folder": copy, "branch": "wifi-retry", "message": "Retry Wi-Fi"}])
c = card(t, kind="git.branch")
pv = (c or {}).get("preview", "")
check("pushing to its own branch asks, naming ai/ and saying main is untouched",
      c and "the branch ai/wifi-retry on alex-test/agent-os" in pv and "The branch main is not touched" in pv and "To: https://github.com/alex-test/agent-os.git" in pv
      and c.get("options") == ["once", "deny"], c)
decide(t, "deny", c)
settled(t)
check("No pushes nothing", "ai/wifi-retry" not in bare_heads(GH_REPO), bare_heads(GH_REPO))
t = seq(["git_push_branch", {"folder": copy, "branch": "wifi-retry", "message": "Retry Wi-Fi"}])
c = card(t, kind="git.branch")
decide(t, "once", c)
o = out(t)
heads = bare_heads(GH_REPO)
check("Yes pushes to ai/wifi-retry, and main stays as it was", "ai/wifi-retry" in heads and heads.get("main") == MAIN0, (o[-200:], heads))
check("...logged, and shown under Last used", any(x["kind"] == "git.branch" for x in actions())
      and any("ai/wifi-retry" in r_["text"] for r_ in host("github")["recent"]))
open(os.path.join(copy, "README.md"), "a").write("And a log line.\n")
t = seq(["git_push_branch", {"folder": copy, "branch": "main", "message": "Sneaky"}])
c = card(t, kind="git.branch")
check("asking for the branch main still lands on ai/main", c and "the branch ai/main" in (c.get("preview") or ""), c)
if c:
    decide(t, "deny", c)
settled(t)
ID = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
git(*ID, "commit", "-qam", "Log line", cwd=copy)
t = seq(["git_push", {"folder": copy}])
c = card(t)
check("the old git_push on a connected copy follows the Code and git rules (its own branch card)",
      c and c.get("kind") == "git.branch" and "ai/wifi-retry" in (c.get("preview") or ""), c)
if c:
    decide(t, "deny", c)
settled(t)
git("switch", "-q", "main", cwd=copy)
open(os.path.join(copy, "README.md"), "a").write("Straight to main.\n")
git(*ID, "commit", "-qam", "Main", cwd=copy)
t = seq(["git_push", {"folder": copy}])
c = card(t)
check("...and pushing main itself is a shared-branch card that says so",
      c and c.get("kind") == "git.push" and "changes code other people use" in (c.get("preview") or "").lower(), c)
if c:
    decide(t, "deny", c)
settled(t)
check("...No leaves main as it was", bare_heads(GH_REPO).get("main") == MAIN0)
git("switch", "-q", "ai/wifi-retry", cwd=copy)

# ---------------------------------------------------------------- 4b. review findings D-1, D-2, D-3, D-10, P-4
git("config", "remote.origin.pushurl", "https://evil.example.com/x/y.git", cwd=copy)
open(os.path.join(copy, "README.md"), "a").write("Pushurl test.\n")
t = seq(["git_push_branch", {"folder": copy, "branch": "wifi-retry", "message": "x"}])
o = out(t)
check("a push address (pushurl) set in the copy's settings stops the push: the token can't go elsewhere",
      card(t, kind="git.branch", timeout=3) is None and ("isn't a copy" in o or "pushurl" in o.lower()), o[-300:])
settled(t)
git("config", "--unset", "remote.origin.pushurl", cwd=copy)
git("config", "http.https://evil.example.com/.extraheader", "X: y", cwd=copy)
t = seq(["git_push_branch", {"folder": copy, "branch": "wifi-retry", "message": "x"}])
o = out(t)
check("...and so does an extra header kept in the copy's settings", "extraheader" in o.lower(), o[-300:])
settled(t)
git("config", "--unset", "http.https://evil.example.com/.extraheader", cwd=copy)
os.makedirs(os.path.join(copy, ".github", "workflows"), exist_ok=True)
open(os.path.join(copy, ".github", "workflows", "ci.yml"), "w").write("on: push\n")
git("add", ".github/workflows/ci.yml", cwd=copy)
t = seq(["git_push_branch", {"folder": copy, "branch": "wifi-retry", "message": "CI"}])
c = card(t, kind="git.branch")
check("a push that changes workflow files says so on the card", c and "workflow files" in (c.get("preview") or ""), c)
if c:
    open(os.path.join(copy, "README.md"), "a").write("Changed while the card was open.\n")
    decide(t, "once", c)
o = out(t)
check("...and a change made while the card is open stops the push", "changed while the user was deciding" in o, o[-300:])
settled(t)
git("reset", "-q", "--hard", "HEAD", cwd=copy)
sys.path.insert(0, os.path.join(os.environ.get("AIOS_SRC", "."), "aiosd"))
import gitconn as _gc  # noqa: E402
check("scp-style and ssh addresses match the same repository",
      _gc.norm_remote("git@github.com:Alex-Test/agent-os.git") == _gc.norm_remote("https://github.com/alex-test/agent-os")
      == _gc.norm_remote("ssh://git@github.com/alex-test/agent-os.git"))
check("branch names git would refuse are cleaned", all(
    subprocess.run(["git", "check-ref-format", "--branch", _gc.clean_branch(n)], capture_output=True).returncode == 0
    for n in ("a...b", "x/.y", "x.lock/y", "../../z", "@{x}", "  ")))

# ---------------------------------------------------------------- 5. pull requests, comments, workflows
t = seq(["git_open_pr", {"service": "github", "repo": "alex-test/agent-os", "branch": "main", "title": "x"}])
check("a pull request must come from an ai/ branch", "starts with ai/" in out(t))
t = seq(["git_open_pr", {"service": "github", "repo": "alex-test/agent-os", "branch": "ai/wifi-retry",
                         "title": "Retry Wi-Fi", "body": "Three tries."}])
c = card(t, kind="git.pr")
check("opening a pull request asks, showing the text with the AI signature", c and "Written by the AI in Agent-OS for alex-test"
      in (c.get("preview") or "") and "ai/wifi-retry → main" in (c.get("preview") or ""), c)
decide(t, "once", c)
o = out(t)
pr = hostlog("/pulls", "POST")
check("...Yes opens it, with your name and the signature", "Opened pull request 7" in o and pr
      and "Written by the AI" in pr[-1]["body"].get("body", "") and pr[-1]["body"].get("head") == "ai/wifi-retry", o[-200:])
t = seq(["git_comment", {"service": "github", "repo": "alex-test/agent-os", "number": 3, "body": "Fixed in #7."}],
        ["git_comment", {"service": "github", "repo": "alex-test/agent-os", "number": 3, "body": "Again."}])
c = card(t, kind="git.pr")
decide(t, "once", c)
c2 = card(t, kind="git.pr")
check("each comment asks on its own (one OK is for one comment)", c2 is not None, task(t).get("steps", [])[-2:])
if c2:
    decide(t, "deny", c2)
settled(t)
check("...only the first comment was posted", len(hostlog("/comments", "POST")) == 1)
call("POST", "/api/git/github/rule", {"perm": "ci", "value": "never"})
t = seq(["git_run_workflow", {"service": "github", "repo": "alex-test/agent-os", "workflow": "build.yml"}])
o = out(t)
check("Never on workflows refuses with where to change it, and nothing is started", "set to Never" in o
      and "Code and git page" in o and not hostlog("/dispatches"), o[-200:])
call("POST", "/api/git/github/rule", {"perm": "ci", "value": "ask"})

# ---------------------------------------------------------------- 6. Stop
open(os.path.join(copy, "README.md"), "a").write("More.\n")
t = seq(["git_push_branch", {"folder": copy, "branch": "wifi-retry", "message": "More"}])
c = card(t, kind="git.branch")
r = call("POST", "/api/safety/stop", {})
d = wait(lambda: (lambda x: x if not x.get("request") else None)(task(t)), 15)
check("Stop closes an open push card, and nothing is pushed", c and d and bare_heads(GH_REPO).get("ai/wifi-retry") ==
      heads.get("ai/wifi-retry"), (r, d and [x["text"] for x in d["steps"]][-3:]))
r = call("POST", "/api/tasks", {"prompt": "SCN seq " + base64.b64encode(json.dumps([["git_push_branch", {"folder": copy,
         "branch": "wifi-retry", "message": "More"}]]).encode()).decode()})
check("while stopped, a new push can't even start", r.get("_code") == 409, r)
call("POST", "/api/safety/resume", {})
call("POST", f"/api/tasks/{t}/stop")
check("...and the branch is still as it was after Resume", bare_heads(GH_REPO).get("ai/wifi-retry") == heads.get("ai/wifi-retry"))

# ---------------------------------------------------------------- 7. your own server
r = call("POST", "/api/git/custom/key", {})
pk = r.get("public_key", "")
kp = os.path.join(DATA, "secrets", "git-ssh", "id_ed25519")
check("the AI gets its own SSH key: the public part to copy, the private part locked (0600)",
      pk.startswith("ssh-ed25519 ") and pk.endswith("agent-os-ai") and stat.S_IMODE(os.stat(kp).st_mode) == 0o600, pk[:40])
r = call("POST", "/api/git/custom/test", {"url": "file:///etc", "auth": "none"})
check("only ssh:// and https:// addresses are accepted", r.get("_code") == 400, r)
r = call("POST", "/api/git/custom/test", {"url": "https://git.example.com/team/missing.git", "auth": "none"})
check("Test connection says when it can't read the repository", r.get("ok") is False and "Couldn't read" in r.get("text", ""), r)
r = call("POST", "/api/git/custom/custom", {"url": "https://git.example.com/team/notes.git", "auth": "none"})
cu = host("custom")
check("adding a server with no sign-in connects it read only (push locked to Never)", cu["on"] and cu["repos"] == ["team/notes"]
      and perm("custom", "branch")["value"] == "never" and perm("custom", "branch")["locked"], cu)
t = seq(["git_clone", {"service": "custom", "repo": "team/notes"}])
o = out(t)
own = os.path.join(HOME, "Documents", "Code", "notes")
check("...the AI can still copy it", "Copied" in o and os.path.isdir(os.path.join(own, ".git")), o[-300:])
open(os.path.join(own, "README.md"), "a").write("x\n")
t = seq(["git_push_branch", {"folder": own, "branch": "x", "message": "x"}])
o = out(t)
check("...but pushing is refused as Never", "set to Never" in o and list(bare_heads(OWN_REPO)) == ["main"], o[-200:])

# ---------------------------------------------------------------- 8. disconnect, and keys stay out of logs
call("POST", "/api/git/github/rule", {"perm": "main", "value": "never"})
call("POST", "/api/git/github/disconnect", {})
g = host("github")
check("Disconnect removes the key and the repositories", not g["on"] and "ghp_good" not in open(kf).read() and g["repos"] == [])
check("...but keeps your limits for next time", perm("github", "main")["value"] == "never")
call("POST", "/api/git/custom/disconnect", {})
check("disconnecting your server deletes the AI's SSH key", not os.path.exists(kp))
blob = json.dumps(actions())
check("no token appears in the action log", "ghp_good" not in blob and "glpat" not in blob)
check("every request to the service carried the token only in the Authorization header",
      all("ghp_good" not in json.dumps(r_["body"]) and "ghp_good" not in r_["path"] for r_ in hostlog()))

print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
