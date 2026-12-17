#!/usr/bin/env python3
"""Look tests (v0.7): themes, the welcome screen choice, the Deck's photos and the daily change, the Svareon
name and the boot screens, driven through aiosd against tests/fake_llama.py (tests/run-look-test.sh).

  look_test.py --phase fresh|again|older|static --base http://127.0.0.1:8470 --home DIR --src DIR

fresh   a new data folder: the theme starts on Aurora; every theme saves without a password, a made-up one is
        refused; welcome_hidden starts off, saves, reads "off" as off; the Deck starts on Wave glow and
        lists the eight photos; every photo and Calm save, a made-up wall is refused; "Change the Deck picture
        every morning" starts off, must be true or false, and turning it on marks today; /api/deck/shown moves
        to the next photo once on a new day, wraps after the last, goes from Calm to the first photo, leaves
        your own picture alone and does nothing when the switch is off. Ends on Helm with the box ticked.
again   the same data folder after a restart: Helm and welcome_hidden are kept, so is the daily switch.
older   a data folder from an older version (its settings have no theme): the theme is Default, and saved.
static  the files: the photos (JPEG, 1920x1080, 150 to 600 KB) and their credits, the logos, the three themes
        in the desk and in aiosd, no "Agent-OS" left on screens, the boot menu theme and start-up screen.
Prints "RESULT n/m passed" and exits non-zero when anything fails.

Licensed under the Apache License, Version 2.0.
"""
import argparse
import base64
import glob
import json
import os
import re
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--phase", required=True, choices=("fresh", "again", "older", "static"))
ap.add_argument("--base", default="http://127.0.0.1:8470")
ap.add_argument("--home", default="")
ap.add_argument("--src", default="/opt/aios")
ap.add_argument("--guard", default="")
a = ap.parse_args()
B = a.base
res = []
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
TOKEN = os.environ.get("AIOS_TOKEN", "")
PHOTOS = ["wave-glow", "swirl", "ribbon", "constellation", "star-arc", "orbit", "northern-lights", "glass-panes"]
THEMES = ["default", "helm", "aurora"]     # v0.8.2: HUD removed (tests/look082_test.py checks a saved HUD)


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
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:300]}" if detail and not ok else ""), flush=True)


def jpeg_size(path):
    """(width, height) from a JPEG's start-of-frame marker, without Pillow."""
    with open(path, "rb") as f:
        d = f.read()
    if d[:2] != b"\xff\xd8":
        return None
    i = 2
    while i < len(d) - 9:
        if d[i] != 0xFF:
            i += 1
            continue
        m = d[i + 1]
        if m in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", d[i + 5:i + 9])
            return w, h
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        i += 2 + struct.unpack(">H", d[i + 2:i + 4])[0]
    return None


def png_size(path):
    with open(path, "rb") as f:
        d = f.read(32)
    return struct.unpack(">II", d[16:24]) if d[:8] == b"\x89PNG\r\n\x1a\n" else None


def read(p):
    with open(os.path.join(a.src, p), encoding="utf-8") as f:
        return f.read()


def guard_boxes():
    """How many times the password box was shown (the stand-in helper notes each one)."""
    try:
        with open(os.path.join(a.guard, ".boxes")) as f:
            return len(f.read().split("\n")[:-1])
    except OSError:
        return 0


# ====================================================================== fresh
if a.phase == "fresh":
    st = call("GET", "/api/state")
    check("a new data folder starts on the Aurora theme", st.get("theme") == "aurora", st.get("theme"))
    s = call("GET", "/api/settings")
    check("Settings also says Aurora", s.get("theme") == "aurora", s.get("theme"))
    n0 = guard_boxes()
    for t in THEMES:
        r = call("POST", "/api/settings", {"theme": t})
        check(f"the {t} theme saves", r.get("_code") == 200 and call("GET", "/api/state").get("theme") == t, r)
    check("changing the theme never asks for the password", guard_boxes() == n0)
    r = call("POST", "/api/settings", {"theme": "neon"})
    check("a made-up theme is refused", r.get("_code") == 400, r)
    check("the refused theme changed nothing", call("GET", "/api/state").get("theme") == THEMES[-1])

    check("the welcome screen choice starts off", call("GET", "/api/state").get("welcome_hidden") is False)
    r = call("POST", "/api/settings", {"welcome_hidden": True})
    check("Don't show this again saves", r.get("_code") == 200 and call("GET", "/api/state").get("welcome_hidden") is True, r)
    check("Settings shows it too", call("GET", "/api/settings").get("welcome_hidden") is True)
    r = call("POST", "/api/settings", {"welcome_hidden": "off"})
    check("welcome_hidden is read as true or false, like the other switches",
          r.get("_code") == 200 and call("GET", "/api/state").get("welcome_hidden") is False, r)
    call("POST", "/api/settings", {"welcome_hidden": True})
    r = call("POST", "/api/settings", {"welcome_hidden": False})
    check("Show welcome screen (Help) turns it back off", call("GET", "/api/state").get("welcome_hidden") is False, r)
    check("the welcome choice never asks for the password", guard_boxes() == n0)

    d = call("GET", "/api/deck")
    check("the Deck starts on the Wave glow photo", d.get("wall") == "wave-glow", d.get("wall"))
    check("the Deck lists the eight photos in order",
          [p.get("id") for p in d.get("photos") or []] == PHOTOS, d.get("photos"))
    check("each photo has a name and a file",
          all(p.get("name") and re.match(r"^0[1-8]-[a-z-]+\.jpg$", p.get("file", "")) for p in d.get("photos") or []))
    check("Change the Deck picture every morning starts off", d.get("daily") is False, d.get("daily"))
    ok = True
    for w in PHOTOS + ["calm"]:
        r = call("POST", "/api/deck", {"wall": w})
        ok = ok and r.get("_code") == 200 and r.get("wall") == w
    check("every photo and Calm save as the Deck wallpaper", ok)
    for w in ["horizon", "dots", "grid", "plain"]:
        r = call("POST", "/api/deck", {"wall": w})
        ok = ok and r.get("_code") == 200
    check("the v0.6 patterns still save for anyone who picked them", ok)
    r = call("POST", "/api/deck", {"wall": "sunset"})
    check("a made-up wallpaper is refused", r.get("_code") == 400, r)
    r = call("POST", "/api/deck", {"daily": "on"})
    check("the daily switch must be true or false", r.get("_code") == 400, r)

    call("POST", "/api/deck", {"wall": "orbit"})
    today = time.strftime("%Y-%m-%d")
    r = call("POST", "/api/deck/shown", {})
    check("with the switch off, showing the Deck changes nothing", r.get("wall") == "orbit" and not r.get("changed"), r)
    r = call("POST", "/api/deck", {"daily": True})
    check("turning the switch on saves it and marks today", r.get("daily") is True and r.get("daily_day") == today, r)
    r = call("POST", "/api/deck/shown", {})
    check("the first show on the same day keeps the photo (the change starts tomorrow)",
          r.get("wall") == "orbit" and not r.get("changed"), r)
    r = call("POST", "/api/deck/shown", {"day": "2099-01-01"})
    check("the first show on a new day moves to the next photo",
          r.get("wall") == "northern-lights" and r.get("changed") is True and r.get("daily_day") == "2099-01-01", r)
    r = call("POST", "/api/deck/shown", {"day": "2099-01-01"})
    check("showing the Deck again that day changes nothing", r.get("wall") == "northern-lights" and not r.get("changed"), r)
    r = call("POST", "/api/deck/shown", {"day": "2099-01-02"})
    r = call("POST", "/api/deck/shown", {"day": "2099-01-03"})
    check("after the last photo it starts again from the first", r.get("wall") == "wave-glow", r.get("wall"))
    check("the change is saved", call("GET", "/api/deck").get("wall") == "wave-glow")
    call("POST", "/api/deck", {"wall": "calm"})
    r = call("POST", "/api/deck/shown", {"day": "2099-01-04"})
    check("from Calm the next morning goes to the first photo", r.get("wall") == "wave-glow", r.get("wall"))
    r = call("POST", "/api/deck/shown", {"day": "tomorrow"})
    check("a day that isn't a date counts as today", r.get("_code") == 200 and r.get("daily_day") == today, r)

    # your own picture stays, whatever the switch says
    pics = os.path.join(a.home, "Pictures")
    os.makedirs(pics, exist_ok=True)
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYPj/HwADAgH/eQ3JTwAAAABJRU5ErkJggg==")
    with open(os.path.join(pics, "mine.png"), "wb") as f:
        f.write(png)
    r = call("POST", "/api/deck/picture", {"path": os.path.join(pics, "mine.png")})
    check("your own picture can still be picked", r.get("_code") == 200 and r.get("wall") == "picture", r)
    r = call("POST", "/api/deck/shown", {"day": "2099-01-05"})
    check("the morning change leaves your own picture alone", r.get("wall") == "picture" and not r.get("changed"), r)
    call("POST", "/api/deck", {"wall": "ribbon"})

    call("POST", "/api/settings", {"theme": "helm"})
    call("POST", "/api/settings", {"welcome_hidden": True})
    check("ends on Helm with the welcome screen hidden",
          call("GET", "/api/state").get("theme") == "helm" and call("GET", "/api/state").get("welcome_hidden") is True)

# ====================================================================== again
elif a.phase == "again":
    st = call("GET", "/api/state")
    check("after a restart the theme you picked stays (Helm, not Aurora)", st.get("theme") == "helm", st.get("theme"))
    check("after a restart the welcome screen stays hidden", st.get("welcome_hidden") is True, st.get("welcome_hidden"))
    d = call("GET", "/api/deck")
    check("after a restart the Deck keeps its photo and the daily switch",
          d.get("wall") == "ribbon" and d.get("daily") is True and d.get("daily_day") == "2099-01-05", d)

# ====================================================================== older
elif a.phase == "older":
    st = call("GET", "/api/state")
    check("a data folder from an older version keeps the Default theme", st.get("theme") == "default", st.get("theme"))
    s = call("GET", "/api/settings")
    check("and Default is now saved, so it stays", s.get("theme") == "default", s.get("theme"))
    check("the welcome screen choice starts off there too", st.get("welcome_hidden") is False)

# ====================================================================== static
else:
    W = os.path.join(a.src, "taskdesk", "wallpapers")
    files = sorted(glob.glob(os.path.join(W, "0[1-8]-*.jpg")))
    check("eight photos come with Svareon", len(files) == 8, files)
    for f in files:
        size = os.path.getsize(f)
        check(f"{os.path.basename(f)} is a 1920x1080 JPEG of 150 to 600 KB",
              jpeg_size(f) == (1920, 1080) and 150_000 <= size <= 600_000, (jpeg_size(f), size))
    thumbs = sorted(glob.glob(os.path.join(W, "thumbs", "0[1-8]-*.jpg")))
    check("each photo has a small picture for the picker",
          [os.path.basename(t) for t in thumbs] == [os.path.basename(f) for f in files])
    cr = read("taskdesk/wallpapers/CREDITS.txt")
    check("the credits say the photos were made with ChatGPT",
          "ChatGPT" in cr and all(os.path.basename(f) in cr for f in files))
    sp = read("taskdesk/SettingsPage.qml")
    check("Settings > About credits the Deck pictures", "made with ChatGPT" in sp)
    check("the ADMIN guide credits the Deck pictures", "ChatGPT" in read("docs/ADMIN.md"))
    deck = read("aiosd/deckstate.py")
    check("aiosd lists the same eight photo files", all(os.path.basename(f) in deck for f in files))

    for n in ("wings-dark.png", "wings-light.png", "svareon-horizontal-dark.png", "svareon-stacked-dark.png"):
        check(f"the logo {n} is in taskdesk/brand", png_size(os.path.join(a.src, "taskdesk", "brand", n)) is not None)
    m = read("taskdesk/main.qml")
    check("the desk has the three themes (Default, Helm, Aurora; v0.8.2 took HUD out)",
          all(f'["{t}"' in m for t in THEMES) and '["hud"' not in m and "ThemesMenu" in m)
    check("the Aurora colours are in the desk", all(c in m for c in ("#071B33", "#0D2747", "#00BFA5", "#D4AF37", "#E8EDF3")))
    # v0.8 (build step 3i): Themes moved from the menu's Look section into Settings > Look > Appearance and themes
    check("the app menu shows the wings and one Settings row; Themes are under Settings > Look (no swatch row)",
          "wings-dark.png" in m and "themesRow" in m and 'text: "LOOK"' not in m
          and '"Look"' in read("taskdesk/settingsnav.js") and "Appearance and themes" in read("taskdesk/settingsnav.js"))
    look = read("aiosd/look.py")
    check("aiosd knows the three themes and starts new installs on Aurora",
          'THEMES = ("default", "helm", "aurora")' in look and 'NEW_INSTALL_THEME = "aurora"' in look)
    check("the phone page has Aurora too", ".th-aurora" in read("aiosd/web/phone/style.css"))

    left = []
    skip = {"GooglePage.qml", "ToolsPage.qml", "BrowserPage.qml"}      # the connections worker's pages (v0.7)
    for f in glob.glob(os.path.join(a.src, "taskdesk", "*.qml")) + glob.glob(os.path.join(a.src, "aiosd", "*.py")) \
            + glob.glob(os.path.join(a.src, "aiosd", "web", "phone", "*")) + [os.path.join(a.src, "build", "grub.cfg")]:
        if os.path.basename(f) in skip or not os.path.isfile(f):
            continue
        with open(f, encoding="utf-8", errors="replace") as fh:
            if "Agent-OS" in fh.read():
                left.append(os.path.basename(f))
    check('no "Agent-OS" left on screens, in aiosd or the boot menu (Svareon now)', not left, left)
    check("the ISO is named svareon-<version>-<distro>-<arch>.iso",
          'svareon-$VERSION-$DISTRO-$ARCH.iso' in read("build/build-iso.sh"))

    g = read("build/grub.cfg")
    entries = re.findall(r"menuentry \"([^\"]+)\" \{\n\s+linux ([^\n]+)", g)
    check("the boot menu waits 5 seconds", "set timeout=5" in g)
    check("the normal boot entry shows the start-up screen (quiet splash)",
          entries and "splash" in entries[0][1].split() and "quiet" in entries[0][1].split(), entries[:1])
    check("the safe graphics entry has no splash and no Plymouth",
          len(entries) > 1 and "splash" not in entries[1][1].split() and "plymouth.enable=0" in entries[1][1]
          and "nomodeset" in entries[1][1], entries[1:2])
    check("every entry still starts live-boot", all("boot=live" in e[1] for e in entries) and len(entries) == 3)
    check("the theme loads only when it's there, so GRUB's text menu is the fallback",
          'if [ -f "${prefix}/themes/svareon/theme.txt" ]' in g and "set theme=" in g)
    th = read("build/grub-theme/svareon/theme.txt")
    fonts = set(re.findall(r'"(DejaVu Sans (?:Regular|Bold) \d+)"', th))
    made = re.findall(r'"(DejaVuSans(?:-Bold)?)\.ttf:(dejavu-sans(?:-bold)?):(\d+)"', read("build/build-iso.sh"))
    have = {("DejaVu Sans Bold " if "-bold" in n else "DejaVu Sans Regular ") + s for _, n, s in made}
    check("every font the boot menu names is made by build-iso.sh with grub-mkfont",
          fonts and fonts <= have and "grub-mkfont" in read("build/build-iso.sh"), (fonts, have))
    check("every .pf2 that grub.cfg loads is one build-iso.sh makes",
          set(re.findall(r"themes/svareon/([a-z-]+-\d+)\.pf2", g)) == {f"{n}-{s}" for _, n, s in made})
    pics = re.findall(r'(?:file|_pixmap_style)\s*=\s*"([^"]+)"', th)
    gd = os.path.join(a.src, "build", "grub-theme", "svareon")
    check("every picture the boot menu names is there",
          all(glob.glob(os.path.join(gd, p.replace("*", "*"))) for p in pics) and len(glob.glob(os.path.join(gd, "select_*.png"))) == 9, pics)
    check("the boot menu has no empty box pattern (GRUB stops with a key press on one)", 'terminal-box: ""' not in th)

    pd = os.path.join(a.src, "overlay", "usr", "share", "plymouth", "themes", "svareon")
    r = subprocess.run([sys.executable, os.path.join(a.src, "tests", "check_plymouth_script.py"), os.path.join(pd, "svareon.plymouth")],
                       capture_output=True, text=True)
    check("the start-up screen's script parses and its pictures are there", r.returncode == 0, r.stdout + r.stderr)
    bi = read("build/build-iso.sh")
    i_alt, i_init = bi.find("default.plymouth default.plymouth"), bi.find("update-initramfs -u -k all")
    check("the start-up screen is made the default before the initramfs is built", 0 < i_alt < i_init)
    al = read("overlay/etc/systemd/system/getty@tty1.service.d/autologin.conf")
    check("Plymouth quits at the tty1 log-in, never stopping it and never waiting long",
          re.search(r"^ExecStartPre=-/usr/bin/timeout \d+ /usr/bin/plymouth quit", al, re.M) is not None)
    qw = read("overlay/etc/systemd/system/plymouth-quit-wait.service.d/svareon.conf")
    check("waiting for Plymouth to quit has a time limit", re.search(r"^TimeoutStartSec=\d+$", qw, re.M) is not None)

    # v0.7 first start (found in the boot-screen pictures): no light flash, no Ubuntu banner, no grey screen
    mq = read("taskdesk/main.qml")
    check("before the service answers, the desk draws Aurora, not the light Default",
          'property string themeName: st.theme || "aurora"' in mq)
    check("the screen behind the desk is midnight blue, like the start-up screen",
          read("overlay/etc/skel-aios/.config/labwc/autostart").startswith("swaybg -c '#071B33'"))
    check("the tty1 log-in shows no Ubuntu banner",
          "--noissue" in al and os.path.isfile(os.path.join(a.src, "overlay", "etc", "skel-aios", ".hushlogin")))

print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if res and all(res) else 1)
