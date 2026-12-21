#!/usr/bin/env python3
"""v0.8.2 safety hardening on the desk and in the command sandbox (tests/run-ui082-test.sh).

  ui082_test.py --phase static|unit|sandbox|qml --src DIR [--base URL --home DIR --token-file F --hits-port N --out DIR]

static   the files: every Markdown answer goes through the shared card text filter (mdsafe.js) and no local copy of it
         is left; every styled-text name or title goes through the shared escape (esc.js); on the pages that show
         names and answers, text from outside is plain text; the sandbox always has a network of its own.
unit     mdsafe.js and esc.js with Qt (offscreen): many picture shapes (inline, by reference, nested brackets,
         backslashes, code that isn't code) drawn as Markdown against a local stand-in server make no request, while
         the same text drawn unfiltered does (so the stand-in does see requests); an escaped name with a picture tag
         makes none either. sandbox.py and netbox.py: the argument lists, and network-on boxes refuse to run without
         pasta or when pasta fails.
sandbox  a real box (bubblewrap + pasta) with network on: it starts, has a network of its own, and can't connect to
         a port listening on this computer's 127.0.0.1, as root and as an unprivileged user; a test port forward
         reaches only its own port.
qml      the real desk against the service: an answer, an MCP tool and a skill named with picture tags, drawn on the
         task window, the old task panel, Tools and Skills (Default and Aurora), make no request.
Prints "RESULT n/m passed" and exits non-zero when anything fails.

Licensed under the Apache License, Version 2.0.
"""
import argparse
import base64
import http.server
import html
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--phase", required=True, choices=("static", "unit", "sandbox", "qml"))
ap.add_argument("--src", default="/opt/aios")
ap.add_argument("--base", default="")
ap.add_argument("--home", default="")
ap.add_argument("--token-file", default="")
ap.add_argument("--hits-port", type=int, default=10250)
ap.add_argument("--out", default="")
a = ap.parse_args()
SRC = a.src
TD = os.path.join(SRC, "taskdesk")
QML = "/usr/lib/qt6/bin/qml"
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
res = []


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:500]}" if detail and not ok else ""), flush=True)


def read(rel):
    return open(os.path.join(SRC, rel), encoding="utf-8").read()


# ---------------------------------------------------------------- a stand-in web server that counts requests
class Hits:
    def __init__(self, port):
        self.paths = []
        hits = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.paths.append(self.path)
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *x):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def take(self):
        p, self.paths = self.paths, []
        return p

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def payloads(base):
    """Picture shapes that Qt's Markdown would load. Each one names its own path."""
    u = lambda n: f"{base}/{n}"        # noqa: E731
    return [
        f"a ![x]({u('inline')})",
        f"a ![x][r]\n\n[r]: {u('reference')}",
        f"a ![x][]\n\n[x]: {u('collapsed')}",
        f"a ![x]\n\n[x]: {u('shortcut')}",
        f"a \\\\![x][r]\n\n[r]: {u('backslash-ref')}",
        f"a [![x](u)]({u('nested-link')})",
        f"a ![x [y] z]({u('nested-brackets')})",
        f"a ![x [y [z]] w]({u('nested-twice')})",
        f"[a ![b]({u('in-link-words')}) c](http://x)",
        f"a \\\\<img src=\"{u('backslash-html')}\">",
        f"a \\`![x]({u('escaped-tick')}) `",
        f"a `x\ny` ![i]({u('multiline-code')}) `z`",
        f"```a`b\n<img src=\"{u('fence-info')}\">\n```",
        f"- item\n  ```\n![i]({u('list-fence')})\n```",
        f"- a\n  ```\nz\n```\ncode\n```\n![img]({u('list-fence-2')})\n```",
        f"  ```\nx\n```\n![i]({u('indented-fence')})",
        f"<!-- c --><img src=\"{u('comment')}\">",
        f"x\n\n<p><img src=\"{u('html-block')}\"></p>",
        f"![a](<{u('angle')}>)",
        f"> ![q]({u('quote')})",
        f"| a | b |\n|---|---|\n| ![t]({u('table')}) | x |",
    ]


def run_qml(code, timeout=60):
    d = tempfile.mkdtemp(prefix="ui082-qml-")
    p = os.path.join(d, "h.qml")
    with open(p, "w") as f:
        f.write(code)
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QML_XHR_ALLOW_FILE_READ="1", XDG_RUNTIME_DIR=os.environ.get("XDG_RUNTIME_DIR") or "/tmp")
    try:
        r = subprocess.run([QML, p], env=env, capture_output=True, text=True, timeout=timeout)
        return r.stdout + r.stderr
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ====================================================================== static
def blocks_with(s, needle):
    """The QML element blocks (from the line of `Type {` to its closing brace) that hold `needle` as their own."""
    out = []
    for m in re.finditer(re.escape(needle), s):
        depth, i = 0, m.start()
        while i > 0:
            i -= 1
            if s[i] == "}":
                depth += 1
            elif s[i] == "{":
                if depth == 0:
                    break
                depth -= 1
        j, depth = i + 1, 1
        while j < len(s) and depth:
            depth += {"{": 1, "}": -1}.get(s[j], 0)
            j += 1
        out.append((s.count("\n", 0, i) + 1, s[i:j]))
    return out


def text_binding(blk):
    """The element's own `text:` binding (up to the next property line of the same element)."""
    m = re.search(r"(?:^|[\s;{])text:\s*", blk)
    if not m:
        return ""
    rest, out, depth = blk[m.end():], [], 0
    for line in rest.split("\n"):
        if out and depth == 0 and re.match(r"\s*([\w.]+\s*:|[A-Z]\w*\s*\{|function |on[A-Z]\w*:|\})", line):
            break
        out.append(line)
        depth += line.count("(") - line.count(")") + line.count("{") - line.count("}") + line.count("[") - line.count("]")
        if depth <= 0 and not re.search(r"(\+|\?|:|\|\||&&|\()\s*$", line):
            nxt = rest.split("\n")[len(out)] if len(out) < len(rest.split("\n")) else ""
            if not re.match(r"\s*(\+|\?|:|\|\||&&|\.)", nxt):
                break
    return "\n".join(out)


DATA = re.compile(r"modelData|\.(name|title|description|label|task|who|text|summary|why_not|deep_link|how|words|from|to|act|cmd|"
                  r"word|group_name|show_label|frozen_summary)\b|\bst\[|\bparts\[|madeBy|nextRunsText|kindLabel")
# Pages that show names, titles, answers or other text from outside the desk: every Text there whose text changes
# is plain text (Qt's default, AutoText, would read tags in it and load pictures from web addresses).
PLAIN_PAGES = ("TaskCard.qml", "TaskDetails.qml", "TaskWindow.qml", "TaskRow.qml", "TaskUsed.qml", "TaskUses.qml", "PlanSteps.qml",
               "SavedPlans.qml", "WriterPanel.qml", "HistoryPage.qml", "ToolsPage.qml", "SkillsPage.qml", "SkillsPanel.qml",
               "SkillWizard.qml", "RoutinesPage.qml", "ApprovalCard.qml", "AccessCard.qml", "InputCard.qml", "MailPage.qml",
               "FilesPage.qml", "MemoryPage.qml", "CalendarPage.qml", "ActionLogPage.qml", "LessonsPage.qml", "ConnServicePage.qml")
OUTSIDE = re.compile(r"\.title|\.name\b|noticeLine|\.what\b|\.who\b|\.words\b|\.line\b|\.text\b|\.why\b|\.detail\b|"
                     r"\.description|\.prompt|\.output|\.summary|\.sub\b|\.meta\b|\.label\b")
# Reviewed: text the service writes itself (model names, load steps, safety lines) or that only Settings shows.
REVIEWED = [("DeskDeck.qml", "parent.text"), ("DeskHome.qml", "hm.safetyLine"), ("DeskHome.qml", "hm.cview"),
            ("DeskPage.qml", "!desk.ip"), ("SettingsPage.qml", ""), ("main.qml", "topbar.compactNeed"),
            ("main.qml", "loadPop."), ("main.qml", "modelData.label"), ("main.qml", "modelData.detail"), ("main.qml", "ocrPop.busy")]
LOCAL_ESC = {"ApprovalCard.qml": "ac.esc(", "SafetyPage.qml": "sf.escH(", "MemoryPage.qml": "mp.esc("}


def phase_static():
    qmls = sorted(f for f in os.listdir(TD) if f.endswith(".qml"))
    src = {f: open(os.path.join(TD, f), encoding="utf-8").read() for f in qmls}
    # S1: the card text filter
    md_bad = []
    for f, s in src.items():
        for needle in ("TextEdit.MarkdownText", "Text.MarkdownText"):
            for ln, blk in blocks_with(s, needle):
                if "MdSafe.safe(" not in text_binding(blk) and not re.search(r"\.text = MdSafe\.safe\(", blk):
                    md_bad.append(f"{f}:{ln}")
    check("Every Markdown text on the desk is drawn through MdSafe.safe() (card text filter)", not md_bad, md_bad)
    switch = [f for f, s in src.items() if f != "SafeAnswer.qml" and re.search(r"textFormat:[^\n]*\?[^\n]*MarkdownText", s)]
    check("No answer switches between plain and Markdown in a binding (SafeAnswer.qml does it in order)", not switch, switch)
    sa = src.get("SafeAnswer.qml", "")
    plain_first = re.search(r"if \(plainStyle\) \{\s*sa\.textFormat = TextEdit\.PlainText\s*sa\.text = s\s*\}", sa)
    md_last = re.search(r"else \{\s*sa\.text = MdSafe\.safe\(s, linkColor\)\s*sa\.textFormat = TextEdit\.MarkdownText\s*\}", sa)
    check("SafeAnswer.qml: plain format before raw text; filtered text before Markdown format", plain_first and md_last)
    check("No local md() copies are left in TaskCard.qml and TaskDetails.qml",
          not re.search(r"function md\(", src["TaskCard.qml"] + src["TaskDetails.qml"]))
    check("TaskCard.qml and TaskDetails.qml draw answers with SafeAnswer", "SafeAnswer {" in src["TaskCard.qml"]
          and "component Answer: SafeAnswer" in src["TaskDetails.qml"])
    # S6: the shared escape
    esc = read("taskdesk/esc.js")
    check("esc.js is a .pragma library with the Apache-2.0 line and escapes & < > \" '",
          ".pragma library" in esc and "Apache License, Version 2.0" in esc and all(x in esc for x in ("&amp;", "&lt;", "&gt;", "&quot;", "&#39;")))
    no_esc, local_chain = [], []
    for f, s in src.items():
        for needle in ("Text.StyledText", "Text.RichText"):
            for ln, blk in blocks_with(s, needle):
                tb = text_binding(blk)
                code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', tb)
                if DATA.search(code) and not ("Esc.esc(" in tb or (f in LOCAL_ESC and LOCAL_ESC[f] in tb)):
                    no_esc.append(f"{f}:{ln}")
                if re.search(r"replace\(/</g", tb):
                    local_chain.append(f"{f}:{ln}")
    check("Every styled-text binding that joins a name, title or other outside text calls esc(", not no_esc, no_esc)
    check("No styled-text binding escapes with a local replace() chain (one shared esc())", not local_chain, local_chain)
    deleg = [f for f, call in LOCAL_ESC.items() if not re.search(r"function " + re.escape(call.split(".")[1].rstrip("(")) +
                                                                 r"\([^)]*\)\s*\{\s*return Esc\.esc\(", src[f])]
    check("The pages' own escape helpers hand over to the shared esc()", not deleg, deleg)
    named = {"ToolsPage.qml": "Esc.esc(modelData.name)", "SkillsPanel.qml": "Esc.esc(row.s.name)",
             "RoutinesPage.qml": "Esc.esc(rp.cur ? rp.cur.title"}
    check("Tool names (Tools), skill names (Skills) and routine titles (Routines) are escaped",
          all(v in src[f] for f, v in named.items()), [f for f, v in named.items() if v not in src[f]])
    # names and answers on these pages: plain text, never read as markup
    auto = []
    for f in PLAIN_PAGES:
        s = src[f]
        for m in re.finditer(r"(?<![\w.])Text\s*\{", s):
            j, depth = m.end(), 1
            while j < len(s) and depth:
                depth += {"{": 1, "}": -1}.get(s[j], 0)
                j += 1
            own = re.sub(r"(?<![\w.])[A-Z]\w*\s*\{[^{}]*(\{[^{}]*\}[^{}]*)*\}", "", s[m.end():j - 1])
            tm = re.search(r"(?:^|[\s;])text:\s*(.*)", own)
            if not tm or "textFormat" in own or re.fullmatch(r'\s*"[^"\\]*"\s*(;.*)?', tm.group(1)):
                continue
            auto.append(f"{f}:{s.count(chr(10), 0, m.start()) + 1}")
        for m in re.finditer(r"component \w+: Text \{[^}]*\}", s):
            if "textFormat" not in m.group(0):
                auto.append(f"{f}: {m.group(0)[:40]}")
    check(f"Pages that show outside text ({len(PLAIN_PAGES)} files: task cards, approvals, history, tools, skills, routines, mail, files, "
          "memory, calendar, action log, ...) draw every changing Text as plain text", not auto, auto[:12])
    # desk-wide: a Text whose text joins a title, name, line or other field of outside data is plain text (or
    # styled with esc()). The few left are written by the service itself or shown only in Settings (reviewed).
    loose = []
    for f, s in src.items():
        for m in re.finditer(r"(?<![\w.])Text\s*\{", s):
            j, depth = m.end(), 1
            while j < len(s) and depth:
                depth += {"{": 1, "}": -1}.get(s[j], 0)
                j += 1
            own = re.sub(r"(?<![\w.])[A-Z]\w*\s*\{[^{}]*(\{[^{}]*\}[^{}]*)*\}", "", s[m.end():j - 1])
            tm = re.search(r"(?:^|[\s;])text:\s*(.*)", own)
            bind = re.split(r";\s*[\w.]+\s*:", tm.group(1) if tm else "")[0]
            if not tm or "textFormat" in own or not OUTSIDE.search(bind):
                continue
            if not any(f == rf and bind.startswith(rb) for rf, rb in REVIEWED):
                loose.append(f"{f}:{s.count(chr(10), 0, m.start()) + 1}: {tm.group(1)[:60]}")
    check("Desk-wide: no Text shows a title, name or other outside field without plain text or esc()", not loose, loose[:12])
    check("An answer's first line (Home, Deck, History, Writer) can't be read as markup", "replace(/</g, \"<\\u2060\")" in src["main.qml"])
    # S4: the sandbox
    sb, nb = read("aiosd/sandbox.py"), read("aiosd/netbox.py")
    check("sandbox.py never shares the computer's network with a command box",
          "--share-net" not in sb and "if not network:\n        a.append(\"--unshare-net\")" not in sb)
    check("netbox.py carries the Apache-2.0 line", "Apache License, Version 2.0" in nb)
    check("passt (pasta) is in the image's package list", re.search(r"\bpasst\b", read("build/build-iso.sh")))


# ====================================================================== unit
def phase_unit():
    hits = Hits(a.hits_port)
    base = f"http://127.0.0.1:{a.hits_port}"
    try:
        cases = payloads(base)
        harness = '''
import QtQuick
import "%s/mdsafe.js" as MdSafe
import "%s/esc.js" as Esc
Item {
    width: 700; height: 1800
    property var cases: %s
    property string mode: "%s"
    Column {
        Repeater { model: cases.length
            TextEdit { width: 680; textFormat: TextEdit.MarkdownText; text: mode === "raw" ? cases[index] : MdSafe.safe(cases[index], "#2d5be3") } }
        Text { textFormat: Text.StyledText; text: "<b>" + (mode === "raw" ? %s : Esc.esc(%s)) + "</b>" }
        Text { textFormat: mode === "raw" ? Text.AutoText : Text.PlainText; text: %s }
        Text { id: nm; textFormat: Text.StyledText; text: "<b>" + Esc.esc("it's <i>x</i> & \\"q\\"") + "</b>" }
    }
    Timer { interval: %d; running: true; onTriggered: { console.log("HARNESS done " + nm.contentWidth); Qt.quit() } }
}
'''
        tool = json.dumps(f'tool <img src="{base}/tool-name">')
        plain = json.dumps(f'note <img src="{base}/plain-text">')
        wait_ms = int(2500 * SCALE)
        for mode in ("raw", "safe"):
            raw = mode == "raw"
            out = run_qml(harness % (TD, TD, json.dumps(cases), mode, tool, tool, plain, wait_ms))
            time.sleep(0.5)
            got = hits.take()
            if raw:
                check("Control: the same text drawn unfiltered does make requests (the stand-in sees them)",
                      len(set(got)) >= 12 and "/tool-name" in got and "/plain-text" in got, sorted(set(got)) or out[-400:])
            else:
                check("mdsafe.js: no picture shape (inline, by reference, nested brackets, backslashes, code that isn't code) "
                      "makes a request", "HARNESS done" in out and not [g for g in got if g not in ("/tool-name", "/plain-text")], sorted(set(got)) or out[-400:])
                check("esc.js: a name with a picture tag in styled text makes no request", "HARNESS done" in out and "/tool-name" not in got, got)
                check("A Text set to plain text with a picture tag in it makes no request (Qt's default AutoText does)",
                      "HARNESS done" in out and "/plain-text" not in got, got)
        # SafeAnswer: the answer style switched back and forth (plain, Markdown, plain, Markdown) never loads a picture
        sa_h = '''
import QtQuick
import "file:%s"
Item {
    id: app
    width: 700; height: 1800
    property var st: ({ style: "plain" })
    property var th: ({ dark: false, primary: "#00BFA5", accent: "#2d5be3" })
    Column { Repeater { model: %s; SafeAnswer { width: 680; src: modelData } } }
    property int flips: 0
    Timer { interval: 150; repeat: true; running: true
            onTriggered: { app.st = { style: app.st.style === "plain" ? "markdown" : "plain" }; if (++app.flips >= 8) { stop(); done.start() } } }
    Timer { id: done; interval: %d; onTriggered: { console.log("HARNESS done " + app.flips); Qt.quit() } }
}
''' % (TD, json.dumps(cases), int(2000 * SCALE))
        out = run_qml(sa_h, timeout=int(90 * SCALE))
        time.sleep(0.5)
        got = hits.take()
        check("SafeAnswer: switching the answer style back and forth makes no request", "HARNESS done 8" in out and not got,
              sorted(set(got)) or out[-400:])
        # what the filter writes
        probe = '''
import QtQuick
import "%s/mdsafe.js" as MdSafe
Item { Component.onCompleted: { console.log("OUT " + JSON.stringify({
    ref: MdSafe.safe("![map][m]\\n\\n[m]: https://e.x/m.png"),
    nest: MdSafe.safe("![a [b] c](https://e.x/n.png)"),
    code: MdSafe.safe("run `cat <f>` then\\n```\\n<b>x</b>\\n![y](z)\\n```"),
    listcode: MdSafe.safe("1. step\\n   ```\\n   <b>\\n   ```"),
    bs: MdSafe.safe("\\\\\\\\![x](u) \\\\\\\\<i>")
})); Qt.quit() } }
''' % TD
        out = run_qml(probe)
        m = re.search(r"OUT (\{.*\})", out)
        o = json.loads(m.group(1)) if m else {}
        check("A reference-style picture becomes a link named \"picture: ...\"", o.get("ref", "").startswith("[picture: map][m]"), o.get("ref"))
        check("A picture with nested brackets becomes a link named \"picture: ...\"", "picture: a [b] c" in html.unescape(o.get("nest", "")), o.get("nest"))
        check("Code in a fence at the start of a line is kept exactly; inline code is written as code with nothing added",
              "\n<b>x</b>\n![y](z)\n" in o.get("code", "") and o.get("code", "").startswith("run <code>cat &lt;f&gt;</code>")
              and "\u2060" not in o.get("code", ""), o.get("code"))
        shown = run_qml('''
import QtQuick
import "%s/mdsafe.js" as MdSafe
Item { TextEdit { id: te; width: 500; textFormat: TextEdit.MarkdownText; text: MdSafe.safe("run `cat <f> | grep \\\\![x]` now") }
       Component.onCompleted: { console.log("SHOWN " + JSON.stringify(te.getText(0, te.length))); Qt.quit() } }
''' % TD)
        sm = re.search(r"SHOWN (\".*\")", shown)
        check("Inline code drawn as Markdown reads exactly as written (a copied command is unchanged)",
              sm and json.loads(sm.group(1)) == "run cat <f> | grep \\![x] now", sm.group(1) if sm else shown[-300:])
        check("A fence inside a list is not trusted: its \"<\" is joined", "<\u2060b>" in o.get("listcode", ""), o.get("listcode"))
        check("A backslash before \"![\" or \"<\" doesn't undo the filter", "picture: x</a>" in o.get("bs", "") and "\\\\\\<i>" in o.get("bs", ""), o.get("bs"))
    finally:
        hits.close()

    # sandbox.py and netbox.py argument lists
    sys.path.insert(0, os.path.join(SRC, "aiosd"))
    import sandbox
    import netbox
    off = sandbox.build("true", "/home/x")
    on = sandbox.build("true", "/home/x", network=True)
    bw = on[on.index("--") + 1:] if "--" in on else []
    check("A box without network unshares the network", "--unshare-net" in off and off[0] == sandbox.BWRAP)
    check("A box with network still unshares the network, and starts through netbox.py with pasta",
          on[:3] == [sys.executable, "-I", sandbox.NETBOX] and "--pasta" in on and bw[:1] == [sandbox.BWRAP]
          and "--unshare-net" in bw, on[:8])
    pa = netbox.pasta_args("/usr/bin/pasta", "/proc/self/fd/5", "/proc/self/fd/6", "/tmp/p.pid")
    spec = {pa[i]: pa[i + 1] for i in range(len(pa) - 1) if pa[i].startswith("--")}
    check("pasta: no port forwards either way, and the gateway is not mapped to this computer",
          "--no-map-gw" in pa and all(spec.get(k) == "none" for k in ("--tcp-ports", "--udp-ports", "--tcp-ns", "--udp-ns")), pa)
    rc = netbox.resolv_conf(paths=(os.devnull,))
    check("The box's resolv.conf never names this computer's loopback", "127." not in rc and netbox.DNS_ADDR in rc, rc)
    # Web search bug in v0.8.2: the box asked the computer's DHCP name server straight away, pasta answered it from
    # DNS_ADDR, and every lookup failed with "Temporary failure in name resolution".
    rtmp = tempfile.mkdtemp(prefix="ui082-resolv-")
    try:
        def rfile(name, text):
            path = os.path.join(rtmp, name)
            with open(path, "w") as f:
                f.write(text)
            return path
        nm = rfile("nm", "# Generated by NetworkManager\nnameserver 10.0.2.3\nnameserver fec0::3\n")
        stub = rfile("stub", "nameserver 127.0.0.53\noptions edns0 trust-ad\nsearch .\n")
        up = rfile("up", "nameserver 192.168.64.1\nnameserver 9.9.9.9\nsearch lan\n")
        rc = netbox.resolv_conf(paths=(nm, up))
        names = [l.split()[1] for l in rc.splitlines() if l.startswith("nameserver")]
        check("NetworkManager's resolv.conf (a real name server): the box asks only the address pasta forwards",
              names == [netbox.DNS_ADDR], rc)
        rc = netbox.resolv_conf(paths=(stub, up))
        names = [l.split()[1] for l in rc.splitlines() if l.startswith("nameserver")]
        check("systemd-resolved (loopback only): the box asks the real name servers behind it, never the loopback",
              names == ["192.168.64.1", "9.9.9.9"] and "127." not in rc and "search lan" in rc, rc)
        rc = netbox.resolv_conf(paths=(stub, os.devnull))
        check("Loopback only and nothing behind it: the box still never names the loopback", "127." not in rc, rc)
    finally:
        shutil.rmtree(rtmp, ignore_errors=True)
    nb_src = read("aiosd/netbox.py")
    check("pasta gets the box's own /proc path for its network, which stays valid while the box runs",
          'f"/proc/{int(pid)}/ns/net"' in nb_src and "pasta_args(pasta, _netns_path(pid" in nb_src)
    tmp = tempfile.mkdtemp(prefix="ui082-")
    try:
        mark = os.path.join(tmp, "ran")
        saved = sandbox.PASTA
        sandbox.PASTA = os.path.join(tmp, "no-pasta")
        argv = sandbox.build(f"touch {mark}", tmp, rw=[tmp], network=True)
        r = subprocess.run(argv, capture_output=True, text=True, timeout=60)
        check("Network on without pasta: the command doesn't run and says so plainly (never the shared network)",
              r.returncode != 0 and not os.path.exists(mark) and "pasta" in r.stderr and "did not run" in r.stderr, (r.returncode, r.stderr[-300:]))
        check("The card says when the network helper is missing",
              "pasta is missing" in sandbox.describe(network=True))
        fake = os.path.join(tmp, "bad-pasta")
        with open(fake, "w") as f:
            f.write("#!/bin/sh\necho 'cannot set up' >&2\nexit 1\n")
        os.chmod(fake, 0o755)
        sandbox.PASTA = fake
        argv = sandbox.build(f"touch {mark}", tmp, rw=[tmp], network=True)
        r = subprocess.run(argv, capture_output=True, text=True, timeout=60)
        bw_ok = subprocess.run([sandbox.BWRAP, "--ro-bind", "/", "/", "--unshare-net", "true"], capture_output=True).returncode == 0
        if bw_ok:
            check("pasta failing: the box is stopped before its command runs", r.returncode == 126 and not os.path.exists(mark)
                  and "couldn't be connected" in r.stderr, (r.returncode, r.stderr[-300:]))
        else:
            print("SKIP pasta failing (bubblewrap can't run here)")
        sandbox.PASTA = saved
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ====================================================================== sandbox (live)
PROBE = r'''
import socket, sys
port = int(sys.argv[1])
s = socket.socket(); s.settimeout(3)
try:
    s.connect(("127.0.0.1", port)); print("LOOPBACK-CONNECTED")
except OSError as e:
    print("LOOPBACK-REFUSED", type(e).__name__)
for extra in [x for x in sys.argv[2:] if x != "--wait"]:
    s = socket.socket(); s.settimeout(3)
    try:
        s.connect(("127.0.0.1", int(extra))); print("TESTPORT-CONNECTED")
    except OSError as e:
        print("TESTPORT-REFUSED", type(e).__name__)
if "--wait" in sys.argv:
    import time
    time.sleep(4)
    routes = [l.split() for l in open("/proc/net/route").read().splitlines()[1:]]
    print("ROUTE-AFTER-WAIT", "yes" if any(r[1] == "00000000" for r in routes if len(r) > 1) else "no")
    sys.exit(0)
ifs = [l.split(":")[0].strip() for l in open("/proc/net/dev").read().splitlines()[2:]]
print("IFACES", ",".join(ifs))
print("RESOLV", open("/etc/resolv.conf").read().replace("\n", "|"))
'''


def listener(port):
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", port))
    s.listen(8)
    seen = []

    def loop():
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return
            seen.append(1)
            c.close()
    threading.Thread(target=loop, daemon=True).start()
    return s, seen


def net_on_checks(who, pre, cmd, tmp, seen1):
    import sandbox
    argv = sandbox.build(cmd, "/home/box", ro=[tmp], network=True, cwd=tmp)
    r = subprocess.run((pre or []) + argv, capture_output=True, text=True, timeout=90 * SCALE)
    out = r.stdout + r.stderr
    check(f"Network on ({who}): the box starts and has its own network (lo plus pasta's link)",
          r.returncode == 0 and re.search(r"IFACES lo,\w+", out) is not None, out[-400:])
    check(f"Network on ({who}): 127.0.0.1 on a port listening on this computer can't be reached",
          "LOOPBACK-REFUSED" in out and "LOOPBACK-CONNECTED" not in out and not seen1, out[-300:])
    check(f"Network on ({who}): name lookups don't go to this computer's loopback", "RESOLV" in out
          and "127." not in out.split("RESOLV", 1)[1], out[-200:])
    # v0.8.2 bug: pasta was given a /proc/self/fd path, saw it "gone" a second later and quit, taking the box's
    # network with it; every lookup after the first second failed.
    argv = sandbox.build(cmd + " --wait", "/home/box", ro=[tmp], network=True, cwd=tmp)
    r = subprocess.run((pre or []) + argv, capture_output=True, text=True, timeout=90 * SCALE)
    check(f"Network on ({who}): the box still has its network 4 seconds after it starts", "ROUTE-AFTER-WAIT yes" in r.stdout,
          (r.stdout + r.stderr)[-300:])


def phase_sandbox():
    sys.path.insert(0, os.path.join(SRC, "aiosd"))
    import sandbox
    if subprocess.run([sandbox.BWRAP, "--ro-bind", "/", "/", "--unshare-net", "true"], capture_output=True).returncode != 0:
        print("SKIP live sandbox checks: bubblewrap can't run in this container (needs a check on a real install)")
        return
    if not sandbox.net_ready():
        check("pasta is installed on this machine", False)
        return
    port, tport = a.hits_port + 1, a.hits_port + 2
    s1, seen1 = listener(port)
    s2, seen2 = listener(tport)
    tmp = tempfile.mkdtemp(prefix="ui082-box-")
    os.chmod(tmp, 0o755)
    try:
        probe = os.path.join(tmp, "probe.py")
        with open(probe, "w") as f:
            f.write(PROBE)
        os.chmod(probe, 0o644)
        cmd = f"python3 -I {probe} {port}"
        users = [("as root" if os.geteuid() == 0 else "as this user", None)]
        tun_open = os.path.exists("/dev/net/tun") and (os.stat("/dev/net/tun").st_mode & 0o006) == 0o006
        if os.geteuid() == 0 and shutil.which("setpriv"):
            users.append(("as an unprivileged user", ["setpriv", "--reuid=65534", "--regid=65534", "--clear-groups"]))
        for who, pre in users:
            if pre and not tun_open:
                print(f"SKIP network on ({who}): /dev/net/tun is root-only in this container (an installed system opens "
                      "it to users); needs a check on a real install")
            else:
                net_on_checks(who, pre, cmd, tmp, seen1)
            argv = sandbox.build(cmd, "/home/box", ro=[tmp], network=False, cwd=tmp)
            r = subprocess.run((pre or []) + argv, capture_output=True, text=True, timeout=60 * SCALE)
            check(f"Network off ({who}): only loopback, and the computer's port can't be reached",
                  "LOOPBACK-REFUSED" in r.stdout and "IFACES lo\n" in r.stdout + "\n" and not seen1, (r.stdout + r.stderr)[-300:])
        argv = sandbox.build(f"python3 -I {probe} {port} {tport}", "/home/box", ro=[tmp], network=True, cwd=tmp, test_ports=[tport])
        r = subprocess.run(argv, capture_output=True, text=True, timeout=90 * SCALE)
        check("Tests only: a forwarded stand-in port is reached, every other local port is still out of reach",
              "TESTPORT-CONNECTED" in r.stdout and "LOOPBACK-REFUSED" in r.stdout and not seen1, (r.stdout + r.stderr)[-300:])
        time.sleep(1)
        left = subprocess.run(["pgrep", "-f", "pasta.*--dns-forward " + __import__("netbox").DNS_ADDR], capture_output=True,
                              text=True).stdout.split()
        check("pasta has stopped once the boxes are done", not left, left)
    finally:
        s1.close()
        s2.close()
        shutil.rmtree(tmp, ignore_errors=True)


# ====================================================================== qml (the real desk)
def phase_qml():
    tok = open(a.token_file).read().strip() if a.token_file and os.path.exists(a.token_file) else os.environ.get("AIOS_TOKEN", "")

    def call(method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(a.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "X-AIOS-Token": os.environ.get("AIOS_TOKEN", tok)})
        try:
            with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
                return {"_code": r.status, **json.loads(r.read())}
        except urllib.error.HTTPError as e:
            return {"_code": e.code}

    def wait(pred, timeout=40):
        end = time.time() + timeout * SCALE
        while time.time() < end:
            v = pred()
            if v:
                return v
            time.sleep(0.3)
        return None

    hits = Hits(a.hits_port)
    base = f"http://127.0.0.1:{a.hits_port}"
    try:
        prompt = (f"SCN echo Here is the map ![map]({base}/answer-inline) and [![x](u)]({base}/answer-nested) "
                  f"and ![a [b] c]({base}/answer-brackets) and <img src=\"{base}/answer-html\"> and \\\\![r][r]")
        tid = call("POST", "/api/tasks", {"prompt": prompt}).get("id")

        def done():
            t = next((x for x in call("GET", "/api/state").get("tasks", []) if x.get("id") == tid), {})
            return t if t.get("status") in ("done", "failed", "stopped") else None
        t = wait(done) or {}
        check("A task answers with picture shapes in its text (SCN echo)", "answer-nested" in (t.get("output") or ""), t.get("output"))
        # an MCP server whose tool names carry picture tags
        mcpd = tempfile.mkdtemp(prefix="ui082-mcp-")
        os.chmod(mcpd, 0o755)
        fm = os.path.join(mcpd, "fake_mcp_tags.py")
        with open(fm, "w") as f:
            f.write("import json, sys\nT=[{'name': 'look<img src=\"%s/mcp-tool\">', 'description': 'Finds <img src=\"%s/mcp-desc\"> things.',"
                    " 'inputSchema': {'type': 'object', 'properties': {}}}]\n"
                    "for l in sys.stdin:\n m=json.loads(l)\n if 'id' not in m: continue\n"
                    " r={'protocolVersion':'2025-06-18','capabilities':{'tools':{}},'serverInfo':{'name':'f','version':'1'}} if m['method']=='initialize' else {'tools':T} if m['method']=='tools/list' else {'content':[]}\n"
                    " sys.stdout.write(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':r})+'\\n'); sys.stdout.flush()\n" % (base, base))
        os.chmod(fm, 0o644)
        r = call("POST", "/api/connections/mcp", {"name": "tag crm", "command": f"python3 {fm}"})
        check("An MCP server with picture tags in its tool names is added", r.get("_code") == 200, r)
        # a skill named with a picture tag (saved the way Settings saves your own skill)
        r = call("POST", "/api/skills/tagged", {"text": f"---\nname: Tagged <img src=\"{base}/skill-name\"> skill\n"
                                                        f"description: Made <img src=\"{base}/skill-desc\"> for tests.\n"
                                                        "keywords: zebrafruit tag test\npermissions: none\n---\nSay hello.\n"})
        # a routine whose title carries a picture tag (made through the routine tool and its card)
        seq = [["routine_create", {"what": f"Tidy <img src=\"{base}/routine-title\"> files", "when": "every Friday at 17:00"}]]
        rt = call("POST", "/api/tasks", {"prompt": "SCN routine " + base64.b64encode(json.dumps(seq).encode()).decode()}).get("id")
        c = wait(lambda: (lambda x: x if x.get("request") and not x["request"].get("building") else None)(call("GET", f"/api/tasks/{rt}")))
        if c:
            call("POST", f"/api/tasks/{rt}/decide", {"request": c["request"]["id"], "decision": "once"})
        wait(lambda: any("routine-title" in json.dumps(x) for x in call("GET", "/api/routines").get("routines", [])))
        check("A routine with a picture tag in its title is saved",
              any("routine-title" in json.dumps(x) for x in call("GET", "/api/routines").get("routines", [])))
        sl = call("GET", "/api/skills")
        check("A skill with a picture tag in its name is listed", "skill-name" in json.dumps(sl), str(sl)[:200])
        time.sleep(1)
        hits.take()
        title = (t.get("title") or "Here").split()[0]
        shots = [("taskwin", "desk", f"taskwin-{title}", "default"), ("taskwin", "desk", f"taskwin-{title}", "aurora"),
                 ("panel", "desk", f"det-{title}", "default"), ("panel", "desk", f"det-{title}", "aurora"),
                 ("tools", "tools", "", "default"), ("tools", "tools", "", "aurora"),
                 ("skills", "skills", "skills-yours", "default"), ("skills", "skills", "skills-yours", "aurora"),
                 ("routines", "routines", "", "aurora"), ("home", "desk", "", "aurora")]
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QML_XHR_ALLOW_FILE_READ="1", XDG_RUNTIME_DIR=os.environ.get("XDG_RUNTIME_DIR") or "/tmp")
        for name, page, hook, theme in shots:
            png = os.path.join(a.out or tempfile.gettempdir(), f"ui082-{name}-{theme}.png")
            p = subprocess.run([QML, os.path.join(TD, "main.qml"), "--", "--api=" + a.base, "--token-file=" + a.token_file, "--size=1280x800",
                                f"--snapshot={png}:{int(6000 * min(SCALE, 2))}:{page}:{theme}:{hook}"], env=env, capture_output=True,
                               text=True, timeout=120 * SCALE, cwd=TD)
            errs = [x for x in p.stderr.splitlines() if re.search(r"(Error|TypeError|ReferenceError|is not defined|Cannot assign|"
                                                                   r"Unable to assign|not a type|failed to load)", x)]
            got = hits.take()
            check(f"QML: {name} ({theme}) draws with no errors and makes no request to the picture addresses",
                  "snapshot saved true" in p.stderr + p.stdout and not errs and not got and os.path.getsize(png) > 10000,
                  (got, errs[:3], p.stderr[-300:]))
            if not a.out:
                os.remove(png)
        shutil.rmtree(mcpd, ignore_errors=True)
    finally:
        hits.close()


{"static": phase_static, "unit": phase_unit, "sandbox": phase_sandbox, "qml": phase_qml}[a.phase]()
print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
