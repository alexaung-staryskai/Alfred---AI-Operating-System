#!/usr/bin/env python3
"""v0.8.2 look tests (tests/run-look082-test.sh): three themes (HUD removed, Y1), window frames that follow the theme
(Y3), moving and placing windows (Y2), text contrast in every theme (#98, UI-1) and the ARM64 start-up screen settings
(#81, BS-4).

  look082_test.py --phase service|hud|static|labwc --base http://127.0.0.1:11200 --home DIR --src DIR

service  a new data folder whose home has the labwc settings from /etc/skel-aios: the frames start on Aurora; picking
         Helm, then Default, rewrites <theme><name> in ~/.config/labwc/rc.xml and asks labwc to reload each time (the
         reload is written to a log in tests, never sent to a real labwc); picking the same theme again asks nothing;
         an old "hud" saves as Default; a made-up theme is refused.
hud      a data folder saved with the HUD theme: it opens as Default, saves Default, and the frames follow.
static   the files: three themes in aiosd, the desk and Settings; every text colour of every theme passes 4.5:1 on
         every surface, and every filled colour with its ink; switch tracks 3:1; frame colours 4.5:1; the frame
         styles in the image match aiosd/frames.py; the labwc settings (placement, Super+drag, Super+Home, the
         theme name); frames.py on its own (name kept, font names left alone, stock frames when a style is missing,
         a broken file left as it was); the ARM64 boot menu, installed-disk GRUB and Plymouth settings, amd64 unchanged.
labwc    only where labwc, grim and Qt's Wayland plugin are installed (else one SKIP line): a headless labwc with the
         Svareon settings; two task windows open apart; their title bars have the Aurora frame; switching the theme
         recolours the open windows (SIGHUP); pictures go to --renders.
Prints "RESULT n/m passed" and exits non-zero when anything fails.

Licensed under the Apache License, Version 2.0.
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

ap = argparse.ArgumentParser()
ap.add_argument("--phase", required=True, choices=("service", "hud", "static", "labwc"))
ap.add_argument("--base", default="http://127.0.0.1:11200")
ap.add_argument("--home", default="")
ap.add_argument("--src", default="/opt/aios")
ap.add_argument("--reload-log", default="")
ap.add_argument("--renders", default="")
a = ap.parse_args()
B = a.base
res = []
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
TOKEN = os.environ.get("AIOS_TOKEN", "")
THEMES = ["default", "helm", "aurora"]
sys.path.insert(0, os.path.join(a.src, "aiosd"))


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


def read(p):
    with open(os.path.join(a.src, p), encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- contrast (WCAG 2.1 relative luminance)
def rgb(h):
    h = h.strip().strip('"').lstrip("#")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def lum(c):
    f = [(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for v in c]
    return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]


def ratio(x, y):
    lx, ly = sorted([lum(x), lum(y)])
    return (ly + 0.05) / (lx + 0.05)


def rc_name(home):
    import frames
    with open(os.path.join(home, ".config", "labwc", "rc.xml"), encoding="utf-8") as f:
        return frames.name_in(f.read())


def reloads():
    try:
        with open(a.reload_log, encoding="utf-8") as f:
            return len(f.read().split())
    except OSError:
        return 0


def wait_name(home, want, secs=10):
    end = time.time() + secs * SCALE
    got = None
    while time.time() < end:
        try:
            got = rc_name(home)
        except OSError:
            got = None
        if got == want:
            return got
        time.sleep(0.2)
    return got


# ================================================================ service
if a.phase == "service":
    st = call("GET", "/api/state")
    check("a new data folder starts on Aurora", st.get("theme") == "aurora", st.get("theme"))
    check("the frames start on Aurora (rc.xml names Svareon-Aurora)", wait_name(a.home, "Svareon-Aurora") == "Svareon-Aurora",
          rc_name(a.home))
    n0 = reloads()
    r = call("POST", "/api/settings", {"theme": "helm"})
    check("picking Helm saves", r.get("_code") == 200 and call("GET", "/api/state").get("theme") == "helm", r)
    check("picking Helm switches the frames to Svareon-Helm", wait_name(a.home, "Svareon-Helm") == "Svareon-Helm", rc_name(a.home))
    time.sleep(0.5)
    check("and asks labwc to reload once, so open windows recolour at once", reloads() == n0 + 1, (n0, reloads()))
    r = call("POST", "/api/settings", {"theme": "default"})
    check("picking Default switches the frames to Svareon-Default",
          r.get("_code") == 200 and wait_name(a.home, "Svareon-Default") == "Svareon-Default", rc_name(a.home))
    time.sleep(0.5)
    check("and reloads again", reloads() == n0 + 2, (n0, reloads()))
    call("POST", "/api/settings", {"theme": "default"})
    time.sleep(1.0)
    check("picking the same theme again asks labwc nothing", reloads() == n0 + 2, (n0, reloads()))
    with open(os.path.join(a.home, ".config", "labwc", "rc.xml"), encoding="utf-8") as f:
        rc = f.read()
    check("the rest of rc.xml is kept (keys, window rules, the theme font)",
          "aios-stop" in rc and 'title="* · Svareon"' in rc and '<font name="Ubuntu Sans"' in rc and "W-Home" in rc)
    r = call("POST", "/api/settings", {"theme": "hud"})
    check('an old "hud" (a script or an old phone page) saves as Default',
          r.get("_code") == 200 and call("GET", "/api/state").get("theme") == "default", r)
    r = call("POST", "/api/settings", {"theme": "neon"})
    check("a made-up theme is still refused", r.get("_code") == 400, r)
    s = call("GET", "/api/settings")
    check("Settings says Default", s.get("theme") == "default", s.get("theme"))
    r = call("POST", "/api/settings", {"theme": "aurora"})
    check("back to Aurora: frames follow", r.get("_code") == 200 and wait_name(a.home, "Svareon-Aurora") == "Svareon-Aurora")

# ================================================================ hud
if a.phase == "hud":
    st = call("GET", "/api/state")
    check("a saved HUD theme opens as Default", st.get("theme") == "default", st.get("theme"))
    s = call("GET", "/api/settings")
    check("Settings says Default too", s.get("theme") == "default", s.get("theme"))
    import sqlite3
    db = sqlite3.connect(os.path.join(a.home, ".local", "share", "aios", "aios.db"))
    row = db.execute("SELECT value FROM settings WHERE key='theme'").fetchone()
    check("Default is now saved, so HUD is gone for good", row is not None and json.loads(row[0]) == "default", row)
    check("the frames follow (Svareon-Default)", wait_name(a.home, "Svareon-Default") == "Svareon-Default", rc_name(a.home))
    ph = read("aiosd/phone.py")
    check("the phone page's look follows the three themes (HUD shows as Default)",
          'return t if t in ("helm", "aurora") else "default"' in ph and '"hud"' not in ph)

# ================================================================ static
if a.phase == "static":
    import frames
    import look
    check("aiosd has three themes: Default, Helm, Aurora", look.THEMES == ("default", "helm", "aurora")
          and set(look.NAMES) == set(look.THEMES) and look.NEW_INSTALL_THEME == "aurora")
    check('a saved "hud" reads as Default', look.normalize("hud") == "default" and look.normalize("HUD") == "default"
          and look.normalize("helm") == "helm")

    class FakeStore:
        def __init__(self, v):
            self.v = {"theme": v} if v is not None else {}

        def setting(self, k, d=None):
            return self.v.get(k, d)

        def set_setting(self, k, v):
            self.v[k] = v
    fs = FakeStore("hud")
    check("first start after the update: someone on HUD moves to Default, saved",
          look.settle_theme(fs, False) == "default" and fs.v["theme"] == "default")
    check("theme() never answers hud", look.theme(FakeStore("hud")) == "default")

    m = read("taskdesk/main.qml")
    allm = re.search(r"readonly property var all: \[(.*?)\]\]", m, re.S)
    ids = re.findall(r'\["(\w+)", "(\w+)"', allm.group(1)) if allm else []
    check("the desk offers exactly three themes (Settings and the Themes menu read th.all)",
          [i for i, _ in ids] == THEMES and [n for _, n in ids] == ["Default", "Helm", "Aurora"], ids)
    check("th.hud is always false (anything that still asks for it gets the Default look)",
          "readonly property bool hud: false" in m and 'app.themeName === "hud"' not in m)
    check("Settings and the Themes menu list th.all", "model: app.th.all" in read("taskdesk/SettingsPage.qml")
          and "model: app.th.all" in read("taskdesk/ThemesMenu.qml"))
    check("no HUD in the Settings search words or the desk's search list",
          "hud" not in read("taskdesk/settingsnav.js").lower() and "Default, HUD" not in m)

    # ---- #98: the palette
    cs = dict(re.findall(r'readonly property color (c\d): "(#[0-9A-Fa-f]{6})"', m))
    th = {}
    for mm in re.finditer(r"readonly property color (\w+): pick\(", m):
        i = j = mm.end()
        d = 1
        while d:
            d += {"(": 1, ")": -1}.get(m[j], 0)
            j += 1
        parts, depth, cur = [], 0, ""
        for ch in m[i:j - 1]:
            depth += {"(": 1, ")": -1}.get(ch, 0)
            if ch == "," and depth == 0:
                parts.append(cur.strip())
                cur = ""
            else:
                cur += ch
        parts.append(cur.strip())
        th[mm.group(1)] = parts
    th["primary"] = [th["accent"][0], th["accent"][1], "c1", th["accent"][3]]
    IDX = {"default": 0, "helm": 2, "aurora": 3}
    ser = re.search(r"readonly property var series: helm \? \[([^\]]*)\]\s*: aurora \? \[([^\]]*)\]\s*: \[([^\]]*)\]", m)
    series = {"helm": ser.group(1), "aurora": ser.group(2), "default": ser.group(3)} if ser else {}

    def col(name, t, over=None):
        v = th[name][IDX[t]] if name in th else name
        v = cs.get(v, v).strip('"')
        if v.startswith("Qt.rgba"):
            r_, g_, b_, al = [float(x) for x in re.findall(r"[\d.]+", v[7:])]
            base = over or col("card", t)
            return [c * al + base[k] * (1 - al) for k, c in enumerate([r_, g_, b_])]
        return rgb(v)
    check("the palette was read (every colour below found in main.qml)", all(
        k in th for k in ("bg", "card", "soft", "button", "hover", "rail", "codeBg", "topBar", "text", "muted", "accent",
                          "amber", "amberText", "amberSoft", "danger", "dangerSoft", "good", "inkAccent", "inkAmber",
                          "inkDanger", "inkGood", "inkSeries", "switchOff", "line")) and len(series) == 3, sorted(th))
    SURF = ("bg", "card", "soft", "button", "hover", "rail", "codeBg", "topBar")
    TEXT = ("text", "muted", "accent", "primary", "amber", "amberText", "danger", "good")
    for t in THEMES:
        bad = []
        for tx in TEXT:
            for s in SURF:
                r = ratio(col(tx, t), col(s, t))
                if r < 4.5:
                    bad.append(f"{tx} on {s} {r:.2f}")
        for tx, s in (("amber", "amberSoft"), ("amberText", "amberSoft"), ("text", "amberSoft"), ("muted", "amberSoft"),
                      ("danger", "dangerSoft"), ("text", "dangerSoft"), ("muted", "dangerSoft")):
            r = ratio(col(tx, t), col(s, t))
            if r < 4.5:
                bad.append(f"{tx} on {s} {r:.2f}")
        check(f"#98 {t}: every text colour passes 4.5:1 on every surface", not bad, bad)
        bad = []
        for f_, ink in (("accent", "inkAccent"), ("primary", "inkAccent"), ("amber", "inkAmber"), ("danger", "inkDanger"),
                        ("good", "inkGood")):
            r = ratio(col(f_, t), col(ink, t))
            if r < 4.5:
                bad.append(f"{ink} on {f_} {r:.2f}")
        for c in [x.strip() for x in series.get(t, "").split(",") if x.strip()]:
            r = ratio(col(c, t), col("inkSeries", t))
            if r < 4.5:
                bad.append(f"inkSeries on {c} {r:.2f}")
        check(f"#98 {t}: ink on every filled colour (buttons, badges, chart and calendar colours) passes 4.5:1", not bad, bad)
        bad = [f"{s} {ratio(col('switchOff', t), col(s, t)):.2f}" for s in ("card", "bg", "button")
               if ratio(col("switchOff", t), col(s, t)) < 3.0]
        check(f"#98 {t}: a switch's off track keeps 3:1 against the card and the page", not bad, bad)
    qml = {f: open(os.path.join(a.src, "taskdesk", f), encoding="utf-8").read()
           for f in os.listdir(os.path.join(a.src, "taskdesk")) if f.endswith(".qml")}
    hard = [f for f, s in qml.items() if re.search(r'selectedTextColor: "#(?:fff|ffffff)"', s)]
    check("#98 selected text takes the theme's ink, not a fixed white (white on teal or gold was 1.7 to 2.3:1)", not hard, hard)
    tracks, knobs = [], 0
    for f, s in qml.items():      # a switch: a white knob that slides (x: on ? 21 : 3); its track is the line(s) above
        ls = s.splitlines()
        for i, l in enumerate(ls):
            if re.search(r'x: [^;\n]*\? \d+ : \d+;[^\n]*color: "#ffffff"', l) or \
                    re.search(r'color: "#ffffff"[^\n]*x: [^;\n]*\? \d+ : \d+', l):
                knobs += 1
                above = "\n".join(ls[max(0, i - 3):i + 1])
                if "app.th.switchOff" not in above:
                    tracks.append(f"{f}:{i + 1}")
    tracks = tracks if knobs >= 6 else tracks + [f"only {knobs} switches found"]
    check("#98 every on/off switch uses the theme's switchOff colour for its off track", not tracks
          and "app.th.switchOff" in qml["Switch2.qml"], tracks)

    # ---- Y3: frames
    for t in THEMES:
        c = frames.FRAMES[t]
        bad = [f"{x} on {y} {ratio(rgb(c[x]), rgb(c[y])):.2f}" for x, y in frames.TEXT_PAIRS if ratio(rgb(c[x]), rgb(c[y])) < 4.5]
        check(f"Y3 {t}: frame title text, buttons, menu and switcher text pass 4.5:1", not bad, bad)
        p = os.path.join(a.src, "overlay", "usr", "share", "themes", frames.DIR_NAMES[t], "openbox-3", "themerc")
        have = open(p, encoding="utf-8").read() if os.path.isfile(p) else ""
        check(f"Y3 {t}: the frame style in the image ({frames.DIR_NAMES[t]}) is the one frames.py makes", have == frames.themerc(t))
        keys = dict(l.split(": ", 1) for l in have.splitlines() if ": " in l and not l.startswith("#"))
        check(f"Y3 {t}: its title bar takes the theme's colours",
              keys.get("window.active.title.bg.color") == c["active.title"]
              and keys.get("window.active.label.text.color") == c["active.label"])
    check("Y3: each theme's frame differs", len({frames.FRAMES[t]["active.title"] for t in THEMES}) == 3)
    pal = {"default": th["card"][0], "helm": th["button"][2], "aurora": th["card"][3]}
    check("Y3: frame colours come from the desk's palette (Helm's and Aurora's title bars are desk colours)",
          frames.FRAMES["aurora"]["active.title"].lower() == pal["aurora"].strip('"').lower()
          and frames.FRAMES["helm"]["active.title"].lower() == pal["helm"].strip('"').lower(), pal)

    # frames.py on its own: a throw-away home and a stand-in reload
    tmp = tempfile.mkdtemp(prefix="look082-")
    try:
        home = os.path.join(tmp, "home")
        os.makedirs(os.path.join(home, ".config", "labwc"))
        tdir = os.path.join(a.src, "overlay", "usr", "share", "themes")
        rcp = os.path.join(home, ".config", "labwc", "rc.xml")
        shutil.copy(os.path.join(a.src, "overlay", "etc", "skel-aios", ".config", "labwc", "rc.xml"), rcp)
        calls = []
        ok, what = frames.apply("helm", home, tdir, reload=lambda: calls.append(1) or True)
        check("frames.apply: Helm writes Svareon-Helm and reloads once", ok and rc_name(home) == "Svareon-Helm" and calls == [1], what)
        ok, what = frames.apply("helm", home, tdir, reload=lambda: calls.append(1) or True)
        check("frames.apply: the same theme again changes nothing and reloads nothing", ok and calls == [1], what)
        ok, what = frames.apply("default", os.path.join(tmp, "nohome"), tdir, reload=lambda: calls.append(1) or True)
        check("frames.apply: no labwc settings (a server, a test): nothing written, no reload", not ok and calls == [1], what)
        empty = os.path.join(tmp, "empty-themes")
        os.makedirs(empty)
        ok, what = frames.apply("aurora", home, empty, reload=lambda: calls.append(1) or True)
        check("frames.apply: a theme with no frame style falls back to labwc's stock frame (name taken out)",
              not ok and rc_name(home) == "" and calls == [1, 1] and "<theme><cornerRadius>" in open(rcp).read(), what)
        with open(rcp, "w") as f:
            f.write("<labwc_config><theme><font place=\"ActiveWindow\"><name>sans</name></font></theme></labwc_config>")
        frames.apply("aurora", home, tdir, reload=lambda: True)
        txt = open(rcp).read()
        check("frames.apply: a font's <name> inside <theme> is left alone", rc_name(home) == "Svareon-Aurora"
              and "<name>sans</name>" in txt, txt)
        with open(rcp, "w") as f:
            f.write("<labwc_config><keyboard><default /></keyboard></labwc_config>")
        frames.apply("helm", home, tdir, reload=lambda: True)
        check("frames.apply: an rc.xml with no <theme> gets one", rc_name(home) == "Svareon-Helm")
        broken = "<labwc_config><theme></labwc_config>"
        with open(rcp, "w") as f:
            f.write(broken)
        ok, what = frames.apply("helm", home, tdir, reload=lambda: calls.append(1) or True)
        check("frames.apply: a file labwc couldn't read is left exactly as it was, no reload, no error",
              not ok and open(rcp).read() == broken and calls == [1, 1], what)
        st0 = os.environ.get("AIOS_TEST_MODE")
        os.environ["AIOS_TEST_MODE"] = "1"
        os.environ["AIOS_FRAME_RELOAD_LOG"] = os.path.join(tmp, "reload.log")
        try:
            check("frames.reconfigure in tests writes a line and never signals a real labwc",
                  frames.reconfigure(env={"LABWC_PID": "1"}) is True and open(os.path.join(tmp, "reload.log")).read() == "reconfigure\n")
        finally:
            os.environ.pop("AIOS_FRAME_RELOAD_LOG", None)
            if st0 is None:
                os.environ.pop("AIOS_TEST_MODE", None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    pr = read("aiosd/protect.py")
    check("~/.config/labwc stays a protected place (no AI tool can write the frame name or the keys)", '".config/labwc"' in pr)
    sv = read("aiosd/aiosd.py")
    check("aiosd syncs the frames at start and after a theme change",
          "frames.sync(look.theme(self.store))" in sv and "frames.sync(look.theme(s.store))" in sv)

    # ---- Y2 + Y3: labwc settings (labwc 0.7.1 in Ubuntu 24.04: placement center|automatic|cursor)
    rcx = read("overlay/etc/skel-aios/.config/labwc/rc.xml")
    root = ET.fromstring(rcx.encode())
    check("rc.xml parses", root.tag == "labwc_config")
    check("Y3: a new home starts with the Aurora frames", root.findtext("theme/name") == "Svareon-Aurora")
    check("Y2: new windows open where they overlap others least (two task windows open apart)",
          root.findtext("placement/policy") == "automatic")
    mouse = root.find("mouse")
    frame = [c for c in (mouse.findall("context") if mouse is not None else []) if c.get("name") == "Frame"]
    drag = [mb for c in frame for mb in c.findall("mousebind") if mb.get("button") == "W-Left" and mb.get("action") == "Drag"]
    check("Y2: labwc's own binds stay (drag by the title bar) and Super+drag anywhere moves a window",
          mouse is not None and mouse.find("default") is not None and len(drag) == 1
          and drag[0].find(".//else/action").get("name") == "Move"
          and drag[0].find(".//query").get("title") == "Svareon")
    keys = {k.get("key"): k for k in root.findall("keyboard/keybind")}
    home_k = keys.get("W-Home")
    acts = [x.get("name") for x in home_k.findall(".//else/action")] if home_k is not None else []
    check("Y2: Super+Home brings every window (not the desk) back on screen",
          home_k is not None and home_k.find("action").get("name") == "ForEach" and acts == ["FitToOutput", "AutoPlace"]
          and home_k.find(".//query").get("title") == "Svareon", acts)
    check("the Stop key, the desk rule and the task-window title bars are still there",
          "W-Escape" in keys and 'title="Svareon" serverDecoration="no"' in rcx and 'title="* · Svareon" serverDecoration="yes"' in rcx)

    # ---- #81: ARM64 start-up screen
    bi = os.path.join(a.src, "build", "build-iso.sh")
    out = {}
    tmp = tempfile.mkdtemp(prefix="look082-boot-")
    try:
        for arch in ("amd64", "arm64"):
            g = os.path.join(tmp, f"grub-{arch}.cfg")
            r = os.path.join(tmp, f"root-{arch}")
            os.makedirs(os.path.join(r, "etc", "plymouth"))
            shutil.copy(os.path.join(a.src, "overlay", "etc", "plymouth", "plymouthd.conf"), os.path.join(r, "etc", "plymouth"))
            p = subprocess.run(["bash", "-c", f'source "{bi}"; ARCH={arch}; live_grub_cfg "{g}"; arm64_boot_settings "{r}"'],
                               capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", "WORK": tmp + "/work"})
            out[arch] = (p.returncode, open(g).read() if os.path.isfile(g) else "",
                         open(os.path.join(r, "etc", "plymouth", "plymouthd.conf")).read(), p.stderr)
        ver = read("VERSION").strip()
        base_cfg = read("build/grub.cfg").replace("@VERSION@", ver)
        check("#81 amd64: the live boot menu is exactly as before", out["amd64"][0] == 0 and out["amd64"][1] == base_cfg, out["amd64"][3])
        ent = re.findall(r'menuentry "([^"]+)" \{\n\s+linux ([^\n]+)', out["arm64"][1])
        check("#81 arm64: the Start entry lets Plymouth draw on the firmware screen at once (plymouth.use-simpledrm)",
              ent and "plymouth.use-simpledrm" in ent[0][1].split() and "splash" in ent[0][1].split(), ent[:1])
        check("#81 arm64: Safe graphics and Self-test stay without a start-up screen, serial on ttyAMA0",
              len(ent) == 3 and all("plymouth.use-simpledrm" not in e[1] for e in ent[1:])
              and "console=ttyAMA0,115200" in ent[2][1] and "ttyS0" not in out["arm64"][1], ent[1:])
        check("#81 amd64: Plymouth still waits 8 seconds for a display", re.search(r"^DeviceTimeout=8$", out["amd64"][2], re.M))
        check("#81 arm64: Plymouth waits longer for a display (30 s); nothing else waits on it",
              re.search(r"^DeviceTimeout=30$", out["arm64"][2], re.M) and "ShowDelay=0" in out["arm64"][2])
        bt = read("build/build-iso.sh")
        check("#81 the image gets the ARM64 display wait before its start-up files are made",
              0 < bt.find('arm64_boot_settings "$ROOTFS"') < bt.find("update-initramfs -u -k all")
              and 'live_grub_cfg "$ISODIR/boot/grub/grub.cfg"' in bt)
        ib = os.path.join(a.src, "overlay", "opt", "aios", "bin", "aios-install-boot")
        for arch, want in (("arm64", '"quiet splash plymouth.use-simpledrm"'), ("amd64", '"quiet splash"')):
            t = os.path.join(tmp, "target-" + arch)
            os.makedirs(os.path.join(t, "etc", "default"))
            with open(os.path.join(t, "etc", "default", "grub"), "w") as f:
                f.write('GRUB_DEFAULT=0\nGRUB_CMDLINE_LINUX_DEFAULT="quiet splash"\nGRUB_CMDLINE_LINUX=""\n')
            env = {"PATH": "/usr/bin:/bin", "AIOS_BOOT_ARCH": arch}
            subprocess.run([ib, "setup", t, os.path.join(tmp, "nolive")], capture_output=True, env=env)
            subprocess.run([ib, "setup", t, os.path.join(tmp, "nolive")], capture_output=True, env=env)
            gd = open(os.path.join(t, "etc", "default", "grub")).read()
            lines = re.findall(r"^GRUB_CMDLINE_LINUX_DEFAULT=(.*)$", gd, re.M)
            check(f"#81 installed disk, {arch}: GRUB_CMDLINE_LINUX_DEFAULT={want}, written once (setup run twice)",
                  lines == [want], gd)
            cfg = os.path.join(t, "boot", "grub", "grub.cfg")
            os.makedirs(os.path.dirname(cfg), exist_ok=True)
            with open(cfg, "w") as f:
                f.write("linux /boot/vmlinuz-6.8.0-1 root=UUID=x ro quiet splash\n")
            p = subprocess.run([ib, "check", t, "6.8.0-1"], capture_output=True, text=True,
                               env={**env, "LSINITRAMFS": "true"})
            said = "plymouth.use-simpledrm" in p.stdout
            check(f"#81 installed disk, {arch}: the boot screen check " + ("reports" if arch == "arm64" else "doesn't ask for")
                  + " a missing plymouth.use-simpledrm", said == (arch == "arm64"), p.stdout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

# ================================================================ labwc (headless)
if a.phase == "labwc":
    qml_bin = "/usr/lib/qt6/bin/qml"
    plug = any(os.path.exists(p) for p in ("/usr/lib/x86_64-linux-gnu/qt6/plugins/platforms/libqwayland-generic.so",
                                          "/usr/lib/aarch64-linux-gnu/qt6/plugins/platforms/libqwayland-generic.so"))
    try:
        from PIL import Image
    except ImportError:
        Image = None
    if not (shutil.which("labwc") and shutil.which("grim") and os.path.exists(qml_bin) and plug and Image):
        print("SKIP labwc phase: needs labwc, grim, Qt's Wayland plugin and Pillow on this machine", flush=True)
        print(f"RESULT {sum(res)}/{len(res)} passed")
        sys.exit(0)
    import frames
    tmp = tempfile.mkdtemp(prefix="look082-labwc-")
    procs = []
    try:
        home = os.path.join(tmp, "home")
        run = os.path.join(tmp, "run")
        os.makedirs(os.path.join(home, ".config", "labwc"))
        os.makedirs(run, mode=0o700)
        shutil.copy(os.path.join(a.src, "overlay", "etc", "skel-aios", ".config", "labwc", "rc.xml"),
                    os.path.join(home, ".config", "labwc", "rc.xml"))
        shutil.copytree(os.path.join(a.src, "overlay", "usr", "share", "themes"), os.path.join(home, ".local", "share", "themes"))
        env = {"PATH": "/usr/bin:/bin", "HOME": home, "XDG_RUNTIME_DIR": run, "WLR_BACKENDS": "headless",
               "WLR_RENDERER": "pixman", "WLR_LIBINPUT_NO_DEVICES": "1", "WLR_HEADLESS_OUTPUTS": "1"}
        log = open(os.path.join(tmp, "labwc.log"), "w")
        lab = subprocess.Popen(["labwc", "-d"], env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        procs.append(lab)
        sock = None
        for _ in range(int(40 * SCALE)):
            time.sleep(0.25)
            names = [n for n in os.listdir(run) if n.startswith("wayland-") and not n.endswith(".lock")]
            if names:
                sock = names[0]
                break
        check("labwc starts with the Svareon settings", sock is not None and lab.poll() is None)
        time.sleep(1.0)
        txt = open(os.path.join(tmp, "labwc.log"), errors="replace").read()
        check("labwc reads the Aurora frame style", "Svareon-Aurora/openbox-3/themerc" in txt, txt[-600:])
        check("labwc takes both Frame binds (Super+drag)", txt.count("create mousebind for Frame") >= 2)
        wenv = {**env, "WAYLAND_DISPLAY": sock or "wayland-0", "QT_QPA_PLATFORM": "wayland", "QT_QUICK_BACKEND": "software",
                "QT_WAYLAND_DISABLE_WINDOWDECORATION": "1"}
        for k in ("WLR_BACKENDS", "WLR_RENDERER", "WLR_LIBINPUT_NO_DEVICES", "WLR_HEADLESS_OUTPUTS"):
            wenv.pop(k)
        # two task windows, each a solid colour so its place can be read from the picture
        q = os.path.join(tmp, "two.qml")
        with open(q, "w") as f:
            f.write('import QtQuick\nimport QtQuick.Window\n'
                    'Window { id: w1; title: "Task one · Svareon"; width: 460; height: 300; visible: true; color: "#ff00ff"\n'
                    '  Timer { interval: 1200; running: true; onTriggered: w2.visible = true }\n'
                    '  property var w2: Window { title: "Task two · Svareon"; width: 460; height: 300; visible: false; color: "#00ff00" } }\n')
        qp = subprocess.Popen([qml_bin, q], env=wenv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        procs.append(qp)
        time.sleep(4 * SCALE)

        def shot(name):
            p = os.path.join(tmp, name)
            subprocess.run(["grim", p], env=wenv, timeout=30, capture_output=True)
            return Image.open(p).convert("RGB") if os.path.isfile(p) else None

        def box(img, c):
            w, h = img.size
            px = img.load()
            xs, ys = [], []
            for y in range(0, h, 2):
                for x in range(0, w, 2):
                    if px[x, y] == c:
                        xs.append(x)
                        ys.append(y)
            return (min(xs), min(ys), max(xs), max(ys)) if xs else None
        img = shot("aurora.png")
        b1, b2 = (box(img, (255, 0, 255)), box(img, (0, 255, 0))) if img else (None, None)
        apart = b1 and b2 and (b1[2] < b2[0] or b2[2] < b1[0] or b1[3] < b2[1] or b2[3] < b1[1])
        check("Y2: two new task windows open apart (no overlap)", apart, (b1, b2))

        def title_px(img, b):
            return img.getpixel((b[0] + 6, max(0, b[1] - 6))) if b else None
        aur = frames.FRAMES["aurora"]
        want_a = {tuple(int(x * 255 + 0.5) for x in rgb(aur["active.title"])),
                  tuple(int(x * 255 + 0.5) for x in rgb(aur["inactive.title"]))}
        got = {title_px(img, b1), title_px(img, b2)} if img else set()
        check("Y3: the task windows' title bars have the Aurora frame (active and inactive)", got == want_a, (got, want_a))
        if a.renders and img:
            os.makedirs(a.renders, exist_ok=True)
            img.save(os.path.join(a.renders, "frames-aurora.png"))
        for t in ("helm", "default"):
            ok, what = frames.apply(t, home, os.path.join(home, ".local", "share", "themes"),
                                    reload=lambda: os.kill(lab.pid, signal.SIGHUP) or True)
            time.sleep(2 * SCALE)
            im2 = shot(t + ".png")
            fr = frames.FRAMES[t]
            want = {tuple(int(x * 255 + 0.5) for x in rgb(fr["active.title"])),
                    tuple(int(x * 255 + 0.5) for x in rgb(fr["inactive.title"]))}
            got2 = {title_px(im2, b1), title_px(im2, b2)} if im2 else set()
            check(f"Y3: switching to {t.capitalize()} recolours the open windows at once", ok and got2 == want, (what, got2, want))
            if a.renders and im2:
                im2.save(os.path.join(a.renders, f"frames-{t}.png"))
        check("labwc is still running after the reloads", lab.poll() is None)
    finally:
        for p in procs[::-1]:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except OSError:
                pass
            try:
                p.wait(timeout=10)
            except Exception:  # noqa: BLE001
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except OSError:
                    pass
        shutil.rmtree(tmp, ignore_errors=True)

print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if res and all(res) else 1)
