"""Authenticator codes (TOTP, RFC 6238) for checks from the phone and Telegram.

The user adds Agent-OS to an authenticator app once (a QR code in Settings). After that a
6-digit code from that app confirms a sign-in or an approval when no passkey can be used.

  * 6 digits, 30-second steps, HMAC-SHA1 (what every authenticator app does by default)
  * one step of clock drift either way is accepted
  * a code works once: after a code is used, that step and every earlier one are refused
    (kept on disk, so a restart does not reopen them, and shared by the phone and Telegram)
  * 5 wrong codes in 10 minutes lock code checks for 10 minutes

The secret is kept with the other keys (cloud.Keys, a file only the user's account can read).
This module never logs a code or the secret.

Licensed under the Apache License, Version 2.0.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import shutil
import struct
import subprocess
import threading
import time
import urllib.parse

DIGITS = 6
STEP = 30
DRIFT = 1
MAX_FAILS = 5
FAIL_WINDOW = 600
LOCK_S = 600

_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def _suffix(channel):
    c = "".join(ch for ch in str(channel or "").lower() if ch.isalnum())[:20]
    return "_" + c if c else ""


def _lock_for(path):
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(os.path.realpath(path), threading.Lock())


def new_secret(nbytes=20):
    """A random base32 secret (160 bits, as RFC 4226 recommends), without padding."""
    return base64.b32encode(secrets.token_bytes(nbytes)).decode().rstrip("=")


def _key(secret):
    s = str(secret).strip().replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def hotp(key, counter, digits=DIGITS, algo=hashlib.sha1):
    """RFC 4226 HOTP. key is raw bytes."""
    mac = hmac.new(key, struct.pack(">Q", counter), algo).digest()
    off = mac[-1] & 0x0F
    n = struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF
    return str(n % (10 ** digits)).zfill(digits)


def totp(secret, t=None, digits=DIGITS, step=STEP, algo=hashlib.sha1, raw=False):
    """The code for time t (default now). secret is base32 text, or raw bytes with raw=True."""
    key = secret if raw else _key(secret)
    return hotp(key, int((time.time() if t is None else t) // step), digits, algo)


def match_step(secret, code, t=None, drift=DRIFT):
    """The time step a code belongs to (within the drift window), or None. Compares in constant time."""
    code = clean_code(code)
    if not code:
        return None
    key = _key(secret)
    now_step = int((time.time() if t is None else t) // STEP)
    found = None
    for st in range(now_step - drift, now_step + drift + 1):
        if hmac.compare_digest(hotp(key, st).encode(), code.encode()):
            found = st          # keep looping: same time whatever matched
    return found


def clean_code(code):
    """'417 092' or '417-092' -> '417092'; anything that is not exactly 6 digits -> ''."""
    c = "".join(ch for ch in str(code or "") if ch not in " - \t")
    return c if len(c) == DIGITS and c.isascii() and c.isdigit() else ""


def uri(secret, account="Agent-OS", issuer="Agent-OS"):
    """otpauth:// link for authenticator apps (shown as a QR code)."""
    label = urllib.parse.quote(f"{issuer}:{account}", safe="")
    q = urllib.parse.urlencode({"secret": secret, "issuer": issuer, "algorithm": "SHA1", "digits": DIGITS, "period": STEP})
    return f"otpauth://totp/{label}?{q}"


def qr_svg(text):
    """An SVG QR code made by the qrencode program, or "" when it is not installed or fails."""
    exe = shutil.which("qrencode")
    if not exe or not text:
        return ""
    try:
        out = subprocess.run([exe, "-t", "SVG", "-m", "1", "-l", "M", "-o", "-", "--", text],
                             capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    if out.returncode != 0:
        return ""
    svg = out.stdout.decode("utf-8", "replace")
    i = svg.find("<svg")
    return svg[i:].strip() if i >= 0 else ""


class Authenticator:
    """The user's one authenticator secret, shared by the phone and Telegram.

    keys: an object with get(name) and set(name, value) (cloud.Keys). state_path: a JSON file
    for the last used step and recent wrong tries (mode 0600)."""

    KEY = "totp"
    PENDING = "totp_pending"

    def __init__(self, keys, state_path, account="Agent-OS"):
        self.keys = keys
        self.path = state_path
        self.account = account
        self.lock = _lock_for(state_path)
        self.clock = time.time          # tests may replace this to step through time

    def _t(self, t):
        return self.clock() if t is None else t

    # ---- setup
    def is_set(self):
        return bool(self.keys.get(self.KEY))

    def setup(self):
        """Start (or restart) setup: a new secret that only counts once confirm() gets a right code."""
        sec = new_secret()
        self.keys.set(self.PENDING, sec)
        u = uri(sec, self.account)
        return {"secret": sec, "uri": u, "qr_svg": qr_svg(u)}

    def confirm(self, code, t=None):
        """Check a code from the new secret; on success it replaces the old one."""
        sec = self.keys.get(self.PENDING)
        if not sec:
            return {"ok": False, "error": "Start the authenticator setup first."}
        t = self._t(t)
        with self.lock:
            st = self._read()
            if self._locked(st, t):
                return {"ok": False, "error": self._lock_words(st, t)}
            step = match_step(sec, code, t)
            if step is None:
                self._fail(st, t)
                return {"ok": False, "error": "That code didn't match. Type the code your authenticator app shows now."}
            st["last_step"] = step
            st["fails"] = []
            st["set_at"] = int(t)
            self._write(st)
        self.keys.set(self.KEY, sec)
        self.keys.set(self.PENDING, "")
        return {"ok": True}

    def remove(self):
        self.keys.set(self.KEY, "")
        self.keys.set(self.PENDING, "")

    def set_at(self):
        return self._read().get("set_at")

    # ---- checking
    def verify(self, code, t=None, channel=""):
        """(True, "") for a right code not used before; else (False, words for the user).

        channel ("phone", "telegram") keeps a separate count of wrong codes and a separate lock for each way in, so
        wrong codes on the phone don't lock Telegram. A used code stays used everywhere."""
        sec = self.keys.get(self.KEY)
        if not sec:
            return False, "No authenticator app is set up yet. Set one up on the computer first."
        t = self._t(t)
        with self.lock:
            st = self._read()
            k = _suffix(channel)
            if self._locked(st, t, k):
                return False, self._lock_words(st, t, k)
            step = match_step(sec, code, t)
            if step is None:
                self._fail(st, t, k)
                return False, "That code didn't work. Codes change every 30 seconds, so send the newest one."
            if step <= int(st.get("last_step", -1)):
                # Already used (or older than one that was): a code works once.
                self._fail(st, t, k)
                return False, "That code was already used. Wait for the next one and send that."
            st["last_step"] = step
            st["fails" + k] = []
            self._write(st)
        return True, ""

    def locked(self, t=None, channel=None):
        """Code checks are locked (for that channel; with channel None, for any)."""
        t = self._t(t)
        with self.lock:
            st = self._read()
            if channel is None:
                return any(self._locked(st, t, k[len("lock_until"):]) for k in list(st) if k.startswith("lock_until"))
            return self._locked(st, t, _suffix(channel))

    def clear_locks(self):
        """The desk's Clear lock: wrong-code counts and locks of every channel go."""
        with self.lock:
            st = self._read()
            for k in [k for k in st if k.startswith("lock_until") or k.startswith("fails")]:
                del st[k]
            self._write(st)

    # ---- internals
    def _locked(self, st, t, k=""):
        return float(st.get("lock_until" + k) or 0) > (time.time() if t is None else t)

    def _lock_words(self, st, t, k=""):
        mins = max(1, int((float(st.get("lock_until" + k) or 0) - (time.time() if t is None else t) + 59) // 60))
        return f"Too many wrong codes. Code checks are paused for {mins} minute{'s' if mins != 1 else ''}."

    def _fail(self, st, t, k=""):
        n = time.time() if t is None else t
        fails = [f for f in st.get("fails" + k, []) if n - f < FAIL_WINDOW] + [n]
        st["fails" + k] = fails
        if len(fails) >= MAX_FAILS:
            st["lock_until" + k] = n + LOCK_S
            st["fails" + k] = []
        self._write(st)

    def _read(self):
        try:
            with open(self.path) as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, d):
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(d, f)
        os.replace(tmp, self.path)
