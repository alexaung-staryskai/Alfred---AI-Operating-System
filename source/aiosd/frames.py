"""Window frames that follow the theme (v0.8.2, Y3).

labwc draws the title bar, border and buttons of every window that has a server-side frame: Svareon's task windows
and Markdown editor ("<name> · Svareon"), Firefox, Thunderbird, the terminal and other apps. Each Svareon theme has
its own frame style, an openbox-style theme that labwc reads:

    /usr/share/themes/Svareon-Default/openbox-3/themerc   (from the overlay; the same text as themerc() below)
    /usr/share/themes/Svareon-Helm/openbox-3/themerc
    /usr/share/themes/Svareon-Aurora/openbox-3/themerc

apply(theme) points labwc at the right one: it writes the theme's name into <theme><name> of the person's
~/.config/labwc/rc.xml and asks labwc to read its settings again (labwc --reconfigure, or SIGHUP to labwc), so open
windows recolour at once. When the frame style for a theme is missing, the name is taken out instead and labwc draws
its stock frame; when labwc can't be reached, nothing else changes and the next start tries again.

Tests (AIOS_TEST_MODE=1, not under systemd): AIOS_FRAME_THEMES names the folder of frame styles and labwc is never
signalled; each reload is written as a line to AIOS_FRAME_RELOAD_LOG instead.

Only the service does this, for the person's own theme choice in Settings; ~/.config/labwc is a protected place that
no AI tool can write (protect.py). A frame style holds colours and sizes only, never a program.

Licensed under the Apache License, Version 2.0. See LICENSE.
"""
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import xml.etree.ElementTree as ET

THEMES_DIR = "/usr/share/themes"
DIR_NAMES = {"default": "Svareon-Default", "helm": "Svareon-Helm", "aurora": "Svareon-Aurora"}

# Colours per theme, from the desk's palette (taskdesk/main.qml, th). The active window's border is the theme's
# action colour, so the window you type into is easy to see. Title text and buttons keep at least 4.5:1 against
# their title bar (tests/look082_test.py checks every pair).
FRAMES = {
    "default": {
        "active.title": "#e2ded6", "active.label": "#1f1d1a", "active.button": "#1f1d1a", "active.border": "#2a55d6",
        "inactive.title": "#f3f0ea", "inactive.label": "#5c574f", "inactive.button": "#5c574f",
        "inactive.border": "#d6d1c7",
        "menu.bg": "#ffffff", "menu.text": "#1f1d1a", "menu.active.bg": "#2a55d6", "menu.active.text": "#ffffff",
        "menu.separator": "#d6d1c7", "osd.bg": "#ffffff", "osd.border": "#2a55d6", "osd.text": "#1f1d1a",
    },
    "helm": {
        "active.title": "#1C1814", "active.label": "#F3E8D8", "active.button": "#D4A84B", "active.border": "#D4A84B",
        "inactive.title": "#0F0D0B", "inactive.label": "#B4A58F", "inactive.button": "#B4A58F",
        "inactive.border": "#2A241D",
        "menu.bg": "#15120F", "menu.text": "#F3E8D8", "menu.active.bg": "#D4A84B", "menu.active.text": "#120E0A",
        "menu.separator": "#3A3229", "osd.bg": "#15120F", "osd.border": "#D4A84B", "osd.text": "#F3E8D8",
    },
    "aurora": {
        "active.title": "#0D2747", "active.label": "#E8EDF3", "active.button": "#D4AF37", "active.border": "#00BFA5",
        "inactive.title": "#071B33", "inactive.label": "#A9B8CB", "inactive.button": "#A9B8CB",
        "inactive.border": "#2A4B72",
        "menu.bg": "#0D2747", "menu.text": "#E8EDF3", "menu.active.bg": "#00BFA5", "menu.active.text": "#071B33",
        "menu.separator": "#2A4B72", "osd.bg": "#0D2747", "osd.border": "#00BFA5", "osd.text": "#E8EDF3",
    },
}
# Text on a background, for the contrast check: (text key, background key)
TEXT_PAIRS = (("active.label", "active.title"), ("active.button", "active.title"),
              ("inactive.label", "inactive.title"), ("inactive.button", "inactive.title"),
              ("menu.text", "menu.bg"), ("menu.active.text", "menu.active.bg"), ("osd.text", "osd.bg"))


def themerc(theme):
    """The labwc theme file for one Svareon theme."""
    c = FRAMES[theme]
    return "\n".join([
        f"# Svareon {DIR_NAMES[theme][8:]}: window frames for labwc (made from aiosd/frames.py; Apache-2.0)",
        "border.width: 2",
        "padding.height: 4",
        f"window.active.border.color: {c['active.border']}",
        f"window.inactive.border.color: {c['inactive.border']}",
        f"window.active.title.bg.color: {c['active.title']}",
        f"window.inactive.title.bg.color: {c['inactive.title']}",
        f"window.active.label.text.color: {c['active.label']}",
        f"window.inactive.label.text.color: {c['inactive.label']}",
        "window.label.text.justify: center",
        f"window.active.button.unpressed.image.color: {c['active.button']}",
        f"window.inactive.button.unpressed.image.color: {c['inactive.button']}",
        f"menu.items.bg.color: {c['menu.bg']}",
        f"menu.items.text.color: {c['menu.text']}",
        f"menu.items.active.bg.color: {c['menu.active.bg']}",
        f"menu.items.active.text.color: {c['menu.active.text']}",
        f"menu.separator.color: {c['menu.separator']}",
        f"osd.bg.color: {c['osd.bg']}",
        f"osd.border.color: {c['osd.border']}",
        f"osd.label.text.color: {c['osd.text']}",
        "",
    ])


def _top_name(body):
    """(start, end, value) of the <name> that is a direct child of <theme> (not a font's name), or None."""
    depth = 0
    for m in re.finditer(r"<(/?)([A-Za-z_][\w.-]*)[^>]*?(/?)>", body):
        close, tag, empty = m.group(1), m.group(2), m.group(3)
        if close:
            depth -= 1
        elif not empty:
            if depth == 0 and tag == "name":
                end = body.find("</name>", m.end())
                if end < 0:
                    return None
                return m.start(), end + len("</name>"), body[m.end():end].strip()
            depth += 1
    return None


def name_in(rc_text):
    """The theme name an rc.xml asks for ("" for labwc's stock frame)."""
    m = re.search(r"<theme\b[^>/]*>(.*?)</theme>", rc_text, re.S)
    n = _top_name(m.group(1)) if m else None
    return n[2] if n else ""


def with_name(rc_text, name):
    """rc.xml text with <theme><name> set to name, or taken out when name is "". The rest is kept as it was."""
    m = re.search(r"(<theme\b[^>/]*>)(.*?)(</theme>)", rc_text, re.S)
    if m:
        body = m.group(2)
        n = _top_name(body)
        if n:
            body = body[:n[0]] + body[n[1]:]
        body = (f"<name>{name}</name>" if name else "") + body
        out = rc_text[:m.start()] + m.group(1) + body + m.group(3) + rc_text[m.end():]
    elif name:
        out = re.sub(r"(<labwc_config\b[^>]*>)", lambda x: x.group(1) + f"\n  <theme><name>{name}</name></theme>",
                     rc_text, count=1)
    else:
        out = rc_text
    ET.fromstring(out.encode())       # never write a file labwc can't read
    return out


def _testing():
    return os.environ.get("AIOS_TEST_MODE") == "1" and not os.environ.get("INVOCATION_ID")


def frame_themes_dir():
    return os.environ.get("AIOS_FRAME_THEMES") or THEMES_DIR if _testing() else THEMES_DIR


def installed(theme, themes_dir=THEMES_DIR):
    return os.path.isfile(os.path.join(themes_dir, DIR_NAMES.get(theme, "-"), "openbox-3", "themerc"))


def reconfigure(env=None):
    """Ask the running labwc to read its settings again. True when it was asked."""
    env = os.environ if env is None else env
    if _testing():                      # tests never touch a real labwc
        log = os.environ.get("AIOS_FRAME_RELOAD_LOG")
        if log:
            with open(log, "a", encoding="utf-8") as f:
                f.write("reconfigure\n")
        return bool(log)
    exe = shutil.which("labwc")
    if exe and env.get("LABWC_PID"):
        try:
            if subprocess.run([exe, "--reconfigure"], env=dict(env), timeout=5,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            pass
    pids = []
    if str(env.get("LABWC_PID", "")).isdigit():
        pids = [int(env["LABWC_PID"])]
    elif shutil.which("pgrep"):
        try:
            out = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "labwc"], capture_output=True, text=True,
                                 timeout=5).stdout
            pids = [int(p) for p in out.split() if p.isdigit()]
        except (OSError, subprocess.SubprocessError):
            pids = []
    sent = False
    for p in pids:
        try:
            os.kill(p, signal.SIGHUP)
            sent = True
        except OSError:
            pass
    return sent


def apply(theme, home=None, themes_dir=None, reload=reconfigure):
    """Make window frames follow theme. Returns (ok, what happened) and never raises.

    Edits only an rc.xml that is there (a desktop session made it from /etc/skel-aios); on a machine without labwc
    (tests, a server) nothing happens. reload is called only when the file changed."""
    try:
        rc = os.path.join(home or os.path.expanduser("~"), ".config", "labwc", "rc.xml")
        if not os.path.isfile(rc):
            return False, "no labwc settings here"
        with open(rc, encoding="utf-8") as f:
            old = f.read()
        want = DIR_NAMES[theme] if theme in DIR_NAMES and installed(theme, themes_dir or frame_themes_dir()) else ""
        new = with_name(old, want)
        if new == old:
            return bool(want), "already set"
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(rc), prefix=".rc.xml.")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(new)
        os.chmod(tmp, os.stat(rc).st_mode & 0o777)
        os.replace(tmp, rc)
        asked = reload()
        if not want:
            return False, "stock frames (no frame style for this theme)"
        return True, "frames " + want + ("" if asked else " from the next start (labwc not reached)")
    except Exception as e:  # noqa: BLE001  (a frame colour must never stop a theme change)
        return False, f"frames unchanged ({type(e).__name__})"


_lock = threading.Lock()


def sync(theme, home=None):
    """apply() in the background, one at a time (the service calls this at start and on a theme change)."""
    def run():
        with _lock:
            ok, what = apply(theme, home)
        print(f"frames: {theme}: {what}", flush=True)
    t = threading.Thread(target=run, name="frames", daemon=True)
    t.start()
    return t
