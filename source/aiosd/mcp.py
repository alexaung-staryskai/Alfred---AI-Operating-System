"""MCP servers, APIs and signing checks.

MCP (Model Context Protocol) servers add tools. One is added by a local command
(it runs in the command sandbox and talks over stdin and stdout) or by a web address
(JSON-RPC over HTTP). Every server is checked when it is added and each time it starts:

  * signature: a local server's program is hashed when you add it. If it changes
    later, the server is switched off until you look at it again. A server that ships
    an 'aios-signature' file signed with a key in /opt/aios/keys/trusted shows as
    signed by that publisher; everything else shows as unsigned.
  * description scan: each tool's description goes through the hidden-instruction
    guard. A tool whose description gives orders to the AI is switched off.
  * risky tools (ones that write, send, delete, pay or run things) always ask each
    time, whatever the setting; you can switch any tool off.

Per tool you choose: ask each time, ask once per task, or off.

APIs: a base address, an optional header for a key, and the key kept in the user's
private key file. GET asks once per task; anything else asks each time.

Licensed under the Apache License, Version 2.0.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import guard

RISKY = re.compile(r"(write|send|post|delete|remove|drop|create|update|edit|insert|upload|exec|run|shell|pay|transfer|"
                   r"purchase|buy|order|book|move|rename|commit|push|publish|email|mail|message|invite|share|merge|assign|"
                   r"close|approve|set|add|archive|transition|comment|deploy|cancel|refund|invoice|charge|grant|revoke)", re.I)
MODES = ("ask", "task", "off")
TRUSTED_KEYS = os.environ.get("AIOS_TRUSTED_KEYS", "/opt/aios/keys/trusted")
PROTOCOL = "2025-06-18"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def verify_signature(data_path, sig_path, keys_dir=TRUSTED_KEYS):
    """Return the publisher name (key file name) whose ed25519 key signed data_path, or None."""
    if not (os.path.isfile(sig_path) and os.path.isdir(keys_dir) and shutil.which("openssl")):
        return None
    for k in sorted(os.listdir(keys_dir)):
        if not k.endswith(".pem"):
            continue
        r = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", os.path.join(keys_dir, k), "-rawin",
                            "-in", data_path, "-sigfile", sig_path], capture_output=True, timeout=20)
        if r.returncode == 0:
            return k[:-4]
    return None


READ_VERBS = ("get", "list", "search", "read", "find", "lookup", "look_up", "query", "fetch", "describe", "show", "count",
              "view", "check", "preview", "summarize", "summarise", "stat", "status", "info")
# Words in a name or description that mean the tool changes, sends, books or pays for something.
STRONG = re.compile(r"(delete|remove|send|pay|transfer|write|update|create|exec|run|drop|refund|book|buy|purchase|"
                    r"checkout|check_out|merge|assign|close|approve|set|add|archive|transition|comment|deploy|"
                    r"cancel|invoice|charge|grant|revoke|post|put|patch|publish|submit|sign|move|rename|upload|share|"
                    r"invite|reserve|confirm|edit|insert|save|reset|enable|disable|install|kill|stop|start|restart|"
                    r"check_in|checkin|login|log_in|wipe|purge|truncate|replace|erase|clear|mark|email|notify|reply|forward|"
                    r"text|sms|call|dial|tweet|like|follow|unfollow|block|ban|mute|flag|rate|vote|subscribe|unsubscribe|"
                    r"accept|decline|reject|withdraw|deposit|redeem|claim|order|enroll|register)", re.I)


def _words(name):
    """Split a tool name into lower-case words: snake_case, kebab-case, camelCase and dots."""
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name or "")
    return [w for w in re.split(r"[_\-.\s/]+", name.lower()) if w]


def risky(name, desc="", annotations=None):
    """True unless the tool only reads. A tool counts as a read only when its name starts with a read verb as a whole
    word (get_, list_, searchFiles ...), nothing else in the name or the description names a change, payment or send,
    and the server doesn't call it destructive. A server's own readOnlyHint never outweighs the name or description.
    Anything else may change, send or pay, so it asks every time."""
    ann = annotations or {}
    if ann.get("destructiveHint") is True:
        return True
    words = _words(name)
    acts = re.search(r"\b(writes?|sends?|deletes?|creates?|modif\w*|runs?|executes?|pays?|charges?|transfers?|buys?|"
                     r"purchases?|orders?|books?|checks? out|checkout|submits?|posts?|publish\w*|cancels?|refunds?|"
                     r"remove\w*|updates?|changes?|moves?|uploads?|shares?|invites?|reserves?|signs?|wipes?|purges?|truncates?|"
                     r"replaces?|erases?|clears?|marks?|emails?|notif\w+|repl(y|ies)|forwards?|overwrites?|resets?)\b", desc or "", re.I)
    if acts or not words:
        return True
    lead = words[0]
    if lead == "look" and len(words) > 1 and words[1] == "up":
        rest = words[2:]
    elif lead in READ_VERBS:
        rest = words[1:]
    else:
        return True
    if lead == "check" and rest[:1] in (["in"], ["out"]):     # check_in_guest, check_out: actions, not checks
        return True
    # get_approve, lookup_and_book, info_set: a strong verb anywhere after the read verb (get_orders is a read: "orders")
    if any(STRONG.fullmatch(w) for w in rest):
        return True
    return False


class StdioClient:
    """One MCP server process, spoken to with newline-delimited JSON-RPC."""

    def __init__(self, argv, env=None, cwd=None):
        self.p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  env=env, cwd=cwd, start_new_session=True)
        self.lock = threading.Lock()
        self.n = 0

    def call(self, method, params=None, timeout=60):
        with self.lock:
            self.n += 1
            mid = self.n
            msg = {"jsonrpc": "2.0", "id": mid, "method": method}
            if params is not None:
                msg["params"] = params
            self.p.stdin.write((json.dumps(msg) + "\n").encode())
            self.p.stdin.flush()
            t0 = time.time()
            while time.time() - t0 < timeout:
                line = self.p.stdout.readline()
                if not line:
                    raise RuntimeError("the server stopped")
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("id") != mid:
                    continue  # a notification or another reply
                if "error" in r:
                    raise RuntimeError(r["error"].get("message", "error"))
                return r.get("result", {})
            raise RuntimeError("the server did not answer in time")

    def notify(self, method, params=None):
        with self.lock:
            msg = {"jsonrpc": "2.0", "method": method}
            if params is not None:
                msg["params"] = params
            self.p.stdin.write((json.dumps(msg) + "\n").encode())
            self.p.stdin.flush()

    def close(self):
        try:
            self.p.terminate()
            self.p.wait(timeout=3)
        except Exception:  # noqa: BLE001
            try:
                self.p.kill()
            except Exception:  # noqa: BLE001
                pass


class HttpClient:
    def __init__(self, url, headers=None):
        self.url = url
        self.headers = dict(headers or {})
        self.n = 0
        self.session = None

    def _post(self, msg, timeout):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "MCP-Protocol-Version": PROTOCOL, **self.headers}
        if self.session:
            h["Mcp-Session-Id"] = self.session
        req = urllib.request.Request(self.url, data=json.dumps(msg).encode(), headers=h, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            self.session = r.headers.get("Mcp-Session-Id") or self.session
            body = r.read().decode("utf-8", "replace")
            ctype = r.headers.get("Content-Type", "")
        if "event-stream" in ctype:
            for line in body.splitlines():
                if line.startswith("data:"):
                    try:
                        v = json.loads(line[5:].strip())
                    except ValueError:
                        continue
                    if v.get("id") == msg.get("id"):
                        return v
            return {}
        return json.loads(body) if body.strip() else {}

    def call(self, method, params=None, timeout=60):
        self.n += 1
        msg = {"jsonrpc": "2.0", "id": self.n, "method": method}
        if params is not None:
            msg["params"] = params
        r = self._post(msg, timeout)
        if "error" in r:
            raise RuntimeError(r["error"].get("message", "error"))
        return r.get("result", {})

    def notify(self, method, params=None):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        try:
            self._post(msg, 15)
        except Exception:  # noqa: BLE001
            pass

    def close(self):
        pass


class Registry:
    """MCP servers and APIs the user added, kept in <data>/connections.json."""

    def __init__(self, path, keys, sandbox_argv=None):
        self.path = path
        self.keys = keys                      # cloud.Keys-like: get(name), set(name, value), delete(name)
        self.sandbox_argv = sandbox_argv      # f(argv, network) -> argv run inside the sandbox
        self.lock = threading.RLock()
        self.clients = {}
        self.data = {"mcp": [], "apis": [], "builtin_off": []}
        if os.path.exists(path):
            try:
                with open(path) as f:
                    self.data.update(json.load(f))
            except (OSError, ValueError):
                pass

    def save(self):
        with self.lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.data, f, indent=1)
            os.replace(tmp, self.path)

    # ---- MCP servers
    def server(self, sid):
        return next((s for s in self.data["mcp"] if s["id"] == sid), None)

    def add_server(self, name, command="", url="", network=False):
        name = (name or "").strip()[:40]
        if not name or not re.fullmatch(r"[\w .-]+", name):
            raise ValueError("Give the server a short name (letters, numbers, spaces, - . _).")
        if bool(command) == bool(url):
            raise ValueError("Give either a local command or a web address.")
        s = {"id": uuid.uuid4().hex[:8], "name": name, "command": command.strip(), "url": url.strip(), "network": bool(network),
             "enabled": True, "added": time.time(), "tools": [], "modes": {}, "hash": "", "signed_by": None, "problem": ""}
        if url:
            u = urllib.parse.urlsplit(url)
            if u.scheme not in ("https", "http") or not u.hostname:
                raise ValueError("The web address must start with https://")
            if u.scheme == "http" and u.hostname not in ("127.0.0.1", "localhost"):
                raise ValueError("Use https:// for servers on other computers.")
        else:
            prog = self._program(s)
            s["hash"] = sha256_file(prog) if prog else ""
            s["signed_by"] = verify_signature(prog, os.path.join(os.path.dirname(prog), "aios-signature")) if prog else None
        with self.lock:
            self.data["mcp"].append(s)
        try:
            self.refresh(s["id"])
        except Exception as e:  # noqa: BLE001
            s["problem"] = f"Couldn't start it: {e}"
        self.save()
        return s

    @staticmethod
    def _program(s):
        argv = s["command"].split()
        if not argv:
            return None
        prog = shutil.which(argv[0]) or argv[0]
        # An interpreter running a script: the script is what we pin.
        if os.path.basename(prog).startswith(("python", "node", "bash", "sh")) and len(argv) > 1:
            cand = next((a for a in argv[1:] if not a.startswith("-")), None)
            if cand and os.path.isfile(os.path.expanduser(cand)):
                return os.path.realpath(os.path.expanduser(cand))
        return os.path.realpath(prog) if os.path.isfile(prog) else None

    def _client(self, s):
        c = self.clients.get(s["id"])
        if c and (not isinstance(c, StdioClient) or c.p.poll() is None):
            return c
        if s["url"]:
            hdr = {}
            key = self.keys.get("mcp:" + s["id"]) if self.keys else None
            if key:
                hdr["Authorization"] = "Bearer " + key
            c = HttpClient(s["url"], hdr)
        else:
            prog = self._program(s)
            if prog and s.get("hash") and sha256_file(prog) != s["hash"]:
                s["enabled"] = False
                s["problem"] = "Its program changed since you added it, so it was switched off. Check it, then press Trust again."
                self.save()
                raise RuntimeError(s["problem"])
            argv = s["command"].split()
            argv = [os.path.expanduser(a) for a in argv]
            if self.sandbox_argv:
                argv = self.sandbox_argv(argv, s.get("network", False), os.path.dirname(prog) if prog else None)
            c = StdioClient(argv)
        c.call("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                              "clientInfo": {"name": "agent-os", "version": "0.4"}}, timeout=30)
        c.notify("notifications/initialized")
        self.clients[s["id"]] = c
        return c

    def refresh(self, sid):
        s = self.server(sid)
        c = self._client(s)
        tools = c.call("tools/list", {}, timeout=30).get("tools", [])
        out = []
        for t in tools[:64]:
            desc = (t.get("description") or "")[:1500]
            found = guard.scan(desc + " " + json.dumps(t.get("inputSchema", {}))[:2000])
            r = risky(t.get("name", ""), desc, t.get("annotations"))
            # New tools ask first; you can let a tool that only reads run without asking in Tools and connections.
            mode = s["modes"].get(t["name"]) or "ask"
            if r and mode == "task":
                mode = "ask"
            if found:
                mode = "off"
            out.append({"name": t["name"], "description": desc, "schema": t.get("inputSchema") or {"type": "object", "properties": {}},
                        "risky": r, "flag": guard.summary(found), "mode": mode})
            s["modes"][t["name"]] = mode
        s["tools"] = out
        s["problem"] = ""
        s["checked"] = time.time()
        self.save()
        return s

    def set_mode(self, sid, tool, mode):
        s = self.server(sid)
        if not s or mode not in MODES:
            raise ValueError("No such server or mode.")
        t = next((x for x in s["tools"] if x["name"] == tool), None)
        if not t:
            raise ValueError("No such tool.")
        if t["flag"] and mode != "off":
            raise ValueError("This tool's description gives orders to the AI, so it stays off.")
        if t["risky"] and mode == "task":
            raise ValueError("This tool changes or sends things, so it asks each time.")
        t["mode"] = s["modes"][tool] = mode
        self.save()
        return s

    def set_enabled(self, sid, on):
        s = self.server(sid)
        if not s:
            raise ValueError("No such server.")
        s["enabled"] = bool(on)
        if on and s["command"]:
            prog = self._program(s)
            if prog:
                s["hash"] = sha256_file(prog)     # turning it on again trusts the program as it is now
            s["problem"] = ""
        self.save()
        return s

    def remove_server(self, sid):
        with self.lock:
            c = self.clients.pop(sid, None)
            if c:
                c.close()
            self.data["mcp"] = [s for s in self.data["mcp"] if s["id"] != sid]
        if self.keys:
            self.keys.delete("mcp:" + sid)
        self.save()

    def tool_defs(self):
        """OpenAI-style function definitions for every enabled tool that isn't off."""
        defs = []
        for s in self.data["mcp"]:
            if not s["enabled"]:
                continue
            for t in s["tools"]:
                if t["mode"] == "off":
                    continue
                name = "mcp__" + re.sub(r"\W", "_", s["name"].lower())[:20] + "__" + re.sub(r"\W", "_", t["name"])[:40]
                schema = t["schema"] if isinstance(t["schema"], dict) else {"type": "object", "properties": {}}
                schema = {"type": "object", "properties": schema.get("properties", {}), "required": schema.get("required", [])}
                defs.append({"type": "function", "function": {"name": name, "description": f"[{s['name']}] " + t["description"][:400],
                                                              "parameters": schema}, "_server": s["id"], "_tool": t["name"]})
        return defs

    def call_tool(self, sid, tool, args, timeout=120):
        s = self.server(sid)
        if not s or not s["enabled"]:
            raise RuntimeError("That server is off.")
        r = self._client(s).call("tools/call", {"name": tool, "arguments": args}, timeout=timeout)
        parts = []
        for c in r.get("content", []):
            if c.get("type") == "text":
                parts.append(c.get("text", ""))
            else:
                parts.append(f"[{c.get('type')} content not shown]")
        if r.get("structuredContent") and not parts:
            parts.append(json.dumps(r["structuredContent"])[:6000])
        text = "\n".join(parts)
        return ("Error from the tool: " if r.get("isError") else "") + text

    def public(self):
        out = []
        for s in self.data["mcp"]:
            d = {k: v for k, v in s.items() if k not in ("modes",)}
            d["has_key"] = bool(self.keys and self.keys.get("mcp:" + s["id"]))
            d["signature"] = (f"Signed by {s['signed_by']}" if s.get("signed_by") else
                              "Web server: checked by address" if s["url"] else "Unsigned: program pinned when added")
            out.append(d)
        return out

    # ---- APIs
    def add_api(self, name, base, header="", key="", allow_write=False):
        name = (name or "").strip()[:40]
        if not name or not re.fullmatch(r"[\w .-]+", name):
            raise ValueError("Give the API a short name.")
        u = urllib.parse.urlsplit(base or "")
        if u.scheme != "https" or not u.hostname:
            raise ValueError("The base address must start with https://")
        a = {"id": uuid.uuid4().hex[:8], "name": name, "base": base.rstrip("/"), "header": header.strip()[:60],
             "enabled": True, "added": time.time(), "allow_write": bool(allow_write)}
        if key:
            self.keys.set("api:" + a["id"], key)
        with self.lock:
            self.data["apis"].append(a)
        self.save()
        return a

    def update_api(self, aid, allow_write=None, enabled=None):
        with self.lock:
            a = next((x for x in self.data["apis"] if x["id"] == aid), None)
            if not a:
                raise ValueError("No such API.")
            if allow_write is not None:
                a["allow_write"] = bool(allow_write)
            if enabled is not None:
                a["enabled"] = bool(enabled)
        self.save()
        return a

    def api(self, ident):
        low = (ident or "").lower()
        return next((a for a in self.data["apis"] if a["id"] == ident or a["name"].lower() == low), None)

    def remove_api(self, aid):
        with self.lock:
            self.data["apis"] = [a for a in self.data["apis"] if a["id"] != aid]
        self.keys.delete("api:" + aid)
        self.save()

    def call_api(self, a, method, path, query=None, body=None, timeout=30):
        method = (method or "GET").upper()
        if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise ValueError("Use GET, POST, PUT, PATCH or DELETE.")
        if method != "GET" and not a.get("allow_write"):
            raise ValueError(f"{a['name']} is read only. Turn on 'Allow changes' for it in Tools and connections.")
        path = "/" + (path or "").lstrip("/")
        if ".." in path or "://" in path:
            raise ValueError("The path must stay under the API's base address.")
        url = a["base"] + path
        if query:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(query)
        h = {"Accept": "application/json", "User-Agent": "Agent-OS/0.4"}
        key = self.keys.get("api:" + a["id"])
        if key and a.get("header"):
            h[a["header"]] = key if a["header"].lower() != "authorization" or " " in key else "Bearer " + key
        data = None
        if body is not None and method != "GET":
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read(200_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read(4000).decode("utf-8", "replace")

    def apis_public(self):
        return [dict(a, has_key=bool(self.keys.get("api:" + a["id"]))) for a in self.data["apis"]]

    # ---- built-in tools the user switched off
    def builtin_off(self):
        return set(self.data.get("builtin_off", []))

    def set_builtin(self, name, on):
        off = self.builtin_off()
        (off.discard if on else off.add)(name)
        self.data["builtin_off"] = sorted(off)
        self.save()

    def close(self):
        for c in self.clients.values():
            c.close()


def sign_file(data_path, key_pem, sig_path):
    """Build time only: sign a file with an ed25519 private key."""
    subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", key_pem, "-rawin", "-in", data_path, "-out", sig_path],
                   check=True, capture_output=True)


def tempdir():
    return tempfile.mkdtemp(prefix="aios-mcp-")
