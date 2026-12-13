"""History: every task that ever ran on this computer, grouped by session, kept for a number of days.

A session is one start of the service (one row in `sessions`). Each task that runs in a session has one row in
`task_history` for that session: its title, kind, result, answer, what it used, and when. A task continued in a
later session gets a row there too, so the History page reads like a diary. Rows are kept across restarts for
history_days (90 by default) and pruned once a day. Nothing here depends on the 300 conversations the desk keeps
loaded: History reads its own table.

Licensed under the Apache License, Version 2.0.
"""
import json
import time
import uuid

RESULTS = ("running", "needs_you", "done", "failed", "stopped", "undone", "declined", "blocked", "held")
RESULT_WORDS = {"running": "Running", "needs_you": "Needed you", "done": "Finished", "failed": "Failed",
                "stopped": "Stopped", "undone": "Undone", "declined": "Declined", "blocked": "Blocked",
                "held": "Not sent (stopped)"}
FINAL = ("done", "failed", "stopped", "undone", "declined", "blocked", "held")
# The filter chips: "Failed" finds every run whose action didn't happen, "Stopped" also finds mail Stop held back.
FILTER = {"failed": ("failed", "blocked", "declined"), "stopped": ("stopped", "held")}
KIND_WORDS = {"oneoff": "One-off", "project": "Project", "recurring": "Recurring", "reminder": "Reminder",
              "command": "Command", "install": "Install", "storage": "Set-up", "gpu": "Set-up", "install_os": "Set-up"}
DAYS = 90


def _day_start(ts):
    lt = time.localtime(ts)
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))


class History:
    def __init__(self, store):
        self.s = store
        self.s.x("CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, started REAL, last_seen REAL, version TEXT)")
        self.s.x("CREATE TABLE IF NOT EXISTS task_history(task_id TEXT, session_id TEXT, kind TEXT, ttype TEXT, title TEXT, "
                 "prompt TEXT, result TEXT, answer TEXT, model TEXT, skills TEXT, apps TEXT, created REAL, started REAL, "
                 "finished REAL, runs INTEGER DEFAULT 0, updated REAL, PRIMARY KEY(task_id, session_id))")
        self.s.x("CREATE INDEX IF NOT EXISTS task_history_updated ON task_history(updated)")
        self.session = None
        self.import_v04()

    def import_v04(self):
        """Once, on the first start of v0.5: the tasks v0.4 kept in its short history list, as one earlier session."""
        if self.s.q("SELECT 1 AS x FROM task_history LIMIT 1", one=True):
            return
        try:
            old = self.s.q("SELECT * FROM history ORDER BY created")
        except Exception:  # noqa: BLE001
            return
        if not old:
            return
        sid = "before-v05"
        a, b = old[0]["created"] or time.time(), old[-1]["created"] or time.time()
        self.s.x("INSERT OR IGNORE INTO sessions(id, started, last_seen, version) VALUES(?,?,?,?)", (sid, a, b, "0.4"))
        for r in old:
            st = r["status"] if r["status"] in RESULTS else "done"
            self.s.x("INSERT OR IGNORE INTO task_history(task_id,session_id,kind,ttype,title,prompt,result,answer,model,skills,"
                     "apps,created,started,finished,runs,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (r["id"], sid, "oneoff", "oneoff", (r["prompt"] or "")[:200], r["prompt"] or "", st, r["summary"] or "",
                      r["model"] or "", "[]", "[]", r["created"], r["created"], r["created"], 1, r["created"]))

    # ---- sessions
    def start_session(self, version=""):
        sid = uuid.uuid4().hex[:10]
        t = time.time()
        self.s.x("INSERT INTO sessions(id, started, last_seen, version) VALUES(?,?,?,?)", (sid, t, t, version))
        # Whatever was still working when the service last ended was stopped by that.
        self.s.x("UPDATE task_history SET result='stopped', finished=COALESCE(finished, updated) "
                 "WHERE result IN ('running','needs_you') AND session_id != ?", (sid,))
        self.session = {"id": sid, "started": t}
        return self.session

    def heartbeat(self):
        if self.session:
            self.s.x("UPDATE sessions SET last_seen=? WHERE id=?", (time.time(), self.session["id"]))

    # ---- recording
    def record(self, task, result=None):
        """Write (or update) this task's row for the current session."""
        if not self.session:
            return
        kind = task.kind if task.kind != "ask" else ("reminder" if (task.meta or {}).get("reminder") else task.ttype or "oneoff")
        if result is None:
            st = task.status
            result = ("needs_you" if st == "needs_you" else "running" if st in ("queued", "thinking", "running") else
                      st if st in RESULTS else "done")
        if result == "done" and getattr(task, "_outcome", None) in RESULTS:
            # The task ended, but what it was for didn't happen (a mail you declined, a blocked file, mail Stop held).
            result = task._outcome
        answer = ""
        try:
            answer = (task.display()[0] or "").strip()
        except Exception:  # noqa: BLE001
            answer = (task.output or "").strip()
        used = getattr(task, "used", None) or {}
        t = time.time()
        old = self.s.q("SELECT runs, started, result FROM task_history WHERE task_id=? AND session_id=?",
                       (task.id, self.session["id"]), one=True)
        final = FINAL
        # One run ends once: a stop that follows a finish (or the other way round) isn't a second run.
        runs = int((old or {}).get("runs") or 0) + (1 if result in final and (old or {}).get("result") not in final else 0)
        self.s.x("INSERT INTO task_history(task_id,session_id,kind,ttype,title,prompt,result,answer,model,skills,apps,created,"
                 "started,finished,runs,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                 "ON CONFLICT(task_id, session_id) DO UPDATE SET kind=excluded.kind, ttype=excluded.ttype, "
                 "title=excluded.title, result=excluded.result, answer=CASE WHEN excluded.answer != '' THEN excluded.answer "
                 "ELSE task_history.answer END, model=excluded.model, skills=excluded.skills, apps=excluded.apps, "
                 "finished=excluded.finished, runs=excluded.runs, updated=excluded.updated",
                 (task.id, self.session["id"], kind, task.ttype or "", task.title[:200], (task.prompt or "")[:4000], result,
                  answer[:8000], task.model or "", json.dumps(sorted(used.get("skills", []))),
                  json.dumps(sorted(used.get("apps", []))), task.created, (old or {}).get("started") or task.started or t,
                  t if result in FINAL else None, runs, t))

    def mark_undone(self, task_id):
        self.s.x("UPDATE task_history SET result='undone' WHERE task_id=? AND result='done'", (task_id,))

    def prune(self, days=DAYS):
        cut = time.time() - max(1, int(days)) * 86400
        self.s.x("DELETE FROM task_history WHERE updated < ?", (cut,))
        self.s.x("DELETE FROM sessions WHERE last_seen < ? AND id NOT IN (SELECT DISTINCT session_id FROM task_history)"
                 + (" AND id != ?" if self.session else ""), (cut, self.session["id"]) if self.session else (cut,))

    # ---- reading
    @staticmethod
    def since(when):
        t = time.time()
        if when == "today":
            return _day_start(t)
        if when == "week":
            return _day_start(t) - 6 * 86400
        if when == "month":
            return _day_start(t) - 29 * 86400
        return None

    def _where(self, q="", when="all", result="all"):
        where, args = [], []
        if when == "session" and self.session:
            where.append("h.session_id=?")
            args.append(self.session["id"])
        else:
            s = self.since(when)
            if s:
                where.append("h.updated>=?")
                args.append(s)
        if result in FILTER:
            where.append("h.result IN (%s)" % ",".join("?" * len(FILTER[result])))
            args += list(FILTER[result])
        elif result in RESULTS:
            where.append("h.result=?")
            args.append(result)
        if q:
            for w in q.split()[:6]:
                # % and _ are plain characters in a search, not wildcards
                w = w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                # ... and what the task did (an invite answered names the meeting only in the action log)
                where.append("(h.title LIKE ? ESCAPE '\\' OR h.prompt LIKE ? ESCAPE '\\' OR h.answer LIKE ? ESCAPE '\\' OR "
                             "h.task_id IN (SELECT task_id FROM actions WHERE summary LIKE ? ESCAPE '\\'))")
                args += ["%" + w + "%"] * 4
        return (" WHERE " + " AND ".join(where)) if where else "", args

    def counts(self, q="", result="all"):
        out = {}
        for w in ("session", "today", "week", "month", "all"):
            wh, args = self._where(q, w, result)
            out[w] = int(self.s.q("SELECT COUNT(*) AS n FROM task_history h" + wh, tuple(args), one=True)["n"])
        return out

    def sessions(self, q="", when="all", result="all", limit=500):
        wh, args = self._where(q, when, result)
        rows = self.s.q("SELECT h.*, s.started AS s_started, s.last_seen AS s_last FROM task_history h "
                        "LEFT JOIN sessions s ON s.id = h.session_id" + wh + " ORDER BY COALESCE(h.started, h.created) DESC LIMIT ?",
                        tuple(args) + (int(limit),))
        groups, order = {}, []
        for r in rows:
            sid = r["session_id"]
            if sid not in groups:
                groups[sid] = {"id": sid, "started": r["s_started"] or r["created"], "last": r["s_last"] or r["updated"], "rows": []}
                order.append(sid)
            groups[sid]["rows"].append(self.row(r))
        out = []
        for sid in sorted(order, key=lambda k: -(groups[k]["started"] or 0)):
            g = groups[sid]
            g["title"], g["sub"] = self.session_words(sid, g["started"], g["last"])
            g.pop("last", None)
            out.append(g)
        return out

    def session_words(self, sid, started, last):
        hm = lambda ts: time.strftime("%H:%M", time.localtime(ts))  # noqa: E731
        today = _day_start(time.time())
        if self.session and sid == self.session["id"]:
            return "This session", "since " + hm(started) + (" today" if started >= today else
                                                             time.strftime(", %a %d %b", time.localtime(started)))
        day = time.strftime("%A %d %B", time.localtime(started)).replace(" 0", " ")
        if started >= today:
            day = "Earlier today"
        elif started >= today - 86400:
            day = "Yesterday"
        return day, f"{hm(started)} to {hm(last)}"

    @staticmethod
    def row(r):
        ts = r["updated"] or r["created"] or 0
        return {"id": r["task_id"], "title": r["title"], "kind": KIND_WORDS.get(r["kind"], "One-off"), "kind_code": r["kind"],
                "result": r["result"], "result_words": RESULT_WORDS.get(r["result"], r["result"]),
                "time": time.strftime("%H:%M", time.localtime(r["started"] or ts)), "ts": ts}

    def latest(self, task_id):
        return self.s.q("SELECT * FROM task_history WHERE task_id=? ORDER BY updated DESC LIMIT 1", (task_id,), one=True)

    def runs_of(self, task_id):
        r = self.s.q("SELECT SUM(runs) AS n, MIN(started) AS a FROM task_history WHERE task_id=?", (task_id,), one=True)
        return r or {}

    def week(self):
        """Tasks finished on each of the last 7 days (today last)."""
        today = _day_start(time.time())
        out = []
        for i in range(6, -1, -1):
            a = today - i * 86400
            b = a + 86400
            n = self.s.q("SELECT COUNT(*) AS n FROM task_history WHERE finished >= ? AND finished < ? AND result IN "
                         "('done','undone')", (a, b), one=True)["n"]
            out.append({"d": time.strftime("%a", time.localtime(a + 3600)), "n": int(n), "date": time.strftime("%Y-%m-%d", time.localtime(a + 3600))})
        return out

    @staticmethod
    def when_words(r):
        a, b = r.get("started") or r.get("created"), r.get("finished")
        if not a:
            return ""
        today = _day_start(time.time())

        def day(ts):
            if ts >= today:
                return "Today " + time.strftime("%H:%M", time.localtime(ts))
            if ts >= today - 86400:
                return "Yesterday " + time.strftime("%H:%M", time.localtime(ts))
            return time.strftime("%a %d %b %H:%M", time.localtime(ts))
        if r.get("result") in ("running", "needs_you") or not b:
            return day(a) + (", still running" if r.get("result") == "running" else ", waiting for you" if r.get("result") == "needs_you" else "")
        mins = int(max(0, b - a) // 60)
        end = time.strftime("%H:%M", time.localtime(b)) if _day_start(b) == _day_start(a) else day(b)
        return f"{day(a)} to {end}" + (f" · {mins} min" if mins >= 1 else "")
