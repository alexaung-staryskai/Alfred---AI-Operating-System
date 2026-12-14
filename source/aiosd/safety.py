"""Safety: the Stop button, the "AI is acting" light and the record of blocked attempts.

Stop (the top bar, Super+Esc, the phone) freezes every AI action at once:
  * every task that is working or waiting in the queue is paused, and Stop remembers which, so Resume all
    carries on with exactly those (a task you had paused yourself stays paused);
  * a card that is waiting for your answer is refused ("Stopped by you"), and while frozen every tool that acts
    (writes, commands, mail, invites, system settings, the clipboard, the screen) refuses the same way;
  * mail waiting in its undo window is held back, so nothing is sent after Stop;
  * input helpers the AI started (typing, the clipboard) are ended, and the summary says so only when one ran.
A restart starts unfrozen; tasks that Stop paused were stopped by the restart, and wait for you.

The acting light: while a tool uses the mouse or keyboard, changes a setting, sends mail or reads the screen,
state.safety.acting says so, and stays on a moment after, so a quick change is still seen.

Blocked attempts are kept in their own table (the action log keeps them too): the guard taking hidden orders out of
outside text, the sandbox refusing a command, and protected places the AI asked for.

Licensed under the Apache License, Version 2.0.
"""
import os
import signal
import threading
import time
import uuid

STOPPED = "Stopped by you. Svareon is stopped, so nothing was done. Press Resume all to carry on."
LINGER = 1.5            # seconds the acting light stays on after a quick action
# Tools that act (change, send, type, read the screen). Reading tools still work while frozen, but a frozen task
# is paused and makes no calls; these refuse even if a task is let go by hand.
ACTING_TOOLS = {"write_file", "run_command", "move_file", "rename_file", "trash_file", "make_folder", "edit_file",
                "git_commit", "git_push", "call_api", "calendar_add", "calendar_move", "create_skill", "remember",
                "send_mail", "respond_invite", "set_volume", "set_brightness", "wifi_control", "change_display",
                "open_app", "clipboard_read", "clipboard_write", "take_screenshot", "read_screen", "describe_image",
                "routine_create", "routine_change", "web_page_act", "mail_draft"}
BLOCK_KINDS = ("guard", "sandbox", "protected", "stop", "command-rule", "protect", "policy")
# What you chose for a blocked command on the Safety page (POST /api/safety/blocked/<id>/allow).
HANDLED_WORDS = {"once": "Allowed once", "always": "Always allowed", "keep": "Kept blocked"}
# Permission kinds that change or send something: while frozen they are refused without a card.
ACT_KINDS = {"file.write", "file.mkdir", "file.move", "file.trash", "command.run", "git.commit", "git.push", "api.write",
             "mcp.risky", "calendar.add", "calendar.move", "calendar.respond", "mail.send", "system.change", "skill.save",
             "app.install", "cloud.send", "screen.read", "routine.save", "routine.change",
             "git.branch", "git.pr", "git.ci", "git.clone", "mail.draft", "google.edit", "web.act"}


def who_words(by, button):
    """Who pressed Stop or Resume, in words: only the desk is "You pressed"."""
    by = str(by or "you")
    if by == "phone":
        return f"{button} was pressed on your phone"
    if by == "telegram":
        return f"{button} was sent from Telegram"
    if by.lower() == "super+esc":
        return f"You pressed {button} with Super+Esc" if button != "Stop" else "You pressed Super+Esc"
    if by == "you":
        return f"You pressed {button}"
    return f"{button} came from {by[:40]}"


def by_how(by):
    """The how-words for the action log (see ActionLog.allowed_words)."""
    by = str(by or "you")
    return {"you": "you (desk)", "phone": "you, on your phone", "telegram": "you, in Telegram"}.get(
        by, "you (Super+Esc)" if by.lower() == "super+esc" else "you (" + by[:40] + ")")


class Safety:
    def __init__(self, svc):
        self.svc = svc
        self.s = svc.store
        self.lock = threading.RLock()
        self.frozen = False
        self.frozen_at = None
        self.frozen_summary = ""
        self.paused_by_stop = []        # task ids Stop paused (Resume all lets exactly these go)
        self.refused = 0                # cards and tool calls refused while frozen
        self._acting = {}               # token -> {"task","title","what","kind","t"}
        self._last_acting = None        # (entry, until)
        self.input_pids = set()         # input helpers started for the AI (typing, the clipboard)
        self.s.x("CREATE TABLE IF NOT EXISTS blocked(id TEXT PRIMARY KEY, ts REAL, task_id TEXT, task_title TEXT, kind TEXT, "
                 "title TEXT, text TEXT, show_label TEXT, show_text TEXT)")
        self.s.x("CREATE INDEX IF NOT EXISTS blocked_ts ON blocked(ts)")
        # A blocked command keeps its exact line and the word and group that matched, so the Safety page can offer
        # Allow once / Always allow / Keep blocked, and what you chose (older rows have none of these).
        cols = [r["name"] for r in self.s.q("PRAGMA table_info(blocked)")]
        for col, typ in (("cmd", "TEXT"), ("cmd_word", "TEXT"), ("cmd_group", "TEXT"), ("action_id", "TEXT"),
                         ("handled", "TEXT"), ("handled_ts", "REAL"), ("source", "TEXT"), ("topic", "TEXT")):
            if col not in cols:
                self.s.x(f"ALTER TABLE blocked ADD COLUMN {col} {typ}")

    # ---- Stop and Resume
    def stop(self, by="you"):
        """Freeze everything. Returns the plain summary shown on the red bar."""
        svc = self.svc
        with self.lock:
            already = self.frozen
            self.frozen = True
            if not already:
                self.frozen_at = time.time()
                self.paused_by_stop = []
                self.refused = 0
        paused, refused = 0, 0
        for t in list(svc.tasks.values()):
            if t.status in ("queued", "thinking", "running", "needs_you") and not t.cancelled:
                if self.freeze_task(t):
                    paused += 1
                    with self.lock:
                        if t.id not in self.paused_by_stop:
                            self.paused_by_stop.append(t.id)
                if t.request and t.status == "needs_you":
                    # The card waiting for you is answered "no": nothing it asked for happens.
                    req = t.request
                    t.step("Stopped by you: the card was closed and nothing it asked for was done.")
                    t.decide(req.get("id"), "deny", {"stopped": True})
                    refused += 1
        held = svc.hold_outbox("Stop") if hasattr(svc, "hold_outbox") else 0
        killed = self.kill_input()
        media = self._media("freeze")
        with self.lock:
            self.refused += refused
            # A change that had already begun (a volume step, a display switch) can't be cut off half way.
            under_way = [e["what"] for e in self._acting.values() if e.get("kind") != "mail"]
            self._acting.clear()
            self._last_acting = None
            n_paused = len(self.paused_by_stop)
        parts = [f"{n_paused} task{'s' if n_paused != 1 else ''} paused" if n_paused else "No task was working"]
        if killed:
            # Only when a typing or clipboard helper was really running.
            parts.append("typing and the clipboard handed back to you")
        if any("listening" in m or "meeting" in m for m in media):
            parts.append("the microphone was switched off")
        if held:
            parts.append(f"{held} mail{'s' if held != 1 else ''} held back, nothing was sent")
        else:
            parts.append("nothing was sent")
        summary = ", ".join(parts) + "."
        if refused:
            summary += f" {refused} waiting card{'s were' if refused != 1 else ' was'} closed."
        if under_way:
            n = len(under_way)
            summary += (f" {n} change{'s were' if n != 1 else ' was'} already under way and will finish: "
                        f"{', '.join(under_way[:3])}.")
        with self.lock:
            self.frozen_summary = summary
        if not already:
            svc.actions.add(None, "safety.stop", f"{who_words(by, 'Stop')}: {summary}"[:300],
                            f"Paused: {', '.join(self._titles(self.paused_by_stop)) or 'none'}\n"
                            f"Input helpers ended: {killed}\nPressed from: {by}", how=by_how(by))
        return summary

    def freeze_task(self, t):
        """Pause a task for Stop, also one that waits for your answer (Pause alone doesn't take those)."""
        if t.paused:
            return False
        if t.status in ("queued", "thinking", "running"):
            ok = t.pause()
            if ok:
                t.steps[-1]["text"] = "Paused by Stop."
            return ok
        if t.status == "needs_you":
            t.paused, t.paused_at = True, time.time()
            t._resume.clear()
            t.step("Paused by Stop.")
            return True
        return False

    def resume(self, by="you"):
        with self.lock:
            if not self.frozen:
                return {"ok": True, "resumed": 0, "summary": "Nothing was stopped."}
            ids, self.paused_by_stop = list(self.paused_by_stop), []
            self.frozen, self.frozen_at, self.frozen_summary = False, None, ""
        self._media("unfreeze")
        n = 0
        for tid in ids:
            t = self.svc.tasks.get(tid)
            if t and t.paused and not t.cancelled:
                t.resume()
                t.steps[-1]["text"] = "Resumed after Stop."
                n += 1
        summary = f"Resumed {n} task{'s' if n != 1 else ''}." if n else "Resumed. No task was waiting to carry on."
        self.svc.actions.add(None, "safety.resume", f"{who_words(by, 'Resume all')}: {summary}"[:300],
                             ", ".join(self._titles(ids)), how=by_how(by))
        return {"ok": True, "resumed": n, "summary": summary}

    def _media(self, how):
        """Voice, screen reading and the vision model: freeze() at Stop (recording ends, audio and screenshots are
        deleted, the vision server stops), unfreeze() at Resume. Returns what freeze said it did."""
        did = []
        for name in ("voice", "ocr", "vision"):
            part = getattr(self.svc, name, None)
            if part is None or not hasattr(part, how):
                continue
            try:
                r = getattr(part, how)()
                if isinstance(r, list):
                    did += [str(x) for x in r]
            except Exception:  # noqa: BLE001
                import traceback
                traceback.print_exc()
        return did

    def refuse(self, task, what):
        """A tool that acts was called while frozen."""
        with self.lock:
            self.refused += 1
        if task is not None:
            task.step(f"Stopped by you: {what} was not done.")
        self.svc.actions.add(task, "safety.refused", f"Not done because Svareon is stopped: {what}"[:300], "", how="Stop")
        return STOPPED

    def _titles(self, ids):
        return [self.svc.tasks[i].title[:60] for i in ids if i in self.svc.tasks]

    # ---- input helpers
    def track_input(self, pid):
        with self.lock:
            self.input_pids.add(pid)

    def kill_input(self):
        """End every input helper the AI started. Returns how many were running."""
        n = 0
        with self.lock:
            pids, self.input_pids = list(self.input_pids), set()
        for pid in pids:
            try:
                os.killpg(pid, signal.SIGTERM)
                n += 1
            except (ProcessLookupError, PermissionError):
                try:
                    os.kill(pid, signal.SIGTERM)
                    n += 1
                except (ProcessLookupError, PermissionError):
                    pass
        return n

    # ---- the acting light
    def acting(self, task, what, kind):
        return _Acting(self, task, what, kind)

    def acting_now(self):
        with self.lock:
            if self._acting:
                e = max(self._acting.values(), key=lambda x: x["t"])
                return {k: e[k] for k in ("task", "title", "what", "kind")}
            if self._last_acting and time.time() < self._last_acting[1]:
                e = self._last_acting[0]
                return {k: e[k] for k in ("task", "title", "what", "kind")}
        return None

    # ---- blocked attempts
    def blocked(self, task, kind, title, text, show_label="", show_text="", cmd=None, word=None, group=None, action_id=None,
                source=None, topic=None):
        """Keep one blocked attempt: a plain title, one sentence, and the raw text behind a Show link. A blocked command
        also keeps its exact line (cmd) and the word and group of your command rules it matched."""
        bid = uuid.uuid4().hex[:10]
        self.s.x("INSERT INTO blocked(id,ts,task_id,task_title,kind,title,text,show_label,show_text,cmd,cmd_word,cmd_group,action_id) "
                 "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (bid, time.time(), getattr(task, "id", "") or "", (getattr(task, "title", "") or "")[:120],
                  kind if kind in BLOCK_KINDS else "guard", title[:120], text[:600], show_label[:60], (show_text or "")[:4000],
                  (cmd or "")[:4000] or None, (word or "")[:40] or None, (group or "")[:20] or None, action_id or None))
        if source or topic:     # v0.7: where an injection-guard attempt came from, and what it aimed at
            self.s.x("UPDATE blocked SET source = ?, topic = ? WHERE id = ?", ((source or "")[:120], (topic or "")[:80], bid))
        return bid

    def blocked_get(self, bid):
        return self.s.q("SELECT * FROM blocked WHERE id = ?", (str(bid),), one=True)

    def mark_handled(self, bid, how):
        self.s.x("UPDATE blocked SET handled = ?, handled_ts = ? WHERE id = ?", (how, time.time(), str(bid)))

    def sandbox_action_ids(self, since=None):
        """Action log rows of commands the sandbox stopped (for "Reached outside its box")."""
        rows = self.s.q("SELECT action_id FROM blocked WHERE kind = 'sandbox' AND action_id IS NOT NULL" +
                        (" AND ts >= ?" if since else ""), ((since,) if since else ()))
        return {r["action_id"] for r in rows}

    def blocked_list(self, limit=50, since=None):
        rows = self.s.q("SELECT * FROM blocked" + (" WHERE ts >= ?" if since else "") + " ORDER BY ts DESC LIMIT ?",
                        ((since, limit) if since else (limit,)))
        return [{"id": r["id"], "ts": r["ts"], "time": time.strftime("%H:%M", time.localtime(r["ts"])),
                 "day": time.strftime("%a %d %b", time.localtime(r["ts"])), "title": r["title"], "text": r["text"],
                 "task": r["task_title"] or "", "task_id": r["task_id"] or "", "kind": r["kind"],
                 "show_label": r["show_label"] or "", "show_text": r["show_text"] or "",
                 "cmd": r.get("cmd") or "", "word": r.get("cmd_word") or "", "group": r.get("cmd_group") or "",
                 "handled": r.get("handled") or "", "handled_label": HANDLED_WORDS.get(r.get("handled") or "", ""),
                 "handled_time": time.strftime("%H:%M", time.localtime(r["handled_ts"])) if r.get("handled_ts") else "",
                 "source": r.get("source") or "", "topic": r.get("topic") or ""}
                for r in rows]

    @staticmethod
    def midnight():
        lt = time.localtime()
        return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))

    def blocked_today(self):
        r = self.s.q("SELECT COUNT(*) AS n FROM blocked WHERE ts >= ?", (self.midnight(),), one=True)
        return int(r["n"]) if r else 0

    def prune(self, days=90):
        self.s.x("DELETE FROM blocked WHERE ts < ?", (time.time() - max(1, int(days)) * 86400,))

    def state(self):
        seal = dict(self.svc.actions.seal_state)
        with self.lock:
            return {"frozen": self.frozen, "frozen_at": self.frozen_at, "frozen_summary": self.frozen_summary,
                    "acting": self.acting_now(), "blocked_today": self.blocked_today(),
                    "guard_on": True, "sandbox_on": bool(self.svc.store.setting("sandbox", True)) and self._sandbox_ok(),
                    "seal": seal, "paused_by_stop": list(self.paused_by_stop)}

    @staticmethod
    def _sandbox_ok():
        try:
            import sandbox
            return sandbox.available()
        except Exception:  # noqa: BLE001
            return False


class _Acting:
    def __init__(self, safety, task, what, kind):
        self.sf, self.key = safety, uuid.uuid4().hex[:8]
        self.entry = {"task": getattr(task, "id", "") or "", "title": (getattr(task, "title", "") or "")[:120],
                      "what": what[:80], "kind": kind if kind in ("input", "settings", "screen", "mail") else "settings",
                      "t": time.time()}

    def __enter__(self):
        with self.sf.lock:
            self.sf._acting[self.key] = self.entry
        return self

    def __exit__(self, *exc):
        with self.sf.lock:
            self.sf._acting.pop(self.key, None)
            if not self.sf.frozen:
                self.sf._last_acting = (self.entry, time.time() + LINGER)
        return False
