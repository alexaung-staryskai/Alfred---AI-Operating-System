"""Calendar kept on this computer: your events, the AI's suggestions and synced events.

The AI never adds or moves an event by itself: it proposes, and the event is written
only after you press OK on the card. .ics files can be imported and exported.

Licensed under the Apache License, Version 2.0.
"""
import datetime as dt
import re
import time
import uuid

KINDS = ("you", "ai", "google", "microsoft", "import")


class Calendar:
    def __init__(self, store):
        self.s = store
        self.s.x("CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, title TEXT NOT NULL, start REAL NOT NULL, "
                 "end REAL NOT NULL, all_day INTEGER DEFAULT 0, kind TEXT DEFAULT 'you', notes TEXT DEFAULT '', "
                 "uid TEXT, source TEXT DEFAULT '', created REAL)")
        # v0.5: invites. organizer is who invited you ('' for your own events), response your answer so far
        # ('', accept, decline, tentative), remote_id the event's id in Google or Microsoft (to answer there).
        cols = {r["name"] for r in self.s.q("PRAGMA table_info(events)")}
        for col in ("organizer", "response", "remote_id"):
            if col not in cols:
                self.s.x(f"ALTER TABLE events ADD COLUMN {col} TEXT DEFAULT ''")

    def list(self, start, end):
        return self.s.q("SELECT * FROM events WHERE end > ? AND start < ? ORDER BY start", (start, end))

    def get(self, eid):
        return self.s.q("SELECT * FROM events WHERE id=?", (eid,), one=True)

    def respond(self, eid, answer):
        if answer not in ("accept", "decline", "tentative"):
            raise ValueError("The answer must be accept, decline or tentative.")
        self.s.x("UPDATE events SET response=? WHERE id=?", (answer, eid))
        return self.get(eid)

    def set_invite(self, eid, organizer="", response="", remote_id=""):
        self.s.x("UPDATE events SET organizer=?, response=?, remote_id=? WHERE id=?",
                 ((organizer or "")[:200], response or "", (remote_id or "")[:300], eid))

    def invites(self, start=None):
        """Invites from someone else that you haven't answered yet."""
        return self.s.q("SELECT * FROM events WHERE organizer != '' AND (response IS NULL OR response = '') AND end > ? "
                        "ORDER BY start", (start if start is not None else time.time(),))

    def add(self, title, start, end, kind="you", all_day=False, notes="", uid=None, source=""):
        title = (title or "").strip()[:200]
        if not title:
            raise ValueError("An event needs a title.")
        start, end = float(start), float(end)
        if end <= start:
            end = start + 1800
        eid = uuid.uuid4().hex[:10]
        self.s.x("INSERT INTO events(id,title,start,end,all_day,kind,notes,uid,source,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
                 (eid, title, start, end, 1 if all_day else 0, kind if kind in KINDS else "you", (notes or "")[:2000],
                  uid or f"{eid}@aios", source, time.time()))
        return self.get(eid)

    def move(self, eid, start, end):
        if not self.get(eid):
            raise ValueError("No such event.")
        self.s.x("UPDATE events SET start=?, end=? WHERE id=?", (float(start), float(end), eid))
        return self.get(eid)

    def delete(self, eid):
        self.s.x("DELETE FROM events WHERE id=?", (eid,))

    def free_slots(self, minutes=30, days=5, day_start=9, day_end=18, step=30, limit=6, after=None):
        """Free times in the coming working days, used to fill a time-picking card."""
        now = dt.datetime.fromtimestamp(after or time.time())
        out = []
        for d in range(days + 2):
            day = (now + dt.timedelta(days=d)).date()
            if day.weekday() >= 5:
                continue
            t = dt.datetime.combine(day, dt.time(day_start))
            stop = dt.datetime.combine(day, dt.time(day_end))
            busy = self.list(t.timestamp(), stop.timestamp())
            while t + dt.timedelta(minutes=minutes) <= stop:
                a, b = t.timestamp(), (t + dt.timedelta(minutes=minutes)).timestamp()
                if a > now.timestamp() + 600 and not any(e["start"] < b and e["end"] > a for e in busy):
                    out.append({"start": a, "end": b, "label": t.strftime("%a %d %b %H:%M")})
                    if len(out) >= limit:
                        return out
                    t += dt.timedelta(minutes=max(minutes, 60) * 2)   # spread the offers out
                    continue
                t += dt.timedelta(minutes=step)
        return out

    # ---- iCalendar (RFC 5545), enough for events from common calendar apps
    def export_ics(self):
        lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Agent-OS//Calendar//EN"]
        for e in self.s.q("SELECT * FROM events ORDER BY start"):
            lines.append("BEGIN:VEVENT")
            lines.append("UID:" + (e["uid"] or e["id"]))
            lines.append("DTSTAMP:" + _utc(e["created"] or time.time()))
            if e["all_day"]:
                lines.append("DTSTART;VALUE=DATE:" + dt.datetime.fromtimestamp(e["start"]).strftime("%Y%m%d"))
                lines.append("DTEND;VALUE=DATE:" + dt.datetime.fromtimestamp(e["end"]).strftime("%Y%m%d"))
            else:
                lines.append("DTSTART:" + _utc(e["start"]))
                lines.append("DTEND:" + _utc(e["end"]))
            lines.append("SUMMARY:" + _esc(e["title"]))
            if e["notes"]:
                lines.append("DESCRIPTION:" + _esc(e["notes"]))
            lines.append("END:VEVENT")
        lines.append("END:VCALENDAR")
        return "\r\n".join(_fold(l) for l in lines) + "\r\n"

    def import_ics(self, text, kind="import"):
        text = re.sub(r"\r?\n[ \t]", "", text)          # unfold
        added, skipped = 0, 0
        known = {r["uid"] for r in self.s.q("SELECT uid FROM events")}
        for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.S):
            props = {}
            for line in block.strip().splitlines():
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                name, _, params = k.partition(";")
                props[name.upper()] = (params, v.strip())
            if "DTSTART" not in props:
                skipped += 1
                continue
            uid = props.get("UID", ("", ""))[1] or uuid.uuid4().hex
            if uid in known:
                skipped += 1
                continue
            start, all_day = _parse_dt(*props["DTSTART"])
            if "DTEND" in props:
                end, _ = _parse_dt(*props["DTEND"])
            else:
                end = start + (86400 if all_day else 3600)
            title = _unesc(props.get("SUMMARY", ("", "(no title)"))[1])
            notes = _unesc(props.get("DESCRIPTION", ("", ""))[1])
            ev = self.add(title, start, end, kind=kind, all_day=all_day, notes=notes, uid=uid, source="ics")
            org = props.get("ORGANIZER", ("", ""))[1]
            if org:
                # an invite someone sent you as a file: its organizer is kept, so it can be answered
                self.set_invite(ev["id"], re.sub(r"(?i)^mailto:", "", org).strip())
            known.add(uid)
            added += 1
        return {"added": added, "skipped": skipped}


def _utc(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _parse_dt(params, value):
    value = value.strip()
    if "VALUE=DATE" in params.upper() or re.fullmatch(r"\d{8}", value):
        d = dt.datetime.strptime(value[:8], "%Y%m%d")
        return d.timestamp(), True
    if value.endswith("Z"):
        d = dt.datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc)
        return d.timestamp(), False
    # Floating or TZID times are read as local time (a TZID other than the local zone
    # would need the tz database; good enough for this version, and stated in the docs).
    d = dt.datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    return d.timestamp(), False


def _esc(s):
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _unesc(s):
    return s.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _fold(line):
    out, b = [], line.encode()
    while len(b) > 75:
        cut = 75
        while cut > 0 and (b[cut] & 0xC0) == 0x80:
            cut -= 1
        out.append(b[:cut].decode())
        b = b" " + b[cut:]
    out.append(b.decode())
    return "\r\n".join(out)
