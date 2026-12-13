"""System controls: volume, brightness, Wi-Fi, the clipboard and screenshots, through the usual commands.

  volume       wpctl (WirePlumber, the PipeWire session manager)
  brightness   brightnessctl (a laptop backlight; most desktop monitors and virtual machines have none)
  Wi-Fi        aios-net (NetworkManager as root, the same helper the desk's Wi-Fi menu uses), else nmcli
  clipboard    wl-paste and wl-copy (wl-clipboard)
  screenshot   grim

Every function says plainly what went wrong when a command is missing or has nothing to control, instead of failing
with a trace. The AI reaches these only through tools that show a card first (volume and brightness can skip the card
when you allow it); your own changes from the desk need no card.

Licensed under the Apache License, Version 2.0.
"""
import os
import re
import shutil
import subprocess
import time

import desktop


class SysError(Exception):
    """A plain sentence for the user."""


MISSING = {
    "wpctl": "Volume control isn't available: the sound service tool (wpctl) isn't on this system.",
    "brightnessctl": "Brightness control isn't available: the brightness tool (brightnessctl) isn't on this system.",
    "wl-paste": "The clipboard can't be read: the clipboard tool (wl-paste) isn't on this system.",
    "wl-copy": "The clipboard can't be changed: the clipboard tool (wl-copy) isn't on this system.",
    "grim": "A screenshot can't be taken: the screenshot tool (grim) isn't on this system.",
    "nmcli": "Wi-Fi control isn't available: NetworkManager's tool (nmcli) isn't on this system.",
}


def have(cmd):
    return shutil.which(cmd) is not None


def run(argv, timeout=10, stdin=None):
    if not have(argv[0]):
        raise SysError(MISSING.get(argv[0], f"{argv[0]} isn't on this system."))
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, input=stdin)
    except subprocess.TimeoutExpired:
        raise SysError(f"{argv[0]} took too long to answer.") from None
    except OSError as e:
        raise SysError(f"{argv[0]} couldn't be started ({e.strerror or e}).") from None
    return r


# ---- volume
def volume_get():
    r = run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    m = re.search(r"Volume:\s*([\d.]+)", r.stdout or "")
    if r.returncode != 0 or not m:
        raise SysError("The sound service didn't answer, so the volume can't be read. Is any sound output connected?")
    return {"volume": max(0, min(150, round(float(m.group(1)) * 100))), "muted": "[MUTED]" in (r.stdout or "")}


def volume_set(level=None, muted=None):
    if level is not None:
        level = max(0, min(100, int(level)))
        r = run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{level / 100:.2f}"])
        if r.returncode != 0:
            raise SysError("The sound service didn't take the new volume. " + (r.stderr or r.stdout or "").strip()[:160])
    if muted is not None:
        r = run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if muted else "0"])
        if r.returncode != 0:
            raise SysError("The sound service didn't take the change. " + (r.stderr or r.stdout or "").strip()[:160])
    return volume_get()


# ---- brightness
NO_BACKLIGHT = ("This screen's brightness can't be changed from here: no backlight control was found. That is usual for "
                "a desktop monitor or a virtual machine; use the monitor's own buttons.")


def brightness_get():
    """0-100, or None when there is no backlight to control."""
    if not have("brightnessctl"):
        return None
    try:
        r = run(["brightnessctl", "-m", "-c", "backlight", "info"])
    except SysError:
        return None
    line = (r.stdout or "").strip().splitlines()
    if r.returncode != 0 or not line:
        return None
    parts = line[0].split(",")
    if len(parts) >= 4 and parts[3].endswith("%"):
        try:
            return int(parts[3].rstrip("%"))
        except ValueError:
            return None
    return None


def brightness_set(level):
    level = max(1, min(100, int(level)))    # never fully dark: a black screen can't be put back by looking at it
    if not have("brightnessctl"):
        raise SysError(MISSING["brightnessctl"])
    if brightness_get() is None:
        raise SysError(NO_BACKLIGHT)
    r = run(["brightnessctl", "-q", "-c", "backlight", "set", f"{level}%"])
    if r.returncode != 0:
        raise SysError("The brightness couldn't be changed. " + (r.stderr or r.stdout or "").strip()[:160])
    return {"brightness": brightness_get()}


# ---- Wi-Fi
def _net_helper():
    return bool(desktop.NET_TEST) or os.path.exists(desktop.NET)


def wifi_status():
    if _net_helper():
        st = desktop.net("status", timeout=20)
        if st.get("ok") is False and st.get("error"):
            raise SysError(st["error"])
        return {"radio": bool(st.get("wifi_radio")), "has_wifi": bool(st.get("wifi")),
                "connected": next((w.get("ssid") for w in st.get("wifi", []) if w.get("connected")), "")}
    r = run(["nmcli", "-t", "-f", "WIFI", "radio"])
    return {"radio": (r.stdout or "").strip() == "enabled", "has_wifi": True, "connected": ""}


def wifi_set(on):
    if _net_helper():
        r = desktop.net("wifi-radio", "on" if on else "off")
    else:
        rr = run(["nmcli", "radio", "wifi", "on" if on else "off"])
        r = {"ok": rr.returncode == 0, "error": (rr.stderr or "").strip()}
    if not r.get("ok"):
        raise SysError("Wi-Fi couldn't be turned " + ("on" if on else "off") + ". " + str(r.get("error") or "")[:160])
    return {"radio": bool(on)}


def wifi_connect(ssid, password=""):
    ssid = (ssid or "").strip()
    if not ssid:
        raise SysError("Say which Wi-Fi network to join.")
    if _net_helper():
        r = desktop.net("wifi-connect", ssid, stdin=password or "")
    else:
        # The password goes in a file only this account can read (never on the command line, where every
        # program can see it), as the system helper does.
        path = ""
        try:
            argv = ["nmcli", "device", "wifi", "connect", ssid]
            if password:
                import tempfile
                fd, path = tempfile.mkstemp(prefix="aios-wifi-", dir=os.environ.get("XDG_RUNTIME_DIR") or None)
                with os.fdopen(fd, "w") as f:
                    f.write("802-11-wireless-security.psk:" + password.replace("\\", "\\\\") + "\n")
                argv += ["passwd-file", path]
            rr = run(argv, timeout=60)
        finally:
            if path:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        r = {"ok": rr.returncode == 0, "error": (rr.stderr or rr.stdout or "").strip()}
    if not r.get("ok"):
        raise SysError(f"Couldn't join {ssid}. " + str(r.get("error") or "Check the password and that the network is in range.")[:200])
    return {"connected": ssid}


# ---- clipboard
def clipboard_get(limit=20000):
    r = run(["wl-paste", "--no-newline"], timeout=5)
    if r.returncode != 0:
        if "No selection" in (r.stderr or "") or "nothing is copied" in (r.stderr or "").lower():
            return ""
        raise SysError("The clipboard couldn't be read. " + (r.stderr or "").strip()[:160])
    return (r.stdout or "")[:limit]


def clipboard_set(text):
    """Put text on the clipboard. wl-copy stays in the background to hand the text to the app you paste into;
    its process id is returned so Stop can end it."""
    if not have("wl-copy"):
        raise SysError(MISSING["wl-copy"])
    p = subprocess.Popen(["wl-copy"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                         start_new_session=True, text=True)
    try:
        p.stdin.write(text or "")
        p.stdin.close()
    except OSError:
        pass
    try:
        code = p.wait(timeout=2)
    except subprocess.TimeoutExpired:
        code = None
    if code not in (None, 0):
        raise SysError("The clipboard couldn't be changed. " + (p.stderr.read() if p.stderr else "").strip()[:160])
    return p.pid


def clipboard_ok():
    return have("wl-paste") and have("wl-copy")


# ---- screenshot
def screenshot(home):
    if not have("grim"):
        raise SysError(MISSING["grim"])
    d = os.path.join(home, "Pictures", "Screenshots")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, time.strftime("Screenshot-%Y-%m-%d-%H%M%S.png"))
    n = 2
    while os.path.lexists(path):
        path, n = path.replace(".png", f"-{n}.png") if n == 2 else re.sub(r"-\d+\.png$", f"-{n}.png", path), n + 1
    r = run(["grim", path], timeout=20)
    if r.returncode != 0 or not os.path.isfile(path):
        raise SysError("The screenshot couldn't be taken. " + (r.stderr or "").strip()[:160])
    return path


def state():
    out = {"volume": None, "muted": None, "brightness": brightness_get(), "clipboard_ok": clipboard_ok(), "errors": {}}
    try:
        out.update(volume_get())
    except SysError as e:
        out["errors"]["volume"] = str(e)
    if out["brightness"] is None:
        out["errors"]["brightness"] = MISSING["brightnessctl"] if not have("brightnessctl") else NO_BACKLIGHT
    return out
