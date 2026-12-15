"""The built-in Markdown editor's service side (v0.8, Alex's pick over Ghostwriter).

The editor itself is a window of the desk program (taskdesk/MarkdownEditor.qml): no new program and no new packages.
This module gives it what QML can't do safely on its own:

  * a queue of files to open: from Files and xdg-open (/opt/aios/bin/svareon-markdown, the .md default app), the
    Memory app and the Home ring (your own clicks), and the AI's open_in_editor tool (after the usual file-read card)
  * reading and saving a file for you, exactly as typed (line endings, a byte-order mark and the last newline are kept)
  * a recovery copy every 30 seconds while a file has unsaved edits, offered when it is opened again
  * which files are open with unsaved edits, so an AI save to one of them is refused until you save or close it

Places the editor never opens or saves, for you or for the AI: Svareon's protected settings (system prompt, profile,
policies, settings, permissions and the guard's own store), the service's own data and keys, start-up files, and the
mail and key folders the AI's file tools are blocked from. Those are changed only in Settings. An AI ask to open one is
refused and kept on the Safety page like any other try (secflow.protect_refused).

The AI's open_in_editor only shows a file to you; it can't type into the editor or save. Opening counts as reading the
file, so it follows the same folder rules, policies and Asks-first card as read_file.

Licensed under the Apache License, Version 2.0. See LICENSE.
"""
import hashlib
import json
import os
import threading
import time

TEXT_EXT = (".md", ".markdown", ".mdown", ".mkd", ".txt")
MAX_BYTES = 8 * 1024 * 1024          # the API's own body limit; the editor pauses the preview over 2 MB itself
PREVIEW_PAUSE = 2 * 1024 * 1024
QUEUE_KEEP = 60                      # seconds an open request waits for the desk
DIRTY_TTL = 90                       # the desk says a file has unsaved edits at least every 20 seconds
UNSAVED_WORDS = ("Not saved: {name} is open in the Markdown editor with changes the user hasn't saved. Their unsaved "
                 "text wins: ask them to save or close it first, then try again.")


class EditorError(ValueError):
    pass


def _bom_eol(raw):
    bom = raw.startswith(b"\xef\xbb\xbf")
    body = raw[3:] if bom else raw
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        raise EditorError("That file isn't plain UTF-8 text, so the editor won't open it (saving could change it).")
    crlf = text.count("\r\n")
    lone_cr = text.count("\r") - crlf
    lf = text.count("\n") - crlf
    if lone_cr:
        raise EditorError("That file uses old Mac line endings (CR only), which the editor can't keep exactly.")
    eol = "crlf" if crlf and not lf else "lf" if not crlf else "mixed"
    return bom, eol, text


class Editor:
    def __init__(self, svc, home, data_dir):
        self.svc = svc
        self.home = home.rstrip("/") or "/"
        self.data_dir = data_dir          # a function, like the service's own data_dir()
        self.lock = threading.Lock()
        self.queue = []                   # [{"seq", "path", "by", "task", "t", "note"}]
        self.seq = 0
        self.dirty = {}                   # real path -> last time the desk said it has unsaved edits
        self.open_files = {}              # real path -> last time the desk said it is open

    # ---------------------------------------------------------------- where a path may be
    def norm(self, path):
        path = str(path or "").strip()
        if not path:
            raise EditorError("Which file?")
        if path.startswith("file://"):
            from urllib.parse import unquote, urlsplit
            path = unquote(urlsplit(path).path)
        return os.path.realpath(os.path.join(self.home, os.path.expanduser(path)))

    def refused_place(self, p, saving=False):
        """Words for a place the editor never opens or saves, else ''. Svareon's own system files (the manual in
        /opt/aios/docs) may be opened to read, never saved."""
        pr = getattr(self.svc, "protect", None)
        if pr is not None:
            w = pr.place_of(p, holds=False, system=saving)
            if w:
                return w
        b = getattr(self.svc, "broker", None)
        if b is not None and b.blocked("file.read", p):
            return "a protected folder (keys, mail or the AI service's own data)"
        return ""

    def check(self, path, must_exist=True, saving=False):
        p = self.norm(path)
        w = self.refused_place(p, saving)
        if w:
            raise EditorError(f"The editor can't {'save to' if saving else 'open'} {w}. "
                              + ("Those are changed only in Settings." if w != "Svareon's own system files" else
                                 "They come with the system. Use Save as to keep your own copy."))
        if must_exist:
            if not os.path.isfile(p):
                raise EditorError("That file isn't there any more." if not os.path.exists(p) else "That isn't a file.")
        else:
            d = os.path.dirname(p)
            if not os.path.isdir(d):
                raise EditorError("That folder isn't there.")
            if os.path.isdir(p):
                raise EditorError("That's a folder. Give the file a name.")
        return p

    def note_file(self, note_id):
        """A memory note's file, from its id (the Home ring and the Memory app)."""
        mem, notes = getattr(self.svc, "memory", None), getattr(self.svc, "notes", None)
        if mem is None or notes is None:
            raise EditorError("Memory isn't ready yet.")
        for r in mem.all():
            if str(r.get("id")) == str(note_id) or r.get("file") == str(note_id) or (r.get("file") or "")[:-3] == str(note_id):
                if r.get("file"):
                    return os.path.join(notes.dir, r["file"])
                raise EditorError("That note has no file yet. Open Memory once so it gets one.")
        raise EditorError("That note isn't in Memory any more.")

    def is_note(self, p):
        notes = getattr(self.svc, "notes", None)
        if notes is None:
            return False
        d = os.path.realpath(notes.dir)
        return p.startswith(d.rstrip("/") + "/") and p.endswith(".md")

    # ---------------------------------------------------------------- the open queue
    def request(self, path, by="you", task=""):
        """Ask the desk to open a file in a new editor window ('' path: a blank page). Returns the queue entry."""
        p = self.check(path) if path else ""
        if p and not p.lower().endswith(TEXT_EXT):
            raise EditorError("The Markdown editor opens .md and .txt files.")
        with self.lock:
            self.seq += 1
            e = {"seq": self.seq, "path": p, "by": by if by in ("you", "ai") else "you", "task": str(task or "")[:20],
                 "t": time.time(), "note": self.is_note(p) if p else False}
            self.queue.append(e)
            cut = time.time() - QUEUE_KEEP
            self.queue = [x for x in self.queue if x["t"] >= cut][-20:]
        return e

    def public(self):
        """For /api/state: the open requests (the desk opens each seq once) and, for each open file, its time on disk."""
        now = time.time()
        with self.lock:
            q = [dict(x) for x in self.queue if x["t"] >= now - QUEUE_KEEP]
            files = {}
            for p, seen in list(self.open_files.items()):
                if seen < now - DIRTY_TTL:
                    self.open_files.pop(p, None)
                    continue
                try:
                    files[p] = os.stat(p).st_mtime
                except OSError:
                    files[p] = 0
        return {"queue": q, "seq": self.seq, "files": files}

    # ---------------------------------------------------------------- read, save, recover
    def read(self, path):
        p = self.check(path)
        size = os.path.getsize(p)
        if size > MAX_BYTES:
            raise EditorError(f"That file is {size // (1024 * 1024)} MB. The editor opens files up to 8 MB.")
        with open(p, "rb") as f:
            raw = f.read()
        bom, eol, text = _bom_eol(raw)
        st = os.stat(p)
        out = {"path": p, "name": os.path.basename(p), "text": text.replace("\r\n", "\n") if eol == "crlf" else text,
               "eol": eol, "bom": bom, "mtime": st.st_mtime, "size": size, "preview_paused": size > PREVIEW_PAUSE,
               "note": self.is_note(p), "writable": os.access(p, os.W_OK)}
        rec = self.recovery(p)
        if rec and rec.get("text") != out["text"] and rec.get("t", 0) > st.st_mtime - 1:
            out["recovery"] = {"t": rec["t"], "text": rec["text"]}
        return out

    def save(self, path, text, eol="lf", bom=False, mtime=None, force=False, new=False):
        """Your save (Ctrl+S, Save as). Refuses a protected place, and a file changed on disk since you opened it unless
        force (the editor asks first). Returns the new mtime."""
        p = self.check(path, must_exist=not new, saving=True)
        if new and os.path.exists(p) and not force:
            raise EditorError("A file with that name is already there. Pick another name, or replace it.")
        if not p.lower().endswith(TEXT_EXT):
            raise EditorError("Give the file a name ending in .md or .txt.")
        text = str(text if text is not None else "")
        if eol == "crlf":
            text = text.replace("\r\n", "\n").replace("\n", "\r\n")
        data = (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")
        if len(data) > MAX_BYTES:
            raise EditorError("That's more than 8 MB, too big to save from the editor.")
        if not force and mtime and os.path.exists(p):
            try:
                moved = abs(os.stat(p).st_mtime - float(mtime)) > 0.0005
            except (TypeError, ValueError):
                moved = False
            if moved:
                raise EditorError("changed")
        tmp = p + ".svareon-save"
        try:
            with open(tmp, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            if os.path.exists(p):
                try:
                    os.chmod(tmp, os.stat(p).st_mode & 0o7777)
                except OSError:
                    pass
            os.replace(tmp, p)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        self.clear_recovery(p)
        with self.lock:
            self.dirty.pop(p, None)
        log = getattr(self.svc, "actions", None)
        if log is not None:       # the Action log, as yours
            log.add(None, "editor.save", f"Saved {p.replace(self.home, '~', 1)} in the Markdown editor", "",
                    how="you (Markdown editor)")
        if self.is_note(p) and getattr(self.svc, "memory", None) is not None:
            try:
                self.svc.memory.sync()      # note search finds the new words at once
            except Exception:  # noqa: BLE001
                pass
        return os.stat(p).st_mtime

    def _rec_path(self, p):
        d = os.path.join(self.data_dir(), "editor-recovery")
        os.makedirs(d, mode=0o700, exist_ok=True)
        return os.path.join(d, hashlib.sha256(p.encode()).hexdigest()[:24] + ".json")

    def keep_recovery(self, path, text):
        p = self.check(path, must_exist=False, saving=True)
        text = str(text or "")
        if len(text.encode()) > MAX_BYTES:
            return False
        rp = self._rec_path(p)
        with open(rp + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"path": p, "t": time.time(), "text": text}, f)
        os.replace(rp + ".tmp", rp)
        return True

    def recovery(self, p):
        try:
            with open(self._rec_path(p), encoding="utf-8") as f:
                r = json.load(f)
            return r if r.get("path") == p else None
        except (OSError, ValueError):
            return None

    def clear_recovery(self, p):
        try:
            os.remove(self._rec_path(p))
        except OSError:
            pass

    # ---------------------------------------------------------------- open and unsaved files
    def set_state(self, path, is_open=True, dirty=False):
        p = self.norm(path)
        with self.lock:
            if is_open:
                self.open_files[p] = time.time()
            else:
                self.open_files.pop(p, None)
            if is_open and dirty:
                self.dirty[p] = time.time()
            else:
                self.dirty.pop(p, None)

    def unsaved(self, path):
        """True while the desk says this file is open with unsaved edits (an AI save to it is refused)."""
        try:
            p = os.path.realpath(path)
        except (TypeError, ValueError):
            return False
        with self.lock:
            t = self.dirty.get(p)
            if t and t < time.time() - DIRTY_TTL:
                self.dirty.pop(p, None)
                t = None
        return bool(t)

    def unsaved_words(self, path):
        return UNSAVED_WORDS.format(name=os.path.basename(str(path)))

    # ---------------------------------------------------------------- the API (desk and launcher only, with the key)
    def handle(self, method, p, body, one):
        if p == "/api/editor" and method == "GET":
            return 200, self.public()
        if p == "/api/editor/file" and method == "GET":
            return 200, self.read(one("path", ""))
        if method != "POST":
            return None
        b = body() or {}
        if p == "/api/editor/open":
            path = self.note_file(b["note"]) if b.get("note") not in (None, "") else str(b.get("path") or "")
            return 200, {"ok": True, **self.request(path, by="you")}
        if p == "/api/editor/save":
            try:
                mt = self.save(str(b.get("path") or ""), b.get("text", ""), eol=str(b.get("eol") or "lf"), bom=bool(b.get("bom")),
                               mtime=b.get("mtime"), force=bool(b.get("force")), new=bool(b.get("new")))
            except EditorError as e:
                if str(e) == "changed":
                    return 409, {"error": "This file changed on disk since you opened it.", "changed": True}
                raise
            return 200, {"ok": True, "mtime": mt, "path": self.norm(b.get("path"))}
        if p == "/api/editor/recover":
            path = str(b.get("path") or "")
            if b.get("clear"):
                self.clear_recovery(self.norm(path))
                return 200, {"ok": True}
            return 200, {"ok": self.keep_recovery(path, b.get("text", ""))}
        if p == "/api/editor/state":
            self.set_state(str(b.get("path") or ""), bool(b.get("open", True)), bool(b.get("dirty")))
            return 200, {"ok": True}
        return None


# ---------------------------------------------------------------- the AI's tool
TOOL_DESC = ("Open a Markdown or text file (.md, .txt) in Svareon's Markdown editor so the user can see it. It only "
             "shows the file to the user: it doesn't read it for you, can't type into the editor and can't save. Needs "
             "the user's OK, like reading a file. Never for Svareon's settings, prompt, profile or policies: those are "
             "changed only by the user in Settings.")


def tool_open(agent, task, args, norm, refused):
    """open_in_editor: counts as reading the file (folder rules, policies, the Asks-first card), then asks the desk to
    open it. norm: the broker's path rule; refused: the words a refused step gives the model."""
    import secflow
    svc = agent.svc
    ed = svc.editor
    raw = str(args.get("path") or "").strip()
    if not raw:
        return "Error: give the path of the file to open."
    path = norm(raw)
    w = ed.refused_place(path)
    if w:
        hit = {"area": w, "what": f"open_in_editor({json.dumps({'path': raw})[:300]})", "kind": "read"}
        return secflow.protect_refused(agent, task, "open_in_editor", hit)
    if not os.path.isfile(path):
        return "Error: there is no file at " + path.replace(ed.home, "~", 1) + "."
    if not path.lower().endswith(TEXT_EXT):
        return "Error: the Markdown editor opens .md and .txt files only."
    r = secflow.file_check(agent, task, path)          # your policies on that folder
    if r:
        return r
    b = svc.broker
    task.folders.add(os.path.dirname(path))
    if path in task.read_ok and not b.blocked("file.read", path):
        task._asked, task._how = False, "your OK earlier in this task"
        b.s.log(task.id, "file.read", path, "allowed: already allowed in this task")
    else:
        task.step(f"Asking to open {path.replace(ed.home, '~', 1)} in the Markdown editor")
        if not b.ask(task, "file.read", path, "The AI wants to open this file in the Markdown editor, for you to see."):
            return refused(task)
    task.read_ok.add(path)
    try:
        ed.request(path, by="ai", task=task.id)
    except EditorError as e:
        return "Error: " + str(e)
    task.step(f"Opened {path.replace(ed.home, '~', 1)} in the Markdown editor for you")
    svc.actions.add(task, "file.read", f"Opened {path} in the Markdown editor", "", asked=task._asked)
    return (f"Opened {os.path.basename(path)} in the Markdown editor on the user's screen. You did not read its text; "
            "use read_file if you need it. To change it, use write_file or edit_file, which ask the user first.")
