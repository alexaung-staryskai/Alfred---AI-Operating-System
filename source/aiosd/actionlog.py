"""Action log with undo.

Every change the AI makes (a file saved, moved, renamed or put in the Trash, a command,
a web read, a blocked hidden instruction, a fixed or stopped tool call) is one row.
Changes to files keep a snapshot first, so Undo can put things back:

  file.write   snapshot of the old file (or a note that the file was new)
  file.move    old and new path (also rename)
  file.trash   where the Trash put it
  file.mkdir   the folder that was made (removed again only if still empty)

Snapshots live in <data>/snapshots and are kept for 30 days.

Licensed under the Apache License, Version 2.0.
"""
import csv
import hashlib
import io
import json
import os
import shutil
import subprocess
import time
import uuid

GROUPS = {"changes": ("file.write", "file.move", "file.trash", "file.mkdir", "git.commit", "git.failed", "memory.forget",
                      "skill.save", "undo", "memory.remember", "calendar.add", "calendar.move", "calendar.delete",
                      "routine.create", "routine.change", "routine.pause", "routine.resume", "routine.delete"),
          "commands": ("command.run", "command.check", "command.blocked", "git.push",
                       # v0.8: the AI terminal (termai.py): what it proposed, what you ran, edited, skipped or stopped
                       "term.propose", "term.run", "term.done", "term.put", "term.edit", "term.skip", "term.stop",
                       "term.context"),
          # v0.5: things that act outside a file: mail sent, invites answered, system settings, the clipboard, the screen
          "system": ("mail.send", "mail.undo", "calendar.respond", "system.volume", "system.brightness", "system.wifi",
                     "system.display", "system.app", "system.clipboard", "system.screenshot", "safety.stop",
                     "safety.resume", "safety.seal"),
          "web": ("web.read", "web.search", "news.read", "api.call", "api.write", "mcp.call", "mcp.risky", "connector.read", "file.read",
                  "file.list", "cloud.send"),
          # Who allowed what, and changes to settings, tools and connections (for an audit)
          "access": ("access.grant", "access.revoke", "access.restore", "settings.change", "mcp.add", "mcp.remove",
                     "mcp.change", "api.add", "api.remove", "api.change", "log.prune", "task.dismiss", "task.stop",
                     "task.done", "task.reopen", "settings.save", "policy.allow", "policy.deny", "term.always"),
          "blocked": ("guard.block", "guard.note", "tool.fixed", "tool.stopped", "guard.ask", "access.denied",
                      "command.denied", "command.blocked", "safety.refused", "guard.protect", "policy.block",
                      "policy.local", "policy.hide", "policy.ask", "term.refused")}
# Rows that record what you did yourself (not the AI): left out of "Actions today".
USER_KINDS = ("safety.stop", "safety.resume", "settings.change", "task.stop", "task.done", "task.reopen", "task.dismiss",
              "access.grant", "access.revoke", "access.restore", "history.clear", "log.prune", "contact.add", "contact.delete",
              "settings.save")
KEEP_DAYS = 30          # snapshots for Undo
LOG_DAYS = 2557         # rows of the log itself: 7 years by default, as many record-keeping rules ask (a setting)


def like_safe(q):
    """A search word for LIKE ... ESCAPE '\\': % and _ are plain characters, not wildcards."""
    return str(q).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def file_hash(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


class ActionLog:
    def __init__(self, store, snapdir, marker=None):
        self.s = store
        self.dir = snapdir
        os.makedirs(self.dir, exist_ok=True)
        # v0.5: a copy of the newest seal and the row count, kept in a file of its own (outside the database), so
        # deleting every row and the meta table together still shows at the next start or check.
        # A log kept only in memory (tests) has no marker unless one is named.
        self.marker_path = marker or (os.path.join(os.path.dirname(os.path.abspath(snapdir)), "actionlog.seal")
                                      if getattr(store, "path", None) else None)
        self.seal_state = {"ok": True, "broken_at": None, "note": ""}
        with self.s.lock:
            self.s.db.execute("CREATE TABLE IF NOT EXISTS actions(id TEXT PRIMARY KEY, ts REAL, task_id TEXT, task_title TEXT,"
                              " kind TEXT, summary TEXT, detail TEXT, asked INTEGER DEFAULT 0, undo TEXT, undone REAL)")
            cols = [r[1] for r in self.s.db.execute("PRAGMA table_info(actions)")]
            if "how" not in cols:     # v0.4: how the step was allowed (once, for the task, always, earlier OK, by you)
                self.s.db.execute("ALTER TABLE actions ADD COLUMN how TEXT")
            if "chain" not in cols:   # v0.4: each row seals the one before it, so a changed or removed row shows
                self.s.db.execute("ALTER TABLE actions ADD COLUMN chain TEXT")
            self.s.db.execute("CREATE INDEX IF NOT EXISTS actions_ts ON actions(ts)")
            # the seal of the last row the keep-for setting removed: the start of the chain for what is kept
            self.s.db.execute("CREATE TABLE IF NOT EXISTS actions_meta(k TEXT PRIMARY KEY, v TEXT)")
            self.s.db.commit()
        self.check_marker()

    # ---- writing
    def add(self, task, kind, summary, detail="", asked=False, undo=None, how=None):
        aid = uuid.uuid4().hex[:10]
        self._counts = None
        if undo and undo.get("op") in ("restore", "remove_new") and os.path.isfile(undo.get("path", "")):
            # What the AI wrote, so Undo can tell if you changed the file afterwards.
            undo["written"] = file_hash(undo["path"])
        if how is None:
            how = self.default_how(task, kind, asked)
        row = (aid, time.time(), getattr(task, "id", "") or "", getattr(task, "title", "") or "", kind, summary[:300],
               (detail or "")[:4000], 1 if asked else 0, json.dumps(undo) if undo else None, how[:120])
        with self.s.lock:
            self.check_marker()
            last = self.s.q("SELECT rowid AS rid, chain FROM actions ORDER BY rowid DESC LIMIT 1", one=True)
            head = self.s.q("SELECT v FROM actions_meta WHERE k='head'", one=True)
            anchor = self.s.q("SELECT v FROM actions_meta WHERE k='anchor'", one=True)
            if head and ":" in (head["v"] or ""):
                hrid, hchain = head["v"].split(":", 1)
                if (str((last or {}).get("rid")) != hrid or ((last or {}).get("chain") or "") != hchain) and \
                        not (not last and hchain == ((anchor or {}).get("v") or "")):
                    # The newest entries went missing since the last write: remember it, so a new entry can't hide it.
                    self.s.x("INSERT OR IGNORE INTO actions_meta(k, v) VALUES('gap', ?)", (f"{time.time()}",))
            # After the keep-for setting removed every row, the chain goes on from the last removed row's seal.
            chain = self.seal((last or {}).get("chain") or "" if last else (anchor or {}).get("v") or "", row)
            self.s.x("INSERT INTO actions(id,ts,task_id,task_title,kind,summary,detail,asked,undo,how,chain) "
                     "VALUES(?,?,?,?,?,?,?,?,?,?,?)", row + (chain,))
            rid = self.s.q("SELECT rowid AS r FROM actions WHERE id = ?", (aid,), one=True)["r"]
            # Where sealing began, and the newest seal: so wiping every seal, or deleting the newest rows, shows too.
            self.s.x("INSERT OR IGNORE INTO actions_meta(k, v) VALUES('first_sealed', ?)", (str(rid),))
            self.s.x("INSERT OR REPLACE INTO actions_meta(k, v) VALUES('head', ?)", (f"{rid}:{chain}",))
            self.write_marker(f"{rid}:{chain}")
        return aid

    # ---- v0.5: the seal kept outside the database
    def _read_marker(self):
        if not self.marker_path:
            return {}
        try:
            with open(self.marker_path) as f:
                m = json.load(f)
            return m if isinstance(m, dict) else {}
        except (OSError, ValueError):
            return {}

    def write_marker(self, head=None, extra=None):
        if not self.marker_path:
            return
        m = self._read_marker()
        if head is None:
            h = self.s.q("SELECT v FROM actions_meta WHERE k='head'", one=True)
            head = (h or {}).get("v") or ""
        n = self.s.q("SELECT COUNT(*) AS n FROM actions", one=True)["n"]
        m.update({"head": head, "count": int(n), "ts": time.time(), "db": os.path.abspath(self.s.path)
                  if getattr(self.s, "path", None) else ""})
        if extra:
            m.update(extra)
        tmp = self.marker_path + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(m, f)
            os.replace(tmp, self.marker_path)
        except OSError:
            pass

    def check_marker(self):
        """Compare the seal kept in the marker file with the database. If the log had rows and now has none, and its
        own record of the newest seal is gone too, it was deleted outside Svareon: say so, and start a new log."""
        if not self.marker_path:
            return self.seal_state
        m = self._read_marker()
        if m.get("broken_at"):
            self.seal_state = {"ok": False, "broken_at": m["broken_at"], "note": m.get("note", "")}
        mhead = m.get("head") or ""
        if not mhead or ":" not in mhead:
            if not m:
                self.write_marker()
            return self.seal_state
        h = self.s.q("SELECT v FROM actions_meta WHERE k='head'", one=True)
        dbhead = (h or {}).get("v") or ""
        n = self.s.q("SELECT COUNT(*) AS n FROM actions", one=True)["n"]
        mrid, mchain = mhead.split(":", 1)
        gone = False
        if not dbhead and not n:
            gone = int(m.get("count") or 0) > 0 or bool(mchain)
        elif dbhead != mhead:
            # The newest row the marker knows of must still be there (with its seal), unless the database moved on
            # past it (a crash between the two writes): then rows newer than it exist.
            row = self.s.q("SELECT chain FROM actions WHERE rowid=?", (int(mrid) if mrid.isdigit() else -1,), one=True)
            newer = self.s.q("SELECT COUNT(*) AS n FROM actions WHERE rowid>?", (int(mrid) if mrid.isdigit() else 0,), one=True)["n"]
            if (not row or (row.get("chain") or "") != mchain) and not newer:
                gone = True
        if gone:
            at = time.time()
            last = m.get("ts")
            note = ("The action log was deleted outside Svareon. It was found at " + time.strftime("%H:%M on %a %d %b", time.localtime(at)) +
                    ((". The last entry before that was written at " + time.strftime("%H:%M on %a %d %b", time.localtime(last))) if last else "") +
                    ". Actions before then can't be checked or undone. A new sealed log started then.")
            self.seal_state = {"ok": False, "broken_at": at, "note": note}
            self.write_marker(head="", extra={"broken_at": at, "note": note, "count": 0})
            # The new log starts with a row that says so (and the marker follows the new chain from here).
            self.s.x("DELETE FROM actions_meta WHERE k IN ('gap')")
            try:
                self.add(None, "safety.seal", "The action log was deleted outside Svareon. A new sealed log starts here.",
                         note, how="Svareon check")
            except Exception:  # noqa: BLE001
                pass
        elif dbhead != mhead:
            self.write_marker(dbhead)
        return self.seal_state

    @staticmethod
    def seal(prev, row):
        aid, ts, tid, title, kind, summary, detail, asked, undo, how = row
        text = "\x1f".join([prev, aid, repr(float(ts)), tid, title, kind, summary, detail, str(int(asked)), how or "", undo or ""])
        return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()

    def verify(self):
        """Check the seal on every row, oldest first, from the seal of the last row the keep-for setting removed.
        Rows from before v0.4 have no seal; a row without a seal after sealing began counts as changed, and
        the newest seal is kept apart, so deleting the newest rows shows as well."""
        with self.s.lock:
            rows = self.s.q("SELECT rowid AS rid,id,ts,task_id,task_title,kind,summary,detail,asked,undo,how,chain "
                            "FROM actions ORDER BY rowid ASC")
            meta = {r["k"]: r["v"] for r in self.s.q("SELECT k, v FROM actions_meta")}
        prev, checked, bad, unsealed = meta.get("anchor") or "", 0, [], 0
        try:
            first = int(meta.get("first_sealed") or 0)
        except ValueError:
            first = 0
        sealed_seen = False
        for r in rows:
            if not r["chain"]:
                if sealed_seen or (first and r["rid"] >= first):
                    bad.append({"id": r["id"], "ts": r["ts"], "summary": (r["summary"] or "")[:120], "why": "seal removed"})
                else:
                    unsealed += 1
                prev = ""
                continue
            sealed_seen = True
            row = (r["id"], r["ts"], r["task_id"] or "", r["task_title"] or "", r["kind"] or "", r["summary"] or "",
                   r["detail"] or "", r["asked"] or 0, r["undo"], r["how"] or "")
            if self.seal(prev, row) != r["chain"]:
                bad.append({"id": r["id"], "ts": r["ts"], "summary": (r["summary"] or "")[:120], "why": "changed"})
            checked += 1
            prev = r["chain"]
        if meta.get("gap"):
            bad.append({"id": "", "ts": float(meta["gap"] or 0), "summary": "Entries went missing before this time.",
                        "why": "newest removed"})
        head = meta.get("head") or ""
        if head and ":" in head:
            hrid, hchain = head.split(":", 1)
            last = rows[-1] if rows else None
            if (last and (str(last["rid"]) != hrid or (last["chain"] or "") != hchain)) or (not last and hchain != (meta.get("anchor") or "")):
                bad.append({"id": "", "ts": last["ts"] if last else 0, "summary": "The newest entries are missing or were replaced.",
                            "why": "newest removed"})
        seal = self.check_marker()
        if not seal["ok"]:
            bad.insert(0, {"id": "", "ts": seal["broken_at"] or 0, "summary": "The whole log was deleted outside Svareon.",
                           "why": "log deleted"})
        return {"ok": not bad, "checked": checked, "broken": bad[:20], "unsealed": unsealed, "seal": seal}

    @staticmethod
    def default_how(task, kind, asked):
        """Who let this step happen, in plain words, when the caller didn't say."""
        if kind.startswith("guard."):
            return "Svareon guard: nothing done" if kind != "guard.block" else "blocked by the guard"
        if kind.startswith("tool."):
            return "Svareon checker"
        if kind.endswith(".denied"):
            return "you: no"
        if task is None:
            return "you"
        how = getattr(task, "_how", "") or ""
        if how:
            return how
        return "asked you" if asked else "no ask needed"

    def snapshot(self, path):
        """Copy a file before it changes. Returns the undo record for file.write."""
        if os.path.isfile(path):
            dst = os.path.join(self.dir, uuid.uuid4().hex[:12] + "-" + os.path.basename(path))
            shutil.copy2(path, dst)
            return {"op": "restore", "path": path, "snap": dst}
        return {"op": "remove_new", "path": path}

    # ---- reading
    def _query(self, group="all", q="", task_id=None, since=None, limit=None, until=None, oldest_first=False):
        """Search the whole log (not only recent rows)."""
        where, args = [], []
        if group in GROUPS:
            where.append("kind IN (%s)" % ",".join("?" * len(GROUPS[group])))
            args += list(GROUPS[group])
        if task_id:
            where.append("task_id=?")
            args.append(task_id)
        if since:
            where.append("ts>=?")
            args.append(since)
        if until:
            where.append("ts<?")
            args.append(until)
        if q:
            where.append("(summary LIKE ? ESCAPE '\\' OR task_title LIKE ? ESCAPE '\\' OR detail LIKE ? ESCAPE '\\')")
            args += ["%" + like_safe(q) + "%"] * 3
        sql = "SELECT * FROM actions" + (" WHERE " + " AND ".join(where) if where else "") + \
            (" ORDER BY ts ASC" if oldest_first else " ORDER BY ts DESC")
        if limit:
            sql += f" LIMIT {int(limit)}"
        return self.s.q(sql, tuple(args))

    def total(self, group="all", q="", since=None, until=None):
        where, args = [], []
        if group in GROUPS:
            where.append("kind IN (%s)" % ",".join("?" * len(GROUPS[group])))
            args += list(GROUPS[group])
        if since:
            where.append("ts>=?")
            args.append(since)
        if until:
            where.append("ts<?")
            args.append(until)
        if q:
            where.append("(summary LIKE ? ESCAPE '\\' OR task_title LIKE ? ESCAPE '\\' OR detail LIKE ? ESCAPE '\\')")
            args += ["%" + like_safe(q) + "%"] * 3
        r = self.s.q("SELECT COUNT(*) AS n FROM actions" + (" WHERE " + " AND ".join(where) if where else ""), tuple(args), one=True)
        return int(r["n"]) if r else 0

    def list(self, group="all", q="", limit=200, task_id=None, since=None, until=None):
        out = []
        for r in self._query(group, q, task_id, limit=limit, since=since, until=until):
            u = json.loads(r["undo"]) if r["undo"] else None
            r["can_undo"] = bool(u) and not r["undone"] and self._undo_possible(u)
            r["undo_note"] = "" if r["can_undo"] or not u or r["undone"] else self._why_not(u)
            r.pop("undo", None)
            out.append(r)
        return out

    KIND_WORDS = {"file": "File", "command": "Command", "git": "Git", "web": "Web", "mcp": "Connector tool",
                  "connector": "Connector", "api": "API", "calendar": "Calendar", "memory": "Memory", "model": "Model",
                  "guard": "Guard", "tool": "Checker", "task": "Task", "access": "Access", "skill": "Skill",
                  "cloud": "Cloud", "app": "App", "disk": "Disk", "gpu": "GPU driver", "network": "Network",
                  "display": "Display", "weather": "Weather", "log": "Action log", "undo": "Undo", "settings": "Settings",
                  "mail": "Mail", "system": "System", "safety": "Safety", "contact": "Contacts", "history": "History",
                  "routine": "Routine", "policy": "Policy", "term": "Terminal"}

    @classmethod
    def kind_words(cls, kind):
        head, _, tail = (kind or "").partition(".")
        return (cls.KIND_WORDS.get(head, head.title()) + (": " + tail.replace("_", " ") if tail else "")).strip()

    @staticmethod
    def allowed_words(r):
        """How a step was allowed, in a few words: "yes, by you" (at the desk), "yes, on your phone with a code",
        "yes, in Telegram with a passkey", "your rule: volume and brightness", "no", "nothing done", "no ask needed"."""
        full = (r.get("how") or "").strip()
        base = full.split(" · ")[0]            # " · <device name>" comes last and is never read as words
        how = base.lower()
        kind = r.get("kind") or ""
        if kind.startswith("guard.") or kind == "safety.refused" or how.startswith("blocked") or "nothing done" in how \
                or how == "stop":
            return "nothing done"
        where = ("on your phone" if "on your phone" in how else "in Telegram" if "in telegram" in how or how == "telegram"
                 else "with Super+Esc" if "super+esc" in how else "on your phone" if how == "phone" else "")
        check = " with a passkey" if "(passkey)" in how else " with a code" if "code)" in how else ""
        if kind.endswith(".denied") or how.endswith(": no") or how == "you: no":
            return "no" + (", " + where if where else "")
        if how.startswith("your rule"):
            rule = base.split(":", 1)[1].strip() if ":" in base else ""
            rule = rule[len("no ask for "):] if rule.lower().startswith("no ask for ") else rule
            return "your rule: " + rule if rule else "your rule"
        you = how in ("you", "phone", "telegram") or how.startswith(("you ", "you:", "you,", "you("))
        if you or "you said" in how or "always" in how or "this task" in how or r.get("asked"):
            return f"yes, {where}{check}" if where else "yes, by you"
        return "no ask needed"

    def export_csv(self, group="all", q="", since=None, count=False, until=None):
        buf = io.StringIO()
        buf.write("\ufeff")            # so Excel reads the file as UTF-8
        w = csv.writer(buf)
        off = time.strftime("%z")      # e.g. +0800
        off = off[:3] + ":" + off[3:] if len(off) == 5 else off
        w.writerow([f"time (UTC{off})", "task", "kind", "kind code", "what", "allowed", "who allowed it", "undone", "detail",
                    "detail cut", "task id", "action id", "seal"])
        rows = self._query(group, q, since=since, until=until, oldest_first=True)   # a record reads from the start
        def safe(v):
            # A cell that starts like a formula is written as text, so a spreadsheet never runs it.
            v = "" if v is None else str(v)
            return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v
        one_line = lambda v: " ".join(str(v or "").split())
        for r in rows:
            w.writerow([safe(x) for x in (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["ts"])), one_line(r["task_title"]),
                        self.kind_words(r["kind"]), r["kind"], one_line(r["summary"]), self.allowed_words(r),
                        r.get("how") or ("asked you" if r["asked"] else "no ask needed"),
                        time.strftime("%Y-%m-%d %H:%M", time.localtime(r["undone"])) if r["undone"] else "",
                        (r["detail"] or "")[:1000],
                        "yes: longer than 1000 characters, full text on the Action log page" if len(r["detail"] or "") > 1000 else "",
                        r["task_id"] or "", r["id"], r.get("chain") or "")])
        return (buf.getvalue(), len(rows)) if count else buf.getvalue()

    def counts(self):
        # The desk asks often; hashing every undoable file each time is wasted work, so keep the answer a few seconds.
        c = getattr(self, "_counts", None)
        if c and time.time() - c[0] < 5:
            return c[1]
        out = self._counts_now()
        self._counts = (time.time(), out)
        return out

    def _counts_now(self):
        lt = time.localtime()             # "today" means since local midnight, as the desk says
        day = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
        rows = self.s.q("SELECT kind, asked, task_id FROM actions WHERE ts >= ?", (day,))
        # "Actions today" counts what tasks did; your own Stop, Resume, settings and task buttons are not the AI's.
        mine = [r for r in rows if r["task_id"] and r["kind"] not in USER_KINDS]
        return {"today": len(mine), "asked": sum(1 for r in mine if r["asked"]), "events": len(rows),
                "blocked": sum(1 for r in rows if r["kind"] in ("guard.block", "tool.stopped")),
                "fixed": sum(1 for r in rows if r["kind"] == "tool.fixed"),
                "undoable": sum(1 for r in self.list("changes", limit=500) if r["can_undo"])}

    remote_undo = {}   # op -> function(undo) for changes kept outside this computer (set by aiosd)

    @staticmethod
    def _changed(u):
        """True when the file is no longer what the AI wrote (you or another program changed it since)."""
        return bool(u.get("written")) and file_hash(u["path"]) != u["written"]

    @classmethod
    def _undo_possible(cls, u):
        op = u.get("op")
        if op == "restore":
            return os.path.isfile(u["snap"]) and not cls._changed(u)
        if op == "remove_new":
            return os.path.exists(u["path"]) and not cls._changed(u)
        if op == "move_back":
            return os.path.exists(u["dst"]) and not os.path.exists(u["src"])
        if op == "untrash":
            return os.path.exists(u["trashed"]) and not os.path.exists(u["path"])
        if op == "rmdir":
            return os.path.isdir(u["path"]) and not os.listdir(u["path"])
        if op == "sheet_restore":    # checked for real (with Google) when you press Undo
            return bool(cls.remote_undo.get("sheet_restore"))
        if op == "git_uncommit":
            r = subprocess.run(["git", "-C", u["path"], "rev-parse", "HEAD"], capture_output=True, text=True, timeout=20)
            if not (r.returncode == 0 and r.stdout.strip() == u["head"]):
                return False
            # Once the commit is on a remote, taking it back here would leave the two out of step.
            pushed = subprocess.run(["git", "-C", u["path"], "branch", "-r", "--contains", "HEAD"],
                                    capture_output=True, text=True, timeout=20)
            return pushed.returncode == 0 and not pushed.stdout.strip()
        return False

    @classmethod
    def _why_not(cls, u):
        op = u.get("op")
        if op in ("restore", "remove_new") and os.path.exists(u["path"]) and cls._changed(u):
            return "The file was changed after this, so Undo would lose that work."
        if op == "git_uncommit":
            return "There are newer commits, or this commit was already pushed, so it can't be taken back here."
        if op == "rmdir":
            return "The folder isn't empty any more."
        return "The file isn't where it was any more."

    # ---- undo
    def undo(self, aid):
        r = self.s.q("SELECT * FROM actions WHERE id=?", (aid,), one=True)
        if not r or not r["undo"]:
            raise ValueError("That action can't be undone.")
        if r["undone"]:
            raise ValueError("That action was already undone.")
        u = json.loads(r["undo"])
        if not self._undo_possible(u):
            raise ValueError(self._why_not(u) + " Nothing was changed.")
        op = u["op"]
        if op == "restore":
            os.makedirs(os.path.dirname(u["path"]), exist_ok=True)
            shutil.copy2(u["snap"], u["path"])
            what = f"Put back the earlier {os.path.basename(u['path'])}"
        elif op == "remove_new":
            # A new file goes to a snapshot too, so Undo itself can't lose anything.
            keep = os.path.join(self.dir, uuid.uuid4().hex[:12] + "-undone-" + os.path.basename(u["path"]))
            shutil.move(u["path"], keep)
            what = f"Removed {os.path.basename(u['path'])} (kept a copy for 30 days)"
        elif op == "move_back":
            os.makedirs(os.path.dirname(u["src"]), exist_ok=True)
            shutil.move(u["dst"], u["src"])
            what = f"Moved {os.path.basename(u['src'])} back"
        elif op == "untrash":
            os.makedirs(os.path.dirname(u["path"]), exist_ok=True)
            shutil.move(u["trashed"], u["path"])
            info = u.get("info")
            if info and os.path.exists(info):
                os.remove(info)
            what = f"Took {os.path.basename(u['path'])} out of the Trash"
        elif op == "rmdir":
            os.rmdir(u["path"])
            what = f"Removed the empty folder {os.path.basename(u['path'])}"
        elif op == "sheet_restore":
            # Puts back what the cells held before, unless someone changed them since (then nothing is changed).
            what = self.remote_undo["sheet_restore"](u)
        elif op == "git_uncommit":
            # The commit is taken back; its changes stay in the files, so nothing you wrote is lost.
            r2 = subprocess.run(["git", "-C", u["path"], "reset", "--soft", "HEAD~1"], capture_output=True, text=True, timeout=30)
            if r2.returncode != 0:
                raise ValueError("git couldn't take the commit back: " + (r2.stderr or r2.stdout).strip()[-200:])
            what = f"Took back the commit in {os.path.basename(u['path'])} (the changes are still in the files)"
        else:
            raise ValueError("Unknown undo.")
        self.s.x("UPDATE actions SET undone=? WHERE id=?", (time.time(), aid))
        self.add(None, "undo", what, f"{r['summary']} (action {aid})")
        return what

    def prune(self, log_days=LOG_DAYS):
        cut = time.time() - KEEP_DAYS * 86400
        for name in os.listdir(self.dir):
            p = os.path.join(self.dir, name)
            try:
                if os.path.getmtime(p) < cut:
                    os.remove(p)
            except OSError:
                pass
        if log_days and int(log_days) > 0:      # 0 keeps the log for ever
            # Remove from the oldest up to the newest row past the cut (by order written, not by clock time, so a
            # wrong clock can't leave a hole), and keep that row's seal as the start of the chain.
            with self.s.lock:
                last = self.s.q("SELECT MAX(rowid) AS r FROM actions WHERE ts < ?", (time.time() - int(log_days) * 86400,), one=True)
                if last and last.get("r"):
                    end = self.s.q("SELECT chain FROM actions WHERE rowid = ?", (last["r"],), one=True)
                    self.s.x("INSERT OR REPLACE INTO actions_meta(k, v) VALUES('anchor', ?)", ((end or {}).get("chain") or "",))
                    self.s.x("DELETE FROM actions WHERE rowid <= ?", (last["r"],))
                    self.write_marker()
