"""The protected store: settings only the person at the computer can change.

Svareon keeps the things that decide what the AI may do in a folder that belongs to a separate system account
(`aios-guard`), not to the `aios` account the AI service, its sandbox and every app run as:

  profile          the system prompt and personal profile (every saved version is kept in history/profile/)
  policies         the user's policies for prompts and data (policy.py)
  permissions      settings that loosen or tighten safety: the sandbox, cloud use, the action log's length, volume and
                   brightness without asking, the search engine, and "AI can use it" per app (All apps)
  command-rules    Settings > Terminal commands (cmdrules.py), with every "Always allow" line
  connections      the limits of connected services (Google per service, git push and merge rules)
  grants           v0.8: every "Always" OK, MCP tools that run without asking, and APIs allowed to make changes (sec08.py)

The service can read these files (0644) but not write them. The only way to write one is the small helper
/opt/aios/bin/aios-guard-save, run through pkexec; its polkit action is auth_self with no "keep", so every save asks for
the computer password in a box the system draws (lxqt-policykit-agent), which the AI can't see, type into or press.

This module is the service's side: read an area (cached by file time, and only trusted when the file and folder belong
to another account), and write one by running the helper with the new JSON on its standard input.

For tests only (AIOS_TEST_MODE=1): AIOS_PROTECTED_DIR names a throw-away folder and AIOS_GUARD_HELPER a stand-in
helper (tests/fake_guard_helper.py) that plays the password box. Without them, on a computer where the helper isn't
installed (running from a source tree), protected areas can be read but never saved.

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import subprocess
import threading
import time

REAL_DIR = "/var/lib/aios-guard"
REAL_HELPER = "/opt/aios/bin/aios-guard-save"
PKEXEC = "/usr/bin/pkexec"
AREAS = ("profile", "policies", "permissions", "command-rules", "connections", "grants")
AREA_WORDS = {"profile": "your system prompt and profile", "policies": "your policies",
              "permissions": "a protected setting", "command-rules": "your terminal command rules",
              "connections": "the limits of a connection", "grants": "your Always OKs"}
MAX_BYTES = 512 * 1024


def _testing():
    return os.environ.get("AIOS_TEST_MODE") == "1" and not os.environ.get("INVOCATION_ID")


def protected_dir():
    if _testing() and os.environ.get("AIOS_PROTECTED_DIR"):
        return os.environ["AIOS_PROTECTED_DIR"]
    return REAL_DIR


def helper():
    """argv prefix that saves an area: the test stand-in, or pkexec and the real helper (None if not installed)."""
    if _testing() and os.environ.get("AIOS_GUARD_HELPER"):
        return [os.environ["AIOS_GUARD_HELPER"]]
    if os.path.isfile(REAL_HELPER) and os.path.isfile(PKEXEC):
        return [PKEXEC, REAL_HELPER]
    return None


def test_mode():
    return _testing() and bool(os.environ.get("AIOS_PROTECTED_DIR"))


class GuardError(Exception):
    """A save that didn't happen. .cancelled: the password box was closed or the password was wrong."""

    def __init__(self, words, cancelled=False):
        super().__init__(words)
        self.cancelled = cancelled


def _trusted(path):
    """A protected file counts only when this account can't have written it: it and its folder belong to another
    account (root or aios-guard) and nobody else may write them. In tests the throw-away folder is ours."""
    if test_mode():
        return True
    try:
        owners = {0}
        try:
            import pwd
            owners.add(pwd.getpwnam("aios-guard").pw_uid)
        except (ImportError, KeyError):
            pass
        for p in (os.path.dirname(path), path):
            st = os.stat(p)
            # Only root or aios-guard may own it (never the AI's own account), and nobody else may write it.
            if st.st_uid not in owners or (st.st_uid == os.getuid() and os.getuid() != 0) or st.st_mode & 0o022:
                return False
        return True
    except OSError:
        return False


class GuardStore:
    def __init__(self, log=None):
        self.lock = threading.RLock()
        self.save_lock = threading.Lock()      # one password box at a time
        self._cache = {}                       # area -> (mtime_ns, data)
        self.log = log or (lambda *a, **k: None)
        self.saving = None                     # {"area", "what", "since"} while a password box is up
        self.untrusted = set()                 # areas whose file was found writable by this account (ignored)

    # ---- where
    @staticmethod
    def dir():
        return protected_dir()

    def path(self, area):
        if area not in AREAS:
            raise ValueError("unknown protected area")
        return os.path.join(self.dir(), area + ".json")

    def can_save(self):
        return helper() is not None

    # ---- reading
    def read(self, area, default=None):
        """The area's data (a dict with "version" and "saved"), or `default` when it was never saved."""
        p = self.path(area)
        try:
            st = os.stat(p)
        except OSError:
            return default
        with self.lock:
            c = self._cache.get(area)
            if c and c[0] == st.st_mtime_ns:
                return c[1]
        if not _trusted(p):
            if area not in self.untrusted:
                self.untrusted.add(area)
                self.log("guard.untrusted", f"The protected file for {AREA_WORDS[area]} could be changed by this account, "
                                            "so it was ignored and the safe defaults are in use.")
            return default
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                return default
        except (OSError, ValueError):
            return default
        with self.lock:
            self._cache[area] = (st.st_mtime_ns, d)
        return d

    def history(self, area, limit=50):
        """Saved versions, newest first: [{"version", "saved", "what", "by"}]."""
        d = os.path.join(self.dir(), "history", area)
        out = []
        try:
            names = sorted((n for n in os.listdir(d) if n.startswith("v") and n.endswith(".json")), reverse=True)[:limit]
        except OSError:
            return out
        for n in names:
            v = self.version(area, n[1:-5])
            if v is not None:
                out.append({"version": int(v.get("version") or 0), "saved": v.get("saved") or 0,
                            "what": str(v.get("what") or "")[:200], "by": str(v.get("by") or "")[:40]})
        return out

    def version(self, area, number):
        """One saved version of an area (its whole data), or None."""
        try:
            n = int(number)
        except (TypeError, ValueError):
            return None
        p = os.path.join(self.dir(), "history", area, f"v{n:04d}.json")
        if area not in AREAS or not _trusted(p):
            return None
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else None
        except (OSError, ValueError):
            return None

    # ---- writing (asks for the password every time)
    def write(self, area, data, what):
        """Save `data` as the new content of `area` through the helper. Blocks while the password box is up.
        Returns the saved data (with its new version). Raises GuardError when nothing was saved."""
        if area not in AREAS:
            raise ValueError("unknown protected area")
        argv = helper()
        if argv is None:
            raise GuardError("This can't be saved here: the password helper isn't installed on this computer.")
        body = json.dumps({"data": data, "what": str(what or "")[:200]}, ensure_ascii=False)
        if len(body.encode()) > MAX_BYTES:
            raise GuardError("That is too long to save.")
        env = dict(os.environ)
        if test_mode():
            env["AIOS_GUARD_TEST_DIR"] = self.dir()
        if not self.save_lock.acquire(timeout=1):
            raise GuardError("Another password box is open. Finish that one first.")
        try:
            self.saving = {"area": area, "what": str(what or "")[:200], "since": time.time()}
            try:
                r = subprocess.run(argv + [area], input=body.encode(), capture_output=True, timeout=300, env=env)
            except subprocess.TimeoutExpired:
                raise GuardError("Not saved: the password box was open too long.", cancelled=True)
            except OSError as e:
                raise GuardError(f"Not saved: the password helper couldn't start ({e.strerror or e}).")
        finally:
            self.saving = None
            self.save_lock.release()
        if r.returncode in (126, 127):
            # pkexec: 126 = the box was closed, 127 = not allowed (wrong password, or no password box could be shown)
            raise GuardError("Not saved: the password box was closed or the password was wrong." if r.returncode == 126
                             else "Not saved: the password wasn't accepted, or the password box couldn't open.", cancelled=True)
        if r.returncode != 0:
            msg = (r.stderr or b"").decode(errors="replace").strip().splitlines()
            raise GuardError("Not saved: " + (msg[-1][:200] if msg else f"the helper stopped (code {r.returncode})."))
        with self.lock:
            self._cache.pop(area, None)
        saved = self.read(area) or {}
        self.log("settings.save", f"Saved {AREA_WORDS[area]} (version {saved.get('version', '?')}) after your password",
                 str(what or ""))
        return saved

    def state(self):
        return {"dir_ok": os.path.isdir(self.dir()), "can_save": self.can_save(), "saving": self.saving,
                "untrusted": sorted(self.untrusted), "test": test_mode()}


# ---- protected settings keys (Settings) ------------------------------------------------------------------------------
# Each is kept in the "permissions" area. The old copy in the service's own database is still written (older code reads
# it), but it can only make a value stricter: a value there that loosens safety is ignored.
def _stricter_bool(safe):
    return lambda a, b: a if a == safe or b != safe else b


def _keep_longer(a, b):
    # 0 means keep for ever (the strictest); otherwise the longer of the two
    a, b = int(a or 0), int(b or 0)
    return 0 if 0 in (a, b) else max(a, b)


def _local_first(a, b):
    return "local" if "local" in (a, b) else a


def _fewer_services(a, b):
    """Search services (v0.7): the old copy may take services out or change their order, never add one."""
    a = a if isinstance(a, list) else []
    b = b if isinstance(b, list) else []
    return [x for x in b if x in a]


_SENT = {"nothing": 0, "offer": 1, "auto": 2}


def _less_sent(a, b):
    """Terminal help (v0.8): the old copy may only send less ("nothing" < "offer" < "auto")."""
    a = a if a in _SENT else "offer"
    b = b if b in _SENT else "offer"
    return a if _SENT[a] <= _SENT[b] else b


PROTECTED_KEYS = {
    "sandbox": (True, _stricter_bool(True)),
    "allow_minor_system": (False, _stricter_bool(False)),
    "cloud_ask_files": (True, _stricter_bool(True)),
    "cloud_fallback": (False, _stricter_bool(False)),
    "ai_mode": ("local", _local_first),
    "cloud_provider": (None, None),          # None: the protected copy alone counts
    "action_log_days": (None, _keep_longer),
    "search_engine": ("duckduckgo", None),
    # v0.7: which search services the AI may send search words to, in order (a service is used only once it has a key
    # or a server address). Adding one asks for the password; taking one out or reordering only tightens.
    "search_order": (["tavily", "brave", "searxng", "duckduckgo"], _fewer_services),
    # v0.8: window titles in the right-now note (on by default). Turning them off only tightens; back on asks.
    "rightnow_titles": (True, _stricter_bool(False)),
    # v0.8: Settings > Terminal (termai.py). Watching new terminals and help that sends output without F1 allow more;
    # each exact line you Always allow in the terminal runs there without its Run press. The old copy can only tighten.
    "term_watch": (True, _stricter_bool(False)),
    "term_on_fail": ("offer", _less_sent),
    "term_exact": ([], _fewer_services),
}
APP_ORDER = {"never": 0, "ask": 1, "allow": 2}


def stricter_app(a, b):
    a = a if a in APP_ORDER else "ask"
    b = b if b in APP_ORDER else "ask"
    return a if APP_ORDER[a] <= APP_ORDER[b] else b


def effective(key, protected_value, legacy_value, default):
    """The value that counts for a protected key: the protected copy (or the default), made stricter by the old copy."""
    base, merge = PROTECTED_KEYS[key]
    v = protected_value if protected_value is not None else (default if default is not None else base)
    if legacy_value is None or merge is None:
        return v
    if key == "action_log_days" and v is None:
        return legacy_value
    try:
        return merge(v, legacy_value)
    except (TypeError, ValueError):
        return v


_tls = threading.local()


class allow_write:
    """`with guardstore.allow_write():` lets Store.set_setting write a protected key's old copy, after a password save."""

    def __enter__(self):
        _tls.ok = getattr(_tls, "ok", 0) + 1

    def __exit__(self, *exc):
        _tls.ok -= 1
        return False


def write_allowed():
    return getattr(_tls, "ok", 0) > 0


# ---- one store for the whole service --------------------------------------------------------------------------------
_SHARED = None


def shared():
    global _SHARED
    if _SHARED is None:
        _SHARED = GuardStore()
    return _SHARED


def is_protected_key(key):
    return key in PROTECTED_KEYS or key == "app_ai"


def _prot_perms():
    return (shared().read("permissions") or {}).get("settings") or {}


def effective_setting(key, legacy, default):
    """What Store.setting returns for a protected key (see Store.setting in aiosd.py)."""
    prot = _prot_perms()
    if key == "app_ai":
        p = prot.get("app_ai") if isinstance(prot.get("app_ai"), dict) else {}
        if not isinstance(legacy, dict):
            return dict(p) if p else (default if default is not None else {})
        out = {}
        for k in set(p) | set(legacy):
            out[k] = stricter_app(p.get(k, "ask"), legacy.get(k, "ask"))
        return out
    return effective(key, prot.get(key), legacy, default)


def _looser(key, new, prot):
    if key == "app_ai":
        p = prot.get("app_ai") if isinstance(prot.get("app_ai"), dict) else {}
        n = new if isinstance(new, dict) else {}
        return any(stricter_app(p.get(k, "ask"), n.get(k, "ask")) != n.get(k, "ask") for k in set(p) | set(n))
    base, merge = PROTECTED_KEYS[key]
    cur = prot.get(key, base)
    if merge is None:
        return new != cur
    if cur is None:
        return True
    try:
        return merge(cur, new) != new
    except (TypeError, ValueError):
        return True


SETTING_WORDS = {"sandbox": "the command sandbox", "allow_minor_system": "volume and brightness without asking",
                 "cloud_ask_files": "asking before files go to the cloud", "cloud_fallback": "the cloud model fallback",
                 "ai_mode": "where the AI runs (this computer or the cloud)", "cloud_provider": "the cloud provider",
                 "action_log_days": "how long the action log is kept", "search_engine": "the search engine (your SearXNG server)",
                 "search_order": "which search services the AI may use",
                 "app_ai": "which apps the AI may use",
                 "rightnow_titles": "window titles in the right-now note",
                 "term_watch": "whether Svareon sees new terminals", "term_on_fail": "what the terminal does when a command fails",
                 "term_exact": "the commands you always allow in the terminal"}


def before_set(key, value, legacy=None, default=None):
    """Store.set_setting for a protected key: a value that is at least as strict as the protected copy only changes the
    service's own copy; anything looser is first saved to the protected store, which asks for the password (and raises
    GuardError when the box is closed). Code running inside `allow_write()` has already been through the password."""
    if write_allowed():
        return
    prot = dict(_prot_perms())
    # Compared with what counts now (the protected copy made stricter by the old copy): allowing more than that asks.
    if not _looser(key, value, {key: effective_setting(key, legacy, default)}):
        return
    prot[key] = value
    st = shared()
    cur = st.read("permissions") or {}
    data = {"settings": prot}
    for k, v in cur.items():
        if k not in ("settings", "version", "saved", "what", "by"):
            data[k] = v
    st.write("permissions", data, f"Changed {SETTING_WORDS.get(key, key)}")
