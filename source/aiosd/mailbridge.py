"""Mail through Thunderbird (v0.7, v0.8): the AI searches and reads mail and opens filled-in drafts in Thunderbird.

Thunderbird signs in to Gmail, Microsoft 365 and any other mail account itself, with Mozilla's own approved sign-in
apps, so Svareon needs no Google or Microsoft approval for mail. A small Svareon add-on in Thunderbird (a MailExtension,
shipped in /opt/aios/thunderbird-addon) does the reading and opens drafts with Thunderbird's own APIs. It never sends:
its manifest doesn't ask for the "compose.send" permission, so Thunderbird itself refuses messenger.compose.sendMessage
(and it doesn't ask for "compose.save" or "messagesModify" either). The user presses Send in Thunderbird every time.

The channel (why not native messaging): Thunderbird comes from Flathub here (Ubuntu 24.04's package is a snap stub).
A Flatpak Thunderbird runs native messaging hosts inside its own sandbox, or through the WebExtensions portal of
xdg-desktop-portal 1.19+, which Ubuntu 24.04 doesn't have. A host inside the sandbox would still have to reach aiosd
over the network. So the add-on talks to aiosd directly over 127.0.0.1 (Flatpak apps share the host's network by
default): it asks for work with a long poll (GET /mailbridge/next), does it, and posts the answer
(POST /mailbridge/result). It works the same for a Flatpak, snap or .deb Thunderbird.

Only the add-on can use the bridge: every call carries a per-install key (header X-Svareon-Mail) that aiosd writes
into the add-on file it installs into the Thunderbird profile. The desk's key doesn't open the bridge and the bridge
key opens nothing else. The AI reaches mail only through the aiosd tools mail_search, mail_read and mail_draft, with
the usual asks, the policies (mail counts as a cloud connection) and the injection guard on every mail it reads.

Licensed under the Apache License, Version 2.0.
"""
import configparser
import hmac
import io
import json
import os
import queue
import secrets
import threading
import time
import uuid
import zipfile

ADDON_ID = "svareon-mail@svareon.org"
# /opt/aios/thunderbird-addon in the system, <source>/thunderbird-addon in a checkout
ADDON_DIR = os.environ.get("AIOS_TB_ADDON") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                          "thunderbird-addon")
import mailapps  # noqa: E402

FLATPAK = mailapps.FLATPAK_INSTALL[0]   # v0.8: ESR under its new Flathub name; every name is in mailapps.py
POLL_S = 25                 # the add-on's long poll; it counts as there while it polled within LIVE_S
LIVE_S = POLL_S + 15
CALL_S = 25                 # how long a task waits for Thunderbird's answer (read, draft)
SEARCH_S = 60               # v0.8 (fix part 11): a search may take longer on a big or still-syncing account
STILL_S = 20                # after this long the task says "Thunderbird is still searching"
ATTACH_MAX = 20 * 1024 * 1024   # v0.8 idea 2: all files on one draft together


def _wait_s(name, default):
    """SEARCH_S and STILL_S; tests (AIOS_TEST_MODE=1) may shorten them with AIOS_MAIL_SEARCH_S / AIOS_MAIL_STILL_S."""
    if os.environ.get("AIOS_TEST_MODE") == "1" and os.environ.get(name):
        try:
            return float(os.environ[name])
        except ValueError:
            pass
    return default


class MailError(Exception):
    pass


class MailBridge:
    def __init__(self, secrets_dir, home, api_port, port_for_addon=None):
        self.dir = secrets_dir
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        self.home = home
        self.port = port_for_addon or api_port
        self.lock = threading.Lock()
        self.jobs = queue.Queue()
        self.waiting = {}            # job id -> {"ev": Event, "out": ...}
        self.last_seen = 0.0         # the add-on's last poll
        self.hello_at = 0.0
        self.version = ""
        self.busy_until = 0.0         # v0.8: the add-on is working on a job (a long search isn't a closed Thunderbird)
        self._tl = threading.local()     # per task thread: did the last search answer with its first results only?

    # ---- settings (no mail in it): mail.json in the private folder
    @property
    def path(self):
        return os.path.join(self.dir, "mail.json")

    def _load(self):
        try:
            with open(self.path) as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, d):
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(d, f)
        os.replace(tmp, self.path)

    def _put(self, **kw):
        with self.lock:
            d = self._load()
            d.update(kw)
            self._save(d)
            return d

    # ---- Thunderbird on this computer
    def profile_roots(self):
        # v0.8: every Flathub name (ESR, Release, the old v0.7 name), the .deb and the snap, from mailapps.py
        return mailapps.profile_roots(self.home)

    def profiles(self, roots=None):
        """Thunderbird profiles as [{root, path, name, default}], the default one first, then the one used last."""
        out = []
        for root in (roots or self.profile_roots()):
            ini = os.path.join(root, "profiles.ini")
            if not os.path.isfile(ini):
                continue
            cp = configparser.ConfigParser(interpolation=None)
            try:
                cp.read(ini)
            except configparser.Error:
                continue
            installs = {cp.get(s, "Default", fallback="") for s in cp.sections() if s.startswith("Install")}
            for s in cp.sections():
                if not s.startswith("Profile"):
                    continue
                rel = cp.get(s, "Path", fallback="")
                if not rel:
                    continue
                full = os.path.join(root, rel) if cp.get(s, "IsRelative", fallback="1") == "1" else rel
                if os.path.isdir(full):
                    out.append({"root": root, "path": full, "name": cp.get(s, "Name", fallback=rel),
                                "default": rel in installs or cp.get(s, "Default", fallback="0") == "1"})
        def used(p):
            try:
                return os.path.getmtime(os.path.join(p["path"], "prefs.js"))
            except OSError:
                return 0.0
        out.sort(key=lambda p: (not p["default"], -used(p)))
        return out

    # ---- the add-on: built with this install's key, put into the Thunderbird profile
    def key(self):
        return str(self._load().get("key") or "")

    def check_key(self, k):
        want = self.key()
        return bool(want) and hmac.compare_digest(str(k or "").encode(), want.encode())

    def build_xpi(self, key):
        """The add-on as a .xpi (a zip), with svareon.json holding where aiosd listens and this install's key."""
        if not os.path.isfile(os.path.join(ADDON_DIR, "manifest.json")):
            raise MailError("The Svareon add-on for Thunderbird is missing from this copy of Svareon.")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for base, _dirs, files in os.walk(ADDON_DIR):
                for n in sorted(files):
                    full = os.path.join(base, n)
                    z.write(full, os.path.relpath(full, ADDON_DIR))
            z.writestr("svareon.json", json.dumps({"base": f"http://127.0.0.1:{self.port}", "key": key}))
        return buf.getvalue()

    def install(self, root=None):
        """Put the add-on into the profile of the Thunderbird that is really here (v0.8: root is its own profile
        folder, from tbapp.profile_root: Flatpak ~/.var/app/<name>/.thunderbird, snap
        ~/snap/thunderbird/common/.thunderbird, .deb ~/.thunderbird), so a leftover profile of another install is
        never picked."""
        profs = self.profiles([root]) if root else self.profiles()
        if not profs:
            raise MailError("Open Thunderbird once and add your mail account first, so it has a profile to add the "
                            "Svareon add-on to.")
        key = secrets.token_urlsafe(32)
        data = self.build_xpi(key)
        prof = profs[0]
        ext = os.path.join(prof["path"], "extensions")
        os.makedirs(ext, exist_ok=True)
        dest = os.path.join(ext, ADDON_ID + ".xpi")
        tmp = dest + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, dest)
        self._put(key=key, installed=True, profile=prof["path"], installed_at=time.time())
        return {"profile": prof["name"], "file": dest}

    def remove(self):
        d = self._load()
        for p in [d.get("profile")] + [x["path"] for x in self.profiles()]:
            if p:
                try:
                    os.remove(os.path.join(p, "extensions", ADDON_ID + ".xpi"))
                except OSError:
                    pass
        # A new key next time: an old copy of the add-on can no longer reach the bridge.
        self._put(key="", installed=False, profile="")
        self.last_seen = 0.0
        self._fail_all("The Svareon add-on was removed from Thunderbird.")

    def installed(self):
        d = self._load()
        return bool(d.get("installed") and d.get("key"))

    def addon_profile(self):
        """The profile folder the add-on was put in (the Mail page shows it)."""
        return str(self._load().get("profile") or "") if self.installed() else ""

    def moved_profile(self, old_root, new_root):
        """Idea 6: the profile folder moved to Thunderbird's new Flathub name; the add-on moved with it."""
        p = str(self._load().get("profile") or "")
        if p and (p == old_root or p.startswith(old_root.rstrip("/") + "/")):
            self._put(profile=new_root.rstrip("/") + p[len(old_root.rstrip("/")):])

    # ---- what the AI may read
    def accounts(self):
        """[{id, name, type, addresses, allowed}] as the add-on last reported them."""
        d = self._load()
        allowed = d.get("allowed")
        out = []
        for a in d.get("accounts") or []:
            aid = str(a.get("id") or "")
            if not aid:
                continue
            out.append({"id": aid, "name": str(a.get("name") or "")[:120], "type": str(a.get("type") or "")[:20],
                        "addresses": [str(x)[:200] for x in (a.get("addresses") or [])][:10],
                        "allowed": aid in allowed if isinstance(allowed, list) else True})
        return out

    def allowed_ids(self):
        return [a["id"] for a in self.accounts() if a["allowed"]]

    def set_allowed(self, ids):
        known = {a["id"] for a in self.accounts()}
        self._put(allowed=[i for i in ids if i in known])
        return self.accounts()

    # ---- the add-on's side of the channel
    def hello(self, b):
        accts = []
        for a in (b.get("accounts") or [])[:30]:
            if isinstance(a, dict) and a.get("id"):
                accts.append({"id": str(a["id"])[:80], "name": str(a.get("name") or "")[:120],
                              "type": str(a.get("type") or "")[:20],
                              "addresses": [str(x)[:200] for x in (a.get("addresses") or []) if isinstance(x, str)][:10]})
        self.version = str(b.get("version") or "")[:20]
        self.hello_at = self.last_seen = time.time()
        d = self._put(accounts=accts, seen_at=time.time())
        if not isinstance(d.get("allowed"), list):        # first contact: every account starts allowed (untick to hide)
            self._put(allowed=[a["id"] for a in accts])
        return {"ok": True}

    def next_job(self, wait=POLL_S):
        self.last_seen = time.time()
        try:
            job = self.jobs.get(timeout=wait)
        except queue.Empty:
            self.last_seen = time.time()
            return None
        self.last_seen = time.time()
        self.busy_until = time.time() + SEARCH_S + 5
        return job

    def result(self, b):
        jid = str(b.get("id") or "")
        with self.lock:
            w = self.waiting.get(jid)
        if not w:
            return False            # an answer to no job (old, or made up) says nothing about Thunderbird being there
        self.last_seen = time.time()
        if not b.get("partial"):
            self.busy_until = 0.0
        if b.get("partial"):
            # v0.8 (fix part 11): the first results of a search, sent while Thunderbird keeps looking
            w["partial"] = b.get("result")
            return True
        w["out"] = b
        w["ev"].set()
        return True

    def _fail_all(self, why):
        with self.lock:
            for w in self.waiting.values():
                w["out"] = {"error": why}
                w["ev"].set()

    # ---- aiosd's side
    def connected(self):
        now = time.time()
        return self.installed() and (now - self.last_seen < LIVE_S or now < self.busy_until)

    def call(self, op, args, timeout=None, on_wait=None):
        """Ask the add-on to do op. timeout: CALL_S, or SEARCH_S for a search. on_wait(words) is called once if the
        add-on is still busy after STILL_S. A search that runs out of time answers with its first results, if any."""
        still = _wait_s("AIOS_MAIL_STILL_S", STILL_S)
        if timeout is None:
            timeout = _wait_s("AIOS_MAIL_SEARCH_S", SEARCH_S) if op == "search" else CALL_S
        if not self.installed():
            raise MailError("The Svareon add-on isn't in Thunderbird. The user can add it on the Mail page in Tools "
                            "and connections.")
        if not self.connected():
            raise MailError("Thunderbird is closed, so mail can't be reached right now.")
        jid = uuid.uuid4().hex[:12]
        w = {"ev": threading.Event(), "out": None, "partial": None}
        with self.lock:
            self.waiting[jid] = w
        self.jobs.put({"id": jid, "op": op, "args": args})
        self._tl.partial = False
        try:
            done = w["ev"].wait(min(still, timeout))
            if not done and timeout > still:
                if on_wait:
                    try:
                        on_wait("Thunderbird is still searching" if op == "search" else "Waiting for Thunderbird")
                    except Exception:  # noqa: BLE001
                        pass
                done = w["ev"].wait(timeout - still)
            if not done:
                if op == "search" and w.get("partial") is not None:
                    self._tl.partial = True
                    return w["partial"]
                raise MailError("Thunderbird is still searching and didn't finish in time. Try fewer or more exact "
                                "words, a sender or a subject." if op == "search" else "Thunderbird didn't answer in time.")
        finally:
            with self.lock:
                self.waiting.pop(jid, None)
        out = w["out"] or {}
        if out.get("error"):
            raise MailError(str(out["error"])[:300])
        return out.get("result")

    def partial(self):
        """True when this thread's last search ran out of time and gave Thunderbird's first results."""
        return bool(getattr(self._tl, "partial", False))

    def search(self, query, account="", limit=10, on_wait=None):
        ids = self.allowed_ids()
        if account:
            want = account.strip().lower()
            ids = [a["id"] for a in self.accounts() if a["allowed"] and
                   (a["id"] == account or want in a["name"].lower() or any(want in x.lower() for x in a["addresses"]))]
        if not ids:
            raise MailError("No mail account is ticked for the AI. The user can tick one on the Mail page in Tools "
                            "and connections." if not account else f"No ticked mail account matches {account}.")
        rows = self.call("search", {"query": str(query or "")[:200], "accounts": ids, "limit": max(1, min(int(limit), 25))},
                         on_wait=on_wait) or []
        # The add-on was told which accounts; the answer is checked again here.
        return [r for r in rows if isinstance(r, dict) and str(r.get("account") or "") in ids][:25]

    def read(self, mid):
        m = self.call("read", {"id": mid, "accounts": self.allowed_ids()}) or {}
        if str(m.get("account") or "") not in self.allowed_ids():
            raise MailError("That mail is in an account the AI may not read.")
        return m

    def draft(self, to, cc, subject, body, reply_to="", attachments=None):
        """attachments: [{name, type, data (base64)}] that the user saw on the card (v0.8 idea 2)."""
        args = {"to": to, "cc": cc, "subject": subject, "body": body, "reply_to": reply_to,
                "accounts": self.allowed_ids()}
        if attachments:
            args["attachments"] = attachments
        return self.call("draft", args, timeout=CALL_S + (30 if attachments else 0)) or {}

    # ---- the Mail page
    def view(self, tb_installed, extra=None):
        d = self._load()
        return {**(extra or {}), "thunderbird": bool(tb_installed), "profiles": [p["name"] for p in self.profiles()],
                "installed": self.installed(), "open": self.connected(), "accounts": self.accounts(),
                "seen_at": d.get("seen_at", 0), "version": self.version,
                "can": [{"name": "Search and read mail", "note": "In the accounts you ticked, while Thunderbird is open.", "on": True},
                        {"name": "Write a draft", "note": "Opens in a Thunderbird new message window, filled in, with "
                         "the files you OK on its card.", "on": True},
                        {"name": "Send", "note": "Never. You press Send in Thunderbird, every time.", "on": False}]}


def xpi_permissions(path=ADDON_DIR):
    """The permissions the shipped add-on asks Thunderbird for (tests check that sending isn't among them)."""
    with open(os.path.join(path, "manifest.json")) as f:
        return json.load(f).get("permissions", [])

