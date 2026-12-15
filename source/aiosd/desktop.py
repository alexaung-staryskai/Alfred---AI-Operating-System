"""Desktop helpers for the desk: network (through aios-net), open windows (wlrctl) and
install progress.

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import shutil
import subprocess
import threading
import time

import syshelpers

NET = "/opt/aios/bin/aios-net"
NET_TEST = os.environ.get("AIOS_NET_TEST", "")   # tests only: a stand-in helper run without sudo
PROGRESS = "/run/aios/install-progress.json"
INSTALL_STEPS = ["Making partitions", "Making file systems", "Copying the system",
                 "Writing settings", "Installing the boot loader", "Finishing"]


def net(*args, stdin=None, timeout=70):
    """Run one aios-net action as root. Returns its JSON answer."""
    # v0.8: no sudo. Reading (status, scan) needs no root; a change runs through pkexec (polkit: org.svareon.network).
    read_only = bool(args) and args[0] in ("status", "wifi-scan")
    cmd = [NET_TEST] if NET_TEST else ([NET] if read_only else [syshelpers.PKEXEC, NET])
    if not NET_TEST and not os.path.exists(NET):
        return {"ok": False, "error": "Network control is not on this system."}
    try:
        r = subprocess.run([*cmd, *args], input=stdin or "", capture_output=True,
                           text=True, timeout=timeout)
        line = (r.stdout.strip().splitlines() or [""])[-1]
        if not line and syshelpers.refused(r.returncode, r.stderr):
            return {"ok": False, "error": syshelpers.refused(r.returncode, r.stderr)}
        return json.loads(line) if line else {"ok": False, "error": (r.stderr or "no answer").strip()[:300]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "The network took too long to answer."}
    except ValueError:
        return {"ok": False, "error": "The network helper gave an answer I couldn't read."}


class NetCache:
    """Network status for the top bar, read at most every few seconds."""

    def __init__(self):
        self.value, self.at = {"ok": False, "wired": [], "wifi": [], "internet": "unknown"}, 0
        self.busy = threading.Lock()

    def refresh(self, wait=False):
        # wait=True (a read right after a change) waits for a background read
        # that is already running and then reads again, so it never returns
        # the state from before the change.
        if self.busy.acquire(timeout=30) if wait else self.busy.acquire(blocking=False):
            try:
                self.value, self.at = net("status", timeout=15), time.time()
            finally:
                self.busy.release()

    def get(self, max_age=5):
        """max_age=0 reads now; otherwise the last answer, refreshed in the background."""
        if max_age == 0:
            self.refresh(wait=True)
        elif time.time() - self.at > max_age:
            threading.Thread(target=self.refresh, daemon=True).start()
        return self.value

    def drop(self):
        self.at = 0


# ---------------------------------------------------------------- windows (minimized apps stack)
def _wlrctl(*args):
    if not shutil.which("wlrctl"):
        return None
    try:
        return subprocess.run(["wlrctl", *args], capture_output=True, text=True, timeout=3)
    except Exception:  # noqa: BLE001
        return None


def windows():
    """Open app windows other than the desk: [{app, title, minimized, focused}]."""
    r = _wlrctl("toplevel", "list", "state:minimized")
    mins = set()
    if r and r.returncode == 0:
        mins = {line.strip() for line in r.stdout.splitlines() if line.strip()}
    r = _wlrctl("toplevel", "list")
    out = []
    if not r or r.returncode != 0:
        return out
    for line in r.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        app, _, title = line.partition(": ")
        if app in ("taskdesk", "org.aios.taskdesk", "agent-os") or title == "Svareon":
            continue
        out.append({"app": app, "title": title or app, "minimized": line in mins})
    return out


def window_action(app, title, action):
    """Bring a window back (focus) or minimize it, matched by app id and title."""
    if action not in ("focus", "minimize"):
        raise ValueError("action must be focus or minimize")
    match = [f"app_id:{app}"] + ([f"title:{title}"] if title else [])
    r = _wlrctl("toplevel", action, *match)
    return bool(r and r.returncode == 0)


# ---------------------------------------------------------------- power menu
POWER = ("lock", "logout", "restart", "shutdown")


def power(action):
    """Lock the screen, log out of labwc, restart or shut down. Returns (ok, error)."""
    if action == "lock":
        import account     # v0.8: no lock without a password you know (the live USB, or before you chose one)
        why = account.lock_refused()
        if why:
            return False, why
        if not shutil.which("swaylock"):
            return False, "The screen locker is not installed."
        cmd = ["swaylock", "-f", "-c", "0a0908"]
    elif action == "logout":
        cmd = ["loginctl", "terminate-user", str(os.getuid())]
    elif action == "restart":
        cmd = ["/usr/bin/systemctl", "reboot"]          # v0.8: through systemd-logind, no sudo
    elif action == "shutdown":
        cmd = ["/usr/bin/systemctl", "poweroff"]
    else:
        return False, "Unknown action."
    try:
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, ""
    except OSError as e:
        return False, str(e)


# ---------------------------------------------------------------- install progress
def install_progress():
    try:
        with open(PROGRESS) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if d.get("failed"):
        return {"failed": True, "detail": d.get("detail", "")}
    pct = float(d.get("pct", 0))
    started, at = d.get("started") or 0, d.get("now") or time.time()
    el = max(0, time.time() - started) if started else 0
    left = None
    # Time left from the copy rate, once enough has been copied to judge it.
    if 10 < pct < 100 and el > 20:
        left = int(el * (100 - pct) / pct)
    # aios-install writes the step as a number from 1; the desk shows its name.
    idx = min(max(int(d.get("step", 1)), 1), len(INSTALL_STEPS)) - 1
    return {"pct": round(pct, 1), "step": INSTALL_STEPS[idx], "step_index": idx, "steps": INSTALL_STEPS,
            "detail": d.get("detail", ""),
            "elapsed": int(el), "left": left, "updated": at}
