"""Contacts kept on this computer, and the mail addresses you have written to or heard from.

The mail card says "in your contacts" when an address is known, and warns plainly when it isn't: a look-alike
address is how most mail fraud starts. An address counts as known when it is in your contacts, or when you sent
mail to it before, or when mail from it was read through a connected account.

Licensed under the Apache License, Version 2.0.
"""
import re
import time
import uuid

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
FIND_RE = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


def clean_email(a):
    a = (a or "").strip()
    m = re.search(r"<([^<>]+)>", a)
    a = (m.group(1) if m else a).strip().strip("<>").strip()
    if a.lower().startswith("mailto:"):
        a = a[7:]
    return a.lower() if EMAIL_RE.match(a) else ""


class Contacts:
    def __init__(self, store):
        self.s = store
        self.s.x("CREATE TABLE IF NOT EXISTS contacts(id TEXT PRIMARY KEY, name TEXT, email TEXT, phone TEXT, notes TEXT, "
                 "created REAL, source TEXT DEFAULT 'you')")
        self.s.x("CREATE TABLE IF NOT EXISTS mail_addrs(addr TEXT PRIMARY KEY, name TEXT, how TEXT, first_seen REAL, last_seen REAL)")

    def list(self, q=""):
        rows = self.s.q("SELECT * FROM contacts ORDER BY name COLLATE NOCASE")
        if q:
            words = q.lower().split()
            rows = [r for r in rows if all(w in f"{r['name']} {r['email']} {r['phone']} {r['notes']}".lower() for w in words)]
        return rows

    def add(self, name, email="", phone="", notes="", source="you"):
        name = " ".join(str(name or "").split())
        if len(name) > 120:
            raise ValueError("A name can be up to 120 characters.")
        if len(str(notes or "")) > 1000:
            raise ValueError("Notes can be up to 1,000 characters.")
        email_in = (email or "").strip()
        email = clean_email(email_in)
        if email_in and not email:
            raise ValueError(f"{email_in[:80]} doesn't look like a mail address.")
        if not name and not email:
            raise ValueError("A contact needs a name or a mail address.")
        if email:
            old = self.s.q("SELECT * FROM contacts WHERE email=?", (email,), one=True)
            if old:
                self.s.x("UPDATE contacts SET name=?, phone=?, notes=? WHERE id=?",
                         (name or old["name"], (phone or old["phone"] or "")[:60], (notes or old["notes"] or "")[:1000], old["id"]))
                c = dict(self.get(old["id"]))
                c["note"] = "You already had a contact with this address, so it was updated."
                return c
        cid = uuid.uuid4().hex[:10]
        self.s.x("INSERT INTO contacts(id,name,email,phone,notes,created,source) VALUES(?,?,?,?,?,?,?)",
                 (cid, name or email.split("@")[0], email, (phone or "")[:60], (notes or "")[:1000], time.time(), source))
        return self.get(cid)

    def get(self, cid):
        return self.s.q("SELECT * FROM contacts WHERE id=?", (cid,), one=True)

    def delete(self, cid):
        c = self.get(cid)
        self.s.x("DELETE FROM contacts WHERE id=?", (cid,))
        return c

    def find(self, q, limit=8):
        """Contacts and known addresses that match a name or an address, best first."""
        q = (q or "").strip().lower()
        if not q:
            return []
        out = []
        for r in self.list():
            hay = f"{r['name']} {r['email']}".lower()
            if q in hay or all(w in hay for w in q.split()):
                out.append({"name": r["name"], "email": r["email"], "phone": r["phone"], "where": "your contacts"})
        seen = {o["email"] for o in out}
        for r in self.s.q("SELECT * FROM mail_addrs ORDER BY last_seen DESC LIMIT 500"):
            if r["addr"] in seen:
                continue
            hay = f"{r['name'] or ''} {r['addr']}".lower()
            if q in hay or all(w in hay for w in q.split()):
                out.append({"name": r["name"] or "", "email": r["addr"], "phone": "",
                            "where": "mail you sent before" if r["how"] == "sent" else "mail you received"})
        return out[:limit]

    def known(self, addr):
        """'contacts', 'sent', 'received' or '' for an address."""
        a = clean_email(addr)
        if not a:
            return ""
        if self.s.q("SELECT 1 AS x FROM contacts WHERE email=?", (a,), one=True):
            return "contacts"
        r = self.s.q("SELECT how FROM mail_addrs WHERE addr=?", (a,), one=True)
        return (r or {}).get("how") or ""

    def name_of(self, addr):
        a = clean_email(addr)
        r = self.s.q("SELECT name FROM contacts WHERE email=?", (a,), one=True)
        return (r or {}).get("name") or ""

    def seen(self, addr, how="received", name=""):
        """Remember an address from mail: 'sent' wins over 'received'."""
        a = clean_email(addr)
        if not a:
            return
        t = time.time()
        old = self.s.q("SELECT how FROM mail_addrs WHERE addr=?", (a,), one=True)
        if old:
            self.s.x("UPDATE mail_addrs SET last_seen=?, how=?, name=COALESCE(NULLIF(?, ''), name) WHERE addr=?",
                     (t, "sent" if "sent" in (how, old["how"]) else how, (name or "")[:120], a))
        else:
            self.s.x("INSERT INTO mail_addrs(addr,name,how,first_seen,last_seen) VALUES(?,?,?,?,?)", (a, (name or "")[:120], how, t, t))

    def seen_in_text(self, text):
        """Addresses in From lines of mail read through a connector."""
        for line in (text or "").splitlines():
            parts = line.split(" | ")
            if len(parts) >= 2:
                m = FIND_RE.search(parts[1])
                if m:
                    name = parts[1].split("<")[0].strip().strip('"') if "<" in parts[1] else ""
                    self.seen(m.group(0), "received", name)
