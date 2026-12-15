"""Add-ons: the voice and screen-reading programs that are not on the install image, got later from Settings.

The image leaves out whisper-cli, espeak-ng and ffmpeg (the voice add-on) and tesseract (the screen-reading add-on)
to keep it small. A root helper installs them when the user asks in Settings, AI vision and voice. It is run as

    $AIOS_ADDON_CMD status            -> one JSON object (see below)
    $AIOS_ADDON_CMD install voice|ocr -> "PROGRESS <0-100> <words>" lines, then "DONE <words>" (exit 0)
                                         or "ERROR <sentence>" (exit 1)
    $AIOS_ADDON_CMD remove voice|ocr  -> the same kind of lines

with AIOS_ADDON_CMD defaulting to "/usr/bin/pkexec /opt/aios/bin/aios-addon" (v0.8; status runs without pkexec). status prints
    {"voice": {"installed": bool, "size_mb": int, "parts": [...], "missing": [...]}, "ocr": {...}}

Only the user starts an install or a removal (from Settings); no AI tool can. One runs at a time, in a background
thread, and its progress shows in state.addons. Whether voice or screen reading works is checked from the programs
themselves each time (the `ready` callbacks), so an install takes effect without a restart.

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import shlex
import subprocess
import threading
import time

ADDON_CMD = "/usr/bin/pkexec /opt/aios/bin/aios-addon"   # v0.8: no sudo; asks for your password
NAMES = ("voice", "ocr")
TITLES = {"voice": "Voice", "ocr": "Screen reading"}
PARTS = {"voice": ["Whisper speech-to-text program", "A voice that reads answers aloud", "A sound converter for voice notes from your phone"],
         "ocr": ["Tesseract text reader (English)"]}
# v0.6 (A-20): the helper names packages; the desk shows what they are for.
PLAIN = {"whisper-cli": "Whisper speech-to-text program", "espeak-ng": "A voice that reads answers aloud",
         "ffmpeg": "A sound converter for voice notes from your phone", "tesseract-ocr": "Tesseract text reader (English)",
         "tesseract-ocr-eng": "Tesseract text reader (English)"}
SIZE_MB = {"voice": 190, "ocr": 30}    # about; the helper's own answer wins (see aios-addon status)
STATUS_TTL = 600                      # seconds before the cached status is read again
JOB_LIMIT = 3600                      # an install that runs longer than this is stopped
NO_HELPER = "Add-ons can't be got on this computer: the program that installs them is missing."
NOT_ALLOWED = "Svareon isn't allowed to install add-ons on this computer (the helper needs permission it doesn't have)."


class Busy(Exception):
    """Another add-on is being installed or removed."""


class Addons:
    def __init__(self, cmd=None, ready=None, log=None):
        self.cmd = shlex.split(cmd or os.environ.get("AIOS_ADDON_CMD") or ADDON_CMD)
        self.ready = ready or {}            # name -> callable() -> bool: the programs are on this computer now
        self.log = log                      # callable(name, action, ok, words)
        self.lock = threading.RLock()
        self._status = None                 # last good answer of `status`
        self._status_at = 0.0
        self._status_err = ""
        self._refreshing = False
        self.job = None                     # {"name", "action", "proc"}
        self.run = {n: {"state": "idle", "pct": 0, "line": "", "error": ""} for n in NAMES}

    # ---- the helper
    def helper_ok(self):
        """The helper's program files are there (a path in the command that is missing means no helper)."""
        if not self.cmd:
            return False
        for w in self.cmd:
            if w.startswith("/") and not os.path.exists(w):
                return False
        return True

    def _call_status(self, timeout=30):
        if not self.helper_ok():
            return None, NO_HELPER
        try:
            # v0.8: status only reads the package list, so it runs without pkexec (no password box)
            cmd = self.cmd[1:] if self.cmd and os.path.basename(self.cmd[0]) == "pkexec" else self.cmd
            r = subprocess.run(cmd + ["status"], capture_output=True, text=True, timeout=timeout,
                               stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, f"The add-on helper didn't answer ({type(e).__name__})."
        if r.returncode != 0:
            err = (r.stderr or r.stdout or "").strip()
            return None, NOT_ALLOWED if r.returncode in (126, 127) or "sudo" in err.lower() or "password" in err.lower() else \
                ("The add-on helper failed: " + " ".join(err.split())[:200] if err else "The add-on helper failed.")
        try:
            lines = [ln for ln in r.stdout.splitlines() if ln.strip().startswith("{")]
            d = json.loads(lines[-1] if lines else r.stdout)
        except (ValueError, IndexError):
            return None, "The add-on helper gave an answer that couldn't be read."
        return (d if isinstance(d, dict) else None), ""

    def refresh(self):
        """Ask the helper again now (blocks while it answers)."""
        d, err = self._call_status()
        with self.lock:
            self._status_at = time.time()
            self._status_err = err
            if d is not None:
                self._status = d
            self._refreshing = False
        return d

    def _maybe_refresh(self):
        with self.lock:
            stale = time.time() - self._status_at > STATUS_TTL
            if not stale or self._refreshing or self.job:
                return
            self._refreshing = True
        threading.Thread(target=self.refresh, name="addon-status", daemon=True).start()

    # ---- what the desk sees
    def _is_ready(self, name):
        f = self.ready.get(name)
        try:
            return bool(f()) if f else False
        except Exception:  # noqa: BLE001
            return False

    def item(self, name):
        st = (self._status or {}).get(name) if isinstance(self._status, dict) else None
        st = st if isinstance(st, dict) else {}
        ready = self._is_ready(name)
        parts = [str(p)[:80] for p in (st.get("parts") or PARTS[name])][:8]
        missing = [PLAIN.get(str(p), str(p))[:80] for p in (st.get("missing") or ([] if ready else parts))][:8]
        missing = list(dict.fromkeys(missing))
        try:
            size = int(st.get("size_mb") or SIZE_MB[name])
        except (TypeError, ValueError):
            size = 0
        r = self.run[name]
        return {"name": name, "title": TITLES[name], "installed": ready,
                "helper_installed": bool(st.get("installed")) if "installed" in st else None,
                "size_mb": size, "parts": parts, "missing": missing if not ready else [m for m in missing if m in parts],
                "state": r["state"], "pct": int(r["pct"]), "line": r["line"], "error": r["error"],
                "can_get": self.helper_ok()}

    def state(self):
        self._maybe_refresh()
        with self.lock:
            return {n: self.item(n) for n in NAMES}

    def status(self):
        """GET /api/addons: the cached status, read from the helper the first time."""
        if self._status is None and not self._status_at and self.helper_ok():
            self.refresh()
        out = self.state()
        out["note"] = self._status_err if not self.helper_ok() or self._status is None else ""
        out["busy"] = bool(self.job)
        return out

    # ---- install and remove (only from Settings)
    def start(self, name, action):
        if name not in NAMES:
            raise ValueError("That add-on isn't known. Choose voice or ocr.")
        if action not in ("install", "remove"):
            raise ValueError("action must be install or remove")
        if not self.helper_ok():
            raise ValueError(NO_HELPER)
        with self.lock:
            if self.job:
                raise Busy(f"{TITLES[self.job['name']]} is being {'set up' if self.job['action'] == 'install' else 'removed'}. "
                           "Wait for it to finish.")
            self.job = {"name": name, "action": action, "proc": None, "started": time.time()}
            self.run[name] = {"state": "installing" if action == "install" else "removing", "pct": 0,
                              "line": "Starting" if action == "install" else "Removing", "error": ""}
        threading.Thread(target=self._work, args=(name, action), name=f"addon-{action}", daemon=True).start()
        return self.item(name)

    def _work(self, name, action):
        r = self.run[name]
        done_words, err, tail = "", "", []
        try:
            p = subprocess.Popen(self.cmd + [action, name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, text=True, bufsize=1, start_new_session=True)
            self.job["proc"] = p
            killer = threading.Timer(JOB_LIMIT, lambda: p.poll() is None and p.kill())
            killer.daemon = True
            killer.start()
            for raw in p.stdout:
                line = raw.strip()
                if not line:
                    continue
                tail = (tail + [line])[-5:]
                word, _, rest = line.partition(" ")
                if word == "PROGRESS":
                    n, _, words = rest.partition(" ")
                    try:
                        r["pct"] = max(0, min(100, int(float(n))))
                    except ValueError:
                        pass
                    if words.strip():
                        r["line"] = words.strip()[:160]
                elif word == "DONE":
                    done_words = rest.strip()[:200]
                elif word == "ERROR":
                    err = rest.strip()[:300] or "It didn't work."
            rc = p.wait()
            killer.cancel()
            if rc != 0 and not err:
                text = " ".join(tail).lower()
                err = (NOT_ALLOWED if "sudo" in text or "password" in text else
                       "It stopped before it finished." if rc < 0 else
                       "It didn't finish. Check the internet connection and try again." if action == "install" else
                       "It didn't finish.")
        except OSError as e:
            err = f"The add-on helper couldn't be started ({e.strerror or e})."
        self.refresh()
        if not err and action == "install" and not self._is_ready(name):
            # The helper said done, but the program isn't where the service looks (see voice_ready / ocr_ready).
            err = "It was set up, but Svareon can't find its program yet. Try again, or restart the computer."
        with self.lock:
            if err:
                r.update({"state": "error", "error": err, "line": ""})
            else:
                r.update({"state": "idle", "pct": 100, "error": "",
                          "line": done_words or ("Installed." if action == "install" else "Removed.")})
            self.job = None
        if self.log:
            try:
                self.log(name, action, not err, err or done_words)
            except Exception:  # noqa: BLE001
                pass

    def wait(self, timeout=None):
        """Tests and shutdown: wait for the running job."""
        t0 = time.time()
        while self.job and (timeout is None or time.time() - t0 < timeout):
            time.sleep(0.1)
        return not self.job
