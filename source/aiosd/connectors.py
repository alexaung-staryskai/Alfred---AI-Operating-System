"""Connectors for Google Workspace, Microsoft 365 and Zoom.

How sign-in works: you register a free OAuth app with each service (instructions in
docs/CONNECTORS.md) and paste its client ID in Settings. Pressing Connect opens the
service's own sign-in page in Firefox; the service sends you back to this computer
(http://127.0.0.1:7700/oauth/<id>) and the token is kept in a file only you can read.
Nothing goes through any other server.

What the AI can do with them: read (mail search, upcoming calendar events, file search,
meetings), and each first use in a task needs your OK. Calendar events can be synced
into the local calendar.

v0.5: sending mail and answering invites, both opt-in per account ("Allow sending mail",
"Allow answering invites" in Settings > Privacy and connectors). Read only stays the
default. Turning one on adds the service's send or calendar-write permission the next
time you press Connect, and every mail and every answer still shows a card first:
nothing is sent until you press Send, and a mail can be taken back for 10 seconds.

Licensed under the Apache License, Version 2.0.
"""
import base64
import hashlib
import json
import mimetypes
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

# Tests only: every service address goes to a stand-in server instead ("https://gmail.googleapis.com/x" ->
# "<base>/gmail.googleapis.com/x"). It counts only with AIOS_TEST_MODE=1, never in the service systemd starts.
TEST_BASE = (os.environ.get("AIOS_CONNECTOR_TEST_URL", "").rstrip("/")
             if os.environ.get("AIOS_TEST_MODE") == "1" and not os.environ.get("INVOCATION_ID") else "")
SEND_SCOPES = {"google": "https://www.googleapis.com/auth/gmail.send", "microsoft": "Mail.Send"}
CAL_SCOPES = {"google": "https://www.googleapis.com/auth/calendar.events", "microsoft": "Calendars.ReadWrite"}
ANSWERS = {"accept": ("accepted", "accept"), "decline": ("declined", "decline"), "tentative": ("tentative", "tentativelyAccept")}

# v0.6 Connect with Google: one sign-in, each Google service with its own level. Read only to start, plus email
# drafts; sending an email asks you every time (one OK per email, never "always"). "Ask to edit" asks Google once
# for the write permission, and each change still asks you first.
GA = "https://www.googleapis.com/auth/"
GWS = [
    # Gmail: "read" = read and draft (the default), "look" = read only, no drafts. Google has no permission for
    # drafts alone: gmail.compose also covers sending, so Google's own page says "send email on your behalf".
    # Agent-OS still shows you every email before it goes; "look" asks Google for reading alone.
    {"id": "gmail", "name": "Gmail", "levels": ("read", "look", "off"),
     "read": [GA + "gmail.readonly", GA + "gmail.compose"], "look": [GA + "gmail.readonly"], "edit": [],
     "what": "Read and summarise mail, write drafts. Sending asks you each time",
     "scope": "Read mail and make drafts. Each send asks you first"},
    {"id": "calendar", "name": "Calendar", "levels": ("read", "edit", "off"),
     "read": [GA + "calendar.readonly"], "edit": [GA + "calendar.events"],
     "what": "See your days, find free time, suggest meetings", "scope": "See your events (read only)"},
    {"id": "drive", "name": "Drive", "levels": ("read", "off"),
     "read": [GA + "drive.readonly"], "edit": [],
     "what": "Find files and read them", "scope": "See your files (read only)"},
    {"id": "docs", "name": "Docs", "levels": ("read", "edit", "off"),
     "read": [GA + "documents.readonly"], "edit": [GA + "documents"],
     "what": "Read documents and pull out what you need", "scope": "See your documents (read only)"},
    {"id": "sheets", "name": "Sheets", "levels": ("read", "edit", "off"),
     "read": [GA + "spreadsheets.readonly"], "edit": [GA + "spreadsheets"],
     "what": "Read tables and answer questions about them", "scope": "See your spreadsheets (read only)"},
    {"id": "slides", "name": "Slides", "levels": ("read", "off"),
     "read": [GA + "presentations.readonly"], "edit": [],
     "what": "Read decks and summarise them", "scope": "See your presentations (read only)"},
    {"id": "contacts", "name": "Contacts", "levels": ("read", "edit", "off"),
     "read": [GA + "contacts.readonly"], "edit": [GA + "contacts"],
     "what": "Look up addresses when it drafts for you", "scope": "See your contacts (read only)"},
]
GWS_BY = {x["id"]: x for x in GWS}
GOOGLE_WHAT = {"mail": "gmail", "calendar": "calendar", "files": "drive", "docs": "docs", "sheets": "sheets",
               "slides": "slides", "contacts": "contacts"}
APPS_FILE = os.environ.get("AIOS_OAUTH_APPS", "/opt/aios/etc/oauth-apps.json")


def builtin_app(sid):
    """The OAuth app this copy of Agent-OS ships with (etc/oauth-apps.json), if any. For a desktop app Google
    doesn't treat the client secret as secret; it is never shown to the AI."""
    try:
        with open(APPS_FILE) as f:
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
        "name": "Google Workspace", "detail": "Gmail, Calendar, Drive (read only)",
        "auth": "https://accounts.google.com/o/oauth2/v2/auth", "token": "https://oauth2.googleapis.com/token",
        "scopes": "https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/calendar.readonly "
                  "https://www.googleapis.com/auth/drive.readonly",
        "extra": {"access_type": "offline", "prompt": "consent"}, "needs_secret": True,
        "what": ["mail", "calendar", "files", "docs", "sheets", "slides", "contacts"],
    },
    "microsoft": {
        "name": "Microsoft 365", "detail": "Outlook mail, Calendar, OneDrive (read only)",
        "auth": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "scopes": "offline_access Mail.Read Calendars.Read Files.Read User.Read", "extra": {}, "needs_secret": False,
        "what": ["mail", "calendar", "files"],
    },
    "zoom": {
        "name": "Zoom", "detail": "Upcoming meetings and recordings (read only)",
        "auth": "https://zoom.us/oauth/authorize", "token": "https://zoom.us/oauth/token",
        "scopes": "", "extra": {}, "needs_secret": True, "what": ["meetings"],
    },
}


class Connectors:
    def __init__(self, data_dir, api_port, opener):
        self.dir = os.path.join(data_dir, "secrets")
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        os.chmod(self.dir, 0o700)
        self.port = api_port
        self.open_url = opener
        self.pending = {}   # state -> (service id, verifier, time)
        self.flow = {}      # sid -> {"state": browser|saving|done|failed|cancelled, "at", "error"}

    # ---- v0.6: the app that signs in (yours if you added one, else the one this copy ships with)
    def client(self, sid):
        c = self.config().get(sid, {})
        if c.get("client_id"):
            return {"client_id": c["client_id"], "client_secret": c.get("client_secret", ""), "source": "yours"}
        a = builtin_app(sid)
        if a:
            return {"client_id": a["client_id"], "client_secret": a.get("client_secret", ""), "source": "agent-os"}
        return {"client_id": "", "client_secret": "", "source": ""}

    # ---- v0.6: Google services and their levels
    def levels(self):
        c = self.config().get("google", {})
        got = c.get("services") if isinstance(c.get("services"), dict) else None
        out = {}
        for x in GWS:
            v = (got or {}).get(x["id"])
            if v is None:
                v = "edit" if (x["id"] == "calendar" and c.get("allow_calendar") and got is None) else "read"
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
        if all(v == "off" for v in cur.values()):
            raise ValueError("Pick at least one Google service, or press Disconnect.")
        cfg = self.config()
        cfg.setdefault("google", {})["services"] = cur
        self._save("connectors.json", cfg)
        return cur

    def google_scopes(self, levels=None):
        lv = levels or self.levels()
        out = ["openid", "email"]
        for x in GWS:
            if lv.get(x["id"]) == "look":
                out += x.get("look", x["read"][:1])
            if lv.get(x["id"]) in ("read", "edit"):
                out += x["read"]
            if lv.get(x["id"]) == "edit":
                out += x["edit"]
        return " ".join(dict.fromkeys(out))

    def google_ok(self, service, need="read"):
        """True when the AI may use this Google service at this level now (set here and allowed by Google)."""
        x = GWS_BY.get(service)
        if not x or not self.connected("google"):
            return False
        lv = self.levels().get(service, "off")
        if lv == "off" or (need == "edit" and lv != "edit"):
            return False
        g = self.granted("google")
        want = x["edit"] if need == "edit" else x["read"][:1]
        return all(w in g for w in want) or (need == "read" and x["edit"] and x["edit"][0] in g)

    def google_missing(self):
        """Services set to a level Google hasn't allowed yet (they need Connect again)."""
        if not self.connected("google"):
            return []
        g, lv = self.granted("google"), self.levels()
        out = []
        for x in GWS:
            need = ((x.get("look", x["read"][:1]) if lv[x["id"]] == "look" else x["read"]) +
                    (x["edit"] if lv[x["id"]] == "edit" else [])) if lv[x["id"]] != "off" else []
            if any(w not in g for w in need):
                out.append(x["id"])
        return out

    def google_view(self):
        lv, miss = self.levels(), self.google_missing()
        return [{"id": x["id"], "name": x["name"], "what": x["what"], "scope": x["scope"], "level": lv[x["id"]],
                 "levels": list(x["levels"]), "needs_connect": x["id"] in miss} for x in GWS]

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
            tok = self._load(f"token-{sid}.json")
            c = cfg.get(sid, {})
            cl = self.client(sid)
            row = {"id": sid, "name": s["name"], "detail": s["detail"],
                   "has_client": bool(cl["client_id"]), "client_source": cl["source"], "needs_secret": s["needs_secret"],
                   "connected": bool(tok.get("access_token")), "account": tok.get("account", ""),
                   "redirect": self.redirect(sid),
                   "status": "Connected" if tok.get("access_token") else
                             ("Ready to connect" if cl["client_id"] else "Needs a client ID")}
            if sid in SEND_SCOPES:
                # The label follows the switches: "(read only)" only while neither is on.
                acts = [w for w, on in (("sends mail after you press Send", c.get("allow_send")),
                                        ("answers invites after you press a button", c.get("allow_calendar"))) if on]
                if acts:
                    row["detail"] = s["detail"].replace("(read only)", "(reads; " + ", ".join(acts) + ")")
                row.update({"allow_send": bool(c.get("allow_send")), "can_send": self.can("send", sid),
                            "allow_calendar": bool(c.get("allow_calendar")), "can_calendar": self.can("calendar", sid),
                            "send_note": self.why_not("send", sid), "calendar_note": self.why_not("calendar", sid)})
            if sid == "google":
                row["services"] = self.google_view()
                row["flow"] = self.flow.get("google") or {}
                row["missing"] = self.google_missing()
                row["detail"] = ("Gmail, Calendar, Drive, Docs, Sheets, Slides and Contacts. Read only, plus email drafts; "
                                 "sending asks each time")
            out.append(row)
        return out

    # ---- v0.5: sending mail and answering invites (opt-in)
    def set_options(self, sid, allow_send=None, allow_calendar=None):
        if sid not in SEND_SCOPES:
            raise ValueError("Sending and answering invites work with Google and Microsoft accounts.")
        cfg = self.config()
        c = cfg.setdefault(sid, {})
        if allow_send is not None:
            c["allow_send"] = bool(allow_send)
        if allow_calendar is not None:
            c["allow_calendar"] = bool(allow_calendar)
        self._save("connectors.json", cfg)
        return {"allow_send": bool(c.get("allow_send")), "allow_calendar": bool(c.get("allow_calendar"))}

    def granted(self, sid):
        """The permissions the service gave at the last Connect."""
        tok = self._load(f"token-{sid}.json")
        return set(str(tok.get("scope") or "").split())

    def can(self, what, sid):
        if sid == "google":
            if what == "send":       # v0.6: Gmail on means read and draft; each send still asks you (one OK per mail)
                g = self.granted("google")
                return self.levels()["gmail"] == "read" and self.connected("google") and \
                    (GA + "gmail.compose" in g or GA + "gmail.send" in g)
            return self.google_ok("calendar", "edit")
        c = self.config().get(sid, {})
        want = SEND_SCOPES if what == "send" else CAL_SCOPES
        flag = "allow_send" if what == "send" else "allow_calendar"
        tok = self._load(f"token-{sid}.json")
        return bool(sid in want and c.get(flag) and tok.get("access_token") and want[sid] in self.granted(sid))

    def why_not(self, what, sid):
        """A plain sentence when sending (or answering invites) isn't possible yet, else ''."""
        name = SERVICES[sid]["name"]
        c = self.config().get(sid, {})
        tok = self._load(f"token-{sid}.json")
        if sid == "google":
            if not tok.get("access_token"):
                return "Google isn't connected. Press Connect with Google in Tools and connections."
            if self.can(what, sid):
                return ""
            svc_ = "gmail" if what == "send" else "calendar"
            lv = self.levels()[svc_]
            if svc_ == "gmail" and lv == "off":
                return "Gmail is off for the AI. Turn it on under Google Workspace in Tools and connections."
            if svc_ == "gmail" and lv == "look":
                return ("Gmail is set to Read only, so the AI can't write drafts or send. The user can choose "
                        "\"Read, draft\" under Google Workspace in Tools and connections, then press Connect again.")
            if svc_ == "calendar" and lv != "edit":
                return ("Calendar is set to read only, so the AI can't answer invites in Google. Set Calendar to "
                        "\"Ask to edit\" under Google Workspace in Tools and connections.")
            return ("Google hasn't allowed this yet. Press Connect with Google again so Google can ask you once.")
        label = "Allow sending mail" if what == "send" else "Allow answering invites"
        doing = "send mail" if what == "send" else "answer invites"
        if not tok.get("access_token"):
            return f"{name} isn't connected. Connect it in Settings > Privacy and connectors."
        if not c.get("allow_send" if what == "send" else "allow_calendar"):
            return (f"{name} is connected read only, so Agent-OS can't {doing} through it. To allow it, turn on "
                    f"\"{label}\" for {name} in Settings > Privacy and connectors, then press Connect again.")
        if not self.can(what, sid):
            return (f"\"{label}\" is on, but {name} was connected before that. Press Connect again in Settings > "
                    f"Privacy and connectors, so {name} can ask you to allow it.")
        return ""

    def connected(self, sid):
        return bool(self._load(f"token-{sid}.json").get("access_token"))

    def account(self, sid):
        return self._load(f"token-{sid}.json").get("account", "")

    def _send_json(self, sid, url, obj, method="POST"):
        data = json.dumps(obj).encode()
        req = urllib.request.Request(_url(url), data=data, method=method,
                                     headers={"Authorization": "Bearer " + self.token(sid), "Content-Type": "application/json",
                                              "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                return json.loads(body) if body.strip() else {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if e.code in (401, 403):
                raise ValueError(f"{SERVICES[sid]['name']} refused this ({e.code}). The account may need to be connected "
                                 "again with sending allowed.") from None
            raise ValueError(f"{SERVICES[sid]['name']} said {e.code}: {detail}") from None

    def send_mail(self, sid, to, cc, subject, body, attachments=(), reply_to="", sender=""):
        """Send one plain-text mail. attachments: [(file name, bytes)]. Returns the service's message id."""
        if not self.can("send", sid):
            raise ValueError(self.why_not("send", sid) or "Sending isn't allowed for this account.")
        if sid == "google":
            msg = EmailMessage()
            msg["To"] = ", ".join(to)
            if cc:
                msg["Cc"] = ", ".join(cc)
            if sender:
                msg["From"] = sender
            msg["Subject"] = subject
            msg["Date"] = formatdate(localtime=True)
            msg["Message-ID"] = make_msgid(domain="agent-os.local")
            thread = None
            if reply_to:
                d = self._get(sid, "https://gmail.googleapis.com/gmail/v1/users/me/messages/"
                                   f"{urllib.parse.quote(reply_to)}?format=metadata&metadataHeaders=Message-ID")
                h = {x["name"].lower(): x["value"] for x in d.get("payload", {}).get("headers", [])}
                if h.get("message-id"):
                    msg["In-Reply-To"] = h["message-id"]
                    msg["References"] = h["message-id"]
                thread = d.get("threadId")
            msg.set_content(body)
            for name, data in attachments:
                ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
                main, sub = ctype.split("/", 1)
                msg.add_attachment(data, maintype=main, subtype=sub, filename=name)
            raw = base64.urlsafe_b64encode(msg.as_bytes()).decode().rstrip("=")
            out = self._send_json(sid, "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                                  {"raw": raw, **({"threadId": thread} if thread else {})})
            return out.get("id", "")
        if sid == "microsoft":
            rec = lambda xs: [{"emailAddress": {"address": a}} for a in xs]  # noqa: E731
            m = {"subject": subject, "body": {"contentType": "Text", "content": body}, "toRecipients": rec(to),
                 "ccRecipients": rec(cc),
                 "attachments": [{"@odata.type": "#microsoft.graph.fileAttachment", "name": n,
                                  "contentBytes": base64.b64encode(d).decode()} for n, d in attachments]}
            if reply_to:
                self._send_json(sid, f"https://graph.microsoft.com/v1.0/me/messages/{urllib.parse.quote(reply_to)}/reply",
                                {"message": {k: v for k, v in m.items() if k != "body" and k != "subject"}, "comment": body})
            else:
                self._send_json(sid, "https://graph.microsoft.com/v1.0/me/sendMail", {"message": m, "saveToSentItems": True})
            return ""
        raise ValueError("Mail can be sent through Google or Microsoft accounts only.")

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

    def set_client(self, sid, client_id, client_secret=""):
        if sid not in SERVICES:
            raise ValueError("unknown connector")
        cfg = self.config()
        keep = {k: v for k, v in cfg.get(sid, {}).items() if k in ("allow_send", "allow_calendar")}
        cfg[sid] = {"client_id": client_id.strip(), "client_secret": client_secret.strip(), **keep}
        self._save("connectors.json", cfg)

    def disconnect(self, sid):
        """Deletes the key here. For Google the access is also taken back on Google's side (best effort)."""
        revoked = False
        if sid == "google":
            tok = self._load("token-google.json")
            t = tok.get("refresh_token") or tok.get("access_token")
            if t:
                try:
                    req = urllib.request.Request(_url("https://oauth2.googleapis.com/revoke"),
                                                 data=urllib.parse.urlencode({"token": t}).encode(),
                                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
                    urllib.request.urlopen(req, timeout=15).close()
                    revoked = True
                except Exception:  # noqa: BLE001
                    revoked = False
        try:
            os.remove(self._path(f"token-{sid}.json"))
        except OSError:
            pass
        self.flow.pop(sid, None)
        return revoked

    def start(self, sid):
        """Open the service's sign-in page. Returns the URL that was opened."""
        s = SERVICES.get(sid)
        c = self.config().get(sid, {})
        cl = self.client(sid) if s else {}
        if not s or not cl.get("client_id"):
            if sid == "google":
                raise ValueError("This copy of Agent-OS has no Google sign-in app yet. Until it has one, add your own "
                                 "client ID under Advanced (Settings > Privacy and connectors).")
            raise ValueError("Add a client ID for this connector first (Settings > Privacy > Connectors).")
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(16)
        self.pending = {k: v for k, v in self.pending.items() if time.time() - v[2] < 900}
        q = {"client_id": cl["client_id"], "response_type": "code", "redirect_uri": self.redirect(sid),
             "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
        if s["scopes"]:
            scopes = s["scopes"]
            if c.get("allow_send") and sid in SEND_SCOPES:
                scopes += " " + SEND_SCOPES[sid]
            if c.get("allow_calendar") and sid in CAL_SCOPES:
                scopes += " " + CAL_SCOPES[sid]
            if sid == "google":
                scopes = self.google_scopes()
            q["scope"] = scopes
        self.pending[state] = (sid, verifier, time.time(), q.get("scope", ""))
        q.update(s["extra"])
        url = s["auth"] + "?" + urllib.parse.urlencode(q)
        self.flow[sid] = {"state": "browser", "at": time.time(), "error": ""}
        self.open_url(url)
        return url

    def finish(self, sid, code, state):
        got = self.pending.pop(state, None)
        if not got or got[0] != sid:
            raise ValueError("This sign-in link is old or was not started here.")
        s, c = SERVICES[sid], self.client(sid)
        self.flow[sid] = dict(self.flow.get(sid) or {}, state="saving")
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": self.redirect(sid),
                "client_id": c["client_id"], "code_verifier": got[1]}
        if c.get("client_secret"):
            form["client_secret"] = c["client_secret"]
        try:
            tok = self._post(s["token"], form, sid)
        except Exception as e:  # noqa: BLE001
            self.flow[sid] = dict(self.flow[sid], state="failed", error=f"{s['name']} didn't send the key back ({e}).")
            raise ValueError(self.flow[sid]["error"]) from None
        tok["obtained"] = time.time()
        if not tok.get("scope") and len(got) > 3:
            tok["scope"] = got[3]       # some services don't repeat what they granted: it is what was asked for
        self._save(f"token-{sid}.json", tok)
        try:            # the address the mail card shows as From
            if sid == "google":
                acct = ""
                for u, k in (("https://openidconnect.googleapis.com/v1/userinfo", "email"),
                             ("https://gmail.googleapis.com/gmail/v1/users/me/profile", "emailAddress")):
                    try:
                        acct = self._get(sid, u).get(k, "")
                    except Exception:  # noqa: BLE001  (Gmail may be off, or userinfo not granted)
                        acct = ""
                    if acct:
                        break
                tok["account"] = acct
            elif sid == "microsoft":
                me = self._get(sid, "https://graph.microsoft.com/v1.0/me")
                tok["account"] = me.get("mail") or me.get("userPrincipalName") or ""
            self._save(f"token-{sid}.json", tok)
        except Exception:  # noqa: BLE001
            pass
        self.flow[sid] = dict(self.flow.get(sid) or {}, state="done", error="")
        return tok

    def _post(self, url, form, sid):
        data = urllib.parse.urlencode(form).encode()
        headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
        c = self.config().get(sid, {})
        if sid == "zoom" and c.get("client_secret"):
            headers["Authorization"] = "Basic " + base64.b64encode(f"{c['client_id']}:{c['client_secret']}".encode()).decode()
        with urllib.request.urlopen(urllib.request.Request(_url(url), data=data, headers=headers), timeout=30) as r:
            return json.load(r)

    def token(self, sid):
        tok = self._load(f"token-{sid}.json")
        if not tok.get("access_token"):
            raise ValueError(f"{SERVICES[sid]['name']} is not connected. Connect it in Settings > Privacy > Connectors.")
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
            self._save(f"token-{sid}.json", new)
            tok = new
        return tok["access_token"]

    def _get(self, sid, url):
        req = urllib.request.Request(_url(url), headers={"Authorization": "Bearer " + self.token(sid), "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)

    # ---- read-only actions the AI may use (each needs an OK in the task)
    def read(self, sid, what, query=""):
        if sid not in SERVICES or what not in SERVICES[sid]["what"]:
            raise ValueError(f"{sid} can't read {what}.")
        q = urllib.parse.quote(query or "")
        if sid == "google":
            svc_ = GOOGLE_WHAT[what]
            if self.levels()[svc_] == "off":
                raise ValueError(f"{GWS_BY[svc_]['name']} is off for the AI. The user can turn it on under Google Workspace "
                                 "in Tools and connections.")
            if not self.google_ok(svc_):
                raise ValueError(f"Google hasn't allowed {GWS_BY[svc_]['name']} yet. The user can press Connect with "
                                 "Google again so Google asks once.")
            if what in ("docs", "sheets", "slides", "contacts"):
                return self._google_read_more(what, query or "")
            if what == "mail":
                ids = self._get(sid, f"https://gmail.googleapis.com/gmail/v1/users/me/messages?maxResults=8&q={q}")
                out = []
                for m in ids.get("messages", [])[:8]:
                    d = self._get(sid, f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{m['id']}?format=metadata"
                                       "&metadataHeaders=From&metadataHeaders=Subject&metadataHeaders=Date")
                    h = {x["name"]: x["value"] for x in d.get("payload", {}).get("headers", [])}
                    out.append(f"{h.get('Date','')} | {h.get('From','')} | {h.get('Subject','')} | {d.get('snippet','')} | id {m['id']}")
                return "\n".join(out) or "No mail found."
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
            if what == "mail":
                url = "https://graph.microsoft.com/v1.0/me/messages?$top=8&$select=id,subject,from,receivedDateTime,bodyPreview"
                if query:
                    url += "&$search=" + urllib.parse.quote(f'"{query}"')
                d = self._get(sid, url)
                return "\n".join(f"{m.get('receivedDateTime','')} | {m.get('from',{}).get('emailAddress',{}).get('address','')} | "
                                 f"{m.get('subject','')} | {m.get('bodyPreview','')[:200]} | id {m.get('id','')}" for m in d.get("value", [])) or "No mail found."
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

    def create_draft(self, to, cc, subject, body, reply_to=""):
        """Save a Gmail draft (nothing is sent). Returns the draft id."""
        if not self.can("send", "google"):
            raise ValueError(self.why_not("send", "google"))
        msg = EmailMessage()
        msg["To"] = ", ".join(to)
        if cc:
            msg["Cc"] = ", ".join(cc)
        msg["Subject"] = subject
        msg.set_content(body)
        obj = {"message": {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}}
        if reply_to:
            try:
                d = self._get("google", f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{urllib.parse.quote(reply_to)}?format=minimal")
                if d.get("threadId"):
                    obj["message"]["threadId"] = d["threadId"]
            except Exception:  # noqa: BLE001
                pass
        out = self._send_json("google", "https://gmail.googleapis.com/gmail/v1/users/me/drafts", obj)
        return out.get("id", "")

    EDITS = {"calendar_add": "calendar", "doc_append": "docs", "sheet_write": "sheets", "contact_add": "contacts"}

    def google_edit(self, action, a):
        """One change in Google, after the user said yes. Returns a short sentence."""
        svc_ = self.EDITS.get(action)
        if not svc_:
            raise ValueError("action is calendar_add, doc_append, sheet_write or contact_add.")
        if not self.google_ok(svc_, "edit"):
            lv = self.levels().get(svc_)
            raise ValueError(f"{GWS_BY[svc_]['name']} is set to {'off' if lv == 'off' else 'read only'} for the AI, so it can't "
                             "change it. The user can choose Ask to edit under Google Workspace in Tools and connections."
                             if lv != "edit" else f"Google hasn't allowed editing {GWS_BY[svc_]['name']} yet. Press Connect "
                             "with Google again so Google asks once.")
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
