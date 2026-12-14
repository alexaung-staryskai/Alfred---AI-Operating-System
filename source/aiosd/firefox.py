"""One Firefox for the user and the AI (v0.7). The light browser is gone.

A task that reads or uses a web page starts Firefox if it is closed, or adds a new tab if it is open, and works in that
tab where the user can see it. The AI's tab runs in its own container (a WebDriver BiDi "user context": separate
cookies and storage, none of the user's sign-ins), shows a Svareon bar with Take over and Stop, and is kept with the
results when the task is done; Firefox is then minimized. Signing in, paying and agreeing to terms stay the user's:
the AI stops and asks the user to take over.

How Svareon drives Firefox: WebDriver BiDi, the W3C protocol Firefox speaks over a WebSocket. Svareon always starts
Firefox with its remote-control switch on (--remote-debugging-port on 127.0.0.1, a random port kept for this computer,
and --remote-allow-hosts=127.0.0.1), from the task, from All apps and from the AI's open_app, so a Firefox the user
opened is ready for a task without a restart. Limits of that switch (docs/CONNECTORS.md):
  * Firefox accepts the connection only from this computer, and refuses any WebSocket that carries a web page's Origin
    (no --remote-allow-origins is given), so a web page can't drive it.
  * Another program of the same account on this computer could still connect to the port while no task holds the one
    session Firefox allows. The port is random per computer; it is not a secret from programs of the same account.
  * While the switch is on, Firefox marks its windows with a striped address bar and a robot icon.

This module needs nothing outside the standard library: a small WebSocket client (RFC 6455) is below.
Tests use tests/fake_bidi.py, which speaks the same protocol.

Licensed under the Apache License, Version 2.0.
"""
import base64
import json
import os
import random
import re
import socket
import struct
import threading
import time
import urllib.parse

FLATPAK = "org.mozilla.firefox"
APP_IDS = ("org.mozilla.firefox", "firefox", "firefox-esr", "Firefox")    # window ids for minimize/focus
SIGN_WORDS = re.compile(r"\b(sign ?in|log ?in|sign ?up|register|create (an )?account|password|pay|buy|purchase|place (the )?order|"
                        r"checkout|check out|subscribe|agree|accept( the)? terms|i accept|confirm (the )?payment|book now)\b", re.I)


class FirefoxError(Exception):
    """kind: missing (not installed) | closed (couldn't start) | noswitch (open without Svareon's switch) | protocol"""
    def __init__(self, msg, kind="protocol"):
        super().__init__(msg)
        self.kind = kind


# ---------------------------------------------------------------- a minimal WebSocket client
class WebSocket:
    def __init__(self, host, port, path, timeout=10):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(1)
            if not chunk:
                raise FirefoxError("Firefox closed the connection.")
            head += chunk
            if len(head) > 8192:
                raise FirefoxError("Firefox's answer was too long.")
        status = head.split(b"\r\n", 1)[0]
        if b" 101 " not in status + b" ":
            raise FirefoxError("Firefox refused the remote-control connection: " + status.decode("latin-1")[:80])
        self.sock.settimeout(None)
        self.wlock = threading.Lock()
        self.closed = False

    def _recv(self, n):
        out = b""
        while len(out) < n:
            c = self.sock.recv(n - len(out))
            if not c:
                raise ConnectionError("closed")
            out += c
        return out

    def send(self, text):
        data = text.encode()
        head = bytes([0x81])
        n = len(data)
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        with self.wlock:
            self.sock.sendall(head + mask + body)

    def _send_ctl(self, op, payload=b""):
        mask = os.urandom(4)
        with self.wlock:
            self.sock.sendall(bytes([0x80 | op, 0x80 | len(payload)]) + mask +
                              bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def recv(self):
        """The next text message (str), or None when the connection is closed."""
        parts = []
        while True:
            b1, b2 = self._recv(2)
            fin, op = b1 & 0x80, b1 & 0x0F
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recv(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recv(8))[0]
            if b2 & 0x80:
                m = self._recv(4)
                data = bytes(b ^ m[i % 4] for i, b in enumerate(self._recv(n)))
            else:
                data = self._recv(n)
            if op == 0x8:
                self.closed = True
                try:
                    self._send_ctl(0x8)
                except OSError:
                    pass
                return None
            if op == 0x9:
                self._send_ctl(0xA, data[:125])
                continue
            if op == 0xA:
                continue
            parts.append(data)
            if fin:
                return b"".join(parts).decode("utf-8", "replace")

    def close(self):
        self.closed = True
        try:
            self._send_ctl(0x8)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


# ---------------------------------------------------------------- WebDriver BiDi over it
class Bidi:
    def __init__(self, port, on_event=None, timeout=10):
        self.ws = WebSocket("127.0.0.1", port, "/session", timeout=timeout)
        self.next_id = 0
        self.lock = threading.Lock()
        self.waiting = {}
        self.on_event = on_event or (lambda m, p: None)
        self.alive = True
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        try:
            while True:
                text = self.ws.recv()
                if text is None:
                    break
                try:
                    msg = json.loads(text)
                except ValueError:
                    continue
                if msg.get("type") == "event" or ("method" in msg and "id" not in msg):
                    try:
                        self.on_event(msg.get("method", ""), msg.get("params") or {})
                    except Exception:  # noqa: BLE001
                        pass
                    continue
                w = self.waiting.get(msg.get("id"))
                if w:
                    w["msg"] = msg
                    w["ev"].set()
        except (OSError, ConnectionError, ValueError):
            pass
        self.alive = False
        for w in list(self.waiting.values()):
            w["msg"] = {"type": "error", "error": "closed", "message": "Firefox closed the connection."}
            w["ev"].set()

    def send(self, method, params=None, timeout=30):
        if not self.alive:
            raise FirefoxError("Firefox isn't connected.", "closed")
        with self.lock:
            self.next_id += 1
            mid = self.next_id
        w = {"ev": threading.Event(), "msg": None}
        self.waiting[mid] = w
        try:
            self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
            if not w["ev"].wait(timeout):
                raise FirefoxError(f"Firefox didn't answer {method} in time.")
        finally:
            self.waiting.pop(mid, None)
        msg = w["msg"]
        if msg.get("type") == "error" or "error" in msg:
            raise FirefoxError(f"{method}: {msg.get('error', '')} {str(msg.get('message', ''))[:200]}".strip())
        return msg.get("result") or {}

    def close(self):
        self.alive = False
        self.ws.close()


# ---------------------------------------------------------------- what runs in the page
# The bar at the top of the AI's tab. A preload script in its own sandbox, so the page's scripts can't reach its
# channel; a closed shadow root, and only real clicks (isTrusted) count, so a page can't press the buttons itself.
BAR_JS = r"""(send) => {
  if (window !== window.top) return;
  const put = () => {
    if (document.getElementById('svareon-ai-bar')) return;
    const host = document.createElement('div');
    host.id = 'svareon-ai-bar';
    host.style.cssText = 'all:initial;position:fixed;z-index:2147483647;top:0;left:0;right:0;height:0';
    const root = host.attachShadow({mode: 'closed'});
    root.innerHTML = '<style>.b{position:fixed;top:8px;left:50%;transform:translateX(-50%);display:flex;gap:10px;align-items:center;'
      + 'font:14px/1.3 system-ui,sans-serif;background:#CFF3EC;color:#071B33;border:1px solid #00BFA5;border-radius:10px;padding:8px 12px;'
      + 'box-shadow:0 2px 10px rgba(0,0,0,.18)}.b.t{background:#F3E3A8;border-color:#B8860B}.m{font-weight:700;background:#071B33;color:#fff;'
      + 'border-radius:6px;padding:2px 6px}button{font:600 13px system-ui,sans-serif;border-radius:6px;padding:4px 10px;cursor:pointer;'
      + 'border:1px solid #071B33;background:#fff;color:#071B33}button.d{background:#071B33;color:#fff}</style>'
      + '<div class="b" part="bar"><span class="m">Svareon</span><span class="w"></span><span class="x"></span></div>';
    const bar = root.querySelector('.b'), words = root.querySelector('.w'), btns = root.querySelector('.x');
    const draw = (state) => {
      bar.className = state === 'take' ? 'b t' : 'b';
      btns.textContent = '';
      const mk = (label, what, dark) => { const b = document.createElement('button'); b.textContent = label; if (dark) b.className = 'd';
        b.addEventListener('click', (e) => { if (e.isTrusted) send({what: what}); }); btns.appendChild(b); };
      if (state === 'take') { words.textContent = 'You have control. The AI is waiting.'; mk('Hand back', 'back', true); }
      else if (state === 'done') { words.textContent = 'Svareon finished in this tab. It is yours now.'; }
      else { words.textContent = 'Svareon is working in this tab. Take over at any time.'; mk('Take over', 'take'); mk('Stop', 'stop', true); }
    };
    window.__svareonDraw = draw;
    draw(window.__svareonState || 'working');
    (document.documentElement || document).appendChild(host);
  };
  if (document.documentElement) put(); else document.addEventListener('DOMContentLoaded', put);
}"""

# The page as text: what people see. Text that people can't see (tiny, transparent, off-screen) is left out and
# reported, because it can carry orders meant for an AI. Runs in Svareon's own sandbox realm.
READ_JS = r"""(() => {
  const b = document.body;
  const hidden = [];
  if (b) {
    const w = document.createTreeWalker(b, NodeFilter.SHOW_ELEMENT);
    let n = 0;
    while (w.nextNode() && n < 4000) {
      n++;
      const el = w.currentNode;
      if (!el.childNodes.length || el.id === 'svareon-ai-bar') continue;
      const own = Array.from(el.childNodes).filter((c) => c.nodeType === 3).map((c) => c.data).join('').trim();
      if (own.length < 20) continue;
      const s = getComputedStyle(el), r = el.getBoundingClientRect();
      if (parseFloat(s.opacity) < 0.1 || parseFloat(s.fontSize) < 3 || r.right < -50 || r.bottom < -50 ||
          r.left > 20000 || (s.clip && s.clip !== 'auto' && s.position === 'absolute' && r.width < 2)) hidden.push(own);
    }
  }
  let text = b ? (b.innerText || '') : '';
  for (const h of hidden) text = text.split(h).join('');
  const links = Array.from(document.links).slice(0, 40).map((a) => ({text: (a.innerText || a.title || '').trim().slice(0, 100), url: a.href}))
    .filter((l) => l.text && /^https?:/.test(l.url));
  const q = (sel) => !!document.querySelector(sel);
  return JSON.stringify({url: location.href, title: document.title || '', text: text.slice(0, 200000), links,
    hidden: hidden.join('\n').slice(0, 4000), password: q('input[type=password]'),
    pay: q('input[autocomplete^="cc-"],input[name*="cardnumber" i],input[name*="card_number" i],iframe[src*="checkout" i]')});
})()"""

# Find the element a step names: a link, button or field, by its words (exact first, then contained).
FIND_JS = r"""(want, kind) => {
  want = String(want || '').trim().toLowerCase();
  const sel = kind === 'type' ? 'input:not([type=hidden]),textarea,[contenteditable=true],select'
                              : 'a,button,input[type=submit],input[type=button],[role=button],[role=link],summary,label';
  const words = (el) => [el.innerText, el.value, el.getAttribute('aria-label'), el.getAttribute('placeholder'),
    el.getAttribute('name'), el.getAttribute('title'), el.id && document.querySelector('label[for="' + el.id + '"]')
    && document.querySelector('label[for="' + el.id + '"]').innerText].filter(Boolean).map((x) => String(x).trim().toLowerCase());
  const all = Array.from(document.querySelectorAll(sel)).filter((el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; });
  return all.find((el) => words(el).some((w) => w === want)) || all.find((el) => words(el).some((w) => w.includes(want))) || null;
}"""

DESCRIBE_JS = r"""(el) => JSON.stringify({tag: el.tagName.toLowerCase(), type: (el.getAttribute('type') || '').toLowerCase(),
  auto: (el.getAttribute('autocomplete') || '').toLowerCase(), name: (el.getAttribute('name') || '').toLowerCase(),
  words: (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').trim().slice(0, 80)})"""


class Firefox:
    """The AI's side of the shared Firefox. One BiDi session, one container for the AI's tabs, one tab per task."""

    def __init__(self, secrets_dir, starter, is_installed, windows=None, test_port=0):
        self.dir = secrets_dir
        self.starter = starter              # starter(args): start Firefox with these extra arguments
        self.is_installed = is_installed    # () -> bool
        self.windows = windows              # (action, app_id) -> bool: "minimize" | "focus"
        self.test_port = test_port
        self.lock = threading.RLock()
        self.bidi = None
        self.user_context = ""
        self.preload_ok = False
        self.tabs = {}                      # task id -> {context, url, title, host, state, why}
        self.by_context = {}                # context id -> task id
        self.on_message = None              # (task id, what) from the bar in the page: take | back | stop

    # ---- the switch
    def port(self):
        if self.test_port:
            return self.test_port
        p = os.path.join(self.dir, "firefox.json")
        try:
            with open(p) as f:
                v = int(json.load(f).get("port") or 0)
            if 20000 <= v < 61000:
                return v
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        v = random.SystemRandom().randint(20000, 60999)
        fd = os.open(p + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"port": v}, f)
        os.replace(p + ".tmp", p)
        return v

    def args(self):
        """The arguments every Firefox Svareon starts gets (task, All apps, open_app)."""
        return [f"--remote-debugging-port={self.port()}", "--remote-allow-hosts=127.0.0.1,localhost"]

    def listening(self):
        try:
            with socket.create_connection(("127.0.0.1", self.port()), timeout=1):
                return True
        except OSError:
            return False

    # ---- connecting
    def _event(self, method, params):
        if method == "script.message" and (params.get("channel") == "svareon"):
            ctx = ((params.get("source") or {}).get("context")) or ""
            data = params.get("data") or {}
            what = ""
            if data.get("type") == "object":
                for k, v in data.get("value") or []:
                    if k == "what" and isinstance(v, dict):
                        what = str(v.get("value") or "")
            tid = self.by_context.get(ctx)
            if tid and what in ("take", "back", "stop") and self.on_message:
                # not on the reader thread: the handler talks to Firefox and needs this thread to read the answers
                threading.Thread(target=self.on_message, args=(tid, what), daemon=True).start()
        elif method == "browsingContext.contextDestroyed":
            ctx = params.get("context", "")
            tid = self.by_context.pop(ctx, None)
            if tid and tid in self.tabs:
                self.tabs[tid]["state"] = "closed"
                self.tabs[tid]["context"] = ""

    def connect(self, start=True, wait_s=30):
        """A live session, starting Firefox first when it is closed. Returns 'open' (it was running) or 'started'."""
        with self.lock:
            if self.bidi and self.bidi.alive:
                return "open"
            how = "open"
            if not self.listening():
                if not start:
                    raise FirefoxError("Firefox is closed.", "closed")
                if not self.is_installed():
                    raise FirefoxError("Firefox isn't on this computer yet.", "missing")
                self.starter(self.args())
                how = "started"
                t0 = time.time()
                while time.time() - t0 < wait_s and not self.listening():
                    time.sleep(0.3)
                if not self.listening():
                    raise FirefoxError("Firefox is open without Svareon's remote-control switch, so a task can't use it. "
                                       "Close Firefox; the next task opens it again with the switch.", "noswitch")
            try:
                self.bidi = Bidi(self.port(), on_event=self._event)
                self.bidi.send("session.new", {"capabilities": {}})
            except (OSError, FirefoxError) as e:
                self.bidi = None
                raise FirefoxError(f"Svareon couldn't take control of Firefox ({str(e)[:160]}). If another program is "
                                   "driving Firefox, close it and try again.", "protocol") from None
            self.user_context = ""
            self.preload_ok = False
            try:
                self.bidi.send("session.subscribe", {"events": ["script.message", "browsingContext.contextDestroyed"]})
            except FirefoxError:
                pass
            return how

    def _container(self):
        if not self.user_context:
            # The AI's own container: its own cookies and storage, none of the user's sign-ins.
            self.user_context = self.bidi.send("browser.createUserContext", {}).get("userContext", "")
            if not self.user_context:
                raise FirefoxError("Firefox didn't make a separate container for the AI's tabs.")
            try:
                self.bidi.send("script.addPreloadScript", {"functionDeclaration": BAR_JS, "sandbox": "svareon",
                                                           "arguments": [{"type": "channel", "value": {"channel": "svareon"}}],
                                                           "userContexts": [self.user_context]})
                self.preload_ok = True
            except FirefoxError:
                self.preload_ok = False      # older Firefox: added per tab below
        return self.user_context

    # ---- a task's tab
    def tab(self, task_id):
        return self.tabs.get(task_id)

    def ensure_tab(self, task_id):
        """The task's tab, made now if it has none. Returns (tab, how): how is open | started | reused."""
        with self.lock:
            how = self.connect()
            t = self.tabs.get(task_id)
            if t and t.get("context") and t.get("state") != "closed":
                return t, "reused"
            uc = self._container()
            ctx = self.bidi.send("browsingContext.create", {"type": "tab", "userContext": uc, "background": False}).get("context", "")
            if not ctx:
                raise FirefoxError("Firefox didn't open a new tab.")
            if not self.preload_ok:
                try:
                    self.bidi.send("script.addPreloadScript", {"functionDeclaration": BAR_JS, "sandbox": "svareon",
                                                               "arguments": [{"type": "channel", "value": {"channel": "svareon"}}],
                                                               "contexts": [ctx]})
                except FirefoxError:
                    pass
            t = {"context": ctx, "url": "", "title": "", "host": "", "state": "working", "why": "", "how": how,
                 "at": time.time()}
            self.tabs[task_id] = t
            self.by_context[ctx] = task_id
            return t, how

    def navigate(self, task_id, url):
        t, how = self.ensure_tab(task_id)
        self.bidi.send("browsingContext.navigate", {"context": t["context"], "url": url, "wait": "complete"}, timeout=60)
        self._draw(t)
        page = self.read(task_id)
        return page, how

    def _eval(self, t, expr):
        r = self.bidi.send("script.evaluate", {"expression": expr, "target": {"context": t["context"], "sandbox": "svareon"},
                                               "awaitPromise": False, "resultOwnership": "none"})
        if r.get("type") == "exception":
            raise FirefoxError("The page's script failed: " + str((r.get("exceptionDetails") or {}).get("text", ""))[:160])
        return (r.get("result") or {}).get("value")

    def read(self, task_id):
        t = self.tabs.get(task_id)
        if not t or not t.get("context"):
            raise FirefoxError("The task's tab is closed.", "closed")
        raw = self._eval(t, READ_JS)
        try:
            page = json.loads(raw) if isinstance(raw, str) else {}
        except ValueError:
            page = {}
        if not isinstance(page, dict):
            page = {}
        t["url"] = str(page.get("url") or t["url"])
        t["title"] = str(page.get("title") or "")[:200]
        t["host"] = (urllib.parse.urlsplit(t["url"]).hostname or "").lower()
        return page

    def _draw(self, t):
        st = "take" if t["state"] == "take" else "done" if t["state"] in ("done", "stopped") else "working"
        try:
            self.bidi.send("script.evaluate", {"expression": f"window.__svareonState = '{st}'; window.__svareonDraw && "
                                                             f"window.__svareonDraw('{st}')",
                                               "target": {"context": t["context"], "sandbox": "svareon"},
                                               "awaitPromise": False, "resultOwnership": "none"}, timeout=5)
        except FirefoxError:
            pass

    def find(self, task_id, target, kind):
        """The element a step names, described: {tag, type, auto, name, words, ref}, or None."""
        t = self.tabs.get(task_id)
        r = self.bidi.send("script.callFunction", {"functionDeclaration": FIND_JS, "awaitPromise": False,
                                                   "target": {"context": t["context"], "sandbox": "svareon"},
                                                   "arguments": [{"type": "string", "value": str(target)},
                                                                 {"type": "string", "value": kind}],
                                                   "resultOwnership": "root"})
        node = r.get("result") or {}
        if node.get("type") != "node" or not node.get("sharedId"):
            return None
        d = self.bidi.send("script.callFunction", {"functionDeclaration": DESCRIBE_JS, "awaitPromise": False,
                                                   "target": {"context": t["context"], "sandbox": "svareon"},
                                                   "arguments": [{"sharedId": node["sharedId"]}], "resultOwnership": "none"})
        try:
            info = json.loads(((d.get("result") or {}).get("value")) or "{}")
        except ValueError:
            info = {}
        info["ref"] = node["sharedId"]
        return info

    def click(self, task_id, ref):
        t = self.tabs[task_id]
        self.bidi.send("input.performActions", {"context": t["context"], "actions": [
            {"type": "pointer", "id": "svareon-mouse", "parameters": {"pointerType": "mouse"}, "actions": [
                {"type": "pointerMove", "x": 0, "y": 0, "origin": {"type": "element", "element": {"sharedId": ref}}},
                {"type": "pointerDown", "button": 0}, {"type": "pointerUp", "button": 0}]}]})
        self.bidi.send("input.releaseActions", {"context": t["context"]})

    def type_text(self, task_id, ref, text):
        self.click(task_id, ref)
        t = self.tabs[task_id]
        keys = []
        for ch in str(text)[:2000]:
            keys += [{"type": "keyDown", "value": ch}, {"type": "keyUp", "value": ch}]
        self.bidi.send("input.performActions", {"context": t["context"], "actions": [
            {"type": "key", "id": "svareon-keys", "actions": keys}]}, timeout=60)
        self.bidi.send("input.releaseActions", {"context": t["context"]})

    def settle(self, task_id, s=1.5):
        time.sleep(s)
        return self.read(task_id)

    # ---- the user and the tab
    def set_state(self, task_id, state, why=""):
        t = self.tabs.get(task_id)
        if not t:
            return None
        t["state"], t["why"] = state, why
        if t.get("context") and self.bidi and self.bidi.alive:
            self._draw(t)
        return t

    def show(self, task_id):
        """Bring Firefox forward with the task's tab in front (Take over, and Open on a finished task)."""
        t = self.tabs.get(task_id)
        if t and t.get("context") and self.bidi and self.bidi.alive:
            try:
                self.bidi.send("browsingContext.activate", {"context": t["context"]}, timeout=5)
            except FirefoxError:
                pass
        self._window("focus")

    def _window(self, action):
        if not self.windows:
            return False
        return any(self.windows(action, a) for a in APP_IDS)

    def task_done(self, task_id, stopped=False):
        """The task finished: the tab stays with its results, the bar says so, and Firefox is minimized."""
        t = self.tabs.get(task_id)
        if not t or t.get("state") in ("done", "stopped", "closed"):
            return False
        self.set_state(task_id, "stopped" if stopped else "done")
        self._window("minimize")
        t["minimized"] = True
        return True

    def public(self, task_id):
        t = self.tabs.get(task_id)
        if not t:
            return None
        return {k: t.get(k) for k in ("url", "title", "host", "state", "why", "how", "minimized")}
