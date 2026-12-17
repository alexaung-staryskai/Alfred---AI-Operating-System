"""Phone reach: a small web app the computer serves to the user's own phone.

The phone opens http://<this computer>:8790 (scan the QR code in Settings, Phone), checks
that the 6-digit code matches, and gets its own long random device key. From then on it can:
  * send a request (and a voice note when the page is secure and voice is set up)
  * see what needs the user, what is running, and recent answers
  * approve or decline a mail, calendar or system card; every approval also needs a fresh
    6-digit authenticator code, or a passkey signature when the page is secure (https)
  * press Stop (only the device key is needed: Stop must always work) and Resume (with a check)
It can't change permissions, turn off the guard or the sandbox, read the action log, or answer
any other kind of card: those stay at the computer. Nothing here offers a way to do that.

The server only starts when phone reach is switched on AND the hidden-instruction guard passes
its self-test (adapter.guard_ok()). It is its own HTTP server, separate from the local API on
127.0.0.1:7700, and it never forwards to that API.

Rules on every request: the Host must be an IP address or one of this computer's names (stops
DNS rebinding); a browser Origin must be this same page; no CORS; JSON only, small bodies;
the device key (X-Phone-Key) on everything except the page files, pairing and the passkey page;
keys and codes are compared in constant time; device keys are stored only as hashes.

Licensed under the Apache License, Version 2.0.
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import totp
import webauthn

PORT = 8790
PHONE_KINDS = ("mail.send", "calendar.respond", "system.change")
AT_COMPUTER = "This one needs you at the computer."
PAIR_TTL = 120
PAIR_MAX_FAILS = 5
PAIR_LOCK_S = 600
FRESH_PAIR_S = 600          # a passkey can be added without a code this long after pairing
CHALLENGE_TTL = 120
VERIFY_TTL = 600
BODY_LIMIT = 16 * 1024
VOICE_LIMIT = 4 * 1024 * 1024
ASK_LIMIT = 4000
GUARD_RECHECK_S = 600
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "phone")
STATIC = {"/index.html": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"),
          "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
          "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
          "/icon.svg": ("icon.svg", "image/svg+xml")}
PAGES = ("/", "/p", "/verify", "/index.html")
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "manifest-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def _now():
    return time.time()


def _hash_key(key):
    return hashlib.sha256(("aios-phone:" + str(key)).encode()).hexdigest()


def lan_ip():
    """This computer's address on the local network (no packet is sent)."""
    for probe in ("192.168.0.1", "10.0.0.1", "172.16.0.1"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect((probe, 9))
                ip = s.getsockname()[0]
            finally:
                s.close()
            if ip and not ip.startswith("127."):
                return ip
        except OSError:
            continue
    return "127.0.0.1"


def device_name(ua):
    """'Pixel 9', 'iPhone', 'Android phone' ... from a browser's User-Agent."""
    ua = str(ua or "")[:400]
    if "iPhone" in ua:
        return "iPhone"
    if "iPad" in ua:
        return "iPad"
    m = re.search(r"Android[ \d.]*;\s*([^;)]+?)(?:\s+Build/[^;)]*)?\)", ua)
    if m:
        model = m.group(1).strip()
        if model and model not in ("K", "wv", "Mobile") and not model.startswith("Linux"):
            return re.sub(r"[^\w .+-]", "", model)[:40] or "Android phone"
        return "Android phone"
    if "Android" in ua:
        return "Android phone"
    # A computer or another device: name the browser and the system, so two devices can be told apart.
    br = next((n for k, n in (("Edg/", "Edge"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari"))
               if k in ua), "")
    os_ = next((n for k, n in (("Windows", "Windows"), ("Mac OS X", "Mac"), ("CrOS", "Chromebook"), ("Linux", "Linux"))
                if k in ua), "")
    return f"{br} on {os_}" if br and os_ else (br or os_ or "Phone")


def unique_name(name, taken):
    """'Android phone', then 'Android phone 2', ... so each paired device has its own name."""
    if name not in taken:
        return name
    n = 2
    while f"{name} {n}" in taken:
        n += 1
    return f"{name} {n}"


def _is_ip(h):
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        return False


def _split_host(host):
    host = (host or "").strip().lower()
    if host.startswith("["):
        return host[1:].split("]")[0]
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32


class PhoneServer:
    """The phone web app and its API. See REMOTE-INTEGRATION.md for the adapter it needs."""

    def __init__(self, adapter, data_dir, port=PORT, auth=None, bind="0.0.0.0", web_dir=WEB_DIR):
        self.a = adapter
        self.dir = data_dir
        self.port = int(port)
        self.bind = bind
        self.web_dir = web_dir
        os.makedirs(data_dir, exist_ok=True)
        self.auth = auth or totp.Authenticator(adapter.keys, os.path.join(data_dir, "totp.json"), account=self._name())
        self.path = os.path.join(data_dir, "phone.json")
        self.lock = threading.RLock()
        self.httpd = None
        self.thread = None
        self.checker = None
        self._stop_ev = threading.Event()
        self.why_not = ""
        self.pairing = None          # {"code", "token", "expires"}
        self.pair_fails = []
        self.challenges = {}         # key -> {"c": bytes, "exp": ts, "purpose": str}
        self.verifies = {}           # token -> {...}
        self._saved_seen = 0.0
        self.data = self._load()

    # ------------------------------------------------------------ storage
    def _load(self):
        try:
            with open(self.path) as f:
                d = json.load(f)
            if not isinstance(d, dict):
                d = {}
        except (OSError, ValueError):
            d = {}
        d.setdefault("enabled", False)
        d.setdefault("devices", [])
        d.setdefault("passkeys", [])
        d.setdefault("pair_lock_until", 0)
        return d

    def _save(self):
        with self.lock:
            tmp = self.path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)

    # ------------------------------------------------------------ adapter helpers
    def _name(self):
        try:
            return str(self.a.computer_name() or "this computer")[:60]
        except Exception:  # noqa: BLE001
            return "this computer"

    def _theme(self):
        try:
            t = str(self.a.theme() or "default")
        except Exception:  # noqa: BLE001
            t = "default"
        return t if t in ("helm", "aurora") else "default"     # v0.8.2: three themes; HUD is now Default

    def _guard(self):
        try:
            ok, why = self.a.guard_ok()
            return bool(ok), str(why or "")
        except Exception as e:  # noqa: BLE001
            return False, f"The guard self-test could not run ({type(e).__name__})."

    def secure_base(self):
        """https://name[:port] when the secure tunnel (or an https front) is on, else ""."""
        try:
            u = str(self.a.secure_url() or "") if hasattr(self.a, "secure_url") else ""
        except Exception:  # noqa: BLE001
            u = ""
        p = urllib.parse.urlparse(u)
        if p.scheme != "https" or not p.hostname or _is_ip(p.hostname):
            return ""
        return f"https://{p.netloc}".rstrip("/")

    def _secure_host(self):
        b = self.secure_base()
        return urllib.parse.urlparse(b).netloc.lower() if b else ""

    def lan_ip(self):
        if hasattr(self.a, "lan_ip"):
            try:
                ip = self.a.lan_ip()
                if ip:
                    return str(ip)
            except Exception:  # noqa: BLE001
                pass
        return lan_ip()

    def _log(self, what):
        try:
            self.a.log_remote("phone", what)
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------ life cycle
    @property
    def running(self):
        return self.httpd is not None

    def start(self):
        """Start serving. Returns (ok, why_not)."""
        with self.lock:
            if self.running:
                return True, ""
            if not self.data.get("enabled"):
                self.why_not = "Phone reach is off."
                return False, self.why_not
            ok, why = self._guard()
            if not ok:
                self.why_not = why or "The hidden-instruction guard did not pass its self-test, so phone reach stays off."
                return False, self.why_not
            try:
                srv = _Server((self.bind, self.port), _make_handler(self))
            except OSError as e:
                self.why_not = f"Port {self.port} is in use or can't be opened ({e.strerror or e})."
                return False, self.why_not
            self.httpd = srv
            self.port = srv.server_address[1]
            self._stop_ev.clear()
            self.thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.3},
                                           name="phone-http", daemon=True)
            self.thread.start()
            self.checker = threading.Thread(target=self._recheck_loop, name="phone-guard", daemon=True)
            self.checker.start()
            self.why_not = ""
            return True, ""

    def stop(self):
        with self.lock:
            srv, self.httpd = self.httpd, None
            self.pairing = None
            self._stop_ev.set()
        if srv:
            srv.shutdown()
            srv.server_close()
        if self.thread:
            self.thread.join(timeout=5)

    def _recheck_loop(self):
        while not self._stop_ev.wait(GUARD_RECHECK_S):
            self.recheck()

    def recheck(self):
        """Run the guard check again; stop serving when it no longer passes."""
        ok, why = self._guard()
        if not ok and self.running:
            self.stop()
            self.why_not = why or "The hidden-instruction guard stopped passing its self-test, so phone reach was switched off."
            self._log("Phone reach switched off: the guard self-test did not pass")
        return ok

    def set_enabled(self, on):
        with self.lock:
            self.data["enabled"] = bool(on)
            self._save()
        if on:
            return self.start()
        self.stop()
        self.why_not = "Phone reach is off."
        return True, ""

    # ------------------------------------------------------------ desktop side
    def public_state(self):
        ok, why = self._guard()
        sec = self.secure_base()
        with self.lock:
            devs = [{"id": d["id"], "name": d["name"], "paired": d["paired"], "last_seen": d.get("last_seen"),
                     "passkey": any(p["device"] == d["id"] for p in self.data["passkeys"])}
                    for d in self.data["devices"]]
        url = (sec or f"http://{self.lan_ip()}:{self.port}") if self.running else ""
        return {"available": ok, "enabled": bool(self.data.get("enabled")), "running": self.running,
                "why_not": "" if self.running else (self.why_not if ok else (why or self.why_not)),
                "paired": devs, "mode": "tunnel" if sec else "wifi", "url": url,
                "totp": self.auth.is_set(), "pairing_locked": self._pair_locked(),
                "codes_locked": bool(self.auth.locked()) if hasattr(self.auth, "locked") else False}

    def state(self):
        """The contract's state.phone (the same dict as public_state)."""
        return self.public_state()

    def rename(self, device_id, name):
        """Settings, Phone: give a paired device your own name."""
        name = " ".join(str(name or "").split())[:40]
        if not name:
            raise ValueError("Type a name for the phone.")
        with self.lock:
            for d in self.data["devices"]:
                if d["id"] == device_id:
                    d["name"] = name
                    self._save()
                    return True
        return False

    def clear_locks(self):
        """The desk's Clear lock: pairing and code checks work again at once."""
        with self.lock:
            self.data["pair_lock_until"] = 0
            self.pair_fails = []
            self._save()
        try:
            self.auth.clear_locks()
        except Exception:  # noqa: BLE001
            pass
        self._log("Locks after wrong codes were cleared on the computer")

    def _pair_locked(self):
        return float(self.data.get("pair_lock_until") or 0) > _now()

    def pair(self):
        """A new 6-digit code and QR link, valid for 2 minutes and once. Replaces any earlier code."""
        if not self.running:
            return {"error": self.why_not or "Phone reach is off."}
        if not self.recheck():
            return {"error": self.why_not}
        if self._pair_locked():
            mins = max(1, int((self.data["pair_lock_until"] - _now() + 59) // 60))
            return {"error": f"Too many wrong tries. Pairing is paused for {mins} minute{'s' if mins != 1 else ''}."}
        code = str(secrets.randbelow(10 ** 6)).zfill(6)
        token = secrets.token_urlsafe(24)
        exp = _now() + PAIR_TTL
        with self.lock:
            self.pairing = {"code": code, "token": token, "expires": exp}
        base = self.secure_base() or f"http://{self.lan_ip()}:{self.port}"
        url = f"{base}/p#{token}"
        return {"code": code, "qr_svg": totp.qr_svg(url), "url": url, "expires": int(exp)}

    def cancel_pairing(self):
        with self.lock:
            self.pairing = None

    def unpair(self, device_id):
        with self.lock:
            before = len(self.data["devices"])
            gone = [d for d in self.data["devices"] if d["id"] == device_id]
            self.data["devices"] = [d for d in self.data["devices"] if d["id"] != device_id]
            self.data["passkeys"] = [p for p in self.data["passkeys"] if p["device"] != device_id]
            self.challenges = {k: v for k, v in self.challenges.items() if not k.startswith(device_id + ":")}
            self._save()
        if gone:
            self._log(f"Phone unpaired: {gone[0]['name']}")
        return len(self.data["devices"]) < before

    def has_passkeys(self):
        return bool(self.data["passkeys"])

    def new_verify(self, title, line, rows, button, on_done, via=""):
        """A one-time /verify page for Telegram: the user confirms with a passkey on their phone.

        on_done() runs once after a good signature and returns a line to show on the page.
        Returns the page's address, or "" when no secure page or no passkey is available."""
        base = self.secure_base()
        if not base or not self.running or not self.has_passkeys():
            return ""
        tok = secrets.token_urlsafe(24)
        with self.lock:
            now = _now()
            self.verifies = {k: v for k, v in self.verifies.items() if v["exp"] > now and not v["used"]}
            self.verifies[tok] = {"title": str(title)[:120], "line": str(line)[:400],
                                  "rows": [[str(k)[:40], str(v)[:120]] for k, v in (rows or [])][:6],
                                  "button": str(button)[:60], "via": str(via)[:80], "on_done": on_done,
                                  "exp": now + VERIFY_TTL, "used": False, "challenge": None}
        return f"{base}/verify#{tok}"

    # ------------------------------------------------------------ request handling
    def handle(self, h, method):
        try:
            self._handle(h, method)
        except _Reply as r:
            if r.code >= 400:
                h.close_connection = True      # the body may not have been read
            self._send(h, r.code, r.obj)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa: BLE001
            try:
                self._send(h, 500, {"error": "Something went wrong on the computer."})
            except OSError:
                pass
            if os.environ.get("AIOS_DEBUG"):
                import traceback
                traceback.print_exception(e)

    def _security_headers(self, h):
        h.send_header("X-Content-Type-Options", "nosniff")
        h.send_header("Referrer-Policy", "no-referrer")
        h.send_header("X-Frame-Options", "DENY")
        h.send_header("Cross-Origin-Opener-Policy", "same-origin")
        h.send_header("Cross-Origin-Resource-Policy", "same-origin")
        h.send_header("Permissions-Policy", "camera=(), geolocation=(), microphone=(self)")

    def _send(self, h, code, obj):
        body = json.dumps(obj).encode()
        h.send_response(code)
        h.send_header("Content-Type", "application/json")
        h.send_header("Content-Length", str(len(body)))
        h.send_header("Cache-Control", "no-store")
        self._security_headers(h)
        h.end_headers()
        if h.command != "HEAD":
            h.wfile.write(body)

    def _send_file(self, h, name, ctype):
        try:
            with open(os.path.join(self.web_dir, name), "rb") as f:
                body = f.read()
        except OSError:
            raise _Reply(404, {"error": "not found"}) from None
        h.send_response(200)
        h.send_header("Content-Type", ctype)
        h.send_header("Content-Length", str(len(body)))
        h.send_header("Cache-Control", "no-cache")
        self._security_headers(h)
        if ctype.startswith("text/html"):
            h.send_header("Content-Security-Policy", CSP)
        if name == "sw.js":
            h.send_header("Service-Worker-Allowed", "/")
        h.end_headers()
        if h.command != "HEAD":
            h.wfile.write(body)

    def _host_ok(self, host):
        if not host:
            return False
        name = _split_host(host)
        if _is_ip(name):
            return True
        names = {"localhost", "agent-os.local"}
        try:
            hn = socket.gethostname().lower()
            names |= {hn, hn + ".local"}
        except OSError:
            pass
        if hasattr(self.a, "host_names"):
            try:
                names |= {str(n).lower() for n in self.a.host_names()}
            except Exception:  # noqa: BLE001
                pass
        sh = self._secure_host()
        if sh:
            names.add(_split_host(sh))
        return name in names

    def _is_secure(self, host):
        sh = self._secure_host()
        return bool(sh) and host.lower() == sh

    def _handle(self, h, method):
        u = urllib.parse.urlsplit(h.path)
        path = u.path
        host = (h.headers.get("Host") or "").strip()
        if not self._host_ok(host):
            raise _Reply(421, {"error": "This address is not one of this computer's names."})
        if method in ("GET", "HEAD") and (path in PAGES or path in STATIC):
            name, ctype = STATIC.get(path, STATIC["/index.html"])
            return self._send_file(h, name, ctype)
        if not path.startswith("/phone/api/"):
            raise _Reply(404, {"error": "not found"})
        # A browser on another site must not reach this API, even through the phone's own browser.
        origin = h.headers.get("Origin")
        if origin is not None:
            o = urllib.parse.urlsplit(origin)
            want = "https" if self._is_secure(host) else "http"
            if o.scheme != want or o.netloc.lower() != host.lower():
                raise _Reply(403, {"error": "Only the Svareon page from this computer can use this."})
        sfs = h.headers.get("Sec-Fetch-Site")
        if sfs is not None and sfs not in ("same-origin", "none"):
            raise _Reply(403, {"error": "Only the Svareon page from this computer can use this."})
        if method not in ("GET", "POST"):
            raise _Reply(405, {"error": "not allowed"})
        if method != "POST" and (h.headers.get("Content-Length") or "0") != "0":
            h.close_connection = True          # a body we don't read must not be taken as the next request
        ep = path[len("/phone/api/"):].rstrip("/")
        body = self._body(h, VOICE_LIMIT if ep == "voice" else BODY_LIMIT) if method == "POST" else {}
        ctx = {"host": host, "secure": self._is_secure(host), "ua": h.headers.get("User-Agent", "")}
        open_eps = {("GET", "hello"): self.api_hello, ("POST", "pair/info"): self.api_pair_info,
                    ("POST", "pair"): self.api_pair, ("POST", "pair/cancel"): self.api_pair_cancel,
                    ("POST", "verify/info"): self.api_verify_info, ("POST", "verify/finish"): self.api_verify_finish}
        fn = open_eps.get((method, ep))
        if fn:
            return self._send(h, 200, fn(body, ctx))
        dev = self._device(h.headers.get("X-Phone-Key", ""))
        if not dev:
            raise _Reply(401, {"error": "This phone isn't connected any more. Pair it again in Settings, Phone on the computer.",
                               "unpaired": True})
        ctx["dev"] = dev
        keyed = {("GET", "state"): self.api_state, ("POST", "ask"): self.api_ask, ("POST", "decide"): self.api_decide,
                 ("POST", "stop"): self.api_stop, ("POST", "resume"): self.api_resume,
                 ("GET", "history"): self.api_history, ("POST", "rerun"): self.api_rerun,
                 ("POST", "reply"): self.api_reply, ("POST", "undo"): self.api_undo,
                 ("POST", "challenge"): self.api_challenge, ("POST", "passkey/begin"): self.api_passkey_begin,
                 ("POST", "passkey/finish"): self.api_passkey_finish, ("POST", "unpair"): self.api_unpair_self,
                 ("POST", "voice"): self.api_voice}
        fn = keyed.get((method, ep))
        if not fn:
            raise _Reply(404, {"error": "not found"})
        return self._send(h, 200, fn(body, ctx))

    def _body(self, h, limit):
        try:
            n = int(h.headers.get("Content-Length") or 0)
        except ValueError:
            raise _Reply(400, {"error": "bad length"}) from None
        if n > limit:
            raise _Reply(413, {"error": "That is too big to send."})
        if n and not (h.headers.get("Content-Type") or "").lower().startswith("application/json"):
            raise _Reply(415, {"error": "Send JSON."})
        if not n:
            return {}
        raw = h.rfile.read(n)
        try:
            d = json.loads(raw, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
        except ValueError:
            raise _Reply(400, {"error": "Send JSON."}) from None
        if not isinstance(d, dict):
            raise _Reply(400, {"error": "Send a JSON object."})
        return d

    def _device(self, key):
        key = str(key or "")
        if len(key) < 20 or len(key) > 200:
            return None
        hk = _hash_key(key)
        found = None
        with self.lock:
            for d in self.data["devices"]:
                if hmac.compare_digest(d["hash"], hk):
                    found = d
            if found:
                now = _now()
                found["last_seen"] = int(now)
                if now - self._saved_seen > 60:
                    self._saved_seen = now
                    self._save()
        return found

    # ------------------------------------------------------------ open endpoints
    def api_hello(self, b, ctx):
        return {"ok": True, "theme": self._theme(), "secure": ctx["secure"],
                "pairing": bool(self.pairing and self.pairing["expires"] > _now())}

    def _pair_fail(self):
        now = _now()
        with self.lock:
            self.pair_fails = [t for t in self.pair_fails if now - t < PAIR_LOCK_S] + [now]
            if len(self.pair_fails) >= PAIR_MAX_FAILS:
                self.data["pair_lock_until"] = now + PAIR_LOCK_S
                self.pair_fails = []
                self.pairing = None
                self._save()
                self._log("Phone pairing paused for 10 minutes after 5 wrong tries")
                raise _Reply(429, {"error": "Too many wrong tries. Pairing is paused for 10 minutes.", "locked": True})

    def _pair_match(self, b):
        """The live pairing if the body's token or code matches it; counts wrong tries."""
        if self._pair_locked():
            raise _Reply(429, {"error": "Too many wrong tries. Pairing is paused for 10 minutes.", "locked": True})
        p = self.pairing
        tok, code = str(b.get("token") or ""), totp.clean_code(b.get("code"))
        if not tok and not code:
            raise _Reply(400, {"error": "Type the 6-digit code your computer shows."})
        ok = False
        if p and p["expires"] > _now():
            if tok:
                ok = hmac.compare_digest(tok.encode(), p["token"].encode())
            else:
                ok = hmac.compare_digest(code.encode(), p["code"].encode())
        if not ok:
            expired = bool(p) and p["expires"] <= _now()
            if p and not expired:
                # Wrong tries count only while a pairing is open, so nobody on the Wi-Fi can keep pairing locked.
                self._pair_fail()
            if expired or not p:
                raise _Reply(410, {"error": "That code has ended. Make a new one in Settings, Phone on the computer.",
                                   "expired": True})
            raise _Reply(403, {"error": "That code doesn't match. Check the code on the computer and try again."})
        return p

    def api_pair_info(self, b, ctx):
        p = self._pair_match(b)
        return {"code": p["code"], "computer": self._name(), "expires": int(p["expires"]), "theme": self._theme()}

    def api_pair_cancel(self, b, ctx):
        self._pair_match(b)
        self.cancel_pairing()
        self._log("Phone pairing cancelled from the phone: the codes didn't match")
        return {"ok": True}

    def api_pair(self, b, ctx):
        with self.lock:
            self._pair_match(b)
            self.pairing = None              # single use
            key = secrets.token_urlsafe(32)
            dev = {"id": secrets.token_hex(6),
                   "name": unique_name(device_name(ctx["ua"]), {d["name"] for d in self.data["devices"]}), "hash": _hash_key(key),
                   "paired": int(_now()), "last_seen": int(_now()), "fresh_until": _now() + FRESH_PAIR_S}
            self.data["devices"].append(dev)
            self.pair_fails = []
            self._save()
        self._log(f"Phone paired: {dev['name']}")
        return {"key": key, "device": {"id": dev["id"], "name": dev["name"]}, "computer": self._name(),
                "theme": self._theme(), "secure": ctx["secure"], "totp": self.auth.is_set()}

    def api_verify_info(self, b, ctx):
        v = self._verify_entry(b)
        if not ctx["secure"]:
            raise _Reply(400, {"error": "This check doesn't work in this version. Use your authenticator code."})
        c = secrets.token_bytes(32)
        with self.lock:
            v["challenge"] = c
            v["c_exp"] = _now() + CHALLENGE_TTL
        rp = _split_host(self._secure_host())
        return {"title": v["title"], "line": v["line"], "rows": v["rows"], "button": v["button"], "via": v["via"],
                "computer": self._name(), "theme": self._theme(),
                "options": webauthn.request_options(rp, c, [p["cred_id"] for p in self.data["passkeys"]])}

    def api_verify_finish(self, b, ctx):
        v = self._verify_entry(b)
        if not ctx["secure"] or not v.get("challenge") or v.get("c_exp", 0) < _now():
            raise _Reply(400, {"error": "Start the check again."})
        with self.lock:
            c, v["challenge"] = v["challenge"], None       # one try per challenge
        self._check_assertion(b.get("assertion"), c, None)
        with self.lock:
            if v["used"]:
                raise _Reply(410, {"error": "This check was already used."})
            v["used"] = True
        try:
            msg = v["on_done"]() or "Done. You can go back to Telegram."
        except Exception:  # noqa: BLE001
            msg = "Your check passed, but the computer could not finish the step. Look at Telegram or the computer."
        return {"ok": True, "message": str(msg)[:300]}

    def _verify_entry(self, b):
        tok = str(b.get("token") or "")
        with self.lock:
            for k, v in self.verifies.items():
                if tok and hmac.compare_digest(k.encode(), tok.encode()):
                    if v["used"] or v["exp"] < _now():
                        raise _Reply(410, {"error": "This check has ended. Ask again in Telegram."})
                    return v
        raise _Reply(404, {"error": "This check has ended. Ask again in Telegram."})

    # ------------------------------------------------------------ second factor
    def _check_assertion(self, a, challenge, device_id):
        if not isinstance(a, dict):
            raise _Reply(400, {"error": "Confirm with your fingerprint or face."})
        cid = str(a.get("id") or "")
        with self.lock:
            cred = next((p for p in self.data["passkeys"] if hmac.compare_digest(p["cred_id"].encode(), cid.encode())), None)
        if not cred or (device_id and cred["device"] != device_id):
            raise _Reply(403, {"error": "This passkey isn't known on the computer. Set it up again on the Safety tab."})
        base = self.secure_base()
        try:
            n = webauthn.verify_assertion(cred, webauthn.unb64u(a.get("clientDataJSON") or ""),
                                          webauthn.unb64u(a.get("authenticatorData") or ""),
                                          webauthn.unb64u(a.get("signature") or ""), challenge, base,
                                          _split_host(self._secure_host()))
        except (webauthn.WebAuthnError, ValueError, TypeError) as e:
            self._log(f"Passkey check refused: {e}")
            raise _Reply(403, {"error": "The passkey check didn't pass. Try again."}) from None
        with self.lock:
            cred["sign_count"] = n
            cred["last_used"] = int(_now())
            self._save()
        return True

    def _second_check(self, b, ctx, purpose):
        """A fresh authenticator code or a passkey signature for this step. Returns how it was checked."""
        dev = ctx["dev"]
        if b.get("assertion") is not None:
            if not ctx["secure"]:
                raise _Reply(400, {"error": "Passkeys don't work in this version. Use your authenticator code."})
            with self.lock:
                ch = self.challenges.pop(dev["id"] + ":" + purpose, None)
            if not ch or ch["exp"] < _now():
                raise _Reply(400, {"error": "Start the check again."})
            self._check_assertion(b["assertion"], ch["c"], dev["id"])
            return "passkey"
        code = b.get("code")
        if code in (None, ""):
            raise _Reply(400, {"error": "Type the 6-digit code from your authenticator app.", "need_check": True,
                               "totp": self.auth.is_set()})
        ok, why = self.auth.verify(code, channel="phone")
        if not ok:
            self._log(f"Authenticator code refused from {dev['name']}")
            raise _Reply(403, {"error": why, "need_check": True})
        return "authenticator code"

    # ------------------------------------------------------------ keyed endpoints
    def _snapshot(self):
        try:
            return self.a.snapshot() or {}
        except Exception:  # noqa: BLE001
            return {}

    @staticmethod
    def _card_for_phone(n):
        req = n.get("request") or {}
        kind = req.get("kind", "")
        ok = kind in PHONE_KINDS
        out = {"task": n.get("task"), "title": n.get("title", ""), "request": req.get("id"), "kind": kind,
               "ok_here": ok, "asked": req.get("asked")}
        if ok:
            out["card"] = req.get("card") if isinstance(req.get("card"), dict) else {}
            out["reason"] = str(req.get("reason") or "")[:400]
        else:
            # Other cards may show file names or commands: the phone only learns that something waits.
            out["note"] = AT_COMPUTER
        return out

    def api_state(self, b, ctx):
        s = self._snapshot()
        dev = ctx["dev"]
        stats = s.get("stats") or {}
        return {"computer": self._name(), "theme": self._theme(), "time": int(_now()),
                "mode": "tunnel" if ctx["secure"] else "wifi", "secure": ctx["secure"],
                "frozen": bool(s.get("frozen")), "frozen_summary": str(s.get("frozen_summary") or ""),
                "acting": s.get("acting") or None,
                "needs": [self._card_for_phone(n) for n in (s.get("needs") or [])][:20],
                "running": [{k: r.get(k) for k in ("id", "title", "state", "pct")} for r in (s.get("running") or [])][:12],
                "pinned": [{k: p.get(k) for k in ("title", "value", "when")} for p in (s.get("pinned") or [])][:4],
                "stats": {"actions": int(stats.get("actions") or 0), "asked": int(stats.get("asked") or 0),
                          "blocked": int(stats.get("blocked") or 0)},
                "blocked": [{"time": x.get("time"), "text": str(x.get("text") or "")[:200]} for x in (s.get("blocked") or [])][:3],
                "device": {"id": dev["id"], "name": dev["name"],
                           "passkey": any(p["device"] == dev["id"] for p in self.data["passkeys"]),
                           "fresh": float(dev.get("fresh_until") or 0) > _now()},
                "totp": self.auth.is_set(),
                "can": {"voice": hasattr(self.a, "transcribe") and ctx["secure"], "rerun": hasattr(self.a, "rerun"),
                        "reply": hasattr(self.a, "reply"), "undo": hasattr(self.a, "undo")}}

    def api_ask(self, b, ctx):
        text = str(b.get("text") or "").strip()[:ASK_LIMIT]
        if not text:
            raise _Reply(400, {"error": "Write a request first."})
        if self._snapshot().get("frozen"):
            raise _Reply(409, {"error": "AI is stopped. Resume to send requests.", "frozen": True})
        r = self.a.new_request(text, source="phone") or {}
        if r.get("error"):
            raise _Reply(400, {"error": str(r["error"])[:300]})
        return {"ok": True, "id": r.get("id"), "title": r.get("title", "")}

    def _find_card(self, task, req):
        for n in self._snapshot().get("needs") or []:
            r = n.get("request") or {}
            if str(n.get("task")) == str(task) and str(r.get("id")) == str(req):
                return n
        return None

    def api_decide(self, b, ctx):
        n = self._find_card(b.get("task"), b.get("request"))
        if not n:
            raise _Reply(409, {"error": "This card was already answered, or its task stopped.", "gone": True})
        kind = (n.get("request") or {}).get("kind", "")
        dec = b.get("decision")
        if dec not in ("approve", "decline"):
            raise _Reply(400, {"error": "bad decision"})
        # Saying no is safe, so any card can be declined from here; a yes only for mail, invites and settings.
        if kind not in PHONE_KINDS and (dec == "approve" or kind in ("ask", "input", "card")):
            raise _Reply(403, {"error": AT_COMPUTER, "at_computer": True})
        how = "device key"
        if dec == "approve":
            how = self._second_check(b, ctx, "approve")
        ok = self.a.decide(n["task"], n["request"]["id"], "once" if dec == "approve" else "deny", source="phone",
                           **self._via_args(how, ctx["dev"]["name"]))
        if not ok:
            raise _Reply(409, {"error": "This card was already answered, or its task stopped.", "gone": True})
        self._log(f"{'Approved' if dec == 'approve' else 'Declined'} from {ctx['dev']['name']} ({how}): {n.get('title', '')}"[:300])
        return {"ok": True, "how": how}

    def _via_args(self, check, device):
        """check and device for the adapter's decide(), when it takes them (an older adapter doesn't)."""
        try:
            import inspect
            params = inspect.signature(self.a.decide).parameters
        except (TypeError, ValueError):
            return {}
        return {"check": check, "device": device} if "check" in params else {}

    def api_stop(self, b, ctx):
        r = self.a.stop(source="phone") or {}
        self._log(f"Stop pressed on {ctx['dev']['name']}")
        return {"ok": bool(r.get("ok", True)), "summary": str(r.get("summary") or "")}

    def api_resume(self, b, ctx):
        how = self._second_check(b, ctx, "resume")
        r = self.a.resume(source="phone") or {}
        self._log(f"Resume pressed on {ctx['dev']['name']} ({how})")
        return {"ok": bool(r.get("ok", True)), "summary": str(r.get("summary") or "")}

    def api_history(self, b, ctx):
        try:
            items = self.a.history(20) or []
        except Exception:  # noqa: BLE001
            items = []
        keep = ("id", "title", "kind", "result", "ts", "answer")
        return {"items": [{k: (str(it.get(k) or "")[:600] if k in ("answer", "title") else it.get(k)) for k in keep}
                          for it in items][:20]}

    def api_rerun(self, b, ctx):
        if not hasattr(self.a, "rerun"):
            raise _Reply(404, {"error": "not found"})
        if self._snapshot().get("frozen"):
            raise _Reply(409, {"error": "AI is stopped. Resume to send requests.", "frozen": True})
        r = self.a.rerun(str(b.get("task") or ""), source="phone") or {}
        if r.get("error"):
            raise _Reply(400, {"error": str(r["error"])[:300]})
        return {"ok": True, "id": r.get("id")}

    def api_reply(self, b, ctx):
        if not hasattr(self.a, "reply"):
            raise _Reply(404, {"error": "not found"})
        text = str(b.get("text") or "").strip()[:ASK_LIMIT]
        if not text:
            raise _Reply(400, {"error": "Write a request first."})
        if self._snapshot().get("frozen"):
            raise _Reply(409, {"error": "AI is stopped. Resume to send requests.", "frozen": True})
        r = self.a.reply(str(b.get("task") or ""), text, source="phone") or {}
        if r.get("error"):
            raise _Reply(400, {"error": str(r["error"])[:300]})
        return {"ok": True, "id": r.get("id")}

    def api_undo(self, b, ctx):
        if not hasattr(self.a, "undo"):
            raise _Reply(404, {"error": "not found"})
        ok = bool(self.a.undo(str(b.get("task") or ""), str(b.get("request") or ""), source="phone"))
        if ok:
            self._log(f"Undo pressed on {ctx['dev']['name']}")
        return {"ok": ok}

    def api_challenge(self, b, ctx):
        purpose = b.get("purpose")
        if purpose not in ("approve", "resume"):
            raise _Reply(400, {"error": "bad purpose"})
        if not ctx["secure"]:
            raise _Reply(400, {"error": "Passkeys don't work in this version. Use your authenticator code."})
        dev = ctx["dev"]
        mine = [p["cred_id"] for p in self.data["passkeys"] if p["device"] == dev["id"]]
        if not mine:
            raise _Reply(400, {"error": "This phone has no passkey yet. Set one up on the Safety tab."})
        c = secrets.token_bytes(32)
        with self.lock:
            self.challenges[dev["id"] + ":" + purpose] = {"c": c, "exp": _now() + CHALLENGE_TTL}
        return {"options": webauthn.request_options(_split_host(self._secure_host()), c, mine)}

    def api_passkey_begin(self, b, ctx):
        if not ctx["secure"]:
            raise _Reply(400, {"error": "Passkeys don't work in this version. Use your authenticator code."})
        dev = ctx["dev"]
        if float(dev.get("fresh_until") or 0) <= _now():
            self._second_check(b, ctx, "passkey")      # an older pairing needs an authenticator code to add a passkey
        c = secrets.token_bytes(32)
        with self.lock:
            self.challenges[dev["id"] + ":register"] = {"c": c, "exp": _now() + CHALLENGE_TTL}
        mine = [p["cred_id"] for p in self.data["passkeys"] if p["device"] == dev["id"]]
        return {"options": webauthn.creation_options(_split_host(self._secure_host()), "Svareon on " + self._name(),
                                                     dev["id"].encode(), dev["name"], c, mine)}

    def api_passkey_finish(self, b, ctx):
        if not ctx["secure"]:
            raise _Reply(400, {"error": "Passkeys don't work in this version. Use your authenticator code."})
        dev = ctx["dev"]
        with self.lock:
            ch = self.challenges.pop(dev["id"] + ":register", None)
        if not ch or ch["exp"] < _now():
            raise _Reply(400, {"error": "Start again."})
        try:
            reg = webauthn.verify_registration(webauthn.unb64u(b.get("clientDataJSON") or ""),
                                               webauthn.unb64u(b.get("attestationObject") or ""),
                                               ch["c"], self.secure_base(), _split_host(self._secure_host()))
        except (webauthn.WebAuthnError, ValueError, TypeError) as e:
            self._log(f"Passkey setup refused: {e}")
            raise _Reply(400, {"error": "The passkey couldn't be set up. Try again."}) from None
        with self.lock:
            if any(p["cred_id"] == reg["cred_id"] for p in self.data["passkeys"]):
                raise _Reply(409, {"error": "This passkey is already set up."})
            reg.update({"device": dev["id"], "created": int(_now())})
            self.data["passkeys"].append(reg)
            dev["fresh_until"] = 0
            self._save()
        self._log(f"Passkey set up on {dev['name']}")
        return {"ok": True}

    def api_unpair_self(self, b, ctx):
        self.unpair(ctx["dev"]["id"])
        return {"ok": True}

    def api_voice(self, b, ctx):
        if not hasattr(self.a, "transcribe") or not ctx["secure"]:
            raise _Reply(404, {"error": "Voice notes aren't available here. Use your keyboard's microphone."})
        if self._snapshot().get("frozen"):
            raise _Reply(409, {"error": "AI is stopped. Resume to send requests.", "frozen": True})
        mime = str(b.get("mime") or "")
        if not re.match(r"^audio/[\w.+-]+(;.*)?$", mime):
            raise _Reply(400, {"error": "That isn't a voice note."})
        try:
            audio = base64.b64decode(str(b.get("audio") or ""), validate=True)
        except ValueError:
            raise _Reply(400, {"error": "That isn't a voice note."}) from None
        try:
            text = str(self.a.transcribe(audio, mime) or "").strip()[:ASK_LIMIT]
        except ValueError as e:          # the adapter's plain reason (too long, no voice model ...)
            raise _Reply(400, {"error": str(e)[:200] or "The voice note couldn't be turned into words."}) from None
        except Exception:  # noqa: BLE001
            raise _Reply(500, {"error": "The voice note couldn't be turned into words."}) from None
        if not text:
            raise _Reply(400, {"error": "No words were heard in the voice note."})
        r = self.a.new_request(text, source="phone") or {}
        if r.get("error"):
            raise _Reply(400, {"error": str(r["error"])[:300]})
        return {"ok": True, "id": r.get("id"), "text": text}


class _Reply(Exception):
    def __init__(self, code, obj):
        super().__init__(code)
        self.code, self.obj = code, obj


def _make_handler(ps):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Svareon"
        sys_version = ""
        protocol_version = "HTTP/1.1"
        timeout = 20

        def log_message(self, fmt, *args):
            if os.environ.get("AIOS_DEBUG"):
                import sys
                sys.stderr.write("phone: " + fmt % args + "\n")

        def do_GET(self):
            ps.handle(self, "GET")

        def do_HEAD(self):
            ps.handle(self, "HEAD" if self.path.startswith("/phone/api/") else "GET")

        def do_POST(self):
            ps.handle(self, "POST")

        def _no(self):
            ps.handle(self, self.command)

        do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _no

    return Handler
