"""v0.8: the computer password (idea 1 of the v0.8 plan).

Svareon 0.7 and earlier shipped one public password ("aios") with sudo, so anyone who knew it could answer the system
password box that guards the locked settings. Now:

  live USB         a random password at every start that nobody knows, and no sudo (aios-live-setup). No question is
                   asked; locked settings can't be changed there, and the screen can't be locked.
  installed disk   no password until the first start, when the desk asks you to choose one (Welcome screen
                   FirstPassword.qml). The AI service hands it once to /opt/aios/bin/aios-set-password through pkexec,
                   on standard input, and keeps no copy. A computer upgraded from 0.7 that still has "aios" is asked too.

state() tells the desk which case this is. set_first() is the one call that sets a password, and only the desk may make
it (sec08.DESK_ONLY). The AI has no tool for it, and the prompt guard refuses any ask to change the password.

For tests (AIOS_TEST_MODE=1): AIOS_ACCOUNT_TEST_DIR is the throw-away root (etc/aios-installed, run/live/medium/live,
var/lib/aios-guard/account.json) and AIOS_PASSWORD_HELPER the stand-in for `pkexec aios-set-password`.

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import subprocess
import threading

import syshelpers

MIN_LEN, MAX_LEN = 8, 128
_lock = threading.Lock()


def _testing():
    return os.environ.get("AIOS_TEST_MODE") == "1" and not os.environ.get("INVOCATION_ID")


def _root():
    t = os.environ.get("AIOS_ACCOUNT_TEST_DIR", "") if _testing() else ""
    return t


def _path(p):
    r = _root()
    return os.path.join(r, p.lstrip("/")) if r else p


def is_live():
    return os.path.isdir(_path("/run/live/medium")) and not os.path.exists(_path("/etc/aios-installed"))


def is_installed():
    return os.path.exists(_path("/etc/aios-installed"))


def _marked_set():
    """account.json in the locked folder says a password was chosen. Only trusted when this account can't write it."""
    p = _path("/var/lib/aios-guard/account.json")
    try:
        st = os.stat(p)
        if not _root():
            dst = os.stat(os.path.dirname(p))
            for s in (st, dst):
                if (s.st_uid == os.getuid() and os.getuid() != 0) or s.st_mode & 0o022:
                    return False
        with open(p, encoding="utf-8") as f:
            return json.load(f).get("password_set") is True
    except (OSError, ValueError, AttributeError):
        return False


def state():
    live = is_live()
    installed = is_installed()
    needs = installed and not live and not _marked_set()
    if live:
        words = ("This is the live USB. Its password is random and changes at every start, so nobody can answer a "
                 "password box here: locked settings can't be changed and the screen can't be locked. Install Svareon "
                 "to choose your own password.")
    elif needs:
        words = "Choose your computer password. Svareon asks for it before anything changes your locked settings."
    elif installed:
        words = "Your computer password is set. Change it with passwd in a terminal."
    else:
        words = "Running from a source tree: the computer's own password is used."
    return {"live": live, "installed": installed, "needs_password": needs, "can_lock": not (live or needs),
            "min_len": MIN_LEN, "words": words}


def lock_refused():
    """Words when Lock must not lock the screen (nobody could unlock it), else ""."""
    s = state()
    if s["live"]:
        return ("The screen isn't locked: on the live USB there is no password you know to unlock it. "
                "Install Svareon to use Lock.")
    if s["needs_password"]:
        return "The screen isn't locked: choose your computer password first (Welcome screen)."
    return ""


def check_words(pw, again=None):
    """The same rules as the helper, so the desk can say what's wrong before anything runs."""
    if not isinstance(pw, str) or not pw:
        return "Type a password."
    if again is not None and pw != again:
        return "The two passwords aren't the same."
    if len(pw) < MIN_LEN:
        return f"Use at least {MIN_LEN} characters."
    if len(pw) > MAX_LEN:
        return f"Use at most {MAX_LEN} characters."
    if any(c in pw for c in "\n\r\0"):
        return "The password can't have line breaks."
    if pw.lower() == "aios":
        return "That is the old public password. Choose another."
    return ""


def _helper():
    if _testing() and os.environ.get("AIOS_PASSWORD_HELPER"):
        return [os.environ["AIOS_PASSWORD_HELPER"]]
    real = os.path.join(syshelpers.BIN, "aios-set-password")
    if os.path.isfile(real) and os.path.isfile(syshelpers.PKEXEC):
        return syshelpers.root_argv("aios-set-password")
    return None


def set_first(pw, again=None):
    """Set the first password. Returns (code, answer). The password goes only to the helper's standard input."""
    bad = check_words(pw, again)
    if bad:
        return 400, {"error": bad}
    s = state()
    if s["live"]:
        return 409, {"error": "This is the live USB: its password is random. Install Svareon to choose your own."}
    if not s["needs_password"]:
        return 409, {"error": "Your computer password is already set. Change it with passwd in a terminal."}
    argv = _helper()
    if argv is None:
        return 500, {"error": "The password can't be set here: the helper isn't installed on this computer."}
    env = dict(os.environ)
    if _root():
        env["AIOS_ACCOUNT_TEST_DIR"] = _root()
    if not _lock.acquire(timeout=1):
        return 409, {"error": "The password is being set already."}
    try:
        try:
            r = subprocess.run(argv + ["first"], input=(pw + "\n").encode(), capture_output=True, timeout=60, env=env)
        except (OSError, subprocess.SubprocessError) as e:
            return 500, {"error": f"The password couldn't be set ({type(e).__name__})."}
    finally:
        _lock.release()
    try:
        ans = json.loads((r.stdout or b"").decode(errors="replace").strip().splitlines()[-1])
    except (ValueError, IndexError):
        ans = {}
    if r.returncode == 0 and ans.get("ok"):
        return 200, {"ok": True}
    if r.returncode == 3:
        return 409, {"error": ans.get("error") or "A password is already set.", "already": True}
    words = syshelpers.refused(r.returncode, (r.stderr or b"").decode(errors="replace"))
    return 500, {"error": ans.get("error") or words or "The password couldn't be set."}
