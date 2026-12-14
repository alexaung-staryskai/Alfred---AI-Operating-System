#!/usr/bin/env python3
"""Svareon Writer helper (v0.6): drives LibreOffice Writer from the inside, through LibreOffice's own scripting
interface (UNO), never the mouse or the keyboard. aiosd starts it (aiosd/writer.py) and talks to it in JSON lines on
stdin and stdout, one request and one answer per line. It runs with the Python that has the uno module (python3 on
Svareon; AIOS_UNO_PYTHON elsewhere), so aiosd itself never loads LibreOffice code.

Requests ({"op": ...}) and what they do:
  start                    connect to Writer, starting it with a private pipe if it isn't listening yet
  new                      a new, blank Writer document in its own window; your key presses in it are noticed
  para  {style}            start a new paragraph: h1, h2, meta or p (Heading 1, Heading 2, Subtitle, Text Body)
  type  {text}             add text at the end of the document, as the AI writes it
  save  {path}             save the new document as .odt, or .docx when the name ends so (never over a file that is already there)
  read                     the document in the window in front: title, file, text, words, and other Writer windows
  insert_top {title, lines}  put a short summary at the top of the front document, as one step Ctrl+Z takes out
  close                    close the document this helper made, without saving
Every answer has "ok", and "typed": true once you pressed a key in the AI's document since the last answer.
"""
import json
import os
import subprocess
import sys
import time

try:
    import uno
    import unohelper
    from com.sun.star.awt import XKeyHandler
    from com.sun.star.beans import PropertyValue
except ImportError:     # this Python has no uno module
    uno = None

PIPE = os.environ.get("AIOS_WRITER_PIPE", "aios-writer")
STYLES = {"h1": "Heading 1", "h2": "Heading 2", "meta": "Subtitle", "p": "Text Body"}
state = {"doc": None, "typed": False, "cursor": None, "first": True, "key": None}


def prop(name, value):
    p = PropertyValue()
    p.Name, p.Value = name, value
    return p


if uno:
    class Keys(unohelper.Base, XKeyHandler):
        """Notices a key you press in the AI's document, so the AI pauses for you."""
        def keyPressed(self, e):
            state["typed"] = True
            return False            # the key still goes to Writer

        def keyReleased(self, e):
            return False

        def disposing(self, e):
            pass


def connect(wait):
    local = uno.getComponentContext()
    resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
    url = f"uno:pipe,name={PIPE};urp;StarOffice.ComponentContext"
    end = time.time() + wait
    while True:
        try:
            ctx = resolver.resolve(url)
            return ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
        except Exception:
            if time.time() > end:
                raise
            time.sleep(0.4)


DESKTOP = [None]


def desktop():
    if DESKTOP[0] is None:
        raise RuntimeError("Writer isn't connected yet")
    return DESKTOP[0]


def _lo_running():
    try:
        return subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", "soffice.bin"], stdout=subprocess.DEVNULL).returncode == 0
    except OSError:
        return False


def op_start(r):
    """Connect to LibreOffice. launch false (reading): never opens Writer; when LibreOffice runs without our pipe it is
    asked to open the pipe, which opens no window."""
    t0 = time.time()
    try:
        DESKTOP[0] = connect(0.5)
        return {"ok": True, "started": False, "running": True, "secs": round(time.time() - t0, 1)}
    except Exception:
        pass
    if r.get("launch") is False:
        if not _lo_running():
            return {"ok": True, "started": False, "running": False}
        subprocess.Popen([os.environ.get("AIOS_SOFFICE", "soffice"), f"--accept=pipe,name={PIPE};urp;"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        DESKTOP[0] = connect(10)
        return {"ok": True, "started": False, "running": True, "secs": round(time.time() - t0, 1)}
    # Not listening yet: ask LibreOffice to open the pipe. If Writer is already open this reaches the running copy.
    cmd = [os.environ.get("AIOS_SOFFICE", "soffice"), "--writer", "--norestore", "--nologo",
           f"--accept=pipe,name={PIPE};urp;"] + os.environ.get("AIOS_SOFFICE_ARGS", "").split()
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    DESKTOP[0] = connect(float(os.environ.get("AIOS_WRITER_WAIT", "40")))
    return {"ok": True, "started": True, "running": True, "secs": round(time.time() - t0, 1)}


def op_new(r):
    doc = desktop().loadComponentFromURL("private:factory/swriter", "_blank", 0, ())
    state.update(doc=doc, typed=False, first=True)
    cur = doc.Text.createTextCursor()
    cur.gotoEnd(False)
    state["cursor"] = cur
    try:
        k = Keys()
        doc.CurrentController.addKeyHandler(k)
        state["key"] = k
    except Exception:
        pass        # no window (headless): there are no key presses to notice
    return {"ok": True}


def _doc():
    if state["doc"] is None:
        raise RuntimeError("no document yet")
    return state["doc"]


def op_para(r):
    doc = _doc()
    cur = state["cursor"]
    cur.gotoEnd(False)
    if not state["first"]:
        doc.Text.insertControlCharacter(cur, 0, False)      # PARAGRAPH_BREAK
    state["first"] = False
    cur.gotoEnd(False)
    try:
        cur.ParaStyleName = STYLES.get(r.get("style"), "Text Body")
    except Exception:
        pass
    return {"ok": True}


def op_type(r):
    doc = _doc()
    cur = state["cursor"]
    cur.gotoEnd(False)
    doc.Text.insertString(cur, str(r.get("text", "")), False)
    return {"ok": True}


def op_save(r):
    doc = _doc()
    path = os.path.abspath(r["path"])
    if os.path.exists(path):
        return {"ok": False, "error": "a file with that name is already there"}
    # v0.7: the file is the type its name says: a Word file (.docx) is saved by Writer's own Word filter
    filt = {".docx": "MS Word 2007 XML", ".doc": "MS Word 97"}.get(os.path.splitext(path)[1].lower(), "writer8")
    doc.storeAsURL(uno.systemPathToFileUrl(path), (prop("FilterName", filt), prop("Overwrite", False)))
    return {"ok": True, "path": path}


def _text_docs():
    out = []
    comps = desktop().Components.createEnumeration()
    while comps.hasMoreElements():
        c = comps.nextElement()
        try:
            if c.supportsService("com.sun.star.text.TextDocument"):
                out.append(c)
        except Exception:
            pass
    return out


def _name(c):
    url = c.getURL()
    if url:
        return os.path.basename(uno.fileUrlToSystemPath(url))
    try:
        return c.Title or "Untitled"
    except Exception:
        return "Untitled"


def _front():
    cur = desktop().CurrentComponent
    docs = _text_docs()
    try:
        if cur is not None and cur.supportsService("com.sun.star.text.TextDocument"):
            return cur, docs
    except Exception:
        pass
    return (docs[0] if docs else None), docs


def op_read(r):
    front, docs = _front()
    if front is None:
        return {"ok": True, "open": False, "others": []}
    text = front.Text.getString()
    url = front.getURL()
    pages = 0
    try:
        pages = int(front.CurrentController.PageCount)
    except Exception:
        pass
    return {"ok": True, "open": True, "name": _name(front), "path": uno.fileUrlToSystemPath(url) if url else "",
            "text": text[:200000], "words": len(text.split()), "pages": pages,
            "others": [_name(c) for c in docs if c != front][:8]}


def op_insert_top(r):
    front, _ = _front()
    if front is None:
        return {"ok": False, "error": "no Writer document is open"}
    if r.get("name") and _name(front) != r["name"]:
        return {"ok": False, "error": f"the document in front is {_name(front)}, not {r['name']}"}
    um = front.UndoManager
    um.enterUndoContext("Insert AI summary")
    try:
        t = front.Text
        cur = t.createTextCursor()
        cur.gotoStart(False)
        items = [("h2", r.get("title") or "Summary")] + [("p", "• " + x) for x in r.get("lines", [])]
        for style, line in items:
            t.insertString(cur, line, False)
            t.insertControlCharacter(cur, 0, False)
        # style the lines just written: step back over them from the start
        para = t.createEnumeration()
        for style, _ in items:
            if not para.hasMoreElements():
                break
            p = para.nextElement()
            try:
                p.ParaStyleName = STYLES[style]
            except Exception:
                pass
    finally:
        um.leaveUndoContext()
    return {"ok": True, "name": _name(front)}


def op_close(r):
    # v0.6 (D-6): with a path, close only the window showing that saved file, never whatever draft came last
    doc = state["doc"]
    if r.get("path"):
        want = uno.systemPathToFileUrl(os.path.abspath(r["path"]))
        doc = next((d for d in _text_docs() if getattr(d, "URL", "") == want), None)
        if doc is None:
            return {"ok": True, "closed": False}
    if doc is not None:
        try:
            doc.setModified(False)
            doc.close(True)
        except Exception:
            try:
                doc.dispose()
            except Exception:
                pass
    if doc is state["doc"]:
        state.update(doc=None, cursor=None)
    return {"ok": True, "closed": doc is not None}


OPS = {"start": op_start, "new": op_new, "para": op_para, "type": op_type, "save": op_save, "read": op_read,
       "insert_top": op_insert_top, "close": op_close}


def main():
    if uno is None:
        print(json.dumps({"ok": False, "error": "LibreOffice's Python bridge (python3-uno) isn't installed"}), flush=True)
        return 1
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
            a = OPS[r["op"]](r)
        except Exception as e:      # noqa: BLE001 - every failure goes back as words
            a = {"ok": False, "error": str(e)[:300] or e.__class__.__name__}
        a["typed"], state["typed"] = state["typed"], False
        print(json.dumps(a), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
