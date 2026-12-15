"""Open apps (v0.8): every open window for the desk's Open apps button, read from labwc with wlrctl.

v0.7's button listed only minimized windows. v0.8 lists every top-level window labwc knows (Firefox, Thunderbird, a
sign-in popup, a terminal, and Svareon's own task and editor windows), open ones first, with a plain app name, and lets
the person bring one to the front (restoring it first when it is minimized), minimize it or close it.

The desk itself (the window titled exactly "Svareon") is never listed. Svareon's task windows and Markdown editor
windows are titled "<name> · Svareon"; they are listed with the Svareon mark.

Only the desk calls these, with the service's key, for the person's own clicks; no AI tool can list, focus or close
windows. wlrctl is in the ISO (from Ubuntu; for ARM64 build/build-iso.sh fetches its pinned package).

Licensed under the Apache License, Version 2.0. See LICENSE.
"""
import shutil
import subprocess

DESK_TITLE = "Svareon"
OWN_SUFFIX = " · Svareon"
DESK_IDS = ("taskdesk", "org.aios.taskdesk", "agent-os")
ACTIONS = ("focus", "minimize", "close")
# Plain names for app ids labwc reports (the rest show their own id, last part, capitalised).
NAMES = {
    "firefox": "Firefox", "firefox-esr": "Firefox", "org.mozilla.firefox": "Firefox",
    "thunderbird": "Thunderbird", "org.mozilla.thunderbird": "Thunderbird", "org.mozilla.thunderbird_esr": "Thunderbird",
    "org.mozilla.Thunderbird": "Thunderbird", "thunderbird_thunderbird": "Thunderbird",
    "foot": "Terminal", "footclient": "Terminal", "pcmanfm-qt": "Files",
    "libreoffice-writer": "LibreOffice Writer", "libreoffice-calc": "LibreOffice Calc",
    "libreoffice-impress": "LibreOffice Impress", "libreoffice-startcenter": "LibreOffice",
    "org.gimp.GIMP": "GIMP", "gimp": "GIMP", "vlc": "VLC", "org.videolan.VLC": "VLC",
    "org.keepassxc.KeePassXC": "KeePassXC", "keepassxc": "KeePassXC", "org.inkscape.Inkscape": "Inkscape",
    "lxqt-policykit-agent": "Password box", "lxqt-policykit": "Password box",
}


def _wlrctl(*args):
    if not shutil.which("wlrctl"):
        return None
    try:
        return subprocess.run(["wlrctl", *args], capture_output=True, text=True, timeout=3)
    except Exception:  # noqa: BLE001
        return None


def _lines(r):
    if not r or r.returncode != 0:
        return []
    return [x.strip() for x in r.stdout.splitlines() if x.strip()]


def app_name(app_id, title):
    if title.endswith(OWN_SUFFIX):
        return "Svareon"
    if app_id in NAMES:
        return NAMES[app_id]
    last = (app_id or title or "App").split(".")[-1]
    return last[:1].upper() + last[1:]


def is_desk(app_id, title):
    return app_id in DESK_IDS or title == DESK_TITLE


def windows():
    """Every open window but the desk: [{app, title, name, own, minimized, focused}], open ones first, then minimized,
    each group in labwc's order."""
    rows = _lines(_wlrctl("toplevel", "list"))
    if not rows:
        return []
    mins = set(_lines(_wlrctl("toplevel", "list", "state:minimized")))
    act = set(_lines(_wlrctl("toplevel", "list", "state:activated")))
    out = []
    for line in rows:
        app, _, title = line.partition(": ")
        if is_desk(app, title):
            continue
        out.append({"app": app, "title": title or app, "name": app_name(app, title),
                    "own": title.endswith(OWN_SUFFIX), "minimized": line in mins, "focused": line in act})
    return [w for w in out if not w["minimized"]] + [w for w in out if w["minimized"]]


def window_action(app, title, action):
    """focus (restores a minimized window first), minimize or close one window, matched by app id and title.
    The desk itself can't be minimized or closed from here."""
    if action not in ACTIONS:
        raise ValueError("action must be focus, minimize or close")
    if is_desk(app, title):
        raise ValueError("That is the desk itself.")
    if not app:
        raise ValueError("Which window?")
    match = [f"app_id:{app}"] + ([f"title:{title}"] if title else [])
    if action == "focus":
        _wlrctl("toplevel", "unminimize", *match)      # no effect on a window that isn't minimized
    r = _wlrctl("toplevel", action, *match)
    return bool(r and r.returncode == 0)


def counts(ws):
    return {"open": sum(1 for w in ws if not w["minimized"]), "minimized": sum(1 for w in ws if w["minimized"])}


def win_size(v):
    """The task window size preference: "WxH", each kept to what a screen can show ('' for the default)."""
    v = str(v or "").strip().lower()
    if not v:
        return ""
    try:
        w, h = (int(x) for x in v.split("x", 1))
    except ValueError:
        raise ValueError("taskwin_size must look like 720x640")
    return f"{max(420, min(w, 3840))}x{max(360, min(h, 2160))}"
