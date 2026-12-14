"""Connectors for Google Workspace, Microsoft 365 and Zoom.

v0.7: every connection lives in Tools and connections, each service with its own page.

Google: each service connects on its own (Sheets, Docs, Drive, Calendar, Slides, Contacts). Each Connect asks Google
for that one service's permissions only, and keeps its own key (token-google-<service>.json). Disconnect deletes that
key. Gmail is not connected through Google any more: mail comes through Thunderbird (aiosd/mailbridge.py).

Signing in: Svareon's own Google sign-in app (a desktop OAuth client: a public client with a loopback redirect and
PKCE, so the user needs no secret) is read from /opt/aios/etc/oauth-apps.json. Until that file names one, the page says
so and the user can add their own sign-in app under Advanced (client ID and secret from their own Google Cloud
account). The client ID is kept in connectors.json, the secret in the private key file (cloud.Keys, keys.json), which
the AI's sandbox can't see and no API answer ever returns.

Microsoft 365 and Zoom keep their v0.6 sign-in (one Connect for the account). Microsoft's mail also comes through
Thunderbird now, so Microsoft connects Calendar and OneDrive; answering invites stays an opt-in switch.

Nothing is ever sent by the AI: mail drafts open in Thunderbird and the user presses Send there.

Licensed under the Apache License, Version 2.0.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

# Tests only: every service address goes to a stand-in server instead ("https://gmail.googleapis.com/x" ->
# "<base>/gmail.googleapis.com/x"). It counts only with AIOS_TEST_MODE=1, never in the service systemd starts.
TEST_BASE = (os.environ.get("AIOS_CONNECTOR_TEST_URL", "").rstrip("/")
             if os.environ.get("AIOS_TEST_MODE") == "1" and not os.environ.get("INVOCATION_ID") else "")
CAL_SCOPES = {"google": "https://www.googleapis.com/auth/calendar.events", "microsoft": "Calendars.ReadWrite"}
ANSWERS = {"accept": ("accepted", "accept"), "decline": ("declined", "decline"), "tentative": ("tentative", "tentativelyAccept")}
MAIL_NOTE = ("Mail comes through Thunderbird now, not through Google or Microsoft. Use mail_search and mail_read to "
             "read mail, and mail_draft to open a filled-in draft in Thunderbird. The user presses Send there.")
NO_SEND = ("Svareon never sends mail itself. A draft opens in Thunderbird, filled in, and the user presses Send there.")

# Google, service by service. Each connects on its own and asks Google for its own permissions only.
# Levels: "read" (the default) or "edit" ("Ask to edit": Google is asked once for the write permission, and each
# change still asks the user first). "off" is kept for older settings: the service is then not used even if connected.
GA = "https://www.googleapis.com/auth/"
GWS = [
    {"id": "sheets", "name": "Google Sheets", "short": "Sheets", "levels": ("read", "edit", "off"),
     "read": [GA + "spreadsheets.readonly"], "edit": [GA + "spreadsheets"], "hosts": ["sheets.googleapis.com"],
     "what": "Read tables and answer questions about them", "scope": "See your spreadsheets (read only)"},
    {"id": "docs", "name": "Google Docs", "short": "Docs", "levels": ("read", "edit", "off"),
     "read": [GA + "documents.readonly"], "edit": [GA + "documents"], "hosts": ["docs.googleapis.com"],
     "what": "Read documents and pull out what you need", "scope": "See your documents (read only)"},
    {"id": "drive", "name": "Google Drive", "short": "Drive", "levels": ("read", "off"),
     "read": [GA + "drive.readonly"], "edit": [], "hosts": ["www.googleapis.com/drive/"],
     "what": "Find files and read them", "scope": "See your files (read only)"},
    {"id": "calendar", "name": "Google Calendar", "short": "Calendar", "levels": ("read", "edit", "off"),
     "read": [GA + "calendar.readonly"], "edit": [GA + "calendar.events"], "hosts": ["www.googleapis.com/calendar/"],
     "what": "See your days, find free time, suggest meetings", "scope": "See your events (read only)"},
    {"id": "slides", "name": "Google Slides", "short": "Slides", "levels": ("read", "off"),
     "read": [GA + "presentations.readonly"], "edit": [], "hosts": ["slides.googleapis.com"],
     "what": "Read decks and summarise them", "scope": "See your presentations (read only)"},
    {"id": "contacts", "name": "Google Contacts", "short": "Contacts", "levels": ("read", "edit", "off"),
     "read": [GA + "contacts.readonly"], "edit": [GA + "contacts"], "hosts": ["people.googleapis.com"],
     "what": "Look up addresses when it drafts for you", "scope": "See your contacts (read only)"},
]
GWS_BY = {x["id"]: x for x in GWS}
FIRST = ("sheets", "docs", "drive")        # shown first on the Google page; the rest "connect the same way"
GOOGLE_WHAT = {"calendar": "calendar", "files": "drive", "docs": "docs", "sheets": "sheets", "slides": "slides",
               "contacts": "contacts"}
APPS_FILE = os.environ.get("AIOS_OAUTH_APPS", "/opt/aios/etc/oauth-apps.json")


def builtin_app(sid):
    """The sign-in app this copy of Svareon ships with (/opt/aios/etc/oauth-apps.json), if any. For a desktop app
    Google doesn't treat a client secret as secret; it is never shown to the AI."""
    try:
        with open(os.environ.get("AIOS_OAUTH_APPS", APPS_FILE)) as f:
            d = json.load(f)
        a = d.get(sid) if isinstance(d, dict) else None
        return a if isinstance(a, dict) and a.get("client_id") else {}
    except (OSError, ValueError):
        return {}


def _url(u):
    if TEST_BASE and u.startswith("https://"):
        return TEST_BASE + "/" + u[len("https://"):]
    return u


SERVICES = {
    "google": {
        "name": "Google Workspace", "detail": "Sheets, Docs and Drive, each connected on its own",
        "auth": "https://accounts.google.com/o/oauth2/v2/auth", "token": "https://oauth2.googleapis.com/token",
        "scopes": "", "extra": {"access_type": "offline", "prompt": "consent"}, "needs_secret": True,
        "what": ["calendar", "files", "docs", "sheets", "slides", "contacts"],
        "how": ["Make a project in Google Cloud console.",
                "Turn on the APIs for the services you want: Sheets, Docs, Drive (and Calendar, Slides, People).",
                "Set up the consent screen and add yourself as a test user.",
                "Make an OAuth client of type Desktop app.",
                "Copy its client ID and secret here."],
    },
    "microsoft": {
        "name": "Microsoft 365", "detail": "Calendar and OneDrive (read only)",
        "auth": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "scopes": "offline_access Calendars.Read Files.Read User.Read", "extra": {}, "needs_secret": False,
        "what": ["calendar", "files"],
        "parts": [["calendar", "Outlook calendar", "See your events, find free time"],
                  ["files", "OneDrive", "Find files and read them"]],
        "how": ["Open Microsoft Entra admin center, App registrations.",
                "Register a new app for personal and work accounts.",
                "Add the redirect address below as a Mobile and desktop app.",
                "Add the Calendars and Files read permissions.",
                "Copy its Application (client) ID here."],
    },
    "zoom": {
        "name": "Zoom", "detail": "Upcoming meetings (read only)",
        "auth": "https://zoom.us/oauth/authorize", "token": "https://zoom.us/oauth/token",
        "scopes": "", "extra": {}, "needs_secret": True, "what": ["meetings"],
        "parts": [["meetings", "Upcoming meetings", "Times and topics of your meetings"]],
        "how": ["Open Zoom App Marketplace, Develop, Build app.",
                "Make a General app with user-level access.",
                "Add the redirect address below.",
                "Add the meeting read permission.",
                "Copy its client ID and secret here."],
    },
}


class Connectors:
    def __init__(self, data_dir, api_port, opener, keys=None):
        self.dir = os.path.join(data_dir, "secrets")
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        os.chmod(self.dir, 0o700)
        self.port = api_port
        self.open_url = opener
        self.keys = keys        # cloud.Keys: your own sign-in app's secret lives there, never in connectors.json
        self.pending = {}       # state -> (service id, verifier, time, scope, google service or "")
        self.flow = {}          # sid or "google:<service>" -> {"state": browser|saving|done|failed|cancelled, "at", "error"}
        self._migrate()

    def attach_keys(self, keys):
        self.keys = keys
        self._migrate()

    # ---- moving older files to the v0.7 layout
    def _migrate(self):
        # v0.6 kept a client secret in connectors.json: it moves to the private key file.
        if self.keys is not None:
            cfg = self.config()
            moved = False
            for sid, c in list(cfg.items()):
                if isinstance(c, dict) and c.get("client_secret"):
                    self.keys.set(f"connector-{sid}-secret", c.pop("client_secret"))
                    moved = True
            if moved:
                self._save("connectors.json", cfg)
        # v0.6 had one Google key for all services: each service it allowed gets its own copy.
        old = self._load("token-google.json")
        if old.get("access_token"):
            got = set(str(old.get("scope") or "").split())
            for x in GWS:
                if any(s in got for s in x["read"] + x["edit"]):
                    t = dict(old)
                    t["scope"] = " ".join(s for s in sorted(got) if s in x["read"] + x["edit"] + ["openid", "email"])
                    self._save(f"token-google-{x['id']}.json", t)
            try:
                os.remove(self._path("token-google.json"))
            except OSError:
                pass

    # ---- the app that signs in (yours under Advanced if you added one, else the one this copy ships with)
    def own_app(self, sid):
        c = self.config().get(sid, {})
        sec = str(self.keys.get(f"connector-{sid}-secret") or "") if self.keys is not None else ""
        return {"client_id": c.get("client_id", ""), "client_secret": sec}

    def client(self, sid):
        own = self.own_app(sid)
        if own["client_id"]:
            return dict(own, source="yours")
        a = builtin_app(sid)
        if a:
            return {"client_id": a["client_id"], "client_secret": a.get("client_secret", ""), "source": "svareon"}
        return {"client_id": "", "client_secret": "", "source": ""}

    def set_client(self, sid, client_id, client_secret=""):
        """Save (or with an empty id, remove) your own sign-in app. The secret goes to the private key file. An empty
        secret with an id keeps the secret saved before ("Saved (type to replace)")."""
        if sid not in SERVICES:
            raise ValueError("unknown connector")
        client_id = (client_id or "").strip()
        cfg = self.config()
        keep = {k: v for k, v in cfg.get(sid, {}).items() if k in ("allow_calendar", "services")}
        if not client_id:
            cfg[sid] = keep
            self._save("connectors.json", cfg)
            if self.keys is not None:
                self.keys.delete(f"connector-{sid}-secret")
            # The keys were issued to your app: without it they can't be renewed, so they go too.
            self.disconnect(sid)
            return
        if SERVICES[sid]["needs_secret"] and not (client_secret or "").strip() and not self.own_app(sid)["client_secret"]:
            raise ValueError("Paste the client ID and the secret.")
        cfg[sid] = {"client_id": client_id, **keep}
        self._save("connectors.json", cfg)
        if (client_secret or "").strip() and self.keys is not None:
            self.keys.set(f"connector-{sid}-secret", client_secret.strip())

    # ---- Google services, their levels and their keys
    def levels(self):
        c = self.config().get("google", {})
        got = c.get("services") if isinstance(c.get("services"), dict) else {}
        out = {}
        for x in GWS:
            v = got.get(x["id"], "read")
            out[x["id"]] = v if v in x["levels"] else "read"
        return out

    def set_levels(self, levels):
        cur = self.levels()
        for k, v in (levels or {}).items():
            if k not in GWS_BY:
                raise ValueError(f"Unknown Google service: {k}.")
            if v not in GWS_BY[k]["levels"]:
                raise ValueError(f"{GWS_BY[k]['name']} can be set to: " + ", ".join(GWS_BY[k]["levels"]) + ".")
            cur[k] = v
        cfg = self.config()
        cfg.setdefault("google", {})["services"] = cur
        self._save("connectors.json", cfg)
        return cur

    def _gtok(self, service):
        return self._load(f"token-google-{service}.json")

    def gconnected(self, service):
        return bool(self._gtok(service).get("access_token"))

    def google_services_connected(self):
        return [x["id"] for x in GWS if self.gconnected(x["id"])]

    def service_scopes(self, service, level=None):
        x = GWS_BY[service]
        lv = level or self.levels().get(service, "read")
        return " ".join(dict.fromkeys(["openid", "email"] + x["read"] + (x["edit"] if lv == "edit" else [])))

    def google_scopes(self, levels=None):
        """Everything the connected services ask for together (for the record; each Connect asks for one service)."""
        lv = levels or self.levels()
        out = ["openid", "email"]
        for x in GWS:
            if lv.get(x["id"]) in ("read", "edit"):
                out += x["read"] + (x["edit"] if lv.get(x["id"]) == "edit" else [])
        return " ".join(dict.fromkeys(out))

    def google_ok(self, service, need="read"):
        """True when the AI may use this Google service at this level now (connected, set here, allowed by Google)."""
        x = GWS_BY.get(service)
        if not x or not self.gconnected(service):
            return False
        lv = self.levels().get(service, "off")
        if lv == "off" or (need == "edit" and lv != "edit"):
            return False
        g = set(str(self._gtok(service).get("scope") or "").split())
        want = x["edit"] if need == "edit" else x["read"][:1]
        return all(w in g for w in want) or (need == "read" and bool(x["edit"]) and x["edit"][0] in g)

    def google_missing(self):
        """Connected services set to a level Google hasn't allowed yet (they need Connect again)."""
        out = []
        lv = self.levels()
        for x in GWS:
            if not self.gconnected(x["id"]) or lv[x["id"]] == "off":
                continue
            g = set(str(self._gtok(x["id"]).get("scope") or "").split())
            need = x["read"][:1] + (x["edit"] if lv[x["id"]] == "edit" else [])
            if any(w not in g and not (w in x["read"] and x["edit"] and x["edit"][0] in g) for w in need):
                out.append(x["id"])
        return out

    def google_view(self):
        lv, miss = self.levels(), self.google_missing()
        out = []
        for x in GWS:
            tok = self._gtok(x["id"])
            out.append({"id": x["id"], "name": x["name"], "short": x["short"], "what": x["what"], "scope": x["scope"],
                        "level": lv[x["id"]], "levels": list(x["levels"]), "connected": bool(tok.get("access_token")),
                        "account": tok.get("account", ""), "needs_connect": x["id"] in miss, "first": x["id"] in FIRST,
                        "flow": self.flow.get("google:" + x["id"]) or {}})
        return out

    # ---- small private files, readable only by this user
    def _path(self, name):
        return os.path.join(self.dir, name)

    def _load(self, name):
        try:
            with open(self._path(name)) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save(self, name, obj):
        p = self._path(name)
        fd = os.open(p + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f)
        os.replace(p + ".tmp", p)

    def config(self):
        return self._load("connectors.json")

    def redirect(self, sid):
        return f"http://127.0.0.1:{self.port}/oauth/{sid}"

    def list(self):
        cfg = self.config()
        out = []
        for sid, s in SERVICES.items():
            c = cfg.get(sid, {})
            cl = self.client(sid)
            own = self.own_app(sid)
            conn = self.connected(sid)
            row = {"id": sid, "name": s["name"], "detail": s["detail"], "has_client": bool(cl["client_id"]),
                   "client_source": cl["source"], "needs_secret": s["needs_secret"], "builtin": bool(builtin_app(sid)),
                   "own": {"client_id": own["client_id"], "has_secret": bool(own["client_secret"])},
                   "connected": conn, "account": self.account(sid), "redirect": self.redirect(sid), "how": s["how"],
                   "status": "Connected" if conn else ("Ready to connect" if cl["client_id"] else "Needs a sign-in app")}
            if sid == "microsoft":
                row.update({"allow_calendar": bool(c.get("allow_calendar")), "can_calendar": self.can("calendar", sid),
                            "calendar_note": self.why_not("calendar", sid), "allow_send": False, "can_send": False})
            if sid in ("microsoft", "zoom"):
                row["parts"] = [{"id": p[0], "name": p[1], "what": p[2], "level": "Read only"} for p in s["parts"]]
                row["flow"] = self.flow.get(sid) or {}
            if sid == "google":
                row["services"] = self.google_view()
                row["missing"] = self.google_missing()
                n = len(self.google_services_connected())
                row["connected_count"] = n
                row["status"] = (f"{n} of {len(GWS)} connected" if n else
                                 "Ready to connect" if cl["client_id"] else "Needs a sign-in app")
                row["builtin_note"] = ("" if builtin_app("google") else
                                       "Svareon's own Google sign-in isn't ready yet. Until it is, connect with your own "
                                       "sign-in app under Advanced.")
            out.append(row)
        return out

    # ---- answering invites (Microsoft, opt-in; Google uses Calendar's "Ask to edit")
    def set_options(self, sid, allow_send=None, allow_calendar=None):
        if sid not in ("google", "microsoft"):
            raise ValueError("Answering invites works with Google and Microsoft calendars.")
        if allow_send:
            raise ValueError(NO_SEND)
        cfg = self.config()
        c = cfg.setdefault(sid, {})
        c.pop("allow_send", None)
        if allow_calendar is not None:
            c["allow_calendar"] = bool(allow_calendar)
        self._save("connectors.json", cfg)
        return {"allow_send": False, "allow_calendar": bool(c.get("allow_calendar"))}

    def granted(self, sid):
        """The permissions the service gave (for Google: all connected services together)."""
        if sid == "google":
            out = set()
            for x in GWS:
                out |= set(str(self._gtok(x["id"]).get("scope") or "").split())
            return out
        tok = self._load(f"token-{sid}.json")
        return set(str(tok.get("scope") or "").split())

    def can(self, what, sid):
        if what == "send":
            return False            # v0.7: never. Drafts open in Thunderbird; the user presses Send there.
        if sid == "google":
            return self.google_ok("calendar", "edit")
        c = self.config().get(sid, {})
        tok = self._load(f"token-{sid}.json")
        return bool(sid in CAL_SCOPES and c.get("allow_calendar") and tok.get("access_token")
                    and CAL_SCOPES[sid] in self.granted(sid))

    def why_not(self, what, sid):
        """A plain sentence when answering invites isn't possible yet (or about sending, which never is), else ''."""
        if what == "send":
            return NO_SEND
        name = SERVICES[sid]["name"]
        if sid == "google":
            if not self.gconnected("calendar"):
                return "Google Calendar isn't connected. Connect it on the Google Workspace page in Tools and connections."
            if self.can(what, sid):
                return ""
            if self.levels()["calendar"] != "edit":
                return ("Google Calendar is set to read only, so the AI can't answer invites in Google. Set Calendar to "
                        "\"Ask to edit\" on the Google Workspace page in Tools and connections.")
            return "Google hasn't allowed this yet. Press Connect for Google Calendar again so Google can ask you once."
        c = self.config().get(sid, {})
        tok = self._load(f"token-{sid}.json")
        if not tok.get("access_token"):
            return f"{name} isn't connected. Connect it on its page in Tools and connections."
        if not c.get("allow_calendar"):
            return (f"{name} is connected read only, so Svareon can't answer invites through it. To allow it, turn on "
                    f"\"Allow answering invites\" on the {name} page in Tools and connections, then press Connect again.")
        if not self.can(what, sid):
            return (f"\"Allow answering invites\" is on, but {name} was connected before that. Press Connect again on "
                    f"the {name} page, so {name} can ask you to allow it.")
        return ""

    def connected(self, sid):
        if sid == "google":
            return bool(self.google_services_connected())
        return bool(self._load(f"token-{sid}.json").get("access_token"))

    def account(self, sid):
        if sid == "google":
            for x in GWS:
                a = self._gtok(x["id"]).get("account", "")
                if a:
                    return a
            return ""
        return self._load(f"token-{sid}.json").get("account", "")

    def _send_json(self, sid, url, obj, method="POST"):
        data = json.dumps(obj).encode()
        req = urllib.request.Request(_url(url), data=data, method=method,
                                     headers={"Authorization": "Bearer " + self.token(sid, url),
                                              "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                return json.loads(body) if body.strip() else {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if e.code in (401, 403):
                raise ValueError(f"{SERVICES[sid]['name']} refused this ({e.code}). The service may need to be "
                                 "connected again with editing allowed.") from None
            raise ValueError(f"{SERVICES[sid]['name']} said {e.code}: {detail}") from None

    def send_mail(self, *_a, **_k):
        raise ValueError(NO_SEND)

    def create_draft(self, *_a, **_k):
        raise ValueError(MAIL_NOTE)

    def respond_invite(self, sid, remote_id, answer, me=""):
        """Tell the organizer your answer to an invite in a connected calendar."""
        if answer not in ANSWERS:
            raise ValueError("The answer must be accept, decline or tentative.")
        if not self.can("calendar", sid):
            raise ValueError(self.why_not("calendar", sid) or "Answering invites isn't allowed for this account.")
        if sid == "google":
            base = f"https://www.googleapis.com/calendar/v3/calendars/primary/events/{urllib.parse.quote(remote_id)}"
            ev = self._get(sid, base)
            me = (me or self.account(sid)).lower()
            att = ev.get("attendees") or []
            hit = False
            for a in att:
                if a.get("self") or (me and str(a.get("email", "")).lower() == me):
                    a["responseStatus"] = ANSWERS[answer][0]
                    hit = True
            if not hit:
                raise ValueError("You aren't on this invite's guest list in Google Calendar, so there is nothing to answer.")
            self._send_json(sid, base + "?sendUpdates=all", {"attendees": att}, method="PATCH")
            return True
        if sid == "microsoft":
            self._send_json(sid, f"https://graph.microsoft.com/v1.0/me/events/{urllib.parse.quote(remote_id)}/"
                                 f"{ANSWERS[answer][1]}", {"sendResponse": True})
            return True
        raise ValueError("Invites can be answered in Google or Microsoft calendars only.")

    def _revoke_google(self, tok):
        t = tok.get("refresh_token") or tok.get("access_token")
        if not t:
            return False
        try:
            req = urllib.request.Request(_url("https://oauth2.googleapis.com/revoke"),
                                         data=urllib.parse.urlencode({"token": t}).encode(),
                                         headers={"Content-Type": "application/x-www-form-urlencoded"})
            urllib.request.urlopen(req, timeout=15).close()
            return True
        except Exception:  # noqa: BLE001
            return False

    def disconnect(self, sid, service=""):
        """Delete the key here. Google: one service, or all with service ''. Google takes back a sign-in app's access
        as a whole (all services at once), so the access is revoked on Google's side only when the last Google
        service is disconnected (best effort); before that, only this service's key is deleted here."""
        revoked = False
        if sid == "google":
            todo = [service] if service else [x["id"] for x in GWS]
            last = {}
            for s in todo:
                if s not in GWS_BY:
                    raise ValueError(f"Unknown Google service: {s}.")
                tok = self._gtok(s)
                if tok.get("access_token"):
                    last = tok
                try:
                    os.remove(self._path(f"token-google-{s}.json"))
                except OSError:
                    pass
                self.flow.pop("google:" + s, None)
            if last and not self.google_services_connected():
                revoked = self._revoke_google(last)
            return revoked
        try:
            os.remove(self._path(f"token-{sid}.json"))
        except OSError:
            pass
        self.flow.pop(sid, None)
        return revoked

    def start(self, sid, service=""):
        """Open the service's sign-in page. Google: one service at a time, asking only for its permissions.
        Returns the URL that was opened."""
        s = SERVICES.get(sid)
        if not s:
            raise ValueError("unknown connector")
        c = self.config().get(sid, {})
        cl = self.client(sid)
        if sid == "google" and service not in GWS_BY:
            raise ValueError("Pick the Google service to connect: " + ", ".join(x["short"] for x in GWS) + ".")
        if not cl.get("client_id"):
            if sid == "google":
                raise ValueError("Svareon's own Google sign-in isn't ready yet. Until it is, add your own sign-in app "
                                 "under Advanced on the Google Workspace page.")
            raise ValueError(f"Add a sign-in app for {s['name']} first, on its page in Tools and connections.")
        if sid == "google" and self.levels().get(service) == "off":
            self.set_levels({service: "read"})
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(16)
        self.pending = {k: v for k, v in self.pending.items() if time.time() - v[2] < 900}
        q = {"client_id": cl["client_id"], "response_type": "code", "redirect_uri": self.redirect(sid),
             "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
        if sid == "google":
            q["scope"] = self.service_scopes(service)
        elif s["scopes"]:
            scopes = s["scopes"]
            if c.get("allow_calendar") and sid in CAL_SCOPES:
                scopes += " " + CAL_SCOPES[sid]
            q["scope"] = scopes
        self.pending[state] = (sid, verifier, time.time(), q.get("scope", ""), service)
        q.update(s["extra"])
        url = s["auth"] + "?" + urllib.parse.urlencode(q)
        self.flow[f"google:{service}" if sid == "google" else sid] = {"state": "browser", "at": time.time(), "error": ""}
        self.open_url(url)
        return url

    def finish(self, sid, code, state):
        """The service sent the user back with a code: trade it for the key. Returns (token, google service or '')."""
        got = self.pending.pop(state, None)
        if not got or got[0] != sid:
            raise ValueError("This sign-in link is old or was not started here.")
        service = got[4] if len(got) > 4 else ""
        fkey = f"google:{service}" if service else sid
        s, c = SERVICES[sid], self.client(sid)
        self.flow[fkey] = dict(self.flow.get(fkey) or {}, state="saving")
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": self.redirect(sid),
                "client_id": c["client_id"], "code_verifier": got[1]}
        if c.get("client_secret"):
            form["client_secret"] = c["client_secret"]
        try:
            tok = self._post(s["token"], form, sid)
        except Exception as e:  # noqa: BLE001
            self.flow[fkey] = dict(self.flow[fkey], state="failed", error=f"{s['name']} didn't send the key back ({e}).")
            raise ValueError(self.flow[fkey]["error"]) from None
        tok["obtained"] = time.time()
        if not tok.get("scope"):
            tok["scope"] = got[3]       # some services don't repeat what they granted: it is what was asked for
        fname = f"token-google-{service}.json" if service else f"token-{sid}.json"
        self._save(fname, tok)
        try:            # the account the page shows
            if sid == "google":
                tok["account"] = self._get(sid, "https://openidconnect.googleapis.com/v1/userinfo").get("email", "")
            elif sid == "microsoft":
                me = self._get(sid, "https://graph.microsoft.com/v1.0/me")
                tok["account"] = me.get("mail") or me.get("userPrincipalName") or ""
            self._save(fname, tok)
        except Exception:  # noqa: BLE001
            pass
        self.flow[fkey] = dict(self.flow.get(fkey) or {}, state="done", error="")
        return tok, service

    def _post(self, url, form, sid):
        data = urllib.parse.urlencode(form).encode()
        headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
        c = self.client(sid)
        if sid == "zoom" and c.get("client_secret"):
            headers["Authorization"] = "Basic " + base64.b64encode(f"{c['client_id']}:{c['client_secret']}".encode()).decode()
        with urllib.request.urlopen(urllib.request.Request(_url(url), data=data, headers=headers), timeout=30) as r:
            return json.load(r)

    @staticmethod
    def service_for(url):
        """The Google service whose key an address needs ('' for an address any key may use, like userinfo)."""
        u = re.sub(r"^https?://", "", str(url or ""))
        for x in GWS:
            if any(u.startswith(h) for h in x["hosts"]):
                return x["id"]
        return ""

    def token(self, sid, url=""):
        if sid == "google":
            svc_ = self.service_for(url)
            names = [svc_] if svc_ else self.google_services_connected()
            fname = f"token-google-{names[0]}.json" if names else ""
            tok = self._load(fname) if fname else {}
            if not tok.get("access_token"):
                n = GWS_BY[svc_]["name"] if svc_ else "Google"
                raise ValueError(f"{n} is not connected. Connect it on the Google Workspace page in Tools and connections.")
        else:
            fname = f"token-{sid}.json"
            tok = self._load(fname)
            if not tok.get("access_token"):
                raise ValueError(f"{SERVICES[sid]['name']} is not connected. Connect it on its page in Tools and connections.")
        if time.time() > tok.get("obtained", 0) + int(tok.get("expires_in", 3600)) - 120 and tok.get("refresh_token"):
            c = self.client(sid)
            form = {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": c["client_id"]}
            if c.get("client_secret"):
                form["client_secret"] = c["client_secret"]
            new = self._post(SERVICES[sid]["token"], form, sid)
            new.setdefault("refresh_token", tok["refresh_token"])
            new.setdefault("scope", tok.get("scope", ""))
            new.setdefault("account", tok.get("account", ""))
            new["obtained"] = time.time()
            self._save(fname, new)
            tok = new
        return tok["access_token"]

    def _get(self, sid, url):
        req = urllib.request.Request(_url(url), headers={"Authorization": "Bearer " + self.token(sid, url),
                                                         "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)

    # ---- read-only actions the AI may use (each needs an OK in the task)
    def read(self, sid, what, query=""):
        if what == "mail" and sid in ("google", "microsoft"):
            raise ValueError(MAIL_NOTE)
        if sid not in SERVICES or what not in SERVICES[sid]["what"]:
            raise ValueError(f"{sid} can't read {what}.")
        q = urllib.parse.quote(query or "")
        if sid == "google":
            svc_ = GOOGLE_WHAT[what]
            name = GWS_BY[svc_]["name"]
            if not self.gconnected(svc_):
                raise ValueError(f"{name} isn't connected. The user can press Connect for {name} on the Google Workspace "
                                 "page in Tools and connections.")
            if self.levels()[svc_] == "off":
                raise ValueError(f"{name} is off for the AI. The user can turn it on on the Google Workspace page.")
            if not self.google_ok(svc_):
                raise ValueError(f"Google hasn't allowed {name} yet. The user can press Connect for {name} again so "
                                 "Google asks once.")
            if what in ("docs", "sheets", "slides", "contacts"):
                return self._google_read_more(what, query or "")
            if what == "calendar":
                tmin = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                d = self._get(sid, "https://www.googleapis.com/calendar/v3/calendars/primary/events?singleEvents=true"
                                   f"&orderBy=startTime&maxResults=20&timeMin={tmin}&q={q}")
                return "\n".join(f"{e.get('start',{}).get('dateTime') or e.get('start',{}).get('date')} | {e.get('summary','')}"
                                 for e in d.get("items", [])) or "No events found."
            if what == "files":
                fq = urllib.parse.quote(f"name contains '{query}'" if query else "trashed=false")
                d = self._get(sid, f"https://www.googleapis.com/drive/v3/files?pageSize=15&q={fq}&fields=files(name,modifiedTime,mimeType)")
                return "\n".join(f"{f['modifiedTime']} | {f['name']}" for f in d.get("files", [])) or "No files found."
        if sid == "microsoft":
            if what == "calendar":
                a = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                b = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 30 * 86400))
                d = self._get(sid, f"https://graph.microsoft.com/v1.0/me/calendarView?startDateTime={a}&endDateTime={b}&$top=25&$select=subject,start,end")
                return "\n".join(f"{e['start']['dateTime']} | {e.get('subject','')}" for e in d.get("value", [])) or "No events found."
            if what == "files":
                d = self._get(sid, f"https://graph.microsoft.com/v1.0/me/drive/root/search(q='{q}')?$top=15")
                return "\n".join(f"{f.get('lastModifiedDateTime','')} | {f.get('name','')}" for f in d.get("value", [])) or "No files found."
        if sid == "zoom" and what == "meetings":
            d = self._get(sid, "https://api.zoom.us/v2/users/me/meetings?type=upcoming&page_size=20")
            return "\n".join(f"{m.get('start_time','')} | {m.get('topic','')}" for m in d.get("meetings", [])) or "No meetings found."
        raise ValueError("Not supported.")

    # ---- v0.6: Docs, Sheets, Slides and Contacts (read), Gmail drafts, and "Ask to edit" changes
    @staticmethod
    def _gid(query):
        """A Google file id from an id or a docs.google.com address, else ''."""
        m = re.search(r"/d/([A-Za-z0-9_-]{20,})", query or "")
        if m:
            return m.group(1)
        return query if re.fullmatch(r"[A-Za-z0-9_-]{25,}", query or "") else ""

    def find_files(self, query, mime):
        """Files that fit, best first, as dicts with id, name, owner, modified and link. An id or address gives that
        file; a name gives the files with exactly that name when there are any, else the ones whose name holds it."""
        fid = self._gid(query)
        fields = "id,name,owners(emailAddress),modifiedTime,webViewLink"

        def row(f):
            return {"id": f.get("id", ""), "name": f.get("name", ""),
                    "owner": ((f.get("owners") or [{}])[0] or {}).get("emailAddress", ""),
                    "modified": (f.get("modifiedTime") or "")[:10], "link": f.get("webViewLink", "")}
        if fid:
            if self.google_ok("drive"):
                try:
                    return [row(self._get("google", f"https://www.googleapis.com/drive/v3/files/{fid}?fields={fields}"))]
                except Exception:  # noqa: BLE001
                    pass
            return [{"id": fid, "name": "", "owner": "", "modified": "", "link": ""}]
        if not self.google_ok("drive"):
            raise ValueError("Give the document's address or id: finding it by name needs Drive turned on.")
        qq = urllib.parse.quote(f"mimeType='{mime}' and trashed=false" +
                                (f" and name contains '{query.replace(chr(39), ' ')}'" if query else ""))
        d = self._get("google", f"https://www.googleapis.com/drive/v3/files?pageSize=10&q={qq}&fields=files({fields})")
        files = [row(f) for f in d.get("files") or []]
        exact = [f for f in files if f["name"].strip().lower() == str(query or "").strip().lower()]
        return exact or files

    def _find_file(self, query, mime):
        files = self.find_files(query, mime)
        if not files:
            raise ValueError(f"No file named like '{query}' was found.")
        return files[0]["id"], files[0]["name"]

    # ---- Sheets: the exact cells a change covers, what is in them now, and what goes in
    @staticmethod
    def _col(n):
        out = ""
        while n:
            n, r = divmod(n - 1, 26)
            out = chr(65 + r) + out
        return out

    @staticmethod
    def _colnum(letters):
        n = 0
        for ch in letters.upper():
            n = n * 26 + ord(ch) - 64
        return n

    def sheet_plan(self, fid, start, values):
        """The full range (Tab!A1:E40) a write covers, its current cells, and the values as they will be stored.
        Values are written as plain values: text that looks like a formula stays text."""
        m = re.match(r"^(?:(.+)!)?\$?([A-Za-z]{1,3})\$?(\d{1,7})(?::.*)?$", str(start or "").strip())
        if not m:
            raise ValueError("range is a start cell like Sheet1!A1 or A1.")
        tab = (m.group(1) or "").strip()
        if tab.startswith("'") and tab.endswith("'"):
            tab = tab[1:-1].replace("''", "'")
        if not tab:
            meta = self._get("google", f"https://sheets.googleapis.com/v4/spreadsheets/{fid}?fields=sheets.properties.title")
            tab = ((meta.get("sheets") or [{}])[0].get("properties") or {}).get("title", "Sheet1")
        c1, r1 = self._colnum(m.group(2)), int(m.group(3))
        width = max((len(r) for r in values), default=1) or 1
        c2, r2 = c1 + width - 1, r1 + len(values) - 1
        full = "'" + tab.replace("'", "''") + f"'!{self._col(c1)}{r1}:{self._col(c2)}{r2}"
        cur = self._get("google", f"https://sheets.googleapis.com/v4/spreadsheets/{fid}/values/"
                                  f"{urllib.parse.quote(full)}?valueRenderOption=FORMULA").get("values", [])
        old = [[str(cur[i][j]) if i < len(cur) and j < len(cur[i]) else "" for j in range(width)] for i in range(len(values))]
        stored, texty = [], []
        for i, r in enumerate(values):
            out = []
            for j in range(width):
                v = str(r[j]) if j < len(r) else ""
                cell = f"{self._col(c1 + j)}{r1 + i}"
                if v[:1] in "=+-@" and not re.fullmatch(r"[-+]?\d+(\.\d+)?", v):
                    texty.append(cell)
                    out.append(v)
                elif re.fullmatch(r"-?(0|[1-9]\d{0,14})(\.\d+)?", v):
                    out.append(float(v) if "." in v else int(v))
                else:
                    out.append(v)
            stored.append(out)
        over = sum(1 for i in range(len(values)) for j in range(width)
                   if old[i][j] != "" and str(old[i][j]) != str(stored[i][j]))
        return {"range": full, "tab": tab, "rows": len(values), "cols": width, "old": old, "new": stored,
                "overwrites": over, "as_text": texty}

    def sheet_cells(self, fid, rng):
        d = self._get("google", f"https://sheets.googleapis.com/v4/spreadsheets/{fid}/values/"
                                f"{urllib.parse.quote(rng)}?valueRenderOption=FORMULA")
        return d.get("values", [])

    def sheet_put(self, fid, rng, values, raw=True):
        self._send_json("google", f"https://sheets.googleapis.com/v4/spreadsheets/{fid}/values/{urllib.parse.quote(rng)}"
                                  f"?valueInputOption={'RAW' if raw else 'USER_ENTERED'}", {"values": values}, method="PUT")

    def _google_read_more(self, what, query):
        if what == "contacts":
            if query:
                d = self._get("google", "https://people.googleapis.com/v1/people:searchContacts?readMask=names,emailAddresses,"
                                        "phoneNumbers&pageSize=15&query=" + urllib.parse.quote(query))
                people = [r.get("person", {}) for r in d.get("results", [])]
            else:
                d = self._get("google", "https://people.googleapis.com/v1/people/me/connections?pageSize=30"
                                        "&personFields=names,emailAddresses,phoneNumbers")
                people = d.get("connections", [])
            return "\n".join(" | ".join([(p.get("names") or [{}])[0].get("displayName", ""),
                                         ", ".join(e.get("value", "") for e in p.get("emailAddresses") or []),
                                         ", ".join(e.get("value", "") for e in p.get("phoneNumbers") or [])])
                             for p in people) or "No contacts found."
        if what == "docs":
            fid, _ = self._find_file(query, "application/vnd.google-apps.document")
            d = self._get("google", f"https://docs.googleapis.com/v1/documents/{fid}")
            out = []
            for el in (d.get("body") or {}).get("content", []):
                for pe in ((el.get("paragraph") or {}).get("elements") or []):
                    out.append((pe.get("textRun") or {}).get("content", ""))
            return f"{d.get('title', '')} (id {fid})\n" + "".join(out)
        if what == "sheets":
            # "Clients Q4" or "Clients Q4 | Tab name": the tab you name, else the first. Up to 2,000 rows and 52
            # columns are read, and the answer says so when the sheet holds more.
            q, _, want_tab = str(query or "").partition("|")
            fid, _ = self._find_file(q.strip(), "application/vnd.google-apps.spreadsheet")
            meta = self._get("google", f"https://sheets.googleapis.com/v4/spreadsheets/{fid}?fields=properties.title,"
                                       "sheets.properties(title,gridProperties)")
            tabs = [(x.get("properties") or {}) for x in meta.get("sheets") or []]
            names = [t.get("title", "") for t in tabs]
            pick = next((t for t in tabs if t.get("title", "").lower() == want_tab.strip().lower()), None) if want_tab.strip() else None
            t = pick or (tabs[0] if tabs else {"title": "Sheet1"})
            tab = t.get("title", "Sheet1")
            grid = t.get("gridProperties") or {}
            rows_all, cols_all = int(grid.get("rowCount") or 0), int(grid.get("columnCount") or 0)
            rng = urllib.parse.quote("'" + tab.replace("'", "''") + "'!A1:AZ2000")
            d = self._get("google", f"https://sheets.googleapis.com/v4/spreadsheets/{fid}/values/{rng}")
            rows = d.get("values", [])
            note = ""
            if (rows_all > 2000 and len(rows) >= 2000) or cols_all > 52:
                note = (f"\nNOTE: only rows 1-{len(rows)} and columns A-AZ of the tab {tab} were read; the tab is bigger. "
                        "Say so in the answer; totals may be incomplete.")
            others = [n for n in names if n != tab]
            return (f"{(meta.get('properties') or {}).get('title', '')} (id {fid}), tab {tab}" +
                    (f" (other tabs: {', '.join(others[:12])})" if others else "") + note + "\n" +
                    "\n".join("\t".join(str(c) for c in r) for r in rows))
        if what == "slides":
            fid, _ = self._find_file(query, "application/vnd.google-apps.presentation")
            d = self._get("google", f"https://slides.googleapis.com/v1/presentations/{fid}")
            out = [f"{d.get('title', '')} (id {fid})"]
            for i, sl in enumerate(d.get("slides") or [], 1):
                texts = []
                for el in sl.get("pageElements") or []:
                    for te in (((el.get("shape") or {}).get("text") or {}).get("textElements") or []):
                        t = (te.get("textRun") or {}).get("content", "")
                        if t.strip():
                            texts.append(t.strip())
                out.append(f"Slide {i}: " + " / ".join(texts))
            return "\n".join(out)
        raise ValueError("Not supported.")

    EDITS = {"calendar_add": "calendar", "doc_append": "docs", "sheet_write": "sheets", "contact_add": "contacts"}

    def google_edit(self, action, a):
        """One change in Google, after the user said yes. Returns a short sentence."""
        svc_ = self.EDITS.get(action)
        if not svc_:
            raise ValueError("action is calendar_add, doc_append, sheet_write or contact_add.")
        if not self.google_ok(svc_, "edit"):
            lv = self.levels().get(svc_)
            if not self.gconnected(svc_):
                raise ValueError(f"{GWS_BY[svc_]['name']} isn't connected. The user can connect it on the Google Workspace "
                                 "page in Tools and connections.")
            raise ValueError(f"{GWS_BY[svc_]['name']} is set to {'off' if lv == 'off' else 'read only'} for the AI, so it can't "
                             "change it. The user can choose Ask to edit on the Google Workspace page in Tools and connections."
                             if lv != "edit" else f"Google hasn't allowed editing {GWS_BY[svc_]['name']} yet. Press Connect "
                             f"for {GWS_BY[svc_]['name']} again so Google asks once.")
        if action == "calendar_add":
            ev = {"summary": a["title"], "start": {"dateTime": a["start"]}, "end": {"dateTime": a["end"]},
                  "description": a.get("notes", "")}
            d = self._send_json("google", "https://www.googleapis.com/calendar/v3/calendars/primary/events", ev)
            return f"Added to Google Calendar: {a['title']} (id {d.get('id', '')})."
        if action == "doc_append":
            fid = a.get("fid") or self._find_file(a["file"], "application/vnd.google-apps.document")[0]
            d = self._get("google", f"https://docs.googleapis.com/v1/documents/{fid}?fields=body.content(endIndex)")
            end = max([c.get("endIndex", 1) for c in (d.get("body") or {}).get("content", [])] or [1])
            self._send_json("google", f"https://docs.googleapis.com/v1/documents/{fid}:batchUpdate",
                            {"requests": [{"insertText": {"location": {"index": max(1, end - 1)}, "text": "\n" + a["text"]}}]})
            return "Added the text at the end of the document."
        if action == "sheet_write":
            plan = a["plan"]
            self.sheet_put(a["fid"], plan["range"], plan["new"], raw=True)
            return f"Wrote {plan['rows']} rows × {plan['cols']} columns in {plan['range']}."
        if action == "contact_add":
            body = {"names": [{"unstructuredName": a["name"]}]}
            if a.get("email"):
                body["emailAddresses"] = [{"value": a["email"]}]
            if a.get("phone"):
                body["phoneNumbers"] = [{"value": a["phone"]}]
            self._send_json("google", "https://people.googleapis.com/v1/people:createContact", body)
            return f"Added {a['name']} to Google Contacts."
        raise ValueError("Not supported.")

    def calendar_events(self, sid, days=30):
        """Upcoming events for syncing into the local calendar: dicts with uid, remote_id, title, start, end, all_day,
        organizer (an address, '' for your own events) and response (your answer to an invite, '' if none)."""
        import datetime as dt

        def ts(v):
            if not v:
                return None
            if len(v) == 10:
                return dt.datetime.strptime(v, "%Y-%m-%d").timestamp()
            v = v.replace("Z", "+00:00")
            if "." in v:
                head, tail = v.split(".", 1)
                tz = tail[tail.find("+"):] if "+" in tail else (tail[tail.find("-"):] if "-" in tail else "")
                v = head + tz
            d = dt.datetime.fromisoformat(v)
            if d.tzinfo is None:
                d = d.replace(tzinfo=dt.timezone.utc)
            return d.timestamp()

        out = []
        me = self.account(sid).lower()
        if sid == "google":
            tmin = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            tmax = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + days * 86400))
            d = self._get(sid, "https://www.googleapis.com/calendar/v3/calendars/primary/events?singleEvents=true"
                               f"&orderBy=startTime&maxResults=250&timeMin={tmin}&timeMax={tmax}")
            for e in d.get("items", []):
                s, en = e.get("start", {}), e.get("end", {})
                org = (e.get("organizer") or {})
                mine = next((a for a in e.get("attendees") or [] if a.get("self")), None)
                resp = {"accepted": "accept", "declined": "decline", "tentative": "tentative"}.get((mine or {}).get("responseStatus"), "")
                out.append({"uid": e.get("iCalUID") or e["id"], "remote_id": e["id"], "title": e.get("summary", "(no title)"),
                            "start": ts(s.get("dateTime") or s.get("date")), "end": ts(en.get("dateTime") or en.get("date")),
                            "all_day": "date" in s, "organizer": "" if org.get("self") else (org.get("email") or ""),
                            "response": resp if mine else ""})
        elif sid == "microsoft":
            a = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            b = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + days * 86400))
            d = self._get(sid, f"https://graph.microsoft.com/v1.0/me/calendarView?startDateTime={a}&endDateTime={b}&$top=250"
                               "&$select=id,iCalUId,subject,start,end,isAllDay,organizer,responseStatus,isOrganizer")
            for e in d.get("value", []):
                org = ((e.get("organizer") or {}).get("emailAddress") or {}).get("address", "")
                rs = (e.get("responseStatus") or {}).get("response", "")
                out.append({"uid": e.get("iCalUId") or e["id"], "remote_id": e["id"], "title": e.get("subject", "(no title)"),
                            "start": ts(e["start"]["dateTime"] + "Z"), "end": ts(e["end"]["dateTime"] + "Z"),
                            "all_day": e.get("isAllDay", False),
                            "organizer": "" if e.get("isOrganizer") or (me and org.lower() == me) else org,
                            "response": {"accepted": "accept", "declined": "decline", "tentativelyAccepted": "tentative"}.get(rs, "")})
        else:
            raise ValueError("Only Google and Microsoft calendars can be synced.")
        return [x for x in out if x["start"] and x["end"]]
