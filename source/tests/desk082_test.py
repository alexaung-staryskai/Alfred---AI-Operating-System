#!/usr/bin/env python3
"""Desk tests for v0.8.2 (tests/run-desk082-test.sh): Home and the Deck in one screen, the model button and its menu,
Stop and the AI-acting light, contrast in Default, Helm and Aurora, the state sent as changes only (#86 DK-1), and the
desk's start (#87 DK-2: no size jump, a start screen until the account is read, Alt+F4 leaves the desk open).

  desk082_test.py --phase unit|static|service|qml|idle --base http://127.0.0.1:8500 --src DIR [--token-file F] [--out DIR]

unit     aiosd/statediff.py alone: one revision per content, only changed keys, a running task's clock and load don't
         count as a change, keys that went away, an unknown revision gets everything; changing the model is desk-only.
static   the files: labwc's Alt+F4 rule leaves the desk ("Svareon") alone and closes every other window, the desk is out of
         Alt+Tab, the Stop key is unchanged; the desk refuses a close; the start screen has no way round it; the nav has
         no Deck tab; the model menu lists installed models only; new files carry the licence line, no blur, no HUD.
service  against aiosd and tests/fake_llama.py: GET /api/state?since answers in full, then with changes only; an idle
         answer holds only the clock and the load; a new task comes as "tasks"; an unknown revision gets everything;
         plain GET /api/state is unchanged; the model menu's list of installed models.
qml      the desk loads with Qt (offscreen) in three themes: idle, AI acting and the model menu open (pictures), the
         Stop states (quiet icon, red pill with a pulse, no pulse with reduced motion, Stopped), the model menu, the
         Deck tray, search and the ask box open, the start screen, a refused close, and 4.5:1 contrast of the new pairs.
idle     the desk left alone against the service: the state is no longer replaced while nothing changes, and the desk's
         CPU stays under 5% (DESK082_IDLE_S seconds, default 40).
Prints "RESULT n/m passed" and exits non-zero when anything fails.

Licensed under the Apache License, Version 2.0.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.dom.minidom

ap = argparse.ArgumentParser()
ap.add_argument("--phase", required=True, choices=("unit", "static", "service", "qml", "idle"))
ap.add_argument("--base", default="http://127.0.0.1:8500")
ap.add_argument("--home", default="")
ap.add_argument("--src", default="/opt/aios")
ap.add_argument("--guard", default="")
ap.add_argument("--wlr", default="")
ap.add_argument("--token-file", default="")
ap.add_argument("--out", default="")
a = ap.parse_args()
B, SRC = a.base, a.src
TD = os.path.join(SRC, "taskdesk")
QML = "/usr/lib/qt6/bin/qml"
res = []
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
TOKEN = os.environ.get("AIOS_TOKEN", "")
NEW_QML = ["CoreView", "DeckTray", "DeskStart", "GrowSearch", "HomeDeck", "ModelButton", "NavIcons", "PathIcon", "RailTile",
           "SlimRail", "StopControl", "TaskFloat"]


def call(method, path, body=None, token=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(B + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-AIOS-Token": TOKEN if token is None else token})
    try:
        with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
            b = r.read()
            return (r.status, b) if raw else {"_code": r.status, **json.loads(b)}
    except urllib.error.HTTPError as e:
        try:
            return {"_code": e.code, **json.loads(e.read() or b"{}")}
        except ValueError:
            return {"_code": e.code}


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


def read(rel):
    with open(os.path.join(SRC, rel), encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- unit
def phase_unit():
    sys.path.insert(0, os.path.join(SRC, "aiosd"))
    import statediff as sd
    sd.reset()
    t1 = {"id": "t1", "title": "Tidy", "status": "running", "elapsed": 3, "load": {"now": {"cpu": 10}}}
    st = {"tasks": [t1], "model": {"name": "Qwen"}, "time": 100, "load": {"cpu": 4}, "notices": []}
    a1 = sd.answer(st, "")
    check("statediff: no revision gets the whole state", "full" in a1 and a1["full"] is st and a1["rev"], a1.keys())
    a2 = sd.answer(dict(st, time=101, load={"cpu": 9}), a1["rev"])
    check("statediff: nothing new sends only the clock, the load and running tasks' load",
          "full" not in a2 and set(a2["changed"]) == {"time", "load", "task_load"} and a2["gone"] == [] and a2["rev"] == a1["rev"]
          and a2["changed"]["task_load"] == {"t1": t1["load"]}, a2)
    t1b = dict(t1, elapsed=9, load={"now": {"cpu": 55}})
    a3 = sd.answer(dict(st, tasks=[t1b]), a1["rev"])
    check("statediff: a running task's clock and load ticking is not a change of the tasks", "tasks" not in a3["changed"]
          and a3["rev"] == a1["rev"] and a3["changed"]["task_load"]["t1"]["now"]["cpu"] == 55, a3)
    a4 = sd.answer(dict(st, tasks=[dict(t1, title="Tidy Downloads")]), a1["rev"])
    check("statediff: a real change of a task sends the tasks and a new revision", "tasks" in a4["changed"] and a4["rev"] != a1["rev"]
          and "model" not in a4["changed"], a4["changed"].keys())
    st5 = {k: v for k, v in st.items() if k != "notices"}
    a5 = sd.answer(st5, a1["rev"])
    check("statediff: a key that went away is listed as gone", a5.get("gone") == ["notices"], a5)
    check("statediff: an unknown revision gets the whole state", "full" in sd.answer(st, "not-a-rev"))
    for i in range(sd.KEEP + 2):
        sd.answer(dict(st, model={"name": f"m{i}"}), "")
    check("statediff: only the last few revisions are kept; an old one gets the whole state", "full" in sd.answer(st, a4["rev"]))
    done = dict(t1, status="done", finished=50)
    a6 = sd.answer(dict(st, tasks=[done]), "")
    a7 = sd.answer(dict(st, tasks=[done]), a6["rev"])
    check("statediff: finished tasks send no load", "task_load" not in a7["changed"], a7)
    a8 = sd.answer({"tasks": [], "time": 1, "load": {}}, "")
    check("statediff: the answer is plain JSON", json.loads(json.dumps(a8)) == a8)
    sd.reset()
    import sec08
    check("changing or reloading the model is desk-only: only the person, not the AI (sec08 gate)",
          sec08.needs_desk("POST", "/api/models/use", lambda: {}) and not sec08.needs_desk("GET", "/api/models", lambda: {})
          and not sec08.needs_desk("GET", "/api/state", lambda: {}))


# ---------------------------------------------------------------- static
def phase_static():
    rc = read("overlay/etc/skel-aios/.config/labwc/rc.xml")
    try:
        dom = xml.dom.minidom.parseString(rc)
        ok_xml = True
    except Exception as e:      # noqa: BLE001
        dom, ok_xml = None, str(e)
    check("labwc rc.xml is well-formed", ok_xml is True, ok_xml)
    if dom:
        kb = {k.getAttribute("key"): k for k in dom.getElementsByTagName("keybind")}
        af4 = kb.get("A-F4")
        ok = False
        if af4:
            q = af4.getElementsByTagName("query")
            els = af4.getElementsByTagName("else")
            acts = [x.getAttribute("name") for x in af4.getElementsByTagName("action")]
            close_in_else = els and any(x.getAttribute("name") == "Close" for x in els[0].getElementsByTagName("action"))
            ok = bool(q and q[0].getAttribute("title") == "Svareon" and close_in_else and acts.count("Close") == 1)
        check("labwc: Alt+F4 closes every window but the desk (DK-2)", ok, af4.toxml() if af4 else "no A-F4 keybind")
        stop = kb.get("W-Escape")
        check("labwc: the Stop key (Super+Esc) still runs aios-stop",
              stop is not None and "/opt/aios/bin/aios-stop" in stop.toxml(), stop.toxml() if stop else "")
        rules = [r for r in dom.getElementsByTagName("windowRule") if r.getAttribute("title") == "Svareon"]
        check("labwc: the desk is left out of Alt+Tab and stays maximized",
              len(rules) == 1 and rules[0].getAttribute("skipWindowSwitcher") == "yes" and "Maximize" in rules[0].toxml(),
              rules[0].toxml() if rules else "no desk rule")
    main = read("taskdesk/main.qml")
    check("desk: a close request is refused unless the desk itself quits (DK-2)",
          re.search(r"onClosing:\s*function\(close\)\s*\{\s*if \(!app\.allowClose\)\s*\{\s*close\.accepted = false", main) is not None
          and main.count("allowClose = true") == 1 and "app.allowClose = true; Qt.quit()" in main)
    check("desk: started maximized it is built at the screen's size and shown only then (DK-2)",
          "visible: !startMax" in main and "Screen.desktopAvailableWidth" in main and "app.showMaximized()" in main)
    ds = read("taskdesk/DeskStart.qml")
    check("start screen: shown until the service answers and the account is read; swallows clicks and keys; no way round it",
          "waiting: !(app.online && app.acct.live !== undefined)" in main and "Keys.onPressed: function(e) { e.accepted = true }" in ds
          and "acceptedButtons: Qt.AllButtons" in ds and "anyway" not in ds.lower() and "dismiss" not in ds)
    check("desk: the account is read with back-off, at most 8 tries, then Try again (no endless retry)",
          "acctTries >= 8" in main and "Math.pow(2" in main and "retryAcct()" in ds)
    nav = read("taskdesk/NavIcons.qml")
    check("top bar: Home, Dashboard and History icons; no Deck tab",
          '["home", "Home"' in nav and '["dashboard", "Dashboard"' in nav and '["history", "History"' in nav and '["deck"' not in nav)
    page = read("taskdesk/DeskPage.qml")
    check("desk: Home is the combined Home and Deck screen", "HomeDeck {" in page and re.search(r"^\s*DeskHome \{", page, re.M) is None)
    mb = read("taskdesk/ModelButton.qml")
    check("model menu: lists installed models only and links the Model library (no downloads, no cloud rows)",
          "o.installed" in mb and "download" not in mb.lower().replace("downloads", "") and "/api/models/get" not in mb
          and "cloud_provider" not in mb and 'app.page = "models"' in mb and "Reload model" in mb)
    check("model button: 36 px round icon with a status dot", "implicitWidth: 36; implicitHeight: 36" in mb and 'objectName: "modelDot"' in mb)
    sc = read("taskdesk/StopControl.qml")
    check("Stop: quiet icon when idle, red 'AI acting · Stop' while acting, pulse only with motion on, click stops all",
          'mode === "idle" ? 36' in sc and '"AI acting · Stop"' in sc and 'running: sc.mode === "acting" && app.motion' in sc
          and sc.count("app.stopAll()") >= 3)
    ask = "askOpen" in main and "shell.askOpen ? shell.askFull : 52" in main
    check("bottom bar: the ask box is small until pointed at or given the keyboard", ask)
    gs = read("taskdesk/GrowSearch.qml")
    check("top bar: search is a 36 px icon that grows while pointed at, focused or holding words",
          "implicitWidth: open ? openWidth : 36" in gs and "hov.hovered" in gs and "field.activeFocus" in gs)
    bad_lic, bad_blur, bad_hud = [], [], []
    for n in NEW_QML:
        s = read(f"taskdesk/{n}.qml")
        if "Licensed under the Apache License, Version 2.0" not in s.splitlines()[0]:
            bad_lic.append(n)
        if re.search(r"MultiEffect|FastBlur|GaussianBlur|blurEnabled|ShaderEffect", s):
            bad_blur.append(n)
        if re.search(r"th\.hud|\"hud\"", s):
            bad_hud.append(n)
    for rel in ("aiosd/statediff.py", "tests/desk082_test.py", "tests/run-desk082-test.sh", "taskdesk/homeicons.js"):
        if "Licensed under the Apache License, Version 2.0" not in read(rel):
            bad_lic.append(rel)
    check("new files carry the Apache-2.0 licence line", not bad_lic, bad_lic)
    check("new desk parts are solid: no blur or shader effects (no GPU)", not bad_blur, bad_blur)
    check("new desk parts don't use the removed HUD theme", not bad_hud, bad_hud)
    hd = read("taskdesk/HomeDeck.qml")
    check("Home: Core is the default middle, Rings the other", 'property string cview: "core"' in hd and '"rings"' in hd)
    loops = []
    for f in glob.glob(os.path.join(TD, "*.qml")):
        for m in re.finditer(r"running:([^;\n]*)[;\n][^\n]*loops: Animation\.Infinite", open(f, encoding="utf-8").read()):
            if m.group(1).strip() == "true":
                loops.append(os.path.basename(f))
    check("DK-1: no animation runs for ever (every endless one has a condition)", not loops, loops)
    rm = read("taskdesk/RingMap.qml")
    check("DK-1: the ring map's pulse stops when it is hidden or Stop is on", "rm.visible && parent.visible && !app.frozen" in rm)
    wl = read("taskdesk/Welcome.qml")
    check("DK-1: the Welcome model list is replaced only when it changed", "JSON.stringify(o.catalogue) !== JSON.stringify(w.cat)" in wl)


# ---------------------------------------------------------------- service
def phase_service():
    plain = call("GET", "/api/state")
    check("GET /api/state without since answers as before (the whole state, no revision)",
          plain.get("_code") == 200 and "tasks" in plain and "rev" not in plain and "full" not in plain, list(plain)[:8])
    f = call("GET", "/api/state?since=0")
    check("GET /api/state?since=0 gets the whole state with a revision", f.get("_code") == 200 and f.get("rev") and "tasks" in (f.get("full") or {}),
          list(f)[:6])
    rev = f.get("rev", "")

    def quiet():
        nonlocal rev
        d = call("GET", "/api/state?since=" + rev)
        if d.get("rev") == rev and set(d.get("changed", {})) <= {"time", "load", "task_load"}:
            return d
        rev = d.get("rev", rev)
        return None
    d = wait(quiet, 20, 1.0)
    check("an idle answer holds only the clock and the load (nothing to redraw)", d is not None and "full" not in d and d.get("gone") == [],
          d)
    code, raw_full = call("GET", "/api/state?since=0", raw=True)
    code2, raw_idle = call("GET", "/api/state?since=" + rev, raw=True)
    check("an idle answer is a small fraction of the whole state", code == 200 and code2 == 200 and len(raw_idle) * 4 < len(raw_full),
          f"{len(raw_idle)} vs {len(raw_full)}")
    tid = call("POST", "/api/tasks", {"prompt": "Say hello in five words"}).get("id")
    d2 = wait(lambda: (lambda x: x if "tasks" in x.get("changed", {}) else None)(call("GET", "/api/state?since=" + rev)), 20, 0.5)
    check("a new task comes as a change of the tasks, with a new revision",
          d2 is not None and d2.get("rev") != rev and any(t.get("id") == tid for t in d2["changed"]["tasks"]), d2 and list(d2.get("changed", {})))
    u = call("GET", "/api/state?since=not-a-revision")
    check("an unknown revision (a restarted service, another desk) gets the whole state", "full" in u and u.get("rev"))
    wait(lambda: any(t.get("id") == tid and t.get("status") in ("done", "failed", "stopped") for t in call("GET", "/api/state").get("tasks", [])), 40, 0.5)
    m = call("GET", "/api/models")
    check("GET /api/models lists the installed models for the model menu", m.get("_code") == 200 and isinstance(m.get("installed"), list)
          and any(x.get("kind") == "chat" for x in m.get("installed", [])), m)


# ---------------------------------------------------------------- qml
def qml_env():
    return dict(os.environ, QT_QPA_PLATFORM="offscreen", QML_XHR_ALLOW_FILE_READ="1", XDG_RUNTIME_DIR=os.environ.get("XDG_RUNTIME_DIR") or "/tmp")


ERR = re.compile(r"(Error|TypeError|ReferenceError|is not defined|Cannot assign|Unable to assign|not a type|failed to load|Binding loop)")


def snap(name, theme, hook, page="desk", fixture=False, delay=5000, keep=True):
    out = a.out or "/tmp"
    png = os.path.join(out, f"{name}.png")
    args = [QML, os.path.join(TD, "main.qml"), "--", "--api=" + B, "--token-file=" + a.token_file, "--size=1280x800",
            f"--snapshot={png}:{delay}:{page}:{theme}:{hook}"]
    if fixture:
        args.append("--fixture=" + os.path.join(SRC, "tests/fixtures/desk082"))
    try:
        p = subprocess.run(args, env=qml_env(), capture_output=True, text=True, timeout=90 * SCALE, cwd=TD)
        log = p.stderr + p.stdout
    except subprocess.TimeoutExpired as e:
        log = "TIMEOUT " + str(e.stderr or "")
    errs = [x for x in log.splitlines() if ERR.search(x) and "/tests/" not in x]
    ok = "snapshot saved true" in log and os.path.exists(png) and os.path.getsize(png) > 10000
    if not keep and os.path.exists(png):
        os.remove(png)
    return ok, errs, log


def lum(h):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4   # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def flat(c, under):
    """A colour as #rrggbb, laid over `under` when it has alpha (#aarrggbb)."""
    c = c.lstrip("#")
    if len(c) == 8:
        al = int(c[:2], 16) / 255
        u = under.lstrip("#")[-6:]
        return "#" + "".join(f"{round(int(c[2 + i:4 + i], 16) * al + int(u[i:i + 2], 16) * (1 - al)):02x}" for i in (0, 2, 4))
    return "#" + c[-6:]


def ratio(fg, bg):
    l1, l2 = sorted((lum(fg), lum(bg)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def phase_qml():
    themes = ("default", "helm", "aurora")
    for th in themes:
        for kind, hook, fx in (("idle", "", False), ("acting", "acting", True), ("model-menu", "model", False)):
            ok, errs, log = snap(f"{th}-{kind}", th, hook, fixture=fx)
            check(f"QML {th}: Home {kind} draws with no errors", ok and not errs, errs[:4] or log[-400:])
        ok, errs, log = snap(f"contrast-{th}", th, "contrast", keep=False)
        m = re.search(r"CONTRAST (\[.*\])", log)
        pairs = json.loads(m.group(1)) if m else []
        card = next((p[2] for p in pairs if p[0] == "text on card"), "#000000")
        low = []
        for name, fg, bg in pairs:
            b = flat(bg, card)
            r = ratio(flat(fg, b), b)
            if r < 4.5:
                low.append(f"{name} {r:.2f}")
        check(f"contrast {th}: every new text pair is at least 4.5:1 ({len(pairs)} pairs)", pairs and not low, low or log[-300:])
    extra = (("aurora-deck-tray", "aurora", "deck-tray", False), ("aurora-panels-open", "aurora", "home-both", False),
             ("aurora-search-ask-open", "aurora", "search-open,ask-open", False), ("aurora-stopped", "aurora", "stop", True),
             ("default-rings", "default", "home-rings", False), ("default-task-card", "default", "card", False),
             ("aurora-start-screen", "aurora", "desk-start", False), ("helm-deck-tray", "helm", "deck-tray", False))
    for name, th, hook, fx in extra:
        ok, errs, log = snap(name, th, hook, fixture=fx)
        check(f"QML {name} draws with no errors", ok and not errs, errs[:4] or log[-400:])

    def stoplog(hook, fx=True):
        ok, errs, log = snap("stoplog", "aurora", hook, fixture=fx, keep=False)
        m = re.search(r"STOPLOG (\{.*\})", log)
        return json.loads(m.group(1)) if m else {"log": log[-300:]}
    s = stoplog("stop-log", False)
    check("Stop idle: a quiet 36 px icon with no words", s.get("mode") == "idle" and s.get("width") == 36 and s.get("label") == "", s)
    s = stoplog("stop-log-acting")
    check("Stop while acting: the red 'AI acting · Stop' pill with a pulsing light", s.get("mode") == "acting"
          and s.get("label") == "AI acting · Stop" and s.get("pulsing") is True and s.get("width", 0) > 100, s)
    s = stoplog("stop-log-still")
    check("Stop while acting with reduced motion: the same pill, the light doesn't pulse", s.get("mode") == "acting"
          and s.get("pulsing") is False and s.get("motion") is False, s)
    s = stoplog("stop-log-frozen")
    check("Stop after stopping: reads Stopped", s.get("mode") == "stopped" and s.get("label") == "Stopped", s)
    s = stoplog("model-log", False)
    check("model menu: opens from the icon and lists the installed chat models", s.get("menu") is True and s.get("rows", 0) >= 1, s)
    ok, errs, log = snap("close", "aurora", "try-close", keep=False)
    m = re.search(r"CLOSE refused=(\d+) visible=(\w+)", log)
    check("DK-2: Alt+F4's close request leaves the desk open", m is not None and m.group(1) == "1" and m.group(2) == "true", log[-300:])


# ---------------------------------------------------------------- idle
def cpu_ticks(pid):
    with open(f"/proc/{pid}/stat") as f:
        v = f.read().rsplit(")", 1)[1].split()
    return int(v[11]) + int(v[12])


def phase_idle():
    secs = int(os.environ.get("DESK082_IDLE_S") or 40)
    log = os.path.join(a.out or "/tmp", "desk082-idle.log")
    with open(log, "w") as lf:
        p = subprocess.Popen([QML, os.path.join(TD, "main.qml"), "--", "--api=" + B, "--token-file=" + a.token_file, "--size=1280x800",
                              "--report-idle=5000"], env=qml_env(), stdout=lf, stderr=subprocess.STDOUT, cwd=TD)
    try:
        time.sleep(20 * SCALE)               # start, first full state, Home's first reads
        hz = os.sysconf("SC_CLK_TCK")
        t0, c0 = time.time(), cpu_ticks(p.pid)
        time.sleep(secs)
        t1, c1 = time.time(), cpu_ticks(p.pid)
        alive = p.poll() is None
    finally:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
    text = open(log).read()
    if not a.out:
        os.remove(log)
    rows = [(int(x), int(y), int(z)) for x, y, z in re.findall(r"IDLE applies=(\d+) polls=(\d+) t=(\d+)", text)]
    win = [r for r in rows if t0 * 1000 <= r[2] <= t1 * 1000 + 100]
    pct = 100.0 * (c1 - c0) / hz / (t1 - t0)
    print(f"idle: {pct:.1f}% CPU over {t1 - t0:.0f} s; reports {win[:1]}..{win[-1:]}", flush=True)
    check("idle: the desk keeps asking the service (it is not stalled)", alive and len(win) >= 2 and win[-1][1] > win[0][1] + secs // 2,
          rows[-3:] or text[-300:])
    check("DK-1 idle: the state is not replaced while nothing changes", len(win) >= 2 and win[-1][0] == win[0][0], win)
    errs = [x for x in text.splitlines() if ERR.search(x)]
    check("idle: no QML errors while running", not errs, errs[:4])
    check(f"DK-1 idle: the desk uses under 5% CPU when idle (measured {pct:.1f}%)", pct < 5.0, f"{pct:.1f}%")


{"unit": phase_unit, "static": phase_static, "service": phase_service, "qml": phase_qml, "idle": phase_idle}[a.phase]()
print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
