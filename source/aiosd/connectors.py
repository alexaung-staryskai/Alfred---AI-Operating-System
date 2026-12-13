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
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

# Tests only: every service address goes to a stand-in server instead ("https://gmail.googleapis.com/x" ->
# "<base>/gmail.googleapis.com/x"). Never set on a real system.
TEST_BASE = os.environ.get("AIOS_CONNECTOR_TEST_URL", "").rstrip("/")
SEND_SCOPES = {"google": "https://www.googleapis.com/auth/gmail.send", "microsoft": "Mail.Send"}
CAL_SCOPES = {"google": "https://www.googleapis.com/auth/calendar.events", "microsoft": "Calendars.ReadWrite"}
ANSWERS = {"accept": ("accepted", "accept"), "decline": ("declined", "decline"), "tentative": ("tentative", "tentativelyAccept")}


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
        "what": ["mail", "calendar", "files"],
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
            row = {"id": sid, "name": s["name"], "detail": s["detail"],
                   "has_client": bool(c.get("client_id")), "needs_secret": s["needs_secret"],
                   "connected": bool(tok.get("access_token")), "account": tok.get("account", ""),
                   "redirect": self.redirect(sid),
                   "status": "Connected" if tok.get("access_token") else
                             ("Ready to connect" if c.get("client_id") else "Needs a client ID")}
            if sid in SEND_SCOPES:
                # The label follows the switches: "(read only)" only while neither is on.
                acts = [w for w, on in (("sends mail after you press Send", c.get("allow_send")),
                                        ("answers invites after you press a button", c.get("allow_calendar"))) if on]
                if acts:
                    row["detail"] = s["detail"].replace("(read only)", "(reads; " + ", ".join(acts) + ")")
                row.update({"allow_send": bool(c.get("allow_send")), "can_send": self.can("send", sid),
                            "allow_calendar": bool(c.get("allow_calendar")), "can_calendar": self.can("calendar", sid),
                            "send_note": self.why_not("send", sid), "calendar_note": self.why_not("calendar", sid)})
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
        try:
            os.remove(self._path(f"token-{sid}.json"))
        except OSError:
            pass

    def start(self, sid):
        """Open the service's sign-in page. Returns the URL that was opened."""
        s = SERVICES.get(sid)
        c = self.config().get(sid, {})
        if not s or not c.get("client_id"):
            raise ValueError("Add a client ID for this connector first (Settings > Privacy > Connectors).")
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(16)
        self.pending = {k: v for k, v in self.pending.items() if time.time() - v[2] < 900}
        q = {"client_id": c["client_id"], "response_type": "code", "redirect_uri": self.redirect(sid),
             "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
        if s["scopes"]:
            scopes = s["scopes"]
            if c.get("allow_send") and sid in SEND_SCOPES:
                scopes += " " + SEND_SCOPES[sid]
            if c.get("allow_calendar") and sid in CAL_SCOPES:
                scopes += " " + CAL_SCOPES[sid]
            q["scope"] = scopes
        self.pending[state] = (sid, verifier, time.time(), q.get("scope", ""))
        q.update(s["extra"])
        url = s["auth"] + "?" + urllib.parse.urlencode(q)
        self.open_url(url)
        return url

    def finish(self, sid, code, state):
        got = self.pending.pop(state, None)
        if not got or got[0] != sid:
            raise ValueError("This sign-in link is old or was not started here.")
        s, c = SERVICES[sid], self.config().get(sid, {})
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": self.redirect(sid),
                "client_id": c["client_id"], "code_verifier": got[1]}
        if c.get("client_secret"):
            form["client_secret"] = c["client_secret"]
        tok = self._post(s["token"], form, sid)
        tok["obtained"] = time.time()
        if not tok.get("scope") and len(got) > 3:
            tok["scope"] = got[3]       # some services don't repeat what they granted: it is what was asked for
        self._save(f"token-{sid}.json", tok)
        try:            # the address the mail card shows as From
            if sid == "google":
                tok["account"] = self._get(sid, "https://gmail.googleapis.com/gmail/v1/users/me/profile").get("emailAddress", "")
            elif sid == "microsoft":
                me = self._get(sid, "https://graph.microsoft.com/v1.0/me")
                tok["account"] = me.get("mail") or me.get("userPrincipalName") or ""
            self._save(f"token-{sid}.json", tok)
        except Exception:  # noqa: BLE001
            pass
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
            c = self.config().get(sid, {})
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
