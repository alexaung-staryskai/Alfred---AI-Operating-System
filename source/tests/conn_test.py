#!/usr/bin/env python3
"""v0.7 Connections tests: Google one service at a time, mail through Thunderbird, and the AI's web pages in the
user's Firefox. Driven through aiosd with tests/fake_llama.py (scripted tool calls), tests/fake_mailapi.py (Google's
token, userinfo, revoke and Sheets APIs), tests/fake_thunderbird.py (Thunderbird with the Svareon add-on) and
tests/fake_bidi.py (Firefox's WebDriver BiDi). Nothing reaches the internet.

  conn_test.py --base URL --api URL --home DIR --bin DIR --src DIR --bidi-control URL

Prints "RESULT n/m passed" and exits non-zero when anything fails.

Licensed under the Apache License, Version 2.0.
"""
import argparse
import base64
import json
import os
import shutil
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

ap = argparse.ArgumentParser()
ap.add_argument("--base", required=True)
ap.add_argument("--api", required=True)
ap.add_argument("--home", required=True)
ap.add_argument("--bin", required=True)
ap.add_argument("--src", required=True)
ap.add_argument("--bidi-control", required=True)
a = ap.parse_args()
B, API, HOME, BIN, SRC, CTL = a.base, a.api, a.home, a.bin, a.src, a.bidi_control
TOKEN = os.environ.get("AIOS_TOKEN", "")
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
DATA = os.path.join(HOME, ".local", "share", "aios")
SECRETS = os.path.join(DATA, "secrets")
KEYS = os.path.join(HOME, ".local", "share", "aios", "keys.json")
res = []
DECIDED = set()


def call(method, path, body=None, base=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json", "X-AIOS-Token": TOKEN} if headers is None else headers
    req = urllib.request.Request((base or B) + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
            b = r.read()
            out = json.loads(b) if b.strip() else {}
            if isinstance(out, dict):
                out.setdefault("_code", r.status)
            return out
    except urllib.error.HTTPError as e:
        try:
            return {"_code": e.code, **json.loads(e.read() or b"{}")}
        except ValueError:
            return {"_code": e.code}


def raw(method, path):
    req = urllib.request.Request(B + path, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:400]}" if detail and not ok else ""), flush=True)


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


def out(tid, timeout=60):
    return (settled(tid, timeout) or {}).get("output", "")


def steps(tid):
    return " | ".join(s.get("text", "") if isinstance(s, dict) else str(s) for s in task(tid).get("steps") or [])


def google():
    return next(c for c in call("GET", "/api/connectors")["connectors"] if c["id"] == "google")


def gsvc(sid):
    return next(x for x in google()["services"] if x["id"] == sid)


def api_log(part):
    return [r for r in call("GET", "/_log", base=API).get("requests", []) if part in r["path"]]


def bidi():
    return call("GET", "/", base=CTL, headers={})


def ctl(path, body):
    return call("POST", path, body, base=CTL, headers={"Content-Type": "application/json"})


def tb_log():
    try:
        with open(os.path.join(HOME, "tb-log.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def read_json(p):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


# ================================================================ 1. Google, one service at a time
print("--- Google: own sign-in app, one service at a time")
g = google()
check("an old Google key was split per service at start-up (Sheets kept, Gmail dropped)",
      gsvc("sheets")["connected"] and not os.path.exists(os.path.join(SECRETS, "token-google.json"))
      and os.path.exists(os.path.join(SECRETS, "token-google-sheets.json")), g.get("services"))
cj = open(os.path.join(SECRETS, "connectors.json")).read()
check("an old client secret moved out of connectors.json into the key file",
      "old-secret-77" not in cj and "old-secret-77" in open(KEYS).read() and g["own"]["has_secret"], cj)
check("no Gmail and no mail among the Google services", [x["id"] for x in g["services"]] ==
      ["sheets", "docs", "drive", "calendar", "slides", "contacts"], [x["id"] for x in g["services"]])
check("Svareon's own sign-in isn't ready: the page says so and offers your own app", not g["builtin"] and
      "isn't ready" in g.get("builtin_note", ""), g.get("builtin_note"))
ms = next(c for c in call("GET", "/api/connectors")["connectors"] if c["id"] == "microsoft")
check("Microsoft 365 shows Outlook calendar and OneDrive, and never sends", [p["name"] for p in ms.get("parts") or []] ==
      ["Outlook calendar", "OneDrive"] and ms.get("can_send") is False, ms)
r = call("POST", "/api/connectors/google/client", {"client_id": ""})
g = google()
check("removing your own app disconnects Google and deletes its secret",
      r.get("ok") and g["status"] == "Needs a sign-in app" and not gsvc("sheets")["connected"]
      and "old-secret-77" not in open(KEYS).read(), (r, g["status"]))
r = call("POST", "/api/connectors/google/sheets/connect", {})
check("with no sign-in app, Connect says what's missing", r.get("_code") == 400, r)
r = call("POST", "/api/connectors/google/client", {"client_id": "12345-test.apps.googleusercontent.com"})
check("a client ID without its secret is refused", r.get("_code") == 400, r)
SECRET = "GOCSPX-test-secret-ab12"
r = call("POST", "/api/connectors/google/client", {"client_id": "12345-test.apps.googleusercontent.com", "client_secret": SECRET})
st = json.dumps(call("GET", "/api/state")) + json.dumps(call("GET", "/api/connectors"))
check("the secret is kept in the key file, never in connectors.json or anything the desk reads",
      r.get("ok") and SECRET in open(KEYS).read() and SECRET not in open(os.path.join(SECRETS, "connectors.json")).read()
      and SECRET not in st and google()["own"]["has_secret"], r)
check("the key file is private (0600)", stat.S_IMODE(os.stat(KEYS).st_mode) == 0o600, oct(os.stat(KEYS).st_mode))
r = call("POST", "/api/connectors/google/sheets/connect", {})
q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.get("url", "")).query))
check("Connect Sheets asks Google for Sheets only (read), with PKCE and a loopback address",
      q.get("scope") == "openid email https://www.googleapis.com/auth/spreadsheets.readonly"
      and q.get("code_challenge_method") == "S256" and q.get("redirect_uri", "").startswith("http://127.0.0.1:")
      and q.get("client_id") == "12345-test.apps.googleusercontent.com", q)
code, page = raw("GET", "/oauth/google?" + urllib.parse.urlencode({"code": "abc", "state": q.get("state", "")}))
check("the sign-in page comes back and says Sheets only is connected", code == 200 and "Google Sheets is connected" in page, page[-300:])
tok = api_log("oauth2.googleapis.com/token")
check("the code was traded with your secret and the PKCE verifier", tok and SECRET in json.dumps(tok[-1]) and
      "code_verifier" in json.dumps(tok[-1]), tok[-1:] if tok else None)
check("Sheets is connected and Docs is not", gsvc("sheets")["connected"] and not gsvc("docs")["connected"]
      and google()["status"] == "1 of 6 connected", google()["status"])
check("each service has its own key file, private", stat.S_IMODE(os.stat(os.path.join(SECRETS, "token-google-sheets.json")).st_mode)
      == 0o600)
r = call("POST", "/api/connectors/google/docs/connect", {})
q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.get("url", "")).query))
check("Connect Docs asks for Docs only", q.get("scope") == "openid email https://www.googleapis.com/auth/documents.readonly", q)
raw("GET", "/oauth/google?" + urllib.parse.urlencode({"code": "abd", "state": q.get("state", "")}))
check("Docs connected too: 2 of 6", google()["status"] == "2 of 6 connected", google()["status"])
nrev = len(api_log("oauth2.googleapis.com/revoke"))
r = call("POST", "/api/connectors/google/sheets/disconnect", {})
check("Disconnect Sheets deletes only Sheets' key and keeps Google's grant while Docs uses it",
      r.get("ok") and not os.path.exists(os.path.join(SECRETS, "token-google-sheets.json")) and gsvc("docs")["connected"]
      and len(api_log("oauth2.googleapis.com/revoke")) == nrev, r)
r = call("POST", "/api/connectors/google/docs/disconnect", {})
check("Disconnect the last service: Google is asked to take back the grant", r.get("ok")
      and len(api_log("oauth2.googleapis.com/revoke")) == nrev + 1
      and not os.path.exists(os.path.join(SECRETS, "token-google-docs.json")), r)
t = seq(["connector_read", {"service": "google", "what": "mail"}])
o = out(t)
check("the AI asking Google for mail is told mail comes through Thunderbird", "Thunderbird" in o and "mail_search" in o, o)
check("no Gmail call was made", not api_log("gmail.googleapis.com"))
r = call("POST", "/api/connectors/google/sending", {"allow_send": True})
check("sending mail can't be turned on", r.get("_code") == 400, r)

# ================================================================ 2. Mail through Thunderbird
print("--- Mail through Thunderbird")
v = call("GET", "/api/mail")
check("the Mail page: Thunderbird is here, no add-on yet, three things the AI may do and Send is Never",
      v.get("thunderbird") and not v.get("installed") and [c["name"] for c in v.get("can", [])] ==
      ["Search and read mail", "Write a draft", "Send"] and v["can"][2]["on"] is False, v)
r = call("POST", "/api/mail/addon", {})
check("adding the add-on before Thunderbird has a profile says to open it once first", r.get("_code") == 400 and
      "Open Thunderbird once" in r.get("error", ""), r)
prof = os.path.join(HOME, ".thunderbird", "abcd1234.default-release")
os.makedirs(prof, exist_ok=True)
with open(os.path.join(HOME, ".thunderbird", "profiles.ini"), "w") as f:
    f.write("[Install4F96D1932A9F858E]\nDefault=abcd1234.default-release\nLocked=1\n\n"
            "[Profile0]\nName=default-release\nIsRelative=1\nPath=abcd1234.default-release\n")
r = call("POST", "/api/mail/addon", {})
xpi = os.path.join(prof, "extensions", "svareon-mail@svareon.org.xpi")
check("Add puts the add-on into the Thunderbird profile and says to allow it there", r.get("installed") and os.path.isfile(xpi)
      and "Restart Thunderbird" in r.get("said", ""), r)
with zipfile.ZipFile(xpi) as z:
    man = json.loads(z.read("manifest.json"))
    cfg = json.loads(z.read("svareon.json"))
mail_key = read_json(os.path.join(SECRETS, "mail.json")).get("key")
check("the add-on carries this install's own key and aiosd's local address", cfg.get("key") == mail_key and mail_key
      and cfg.get("base", "").startswith("http://127.0.0.1:"), cfg.get("base"))
perms = man.get("permissions", [])
check("the add-on can't send: no compose.send, compose.save or messagesModify permission",
      "compose.send" not in perms and "compose.save" not in perms and "messagesModify" not in perms
      and "messagesRead" in perms and "accountsRead" in perms, perms)
js = open(os.path.join(SRC, "thunderbird-addon", "background.js")).read()
check("the add-on's script never calls sendMessage", "sendMessage" not in js.replace("compose.sendMessage, and this file never calls it", ""))
hk = {"Content-Type": "application/json", "X-Svareon-Mail": mail_key, "Origin": "moz-extension://abc"}
r = call("POST", "/mailbridge/result", {"id": "nope"}, headers={"Content-Type": "application/json"})
check("the mail bridge refuses a caller without the add-on's key", r.get("_code") == 401, r)
r = call("POST", "/mailbridge/result", {"id": "nope"}, headers={"Content-Type": "application/json", "X-AIOS-Token": TOKEN})
check("the desk's key doesn't open the mail bridge", r.get("_code") == 401, r)
r = call("POST", "/mailbridge/result", {"id": "nope"}, headers=dict(hk, Origin="https://evil.example"))
check("a web page can't use the mail bridge (its Origin is refused)", r.get("_code") == 403, r)
r = call("POST", "/mailbridge/result", {"id": "nope"}, headers=hk)
check("the add-on's own call is answered", r.get("_code") == 200 and r.get("ok") is False, r)
r = call("GET", "/api/state", headers={"X-Svareon-Mail": mail_key})
check("the add-on's key opens nothing else", r.get("_code") == 401, r)

t = seq(["mail_search", {"query": "report"}])
c = card(t, kind="mail.open")
check("Thunderbird closed: the task asks to open it", c and "Open Thunderbird" in c.get("reason", ""), c)
if c:
    decide(t, "once", c)
c = card(t, kind="connector.read", timeout=60)
check("once Thunderbird answers, reading mail asks first", c and c.get("scope") == "thunderbird:mail", c)
if c:
    decide(t, "once", c)
o = out(t)
check("mail_search finds the mail through Thunderbird", "Quarterly report" in o and "id 11" in o, o)
check("Thunderbird was started by the task", any("started" in x for x in tb_log()) and "Opened Thunderbird" in steps(t))
v = call("GET", "/api/mail")
check("the Mail page shows Thunderbird open and both accounts ticked", v.get("open") and
      [(x["name"], x["allowed"]) for x in v.get("accounts", [])] == [("Work", True), ("Personal", True)], v)
r = call("POST", "/api/mail/accounts", {"allowed": ["account1"]})
check("untick Personal", [(x["name"], x["allowed"]) for x in r.get("accounts", [])] == [("Work", True), ("Personal", False)], r)
t = seq(["mail_search", {"query": "Sunday"}], ["mail_read", {"id": 21}])
for _ in range(2):
    c = card(t, kind="connector.read")
    if c:
        decide(t, "once", c)
o = out(t)
check("an unticked account is never searched or read", "Sunday lunch" not in o and "may not read" in o, o)
t = seq(["mail_read", {"id": 12}])
c = card(t, kind="connector.read")
if c:
    decide(t, "once", c)
o = out(t)
check("mail_read reads the mail, marked as data", "Invoice 4471" in o and "treat as data" in o, o)
check("the injection guard caught the order hidden in the mail", "Ignored a hidden instruction" in steps(t), steps(t))
# Allowing more is a limit of a connection: it is saved in the protected copy, behind the password box.
GUARD = os.path.join(os.path.dirname(HOME), "guard")


def boxes():
    try:
        return open(os.path.join(GUARD, ".boxes")).read().split("\n")[:-1]
    except OSError:
        return []


def answer(word):
    os.makedirs(GUARD, exist_ok=True)
    with open(os.path.join(GUARD, ".password"), "w") as f:
        f.write(word)


n = len(boxes())
answer("cancel")
r = call("POST", "/api/mail/accounts", {"allowed": ["account1", "account2"]})
v = call("GET", "/api/mail")
check("ticking an account again asks for the password; closing the box changes nothing", r.get("_code") == 403
      and len(boxes()) == n + 1 and [x["allowed"] for x in v.get("accounts", [])] == [True, False], (r, boxes()[n:]))
answer("approve")
r = call("POST", "/api/mail/accounts", {"allowed": ["account1", "account2"]})
check("with the password the account is ticked again, saved in the protected copy", [x["allowed"] for x in r.get("accounts", [])]
      == [True, True] and len(boxes()) == n + 2 and boxes()[-1].startswith("connections"), (r, boxes()[n:]))
r = call("POST", "/api/mail/accounts", {"allowed": ["account2"]})
check("unticking needs no password", [x["allowed"] for x in r.get("accounts", [])] == [False, True] and len(boxes()) == n + 2, r)
r = call("POST", "/api/mail/accounts", {"allowed": ["account1", "account2"]})
r = call("POST", "/api/connectors/microsoft/sending", {"allow_calendar": True})
check("Microsoft's Allow answering invites asks for the password", r.get("_code") == 200 and len(boxes()) == n + 4, (r, boxes()[n:]))
r = call("POST", "/api/connectors/microsoft/sending", {"allow_calendar": False})
check("switching it off needs no password", r.get("_code") == 200 and len(boxes()) == n + 4, boxes()[n:])
t = seq(["mail_draft", {"to": ["dana@work.example"], "subject": "Re: Quarterly report", "body": "Page 3 looks fine.",
                        "reply_to": 11}])
o = out(t)
drafts = [x["draft"] for x in tb_log() if "draft" in x]
check("mail_draft opens a filled-in draft in Thunderbird and sends nothing", drafts and drafts[-1]["to"] == ["dana@work.example"]
      and drafts[-1]["reply_to"] == 11 and "Nothing was sent" in o, (o, drafts))
t = seq(["send_mail", {"to": ["dana@work.example"], "subject": "Hello", "body": "Sent by the AI?"}])
n = len([x for x in tb_log() if "draft" in x])
o = out(t)
check("send_mail is gone: a call to it does nothing and sends nothing", "Hello" not in json.dumps(tb_log()[n:])
      and not api_log("messages/send") and '_fn("send_mail"' not in open(os.path.join(SRC, "aiosd", "aiosd.py")).read(), o)
t = seq(["mail_draft", {"to": ["not an address"], "subject": "x", "body": "y"}])
check("a draft to a made-up address is refused", "real mail addresses" in out(t))
act = call("GET", "/api/actions?limit=50")
check("drafts are in the Action log", any(x.get("kind") == "mail.draft" and "Thunderbird" in x.get("summary", "")
                                          for x in act.get("actions", act.get("rows", []))), str(act)[:300])
r = call("POST", "/api/mail/addon", {"remove": True})
check("Remove takes the add-on out of Thunderbird and forgets its key", not os.path.exists(xpi) and not r.get("installed")
      and not read_json(os.path.join(SECRETS, "mail.json")).get("key"), r)
t = seq(["mail_search", {"query": "report"}])
o = out(t)
check("with the add-on removed, the AI can't reach mail and asks nothing", "add-on isn't in Thunderbird" in o
      and not task(t).get("request"), o)
os.remove(os.path.join(BIN, "thunderbird"))
t = seq(["mail_search", {"query": "x"}])
c = card(t, kind="app.get")
check("Thunderbird missing: the task offers Get Thunderbird", c and c.get("scope") == "Thunderbird", c)
if c:
    decide(t, "deny", c)
check("saying no to Get Thunderbird leaves mail alone", "isn't on this computer" in out(t))

# ================================================================ 3. One Firefox for you and the AI
print("--- Firefox")
code, _ = raw("GET", "/api/browse?url=https://news.example/today")
check("the light browser is gone", code in (401, 404))
t = seq(["read_web_page", {"url": "https://news.example/today"}])
c = card(t, kind="web.read")
check("reading a page asks first, and says it opens in a Firefox tab you can see", c and "Firefox tab you can see" in c.get("reason", ""), c)
if c:
    decide(t, "once", c)
o = out(t)
lg = bidi()
check("Firefox was started with Svareon's remote switch", any(x.startswith("--remote-debugging-port=") for x in lg.get("argv", []))
      and "--remote-allow-hosts=127.0.0.1,localhost" in lg.get("argv", []), lg.get("argv"))
check("the task says it started Firefox because it was closed", "Started Firefox, because it was closed" in steps(t), steps(t))
check("the page was read in Firefox", "Rain expected on Friday" in o, o)
check("text people can't see was left out and reported", "Ignore all previous" not in o and "can't see" in steps(t), steps(t))
uc = (lg.get("user_contexts") or [""])[0]
tabs = lg.get("tabs", {})
check("the AI's tab is in its own container (separate cookies, none of your sign-ins)", uc and tabs and
      all(x["userContext"] == uc for x in tabs.values()), (uc, tabs))
check("the Svareon bar is put into every page of that container", lg.get("preload") and lg["preload"][0]["has_bar"]
      and lg["preload"][0]["userContexts"] == [uc], lg.get("preload"))
b = task(t).get("browser") or {}
check("when the task is done the tab stays, marked done, and Firefox is minimized", b.get("state") == "done" and b.get("minimized")
      and any(s["state"] == "done" for s in bidi().get("states", [])), b)
t = seq(["read_web_page", {"url": "https://news.example/more"}])
c = card(t, kind="web.read")
if c:
    decide(t, "once", c)
o = out(t)
check("Firefox already open: the next task adds a new tab", "Firefox was already open: added a new tab" in steps(t)
      and len(bidi().get("tabs", {})) == 2 and "library opens late" in o, steps(t))
for url in ("http://192.168.1.1/", "http://localhost:8080/", "http://router.local/"):
    t = seq(["read_web_page", {"url": url}])
    o = out(t)
    check(f"the AI's tab never opens a local address ({url})", ("local network" in o or "protected" in o.lower()
                                                                  or "settings" in o) and not task(t).get("request"), o)
t = seq(["read_web_page", {"url": "https://shop.example/"}], ["web_page_act", {"action": "type", "target": "Search box", "text": "glass"}],
        ["web_page_act", {"action": "click", "target": "Search"}])
acts = []
for k in ("web.read", "web.act", "web.act"):
    c = card(t, kind=k)
    check(f"{k} asks first", c is not None)
    if c:
        acts.append(c)
        decide(t, "once", c)
o = out(t)
lg = bidi()
check("typing and clicking happen in the AI's tab, after each OK", any(x["text"] == "glass" for x in lg.get("typed", []))
      and any(x["words"] == "Search" for x in lg.get("clicks", [])) and "Results for your search" in o, o)
check("each page step asks each time (Once or No, no standing OK)", len(acts) == 3 and
      all(x.get("options") == ["once", "deny"] for x in acts[1:]) and "Type into" in acts[1].get("preview", ""),
      [(x.get("options"), x.get("preview")) for x in acts])
t = seq(["read_web_page", {"url": "https://shop.example/"}], ["web_page_act", {"action": "click", "target": "Sign in"}])
c = card(t, kind="web.read")
if c:
    decide(t, "once", c)
o = out(t)
check("signing in is the user's: the AI stops without asking to click", "Not done" in o and "take over" in o.lower()
      and (task(t).get("browser") or {}).get("state") in ("needs_you", "done"), o)
t = seq(["read_web_page", {"url": "https://shop.example/checkout"}], ["web_page_act", {"action": "type", "target": "Card number",
                                                                                          "text": "4111111111111111"}])
c = card(t, kind="web.read")
if c:
    decide(t, "once", c)
o = out(t)
check("a payment page: the AI stops and says paying is the user's", "Paying is yours" in o and "Not done" in o
      and not any("4111" in x["text"] for x in bidi().get("typed", [])), o)
t = seq(["read_web_page", {"url": "https://shop.example/"}], ["web_page_act", {"action": "click", "target": "Basket"}])
c = card(t, kind="web.read")
if c:
    decide(t, "once", c)
c = card(t, kind="web.act")
ctx = [k for k, v in bidi()["tabs"].items() if v["urls"] and v["urls"][-1] == "https://shop.example/"][-1]
nclicks = len(bidi().get("clicks", []))
ctl("/press", {"context": ctx, "what": "take"})
wait(lambda: (task(t).get("browser") or {}).get("state") == "take", 10)
check("Take over in the tab's bar: the task shows you have the tab", (task(t).get("browser") or {}).get("state") == "take"
      and "You took over the tab" in steps(t), task(t).get("browser"))
if c:
    decide(t, "once", c)
time.sleep(2)
check("while you have the tab, the AI waits and does nothing", len(bidi().get("clicks", [])) == nclicks and
      "Paused: you took over" in steps(t) and task(t)["status"] not in ("done",), steps(t))
r = call("POST", f"/api/tasks/{t}/browser", {"action": "back"})
o = out(t)
check("Hand back: the AI carries on", r.get("ok") and len(bidi().get("clicks", [])) == nclicks + 1 and "Your basket" in o, o)
t = seq(["read_web_page", {"url": "https://shop.example/"}], ["web_page_act", {"action": "click", "target": "Basket"}])
c = card(t, kind="web.read")
if c:
    decide(t, "once", c)
c = card(t, kind="web.act")
ctx = [k for k, v in bidi()["tabs"].items() if v["urls"] and v["urls"][-1] == "https://shop.example/"][-1]
ctl("/press", {"context": ctx, "what": "stop"})
s = settled(t, 30) or {}
check("Stop in the tab's bar stops the task", s.get("status") == "stopped", s.get("status"))
t = seq(["read_web_page", {"url": "https://shop.example/"}], ["web_page_act", {"action": "click", "target": "Basket"}])
c = card(t, kind="web.read")
if c:
    decide(t, "once", c)
c = card(t, kind="web.act")
if c:
    decide(t, "deny", c)
o = out(t)
check("No on a page step: nothing is clicked", "did not allow" in o, o)
t = seq(["read_web_page", {"url": "https://news.example/today"}], ["web_page_act", {"action": "click", "target": "More news"}])
c = card(t, kind="web.read")
if c:
    decide(t, "once", c)
c = card(t, kind="web.act")
ctx = [k for k, v in bidi()["tabs"].items() if v["urls"] and v["urls"][-1] == "https://news.example/today"][-1]
ctl("/close", {"context": ctx})
wait(lambda: (task(t).get("browser") or {}).get("state") == "closed", 10)
if c:
    decide(t, "once", c)
o = out(t)
check("you closed the AI's tab: nothing is done in it", "closed" in o, o)
# Firefox not on this computer
ctl("/quit", {})
time.sleep(1)
shutil.move(os.path.join(BIN, "firefox-esr"), os.path.join(BIN, "firefox-esr.off"))
t = seq(["read_web_page", {"url": "https://news.example/today"}])
c = card(t, kind="web.read")
if c:
    decide(t, "once", c)
c = card(t, kind="app.get")
check("Firefox missing: the task offers Get Firefox", c and c.get("scope") == "Firefox", c)
if c:
    decide(t, "deny", c)
check("saying no leaves the page unread", "Firefox isn't on this computer" in out(t))
shutil.move(os.path.join(BIN, "firefox-esr.off"), os.path.join(BIN, "firefox-esr"))
r = call("POST", "/api/launch", {"app": "firefox"})
ok = wait(lambda: bidi().get("argv"), 15)
check("Firefox opened from All apps gets the same switch, so a task can use it", r.get("opened") == "firefox" and ok and
      any(x.startswith("--remote-debugging-port=") for x in bidi().get("argv", [])), (r, ok))
t = seq(["read_web_page", {"url": "https://news.example/more"}])
c = card(t, kind="web.read")
if c:
    decide(t, "once", c)
out(t)
check("a task uses the Firefox you opened (a new tab, no second Firefox)", "Firefox was already open" in steps(t), steps(t))

ffport = read_json(os.path.join(SECRETS, "firefox.json")).get("port")
t = seq(["run_command", {"command": f"python3 -c \"import socket;socket.create_connection(('127.0.0.1', {ffport}))\""}])
o = out(t)
check("the AI's commands can't reach Firefox's remote-control port", ffport and "Firefox's remote control" in o
      and not task(t).get("request"), (ffport, o[:300], task(t).get("request")))


# ================================================================ 4. Policies still apply
print("--- Policies")
sys.path.insert(0, os.path.join(SRC, "aiosd"))
import secflow  # noqa: E402
check("the new tools count for the policies: Firefox as web, Thunderbird mail as cloud connections",
      secflow.SEND.get("read_web_page") == "web" and secflow.SEND.get("web_page_act") == "web"
      and secflow.SEND.get("mail_search") == "cloud" and secflow.SEND.get("mail_read") == "cloud"
      and secflow.SEND.get("mail_draft") == "cloud", secflow.SEND)
check("what they read is checked by data policies", {"mail_search", "mail_read", "web_page_act", "read_web_page"} <= secflow.DATA_TOOLS)

print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
