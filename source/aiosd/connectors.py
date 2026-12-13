"""Connectors for Google Workspace, Microsoft 365 and Zoom.

How sign-in works: you register a free OAuth app with each service (instructions in
docs/CONNECTORS.md) and paste its client ID in Settings. Pressing Connect opens the
service's own sign-in page in Firefox; the service sends you back to this computer
(http://127.0.0.1:7700/oauth/<id>) and the token is kept in a file only you can read.
Nothing goes through any other server.

What the AI can do with them in this version: read only (mail search, upcoming
calendar events, file search, meetings), and each first use in a task needs your OK.
Calendar events can be synced into the local calendar. Sending mail or changing
anything in these services is not built yet.

Licensed under the Apache License, Version 2.0.
"""
import base64
import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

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
            out.append({"id": sid, "name": s["name"], "detail": s["detail"],
                        "has_client": bool(c.get("client_id")), "needs_secret": s["needs_secret"],
                        "connected": bool(tok.get("access_token")), "account": tok.get("account", ""),
                        "redirect": self.redirect(sid),
                        "status": "Connected" if tok.get("access_token") else
                                  ("Ready to connect" if c.get("client_id") else "Needs a client ID")})
        return out

    def set_client(self, sid, client_id, client_secret=""):
        if sid not in SERVICES:
            raise ValueError("unknown connector")
        cfg = self.config()
        cfg[sid] = {"client_id": client_id.strip(), "client_secret": client_secret.strip()}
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
        self.pending[state] = (sid, verifier, time.time())
        q = {"client_id": c["client_id"], "response_type": "code", "redirect_uri": self.redirect(sid),
             "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
        if s["scopes"]:
            q["scope"] = s["scopes"]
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
        self._save(f"token-{sid}.json", tok)
        return tok

    def _post(self, url, form, sid):
        data = urllib.parse.urlencode(form).encode()
        headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
        c = self.config().get(sid, {})
        if sid == "zoom" and c.get("client_secret"):
            headers["Authorization"] = "Basic " + base64.b64encode(f"{c['client_id']}:{c['client_secret']}".encode()).decode()
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=30) as r:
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
            new["obtained"] = time.time()
            self._save(f"token-{sid}.json", new)
            tok = new
        return tok["access_token"]

    def _get(self, sid, url):
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + self.token(sid), "Accept": "application/json"})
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
                    out.append(f"{h.get('Date','')} | {h.get('From','')} | {h.get('Subject','')} | {d.get('snippet','')}")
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
                url = "https://graph.microsoft.com/v1.0/me/messages?$top=8&$select=subject,from,receivedDateTime,bodyPreview"
                if query:
                    url += "&$search=" + urllib.parse.quote(f'"{query}"')
                d = self._get(sid, url)
                return "\n".join(f"{m.get('receivedDateTime','')} | {m.get('from',{}).get('emailAddress',{}).get('address','')} | "
                                 f"{m.get('subject','')} | {m.get('bodyPreview','')[:200]}" for m in d.get("value", [])) or "No mail found."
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
        """Upcoming events as (uid, title, start ts, end ts) for syncing into the local calendar."""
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
        if sid == "google":
            tmin = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            tmax = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + days * 86400))
            d = self._get(sid, "https://www.googleapis.com/calendar/v3/calendars/primary/events?singleEvents=true"
                               f"&orderBy=startTime&maxResults=250&timeMin={tmin}&timeMax={tmax}")
            for e in d.get("items", []):
                s, en = e.get("start", {}), e.get("end", {})
                out.append((e.get("iCalUID") or e["id"], e.get("summary", "(no title)"),
                            ts(s.get("dateTime") or s.get("date")), ts(en.get("dateTime") or en.get("date")), "date" in s))
        elif sid == "microsoft":
            a = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            b = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + days * 86400))
            d = self._get(sid, f"https://graph.microsoft.com/v1.0/me/calendarView?startDateTime={a}&endDateTime={b}&$top=250"
                               "&$select=iCalUId,subject,start,end,isAllDay")
            for e in d.get("value", []):
                out.append((e.get("iCalUId") or e["id"], e.get("subject", "(no title)"),
                            ts(e["start"]["dateTime"] + "Z"), ts(e["end"]["dateTime"] + "Z"), e.get("isAllDay", False)))
        else:
            raise ValueError("Only Google and Microsoft calendars can be synced.")
        return [x for x in out if x[2] and x[3]]
