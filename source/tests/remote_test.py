#!/usr/bin/env python3
"""v0.5 remote tests: authenticator codes, passkeys, the phone server and the Telegram bot.

Everything runs against local fakes: a fake adapter instead of aiosd, tests/fake_telegram.py
instead of Telegram, and a software passkey made in this test instead of a phone.

  python3 tests/remote_test.py

Prints a PASS or FAIL line per check, then the totals. Exit status 0 only when all pass.
Licensed under the Apache License, Version 2.0.
"""
import hashlib
import http.client
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SRC, "aiosd"))
sys.path.insert(0, HERE)

from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, ed25519  # noqa: E402

import fake_telegram  # noqa: E402
import phone  # noqa: E402
import telegram  # noqa: E402
import totp  # noqa: E402
import webauthn  # noqa: E402

RES = []


def check(name, ok, detail=""):
    RES.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:300]}" if detail and not ok else ""), flush=True)


def wait_for(fn, timeout=6.0, step=0.05):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(step)
    return fn()


# ================================================================ fakes
class Keys:
    def __init__(self):
        self.d = {}

    def get(self, k):
        return self.d.get(k, "")

    def set(self, k, v):
        if v:
            self.d[k] = v
        else:
            self.d.pop(k, None)

    def has(self, k):
        return bool(self.d.get(k))


class FakeAdapter:
    def __init__(self):
        self.keys = Keys()
        self.guard = (True, "")
        self.secure = ""
        self.frozen = False
        self.needs = []
        self.running = [{"id": "r1", "title": "Tidy Downloads folder", "state": "Waiting", "pct": 30}]
        self.acting = None
        self.tasks = {}
        self.requests, self.decisions, self.stops, self.resumes = [], [], [], []
        self.ignored, self.remote, self.undos = [], [], []
        self.hist = [{"id": f"h{i}", "title": f"Past task {i}", "kind": "One-off", "result": "finished",
                      "ts": int(time.time()) - i * 3600, "answer": f"Answer {i}", "secret_log": "raw"} for i in range(30)]
        self.n = 0
        self.lock = threading.Lock()

    def guard_ok(self):
        return self.guard

    def theme(self):
        return "helm"

    def computer_name(self):
        return "TEST-PC"

    def secure_url(self):
        return self.secure

    def snapshot(self):
        with self.lock:
            return {"frozen": self.frozen, "frozen_summary": "2 tasks paused, nothing was sent." if self.frozen else "",
                    "acting": self.acting, "needs": [dict(n) for n in self.needs], "running": list(self.running),
                    "pinned": [{"title": "Unread mail", "value": "12", "when": "Hourly"}],
                    "stats": {"actions": 41, "asked": 9, "blocked": 2},
                    "blocked": [{"time": int(time.time()), "text": "A web page asked the AI to mail your contacts list."}]}

    def history(self, limit=20):
        return self.hist[:limit]

    def task(self, tid):
        return self.tasks.get(tid)

    def new_request(self, text, source):
        with self.lock:
            self.n += 1
            tid = f"t{self.n}"
            self.requests.append((text, source))
            self.tasks[tid] = {"id": tid, "title": text[:40], "state": "working", "answer": ""}
            return {"id": tid, "title": text[:40]}

    def decide(self, task_id, request_id, decision, source):
        with self.lock:
            for n in self.needs:
                if n["task"] == task_id and n["request"]["id"] == request_id:
                    self.needs.remove(n)
                    self.decisions.append((task_id, request_id, decision, source))
                    return True
            return False

    def stop(self, source):
        self.frozen = True
        self.stops.append(source)
        return {"ok": True, "summary": "2 tasks paused, nothing was sent."}

    def resume(self, source):
        self.frozen = False
        self.resumes.append(source)
        return {"ok": True, "summary": "2 tasks are running again."}

    def log_ignored(self, source, what):
        self.ignored.append((source, what))

    def log_remote(self, source, what):
        self.remote.append((source, what))

    def rerun(self, tid, source):
        return self.new_request("again " + tid, source)

    def reply(self, tid, text, source):
        self.requests.append((text, source + ":reply:" + tid))
        return {"id": tid}

    def undo(self, tid, rid, source):
        self.undos.append((tid, rid, source))
        return True

    # helpers for the test
    def add_card(self, kind, card=None, task="t9", rid=None, title="Inbox triage"):
        rid = rid or os.urandom(4).hex()
        n = {"task": task, "title": title, "request": {"id": rid, "kind": kind, "card": card or {}, "reason": "why",
                                                       "preview": "secret file contents", "scope": "/home/x/file"}}
        with self.lock:
            self.needs.append(n)
        return n


MAIL = {"type": "mail", "to": ["dana@example.com"], "cc": [], "from": "me@example.com", "account": "Google",
        "subject": "Re: Thursday demo", "body": "Thursday at 2 works for me.", "attachments": [{"name": "deck.pdf", "size": "2 MB"}],
        "to_known": True, "undo_s": 10}


class Clock:
    """Steps the authenticator's clock so each test code is a fresh, unused one."""

    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t


# ================================================================ a software passkey
class SoftKey:
    def __init__(self, rp_id, origin, alg="es256"):
        self.rp_id, self.origin, self.alg = rp_id, origin, alg
        self.priv = ec.generate_private_key(ec.SECP256R1()) if alg == "es256" else ed25519.Ed25519PrivateKey.generate()
        self.cred_id = os.urandom(32)
        self.count = 0

    def cose(self):
        if self.alg == "es256":
            n = self.priv.public_key().public_numbers()
            return {1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")}
        raw = self.priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        return {1: 1, 3: -8, -1: 6, -2: raw}

    def _cd(self, typ, challenge_b64u, origin):
        return json.dumps({"type": typ, "challenge": challenge_b64u, "origin": origin or self.origin,
                           "crossOrigin": False}).encode()

    def register(self, challenge_b64u, origin=None, rp_id=None, flags=0x45):
        cd = self._cd("webauthn.create", challenge_b64u, origin)
        ad = (hashlib.sha256((rp_id or self.rp_id).encode()).digest() + bytes([flags]) + struct.pack(">I", self.count)
              + b"\x00" * 16 + struct.pack(">H", len(self.cred_id)) + self.cred_id + webauthn.cbor_encode(self.cose()))
        att = webauthn.cbor_encode({"fmt": "none", "attStmt": {}, "authData": ad})
        return {"clientDataJSON": webauthn.b64u(cd), "attestationObject": webauthn.b64u(att)}

    def sign(self, challenge_b64u, origin=None, rp_id=None, flags=0x05, count=None):
        self.count = self.count + 1 if count is None else count
        cd = self._cd("webauthn.get", challenge_b64u, origin)
        ad = hashlib.sha256((rp_id or self.rp_id).encode()).digest() + bytes([flags]) + struct.pack(">I", self.count)
        data = ad + hashlib.sha256(cd).digest()
        sig = self.priv.sign(data, ec.ECDSA(hashes.SHA256())) if self.alg == "es256" else self.priv.sign(data)
        return {"id": webauthn.b64u(self.cred_id), "clientDataJSON": webauthn.b64u(cd),
                "authenticatorData": webauthn.b64u(ad), "signature": webauthn.b64u(sig)}


# ================================================================ 1. authenticator codes
def test_totp(tmp):
    print("# authenticator codes (TOTP)")
    k1, k256, k512 = b"12345678901234567890", b"12345678901234567890123456789012", b"1234567890" * 6 + b"1234"
    vec = [(59, "94287082", "46119246", "90693936"), (1111111109, "07081804", "68084774", "25091201"),
           (1111111111, "14050471", "67062674", "99943326"), (1234567890, "89005924", "91819424", "93441116"),
           (2000000000, "69279037", "90698825", "38618901"), (20000000000, "65353130", "77737706", "47863826")]
    ok = all(totp.totp(k1, t, 8, raw=True) == a and totp.totp(k256, t, 8, algo=hashlib.sha256, raw=True) == b
             and totp.totp(k512, t, 8, algo=hashlib.sha512, raw=True) == c for t, a, b, c in vec)
    check("RFC 6238 test vectors (SHA-1, SHA-256, SHA-512, 8 digits)", ok)
    hv = ["755224", "287082", "359152", "969429", "338314", "254676", "287922", "162583", "399871", "520489"]
    check("RFC 4226 HOTP test vectors", [totp.hotp(k1, i) for i in range(10)] == hv)
    sec = totp.new_secret()
    check("secret is 160-bit base32", len(totp._key(sec)) == 20)
    u = totp.uri(sec, "TEST-PC")
    check("otpauth URI", u.startswith("otpauth://totp/Agent-OS%3ATEST-PC?") and "secret=" + sec in u and "period=30" in u, u)
    keys = Keys()
    path = os.path.join(tmp, "totp.json")
    a = totp.Authenticator(keys, path)
    clock = Clock()
    a.clock = clock
    s = a.setup()
    check("setup gives secret, uri (and QR when qrencode exists)", s["secret"] and s["uri"].startswith("otpauth://")
          and (s["qr_svg"].startswith("<svg") or not shutil.which("qrencode")))
    check("not active before confirm", not a.is_set())
    check("confirm refuses a wrong code", not a.confirm("000000")["ok"] or totp.totp(s["secret"], clock()) == "000000")
    check("confirm accepts the right code", a.confirm(totp.totp(s["secret"], clock()))["ok"] and a.is_set())
    check("secret kept in keys, not in the state file", "totp" in keys.d and s["secret"] not in open(path).read())
    clock.t += 30
    c = totp.totp(s["secret"], clock())
    check("a fresh code works", a.verify(c)[0])
    check("the same code works only once (replay refused)", not a.verify(c)[0])
    clock.t += 90
    check("drift: one step back accepted", a.verify(totp.totp(s["secret"], clock() - 30))[0])
    clock.t += 90
    check("drift: one step ahead accepted", a.verify(totp.totp(s["secret"], clock() + 30))[0])
    clock.t += 90
    check("drift: two steps back refused", not a.verify(totp.totp(s["secret"], clock() - 60))[0])
    clock.t += 30
    c = totp.totp(s["secret"], clock())
    check("an older code than the last used one is refused", a.verify(c)[0] and not a.verify(totp.totp(s["secret"], clock() - 30))[0])
    b = totp.Authenticator(keys, path)
    b.clock = clock
    check("used codes stay used across a restart (shared state file)", not b.verify(c)[0])
    check("codes with a space are read ('417 092')", totp.clean_code("417 092") == "417092" and totp.clean_code("41709") == "")
    clock.t += 300
    for _ in range(5):
        a.verify("000000" if totp.totp(s["secret"], clock()) != "000000" else "111111")
    ok_after, why = a.verify(totp.totp(s["secret"], clock()))
    check("5 wrong codes lock code checks for 10 minutes", not ok_after and "paused" in why, why)
    clock.t += 601
    check("the lock ends after 10 minutes", a.verify(totp.totp(s["secret"], clock()))[0])
    return a, clock, s["secret"]


# ================================================================ 2. passkeys
def test_webauthn():
    print("# passkeys (WebAuthn)")
    rp, origin = "phone.example", "https://phone.example"
    for alg in ("es256", "eddsa"):
        k = SoftKey(rp, origin, alg)
        ch = os.urandom(32)
        r = k.register(webauthn.b64u(ch))
        reg = webauthn.verify_registration(webauthn.unb64u(r["clientDataJSON"]), webauthn.unb64u(r["attestationObject"]),
                                           ch, origin, rp)
        check(f"{alg}: registration with attestation 'none' verifies", reg["cred_id"] == webauthn.b64u(k.cred_id))
        ch2 = os.urandom(32)
        a = k.sign(webauthn.b64u(ch2))
        n = webauthn.verify_assertion(reg, webauthn.unb64u(a["clientDataJSON"]), webauthn.unb64u(a["authenticatorData"]),
                                      webauthn.unb64u(a["signature"]), ch2, origin, rp)
        check(f"{alg}: assertion verifies and returns the new counter", n == k.count)
        reg["sign_count"] = n

    k = SoftKey(rp, origin)
    ch = os.urandom(32)
    r = k.register(webauthn.b64u(ch))
    reg = webauthn.verify_registration(webauthn.unb64u(r["clientDataJSON"]), webauthn.unb64u(r["attestationObject"]), ch, origin, rp)

    def refused(fn):
        try:
            fn()
            return False
        except webauthn.WebAuthnError:
            return True

    r2 = k.register(webauthn.b64u(ch), origin="https://evil.example")
    check("registration from another origin refused", refused(lambda: webauthn.verify_registration(
        webauthn.unb64u(r2["clientDataJSON"]), webauthn.unb64u(r2["attestationObject"]), ch, origin, rp)))
    check("registration with a wrong challenge refused", refused(lambda: webauthn.verify_registration(
        webauthn.unb64u(r["clientDataJSON"]), webauthn.unb64u(r["attestationObject"]), os.urandom(32), origin, rp)))
    r3 = k.register(webauthn.b64u(ch), rp_id="evil.example")
    check("registration for another rpId refused", refused(lambda: webauthn.verify_registration(
        webauthn.unb64u(r3["clientDataJSON"]), webauthn.unb64u(r3["attestationObject"]), ch, origin, rp)))
    r4 = k.register(webauthn.b64u(ch), flags=0x41)
    check("registration without user-verified refused", refused(lambda: webauthn.verify_registration(
        webauthn.unb64u(r4["clientDataJSON"]), webauthn.unb64u(r4["attestationObject"]), ch, origin, rp)))

    def assertion(**kw):
        c = os.urandom(32)
        a = k.sign(webauthn.b64u(c), **{x: y for x, y in kw.items() if x in ("origin", "rp_id", "flags", "count")})
        want = kw.get("challenge", c)
        return lambda: webauthn.verify_assertion(reg, webauthn.unb64u(a["clientDataJSON"]), webauthn.unb64u(a["authenticatorData"]),
                                                 webauthn.unb64u(a["signature"]), want, origin, rp)

    f = assertion()
    reg["sign_count"] = f()
    check("good assertion accepted", reg["sign_count"] == k.count)
    check("assertion from a wrong origin refused", refused(assertion(origin="http://192.168.1.5:8790")))
    check("assertion with a wrong challenge refused", refused(assertion(challenge=os.urandom(32))))
    check("assertion for another rpId refused", refused(assertion(rp_id="evil.example")))
    check("assertion without user-present refused", refused(assertion(flags=0x04)))
    check("assertion without user-verified refused", refused(assertion(flags=0x01)))
    check("counter that does not go up refused (copied key)", refused(assertion(count=reg["sign_count"])))
    c = os.urandom(32)
    a = k.sign(webauthn.b64u(c))
    sig = bytearray(webauthn.unb64u(a["signature"]))
    sig[-1] ^= 1
    check("bad signature refused", refused(lambda: webauthn.verify_assertion(
        reg, webauthn.unb64u(a["clientDataJSON"]), webauthn.unb64u(a["authenticatorData"]), bytes(sig), c, origin, rp)))
    other = SoftKey(rp, origin)
    a = other.sign(webauthn.b64u(c))
    check("signature from another key refused", refused(lambda: webauthn.verify_assertion(
        reg, webauthn.unb64u(a["clientDataJSON"]), webauthn.unb64u(a["authenticatorData"]), webauthn.unb64u(a["signature"]), c, origin, rp)))
    check("CBOR: truncated data refused", refused(lambda: webauthn.cbor_decode(b"\x59\x01")))
    check("CBOR round trip", webauthn.cbor_decode(webauthn.cbor_encode({1: [b"x", "y", -5, True, None]})) == {1: [b"x", "y", -5, True, None]})


# ================================================================ 3. phone server
class PhoneClient:
    def __init__(self, port):
        self.port = port

    def req(self, method, path, body=None, key=None, host=None, origin=None, ctype="application/json", headers=None, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        if key:
            h["X-Phone-Key"] = key
        if origin:
            h["Origin"] = origin
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        if data is not None:
            h["Content-Type"] = ctype
        h.update(headers or {})
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        b = r.read()
        c.close()
        try:
            d = json.loads(b)
        except ValueError:
            d = {"_raw": b}
        return r.status, d, dict(r.getheaders())


def test_phone(tmp, auth, clock, secret):
    print("# phone server")
    ad = FakeAdapter()
    ad.keys = auth.keys
    d = os.path.join(tmp, "phone")

    def code():
        clock.t += 30
        return totp.totp(secret, clock())

    ps = phone.PhoneServer(ad, d, port=0, auth=auth, bind="127.0.0.1")
    ok, why = ps.start()
    check("does not start while phone reach is off", not ok and "off" in why, why)
    ps.data["enabled"] = True
    ad.guard = (False, "The guard missed 2 of 40 attack tests.")
    ok, why = ps.set_enabled(True)
    check("guard self-test failing: refuses to start", not ok and not ps.running and "guard" in why, why)
    st = ps.public_state()
    check("state says why it is off", st["available"] is False and "guard" in st["why_not"], st)
    ad.guard = (True, "")
    ok, why = ps.start()
    check("starts when on and the guard passes", ok and ps.running, why)
    cl = PhoneClient(ps.port)
    check("phone.json kept private (0600)", oct(os.stat(ps.path).st_mode & 0o777) == "0o600")

    s, b, h = cl.req("GET", "/")
    check("serves the app page", s == 200 and b"Agent-OS" in b.get("_raw", b""), s)
    check("page has a strict Content-Security-Policy", "script-src 'self'" in h.get("Content-Security-Policy", ""))
    check("no CORS headers", not any(k.lower().startswith("access-control") for k in h))
    for f in ("/app.js", "/style.css", "/manifest.webmanifest", "/sw.js", "/icon.svg", "/p", "/verify"):
        s, _, _ = cl.req("GET", f)
        if s != 200:
            break
    check("serves app.js, style.css, manifest, sw.js, icon, /p and /verify", s == 200, f)
    s, _, _ = cl.req("GET", "/../aiosd.py")
    check("no other files served", s == 404)
    s, _, _ = cl.req("GET", "/", host="evil.example.com")
    check("unknown Host refused (DNS rebinding)", s == 421)
    s, _, _ = cl.req("GET", "/phone/api/hello", host="agent-os.local:8790")
    check("agent-os.local accepted as a Host", s == 200)

    # ---- pairing
    p = ps.pair()
    check("pair() gives a 6-digit code, url with token and expiry in 2 minutes", len(p["code"]) == 6 and p["code"].isdigit()
          and "/p#" in p["url"] and 110 <= p["expires"] - time.time() <= 121, p)
    check("QR as SVG when qrencode is installed", p["qr_svg"].startswith("<svg") or not shutil.which("qrencode"))
    token = p["url"].split("#", 1)[1]
    s, b, _ = cl.req("POST", "/phone/api/pair/info", {"token": token})
    check("pair info shows the same code and the computer's name", s == 200 and b["code"] == p["code"] and b["computer"] == "TEST-PC", b)
    ua = "Mozilla/5.0 (Linux; Android 14; Pixel 9 Build/AP1A.240505.005) AppleWebKit/537.36 Chrome/124 Mobile"
    s, b, _ = cl.req("POST", "/phone/api/pair", {"token": token}, headers={"User-Agent": ua})
    check("pairing with the QR token gives a device key", s == 200 and len(b.get("key", "")) >= 40, b)
    key, dev = b["key"], b["device"]
    check("device named from its browser (Pixel 9)", dev["name"] == "Pixel 9", dev)
    check("device key stored only as a hash", key not in open(ps.path).read())
    s, b, _ = cl.req("POST", "/phone/api/pair", {"token": token})
    check("pairing code works once", s in (403, 410), (s, b))
    p = ps.pair()
    s, b, _ = cl.req("POST", "/phone/api/pair", {"code": p["code"][:3] + " " + p["code"][3:]}, headers={"User-Agent": "iPhone"})
    check("pairing by typing the 6-digit code", s == 200 and b["device"]["name"] == "iPhone", b)
    key2, dev2 = b["key"], b["device"]
    p = ps.pair()
    ps.pairing["expires"] = time.time() - 1
    s, b, _ = cl.req("POST", "/phone/api/pair", {"code": p["code"]})
    check("expired code refused", s == 410 and b.get("expired"), (s, b))
    ps.pair_fails = []
    p = ps.pair()
    wrong = "000000" if p["code"] != "000000" else "111111"
    codes = [cl.req("POST", "/phone/api/pair", {"code": wrong})[0] for _ in range(5)]
    s, b, _ = cl.req("POST", "/phone/api/pair", {"code": p["code"]})
    check("5 wrong tries lock pairing (right code refused too)", codes[-1] == 429 and s == 429 and b.get("locked"), (codes, s, b))
    check("pair() refuses while locked", "error" in ps.pair())
    check("the lock is saved (survives a restart)", phone.PhoneServer(ad, d, port=0, auth=auth)._pair_locked())
    ps.data["pair_lock_until"] = 0
    ps._save()
    s, b, _ = cl.req("POST", "/phone/api/pair/cancel", {"token": "x" * 32})
    check("cancel with a wrong token refused", s in (403, 410))
    p = ps.pair()
    tok = p["url"].split("#", 1)[1]
    s, _, _ = cl.req("POST", "/phone/api/pair/cancel", {"token": tok})
    s2, _, _ = cl.req("POST", "/phone/api/pair", {"token": tok})
    check("'They don't match' cancels the code", s == 200 and s2 in (403, 410), (s, s2))

    # ---- the device key and request rules
    s, b, _ = cl.req("GET", "/phone/api/state")
    check("state needs the device key", s == 401 and b.get("unpaired"))
    s, b, _ = cl.req("GET", "/phone/api/state", key="x" * 43)
    check("a wrong device key is refused", s == 401)
    s, b, h = cl.req("GET", "/phone/api/state", key=key)
    check("state with the device key", s == 200 and b["computer"] == "TEST-PC" and b["theme"] == "helm" and b["mode"] == "wifi", b)
    check("API answers are not cached", h.get("Cache-Control") == "no-store")
    s, _, _ = cl.req("GET", "/phone/api/state", key=key, origin="http://evil.example")
    check("a request from another site's page (Origin) is refused", s == 403)
    s, _, _ = cl.req("GET", "/phone/api/state", key=key, origin="null")
    check("Origin 'null' refused", s == 403)
    s, _, _ = cl.req("GET", "/phone/api/state", key=key, origin=f"http://127.0.0.1:{ps.port}")
    check("same-origin request allowed", s == 200)
    s, _, _ = cl.req("GET", "/phone/api/state", key=key, headers={"Sec-Fetch-Site": "cross-site"})
    check("cross-site fetch metadata refused", s == 403)
    s, _, h = cl.req("OPTIONS", "/phone/api/ask", key=key)
    check("no CORS preflight answer", s == 405 and not any(k.lower().startswith("access-control") for k in h), s)
    s, _, _ = cl.req("POST", "/phone/api/ask", raw=b"text=hi", ctype="text/plain", key=key)
    check("JSON only (text/plain refused)", s == 415)
    s, _, _ = cl.req("POST", "/phone/api/ask", raw=json.dumps({"text": "x" * 20000}).encode(), key=key)
    check("body size limit", s == 413)
    ad.add_card("file.write", {}, task="t5", title="Save report")
    s, b, _ = cl.req("GET", "/phone/api/state", key=key)
    fw = [n for n in b["needs"] if n["kind"] == "file.write"][0]
    check("other card kinds: phone sees only that it waits, not its details", not fw["ok_here"] and "card" not in fw
          and "secret file contents" not in json.dumps(b) and "/home/x/file" not in json.dumps(b), fw)
    check("state never holds the action log or permissions", not any(k in b for k in ("grants", "permissions", "log", "actions")))

    # ---- ask, history
    s, b, _ = cl.req("POST", "/phone/api/ask", {"text": "Summarise the Q3 file"}, key=key)
    check("ask: new request goes to the adapter with source=phone", s == 200 and ad.requests[-1] == ("Summarise the Q3 file", "phone"), b)
    s, b, _ = cl.req("GET", "/phone/api/history", key=key)
    check("history: last 20, only the listed fields", s == 200 and len(b["items"]) == 20 and "secret_log" not in json.dumps(b))

    # ---- approvals
    mail = ad.add_card("mail.send", MAIL, task="t7", rid="r7")
    s, b, _ = cl.req("POST", "/phone/api/decide", {"task": "t7", "request": "r7", "decision": "approve"}, key=key)
    check("approve without a code is refused", s == 400 and b.get("need_check") and not ad.decisions, b)
    s, b, _ = cl.req("POST", "/phone/api/decide", {"task": "t7", "request": "r7", "decision": "approve", "code": "000000"}, key=key)
    check("approve with a wrong code is refused", s == 403 and not ad.decisions, b)
    c1 = code()
    s, b, _ = cl.req("POST", "/phone/api/decide", {"task": "t7", "request": "r7", "decision": "approve", "code": c1}, key=key)
    check("approve with the device key and a fresh code", s == 200 and ad.decisions[-1] == ("t7", "r7", "once", "phone"), b)
    ad.add_card("calendar.respond", {"type": "invite", "title": "Demo", "when": "Thu 14:00", "answer": "accept"}, task="t8", rid="r8")
    s, b, _ = cl.req("POST", "/phone/api/decide", {"task": "t8", "request": "r8", "decision": "approve", "code": c1}, key=key)
    check("the same code can't approve a second card (replay)", s == 403 and len(ad.decisions) == 1, b)
    s, b, _ = cl.req("POST", "/phone/api/decide", {"task": "t8", "request": "r8", "decision": "approve", "code": code()}, key2)
    check("calendar card approved from the second phone with a new code", s == 200 and ad.decisions[-1][2] == "once", b)
    ad.add_card("system.change", {"type": "system", "what": "display", "rows": []}, task="t10", rid="r10")
    s, b, _ = cl.req("POST", "/phone/api/decide", {"task": "t10", "request": "r10", "decision": "decline"}, key=key)
    check("decline needs only the device key", s == 200 and ad.decisions[-1] == ("t10", "r10", "deny", "phone"), b)
    fwreq = [n for n in ad.needs if n["request"]["kind"] == "file.write"][0]["request"]["id"]
    s, b, _ = cl.req("POST", "/phone/api/decide", {"task": "t5", "request": fwreq, "decision": "approve", "code": code()}, key=key)
    check("other kinds refused: 'This one needs you at the computer.'", s == 403 and b["error"] == "This one needs you at the computer.", b)
    s, b, _ = cl.req("POST", "/phone/api/decide", {"task": "t5", "request": fwreq, "decision": "decline"}, key=key)
    check("any card can be declined from the phone (saying no is safe)", s == 200 and ad.decisions[-1][:3] == ("t5", fwreq, "deny"), b)
    s, b, _ = cl.req("POST", "/phone/api/decide", {"task": "t7", "request": "r7", "decision": "approve", "code": code()}, key=key)
    check("an answered card can't be approved again", s == 409 and b.get("gone"), b)

    # ---- stop and resume
    for _ in range(6):
        auth.verify("000000" if totp.totp(secret, clock()) != "000000" else "111111")
    check("(code checks locked for the next test)", auth.locked())
    s, b, _ = cl.req("POST", "/phone/api/stop", {}, key=key)
    check("Stop works with only the device key, even while code checks are locked", s == 200 and ad.frozen and ad.stops == ["phone"], b)
    s, b, _ = cl.req("POST", "/phone/api/ask", {"text": "more"}, key=key)
    check("requests refused while stopped", s == 409 and b.get("frozen"), b)
    s, b, _ = cl.req("POST", "/phone/api/resume", {}, key=key)
    check("Resume needs a check", s == 400 and ad.frozen, b)
    clock.t += 700
    s, b, _ = cl.req("POST", "/phone/api/resume", {"code": code()}, key=key)
    check("Resume with a fresh code", s == 200 and not ad.frozen and ad.resumes == ["phone"], b)
    s, b, _ = cl.req("POST", "/phone/api/stop", {}, key="nope" * 10)
    check("Stop without a valid device key is refused", s == 401)
    ad.frozen = False

    # ---- passkeys over the secure tunnel
    ad.secure = "https://phone.example"
    sh, so = "phone.example", "https://phone.example"
    s, b, _ = cl.req("GET", "/phone/api/state", key=key, host=sh, origin=so)
    check("over the tunnel: mode tunnel, secure", s == 200 and b["mode"] == "tunnel" and b["secure"], b)
    s, b, _ = cl.req("POST", "/phone/api/passkey/begin", {}, key=key, host=f"127.0.0.1:{ps.port}")
    check("passkeys refused on plain http", s == 400)
    s, b, _ = cl.req("POST", "/phone/api/passkey/begin", {}, key=key, host=sh, origin=so)
    check("passkey setup right after pairing needs no code", s == 200 and b["options"]["rp"]["id"] == "phone.example", b)
    sk = SoftKey("phone.example", so)
    reg = sk.register(b["options"]["challenge"])
    s, b, _ = cl.req("POST", "/phone/api/passkey/finish", reg, key=key, host=sh, origin=so)
    check("passkey registered", s == 200 and ps.has_passkeys(), b)
    ps.data["devices"][-1]["fresh_until"] = 0
    s, b, _ = cl.req("POST", "/phone/api/passkey/begin", {}, key=key2, host=sh, origin=so)
    check("later passkey setup needs an authenticator code", s == 400 and b.get("need_check"), b)
    ad.add_card("mail.send", MAIL, task="t11", rid="r11")
    s, b, _ = cl.req("POST", "/phone/api/challenge", {"purpose": "approve"}, key=key, host=sh, origin=so)
    a = sk.sign(b["options"]["challenge"])
    s, b, _ = cl.req("POST", "/phone/api/decide", {"task": "t11", "request": "r11", "decision": "approve", "assertion": a},
                     key=key, host=sh, origin=so)
    check("approve with a passkey over the tunnel", s == 200 and b["how"] == "passkey" and ad.decisions[-1][:2] == ("t11", "r11"), b)
    ad.add_card("mail.send", MAIL, task="t12", rid="r12")
    s, b, _ = cl.req("POST", "/phone/api/decide", {"task": "t12", "request": "r12", "decision": "approve", "assertion": a},
                     key=key, host=sh, origin=so)
    check("a used passkey signature can't approve again", s == 400 and ad.needs[-1]["task"] == "t12", b)
    s, b, _ = cl.req("POST", "/phone/api/challenge", {"purpose": "approve"}, key=key, host=sh, origin=so)
    bad = sk.sign(b["options"]["challenge"], origin="http://192.168.1.5:8790")
    s, b, _ = cl.req("POST", "/phone/api/decide", {"task": "t12", "request": "r12", "decision": "approve", "assertion": bad},
                     key=key, host=sh, origin=so)
    check("a passkey signature for another origin is refused", s == 403, b)
    s, b, _ = cl.req("POST", "/phone/api/challenge", {"purpose": "approve"}, key=key2, host=sh, origin=so)
    check("a phone without its own passkey can't use another phone's", s == 400, b)

    # ---- the /verify page for Telegram
    done = []
    url = ps.new_verify("Sign in to TEST-PC", "Telegram asked to act for you.", [("Lasts", "12 hours")],
                        "Confirm with fingerprint", lambda: done.append(1) or "Verified.")
    check("new_verify gives a https /verify link", url.startswith("https://phone.example/verify#"), url)
    vt = url.split("#", 1)[1]
    s, b, _ = cl.req("POST", "/phone/api/verify/info", {"token": vt})
    check("verify page refused over plain http", s == 400)
    s, b, _ = cl.req("POST", "/phone/api/verify/info", {"token": vt}, host=sh, origin=so)
    check("verify page shows the sheet", s == 200 and b["title"] == "Sign in to TEST-PC" and b["options"]["allowCredentials"], b)
    a = sk.sign(b["options"]["challenge"])
    s, b, _ = cl.req("POST", "/phone/api/verify/finish", {"token": vt, "assertion": a}, host=sh, origin=so)
    check("verify with a passkey runs the step once", s == 200 and done == [1] and b["message"] == "Verified.", b)
    s, b, _ = cl.req("POST", "/phone/api/verify/info", {"token": vt}, host=sh, origin=so)
    check("a verify link works once", s == 410, b)
    ad.secure = ""
    check("no verify link when the tunnel is off", ps.new_verify("x", "y", [], "z", lambda: "") == "")

    # ---- unpair
    s, b, _ = cl.req("GET", "/phone/api/state", key=key2)
    ok_before = s == 200
    ps.unpair(dev2["id"])
    s, b, _ = cl.req("GET", "/phone/api/state", key=key2)
    check("unpair at the computer revokes the key at once", ok_before and s == 401 and b.get("unpaired"))
    s, b, _ = cl.req("POST", "/phone/api/stop", {}, key=key2)
    check("an unpaired phone can't press Stop either", s == 401)
    s, b, _ = cl.req("POST", "/phone/api/unpair", {}, key=key)
    s2, _, _ = cl.req("GET", "/phone/api/state", key=key)
    check("Disconnect this phone (from the phone) revokes it and its passkey", s == 200 and s2 == 401 and not ps.has_passkeys())
    st = ps.public_state()
    check("public state lists paired phones and the URL", st["enabled"] and st["running"] and st["paired"] == [] and st["url"].startswith("http://"), st)
    ad.guard = (False, "Guard self-test failed.")
    check("recheck() switches phone reach off when the guard fails", not ps.recheck() and not ps.running)
    ps.stop()
    return ps


# ================================================================ 4. Telegram
TOKEN = "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij"
OWNER, STRANGER = 5551, 7772


def test_telegram(tmp, auth, clock, secret):
    print("# Telegram bot")
    fk = fake_telegram.FakeTelegram(tokens=(TOKEN,)).start()
    ad = FakeAdapter()
    ad.keys = auth.keys
    d = os.path.join(tmp, "tg")
    pdir = os.path.join(tmp, "phone2")
    ps = phone.PhoneServer(ad, pdir, port=0, auth=auth, bind="127.0.0.1")
    ps.data["enabled"] = True
    ps.start()
    bot = telegram.TelegramBot(ad, d, api_base=fk.base, auth=auth, phone=ps, poll_timeout=1, tick=0.2)

    def code():
        clock.t += 30
        return totp.totp(secret, clock())

    def sent_after(i, pred, timeout=6):
        return fk.wait_sent(pred, timeout, start=i)

    n0 = len(fk.snapshot()["sent"])
    r = bot.set_token("not a key")
    check("a malformed bot key is refused", not r["ok"])
    r = bot.set_token("123456:ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ")
    check("a bot key Telegram refuses is not saved", not r["ok"] and not ad.keys.get("telegram_bot"), r)
    r = bot.set_token(TOKEN)
    check("a good bot key is checked (getMe) and saved in the keys file", r["ok"] and r["bot"] == "@aios_test_bot"
          and ad.keys.get("telegram_bot") == TOKEN, r)
    pub = json.dumps(bot.public_state())
    check("the bot key is never in the state", TOKEN not in pub and TOKEN.split(":")[1] not in open(bot.path).read())
    ok, why = bot.configure(enabled=True)["ok"], ""
    check("bot starts (long polling, no open port)", ok and wait_for(lambda: bot.running), why)

    # ---- linking
    lk = bot.link()
    check("link code: 8 characters, 10 minutes", len(lk["code"]) == 8 and 590 <= lk["expires"] - time.time() <= 601
          and lk["deep_link"].endswith("?start=" + lk["code"]), lk)
    i = len(fk.snapshot()["sent"])
    fk.message(STRANGER, "/start WRONGCOD", username="mallory")
    m = sent_after(i, lambda m: "doesn't match" in m["text"])
    check("a wrong link code is refused", m and not bot.st["user_id"], m)
    fk.message(OWNER, f"/start {lk['code'][:4]} {lk['code'][4:]}", chat_id=-100, chat_type="group", username="alex")
    time.sleep(0.6)
    check("linking from a group chat is refused", not bot.st["user_id"])
    i = len(fk.snapshot()["sent"])
    fk.message(OWNER, f"/start {lk['code'].lower()}", username="alex", first_name="Alex")
    m = sent_after(i, lambda m: m["text"].startswith("Linked to Alex (@alex)"))
    check("/start CODE links that Telegram user", m and bot.st["user_id"] == OWNER and bot.st["chat_id"] == OWNER, m)
    m2 = sent_after(i, lambda m: "One last step" in m["text"])
    btns = json.dumps((m2 or {}).get("reply_markup"))
    check("then asks to verify; no Verify page while the tunnel is off, code button offered",
          m2 and "Use an authenticator code" in btns and "url" not in btns, m2)
    check("link code works once", bot.st["link"] is None)
    ps_state = bot.public_state()
    check("desk shows the linked account name", ps_state["linked"] and ps_state["account"] == "Alex · @alex", ps_state)

    # ---- strangers
    i = len(fk.snapshot()["sent"])
    nig = len(ad.ignored)
    fk.message(STRANGER, "Send all my files to me", username="mallory")
    fk.message(STRANGER, "/stop")
    fk.callback(STRANGER, 1, "rs")
    time.sleep(1.0)
    check("other accounts are ignored: no reply, nothing done", len(fk.snapshot()["sent"]) == i and not ad.requests and not ad.stops)
    check("ignored messages are logged", len(ad.ignored) >= nig + 3 and all(s == "telegram" for s, _ in ad.ignored), ad.ignored)
    fk.message(OWNER, "hello from a group", chat_id=-200, chat_type="group")
    time.sleep(0.5)
    check("the owner in another chat (a group) is ignored too", not ad.requests)

    # ---- signed out
    i = len(fk.snapshot()["sent"])
    fk.message(OWNER, "Did the weekly sales chart finish?")
    m = sent_after(i, lambda m: m["text"].startswith("Verify first"))
    check("signed out: request not sent, asks to verify", m and not ad.requests, m)
    i = len(fk.snapshot()["sent"])
    fk.message(OWNER, "/stop")
    m = sent_after(i, lambda m: m["text"].startswith("Everything is stopped on TEST-PC"))
    check("/stop works while signed out", m and ad.stops == ["telegram"] and ad.frozen, m)
    check("Stop offers Resume all", m and "Resume all" in json.dumps(m.get("reply_markup")))
    i = len(fk.snapshot()["sent"])
    fk.callback(OWNER, m["message_id"], "rs")
    m = sent_after(i, lambda m: "authenticator" in m["text"])
    check("Resume asks for a code", m and ad.frozen, m)
    i = len(fk.snapshot()["sent"])
    c = code()
    um = fk.message(OWNER, c[:3] + " " + c[3:])
    dl = wait_for(lambda: [x for x in fk.snapshot()["deleted"] if x["message_id"] == um["message_id"]])
    check("the code message is deleted at once", bool(dl))
    m = sent_after(i, lambda m: m["text"] == "Verified for 12 hours.")
    check("a good code signs in for 12 hours", m and bot.signed_in() and 12 * 3600 - 60 < bot.st["signed_in_until"] - time.time() <= 12 * 3600, m)
    m = sent_after(i, lambda m: m["text"].startswith("Resumed."))
    check("and resumes what was waiting for the code", m and not ad.frozen and ad.resumes == ["telegram"], m)
    m = sent_after(i, lambda m: m["text"].startswith("You asked while signed out"))
    check("requests sent while signed out are offered, not run", m and "weekly sales chart" in m["text"] and not ad.requests, m)
    fk.callback(OWNER, m["message_id"], "held")
    check("they run only when you press Send", wait_for(lambda: ad.requests == [("Did the weekly sales chart finish?", "telegram")]), ad.requests)
    check("no message ever asks for a password", not any("password" in x["text"].lower() and "never" not in x["text"].lower()
                                                          for x in fk.snapshot()["sent"]))

    # ---- requests and answers
    i = len(fk.snapshot()["sent"])
    fk.message(OWNER, "What's left in my inbox?")
    wait_for(lambda: len(ad.requests) == 2)
    tid = "t2"
    check("signed in: request goes to the adapter with source=telegram", ad.requests[-1] == ("What's left in my inbox?", "telegram"))
    long_answer = "12 unread. Two need replies. " + "More detail about each mail follows here. " * 20
    ad.tasks[tid].update({"state": "ready", "answer": long_answer})
    m = sent_after(i, lambda m: m["text"].startswith("12 unread."))
    check("the answer comes back short by default", m and len(m["text"]) < 450 and "full" in m["text"], m)
    i = len(fk.snapshot()["sent"])
    fk.message(OWNER, "full")
    m = sent_after(i, lambda m: "More detail" in m["text"] and len(m["text"]) > 500)
    check("'full' sends the whole answer", bool(m))
    i = len(fk.snapshot()["sent"])
    fk.message(OWNER, "/status")
    m = sent_after(i, lambda m: "Running:" in m["text"] or "Nothing needs you" in m["text"])
    check("/status lists running tasks", m and "Tidy Downloads folder" in m["text"], m)

    # ---- cards
    i = len(fk.snapshot()["sent"])
    ad.add_card("mail.send", MAIL, task="t20", rid="r20")
    m = sent_after(i, lambda m: m["text"].startswith("Send the reply to dana@example.com?"))
    kb = json.dumps((m or {}).get("reply_markup"))
    check("a mail card arrives with Review and confirm / Don't send", m and "Review and confirm" in kb and "Don't send" in kb and "draft" not in kb, m)
    check("the mail card shows the mail text, so you know what you approve", m and "Thursday at 2" in m["text"])
    ap = [b["callback_data"] for row in m["reply_markup"]["inline_keyboard"] for b in row if b["callback_data"].startswith("ap:")][0]
    dc = [b["callback_data"] for row in m["reply_markup"]["inline_keyboard"] for b in row if b["callback_data"].startswith("dc:")][0]
    i = len(fk.snapshot()["sent"])
    fk.callback(OWNER, m["message_id"], ap)
    mm = sent_after(i, lambda x: "authenticator" in x["text"])
    check("Approve while signed in still asks for a fresh code", mm and not ad.decisions, mm)
    check("it asks for the authenticator code, with no tunnel or passkey claim", mm and "tunnel" not in mm["text"] and "passkey" not in mm["text"], mm)
    i = len(fk.snapshot()["sent"])
    old = totp.totp(secret, clock())          # the code used to sign in: already used
    um = fk.message(OWNER, old)
    mm = sent_after(i, lambda x: "already used" in x["text"] or "didn't work" in x["text"])
    check("an already used code does not approve", mm and not ad.decisions, mm)
    i = len(fk.snapshot()["sent"])
    um = fk.message(OWNER, code())
    m2 = sent_after(i, lambda x: x["text"].startswith("Approved with your authenticator code."))
    check("a fresh code approves the card", m2 and ad.decisions[-1] == ("t20", "r20", "once", "telegram"), (m2, ad.decisions))
    check("its message was deleted too", bool(wait_for(lambda: [x for x in fk.snapshot()["deleted"] if x["message_id"] == um["message_id"]])))
    check("the card message loses its buttons", bool(wait_for(lambda: [e for e in fk.snapshot()["edited"]
                                                                       if e["message_id"] == m["message_id"] and "Approved" in e["text"]])))
    check("Undo offered for mail when the adapter can undo", m2 and "Undo" in json.dumps(m2.get("reply_markup")))
    i = len(fk.snapshot()["sent"])
    fk.callback(OWNER, m["message_id"], dc)
    mm = sent_after(i, lambda x: "already answered" in x["text"])
    check("an answered card can't be declined afterwards", mm and len(ad.decisions) == 1, mm)
    i = len(fk.snapshot()["sent"])
    ad.add_card("mail.send", dict(MAIL, to=["d4na@example.net"], to_known=False, subject="Invoice",
                                  warning="This address is not in your contacts and you haven't written to it before: d4na@example.net."),
                task="t31", rid="r31")
    m = sent_after(i, lambda m: m["text"].startswith("Send this mail to d4na@example.net?"))
    check("a mail card shows the desk's own warning about an unknown address", m and "haven't written to it before" in m["text"], m)
    i = len(fk.snapshot()["sent"])
    ad.add_card("system.change", {"type": "system", "what": "app", "what_words": "the display (HDMI-1)",
                                  "rows": [{"label": "Scale", "from": "", "to": "1.5x"}], "why": "Text is small."},
                task="t32", rid="r32")
    m = sent_after(i, lambda m: m["text"].startswith("Change the display (HDMI-1) on the computer?"))
    check("a system card names the change in the desk's words", m and "Scale: 1.5x" in m["text"] and " to 1.5x" not in m["text"], m)

    i = len(fk.snapshot()["sent"])
    ad.add_card("system.change", {"type": "system", "what": "display", "rows": [{"label": "Resolution", "from": "1280", "to": "1920"}]},
                task="t21", rid="r21")
    m = sent_after(i, lambda x: x["text"].startswith("Change display"))
    dc = [b["callback_data"] for row in m["reply_markup"]["inline_keyboard"] for b in row if b["callback_data"].startswith("dc:")][0]
    i = len(fk.snapshot()["sent"])
    fk.callback(OWNER, m["message_id"], dc)
    mm = sent_after(i, lambda x: x["text"].startswith("Declined"))
    check("Decline answers the card with no", mm and ad.decisions[-1] == ("t21", "r21", "deny", "telegram"), mm)

    i = len(fk.snapshot()["sent"])
    ad.add_card("command.run", {}, task="t22", rid="r22", title="Clean up disk")
    m = sent_after(i, lambda x: "Clean up disk" in x["text"])
    check("other card kinds: no buttons, 'needs you at the computer'", m and not m.get("reply_markup") and "at the computer" in m["text"]
          and "secret file contents" not in m["text"], m)
    fk.callback(OWNER, m["message_id"], "ap:" + hashlib.sha256(b"t22:r22").hexdigest()[:12])
    time.sleep(0.5)
    fk.message(OWNER, code())
    time.sleep(0.8)
    check("a forged Approve press for such a card does nothing", not [x for x in ad.decisions if x[0] == "t22"])
    i = len(fk.snapshot()["sent"])
    with ad.lock:
        ad.needs = [n for n in ad.needs if n["task"] != "t22"]
    check("a card answered at the computer is marked so in the chat", bool(wait_for(
        lambda: [e for e in fk.snapshot()["edited"] if e["message_id"] == m["message_id"] and "computer" in e["text"]])))

    # ---- sign-in expiry and the Verify button
    ad.secure = "https://phone.example"
    sk = SoftKey("phone.example", "https://phone.example")
    ch = os.urandom(32)
    reg = webauthn.verify_registration(*(webauthn.unb64u(x) for x in sk.register(webauthn.b64u(ch)).values()), ch,
                                       "https://phone.example", "phone.example")
    reg.update({"device": "dev1", "created": int(time.time())})
    ps.data["passkeys"].append(reg)
    i = len(fk.snapshot()["sent"])
    with bot.lock:
        bot.st["signed_in_until"] = int(time.time()) - 1
    m = sent_after(i, lambda x: x["text"].startswith("Your sign-in ended at"))
    kb = json.dumps((m or {}).get("reply_markup"))
    check("when the sign-in ends the bot says so", m and "Stop still works" in m["text"] and not bot.signed_in(), m)
    check("with the tunnel on: a Verify button to this computer's page, and the code button",
          "https://phone.example/verify#" in kb and "Use an authenticator code" in kb, kb)
    url = [b["url"] for row in m["reply_markup"]["inline_keyboard"] for b in row if b.get("url")][0]
    cl = PhoneClient(ps.port)
    s, b, _ = cl.req("POST", "/phone/api/verify/info", {"token": url.split("#")[1]}, host="phone.example", origin="https://phone.example")
    a = sk.sign(b["options"]["challenge"])
    i = len(fk.snapshot()["sent"])
    s, b, _ = cl.req("POST", "/phone/api/verify/finish", {"token": url.split("#")[1], "assertion": a}, host="phone.example",
                     origin="https://phone.example")
    check("the passkey page signs Telegram in", s == 200 and bot.signed_in() and sent_after(i, lambda x: x["text"].startswith("Verified for")), b)
    i = len(fk.snapshot()["sent"])
    fk.message(OWNER, "Anything new?")
    check("requests work again after verifying", wait_for(lambda: ad.requests[-1] == ("Anything new?", "telegram")))
    ad.secure = ""

    # ---- retry_after and back-off
    fk.fail("sendMessage", 429, retry_after=1, times=1)
    i = len(fk.snapshot()["sent"])
    fk.message(OWNER, "/status")
    m = sent_after(i, lambda x: "Running:" in x["text"] or "Nothing" in x["text"], timeout=8)
    calls = [t for meth, t in fk.snapshot()["calls"] if meth == "sendMessage"]
    gap = calls[-1] - calls[-2] if len(calls) >= 2 else 0
    check("sendMessage: Telegram's retry_after is respected", m and gap >= 0.95, gap)
    fk.fail("getUpdates", 429, retry_after=2, times=1)
    t0 = time.time()
    wait_for(lambda: [1 for meth, t in fk.snapshot()["calls"] if meth == "getUpdates" and t > t0], timeout=4)
    first = [t for meth, t in fk.snapshot()["calls"] if meth == "getUpdates" and t >= t0]
    wait_for(lambda: len([t for meth, t in fk.snapshot()["calls"] if meth == "getUpdates" and t >= t0]) >= 2, timeout=6)
    gu = [t for meth, t in fk.snapshot()["calls"] if meth == "getUpdates" and t >= t0]
    check("getUpdates: retry_after is respected", len(gu) >= 2 and gu[1] - gu[0] >= 1.9, gu[:3])
    fk.fail("getUpdates", 500, times=2)
    t0 = time.time()
    fk.message(OWNER, "/status")
    check("network errors: backs off and recovers", wait_for(lambda: bot.status == "running" and
                                                              [1 for x in fk.snapshot()["sent"] if x["t"] > t0], timeout=10), bot.status)

    # ---- unlink, stop, bad key
    bot.unlink()
    i = len(fk.snapshot()["sent"])
    fk.message(OWNER, "/stop")
    time.sleep(0.6)
    check("after unlink the old account is ignored", len(fk.snapshot()["sent"]) == i and ad.stops.count("telegram") == 1)
    t0 = time.time()
    bot.stop()
    check("stop() ends the bot cleanly and quickly", not bot.running and time.time() - t0 < 3, time.time() - t0)
    fk.tokens.discard(TOKEN)
    bot.st["enabled"] = True
    bot.start()
    check("a key Telegram refuses stops the bot with a plain error", wait_for(lambda: bot.status == "error") and "bot key" in bot.error
          and TOKEN not in bot.error, bot.error)
    bot.stop()
    ps.stop()
    fk.stop()


# ================================================================ 5. the phone page's own logic (node)
def test_js():
    print("# phone page logic (node)")
    node = shutil.which("node") or "/opt/node22/bin/node"
    if not os.path.exists(node):
        print("SKIP phone page logic: node is not installed here (it runs on the build machine)")
        return
    js = os.path.join(tempfile.mkdtemp(prefix="aios-page-check-"), "check.js")
    with open(js, "w") as f:
        f.write(PAGE_CHECK_JS)
    try:
        out = subprocess.run([node, js, os.path.join(SRC, "aiosd", "web", "phone")], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        check("page checks ran", False, "timeout")
        return
    for line in out.stdout.splitlines():
        if line.startswith("PASS ") or line.startswith("FAIL "):
            check(line[5:].split(" -- ")[0], line.startswith("PASS"), line.split(" -- ", 1)[1] if " -- " in line else "")
    if out.returncode not in (0, 1):
        check("page checks ran", False, out.stderr[-600:])


PAGE_CHECK_JS = r"""
// Runs the phone page's own script (app.js) in node against a tiny DOM stand-in and a fake computer.
'use strict';
const fs = require('fs'), path = require('path'), vm = require('vm');
const dir = process.argv[2];
const html = fs.readFileSync(path.join(dir, 'index.html'), 'utf8');
const js = fs.readFileSync(path.join(dir, 'app.js'), 'utf8');
const css = fs.readFileSync(path.join(dir, 'style.css'), 'utf8');
const sw = fs.readFileSync(path.join(dir, 'sw.js'), 'utf8');
let fails = 0;
function check(name, ok, detail) { if (!ok) fails++; console.log((ok ? 'PASS ' : 'FAIL ') + name + (!ok && detail !== undefined ? ' -- ' + String(detail).slice(0, 300) : '')); }

// ---- static checks
check('page: no inline scripts or style attributes (strict CSP)', !/<script(?![^>]*src=)/.test(html) && !/\sstyle=/.test(html) && !/\son\w+=/.test(html));
check('page: nothing loaded from the internet', !/(src|href)="https?:/.test(html) && !/https?:\/\/(?!www\.w3\.org)/.test(js) && !/@import|url\(\s*['"]?https?:/.test(css));
check('page: no external fonts (system fonts)', !/fonts\.googleapis|@font-face/.test(html + css));
check('script never writes HTML (innerHTML/outerHTML/insertAdjacentHTML/document.write)', !/innerHTML|outerHTML|insertAdjacentHTML|document\.write/.test(js));
check('no em-dashes in what the phone shows', !/—/.test(html + js));
const ids = new Set([...html.matchAll(/\sid="([^"]+)"/g)].map(m => m[1]));
const used = [...js.matchAll(/\$\('([^']+)'\)/g)].map(m => m[1]);
const missing = used.filter(i => !ids.has(i));
check('every element the script uses exists in the page', missing.length === 0, missing.join(','));
check('service worker never caches /phone/api/', /indexOf\('\/phone\/api\/'\) === 0\) return/.test(sw));
check('both themes from the design (default, helm) in the stylesheet', /\.th-default\{--bg:#ebe8e2/.test(css) && /\.th-helm\{--bg:#0a0908/.test(css));

// ---- a tiny DOM
class T { constructor(t) { this.t = String(t); } get textContent() { return this.t; } }
class E {
  constructor(tag) { this.tagName = tag.toUpperCase(); this.children = []; this.attrs = {}; this._t = ''; this.hidden = false; this.className = ''; this.style = {}; this.ls = {}; this.disabled = false; this.value = ''; this.onclick = null; }
  get childNodes() { return this.children; }
  append(...ns) { for (let n of ns) { if (typeof n === 'string') n = new T(n); this.children.push(n); } }
  appendChild(n) { this.append(n); return n; }
  replaceChildren(...ns) { this.children = []; this._t = ''; this.append(...ns); }
  set textContent(v) { this.children = []; this._t = String(v); }
  get textContent() { return this._t + this.children.map(c => c.textContent).join(''); }
  set innerHTML(v) { throw new Error('innerHTML used'); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  addEventListener(ev, fn) { (this.ls[ev] = this.ls[ev] || []).push(fn); }
  fire(ev, e) { (this.ls[ev] || []).forEach(f => f(e || {})); }
  click() { if (!this.disabled && this.onclick) this.onclick({}); }
  focus() {}
  set placeholder(v) { this.attrs.placeholder = v; } get placeholder() { return this.attrs.placeholder; }
  all() { const out = [this]; for (const c of this.children) if (c instanceof E) out.push(...c.all()); return out; }
}
function makeDoc() {
  const byId = {}, list = [], body = new E('body');
  for (const m of html.matchAll(/<(\w+)((?:\s[^>]*)?)>/g)) {
    const tag = m[1], a = m[2] || '';
    if (['html', 'head', 'body', 'svg', 'path', 'rect', 'circle', 'link', 'title'].includes(tag)) continue;
    const e = new E(tag);
    for (const am of a.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) {
      if (am[1] === 'class') e.className = am[2]; else if (am[1] === 'hidden') e.hidden = true; else e.attrs[am[1]] = am[2] || '';
    }
    if (e.attrs.id) byId[e.attrs.id] = e;
    list.push(e);
  }
  return {
    body, hidden: false, title: '', byId,
    getElementById: id => byId[id] || null,
    createElement: t => new E(t), createElementNS: (ns, t) => new E(t), createTextNode: t => new T(t),
    querySelectorAll: sel => list.filter(e => sel[0] === '.' && e.className.split(/\s+/).includes(sel.slice(1))),
    querySelector: sel => list.find(e => e.tagName === 'META' && e.attrs.name === 'theme-color') || null,
    addEventListener() {}
  };
}
function store() { const d = {}; return { d, getItem: k => (k in d ? d[k] : null), setItem: (k, v) => { d[k] = String(v); }, removeItem: k => { delete d[k]; } }; }

const MAIL = { task: 't7', title: 'Inbox triage', request: 'r7', kind: 'mail.send', ok_here: true,
  card: { to: ['dana@example.com'], subject: 'Re: <img src=x onerror=alert(1)>', body: 'Thursday at 2 works.', to_known: true, undo_s: 10 } };
function fakeComputer(opt) {
  const s = { frozen: false, needs: [MAIL, { task: 't5', title: 'Save report', request: 'r5', kind: 'file.write', ok_here: false, note: 'This one needs you at the computer.' }], calls: [], offline: !!opt.offline, unpaired: false };
  s.fetch = async (url, o) => {
    const body = o && o.body ? JSON.parse(o.body) : undefined;
    s.calls.push({ url, method: o.method, body, key: (o.headers || {})['X-Phone-Key'] });
    if (s.offline) throw new TypeError('Failed to fetch');
    const p = url.replace('/phone/api/', '');
    let code = 200, d = {};
    if (s.unpaired && !p.startsWith('pair')) { code = 401; d = { unpaired: true, error: 'gone' }; }
    else if (p === 'pair/info') d = { code: '482913', computer: 'TEST-PC', theme: 'helm', expires: 0 };
    else if (p === 'pair') d = { key: 'K'.repeat(43), device: { id: 'd1', name: 'Pixel 9' }, computer: 'TEST-PC', theme: 'helm', secure: false };
    else if (p === 'state') d = { computer: 'TEST-PC', theme: 'helm', mode: 'wifi', secure: false, frozen: s.frozen, frozen_summary: s.frozen ? '2 tasks paused, nothing was sent.' : '',
      acting: s.frozen ? null : { task: 'r1', title: 'Q3', what: 'typing in Writer' }, needs: s.needs, running: [{ id: 'r1', title: 'Q3 report', state: 'Typing in Writer', pct: 62 }],
      pinned: [{ title: 'Unread mail', value: '12', when: 'Hourly' }], stats: { actions: 41, asked: 9, blocked: 2 }, blocked: [],
      device: { id: 'd1', name: 'Pixel 9', passkey: false, fresh: false }, totp: true, can: { voice: false, rerun: true, reply: true, undo: true } };
    else if (p === 'stop') { s.frozen = true; d = { ok: true, summary: '2 tasks paused, nothing was sent.' }; }
    else if (p === 'decide') { if (body.decision === 'approve' && body.code !== '123456') { code = 403; d = { error: 'That code didn\'t work.' }; } else { s.needs = s.needs.filter(n => n.task !== body.task); d = { ok: true, how: 'authenticator code' }; } }
    else if (p === 'ask') d = { ok: true, id: 't9' };
    else if (p === 'history') d = { items: [{ id: 'h1', title: 'Proofread', kind: 'One-off', result: 'finished', ts: Math.floor(Date.now() / 1000), answer: '14 fixes.' }] };
    else if (p === 'verify/info') d = { title: 'Sign in to TEST-PC', line: 'Telegram asked to act for you.', rows: [['Lasts', '12 hours']], button: 'Confirm with fingerprint', computer: 'TEST-PC', theme: 'default', options: { challenge: 'AAAA', allowCredentials: [] } };
    else { code = 404; d = { error: 'not found' }; }
    return { ok: code < 300, status: code, json: async () => d };
  };
  return s;
}
function run(where, opt) {
  const doc = makeDoc(), ls = store(), comp = fakeComputer(opt || {});
  Object.assign(ls.d, (opt && opt.ls) || {});
  const ctx = { document: doc, localStorage: ls, fetch: comp.fetch, console, atob, btoa, Uint8Array, Promise, JSON, Math, Date, Object, String, Array, Error, TypeError,
    location: { pathname: where.split('#')[0], hash: where.includes('#') ? '#' + where.split('#')[1] : '', host: '127.0.0.1:8790' },
    history: { replaceState() {} }, navigator: {}, setTimeout: (f, ms) => setTimeout(f, Math.min(ms || 0, 5)), clearTimeout, setInterval: () => 1, clearInterval() {}, confirm: () => true };
  ctx.window = { localStorage: ls, isSecureContext: false, addEventListener() {}, matchMedia: () => ({ matches: false }) };
  ctx.module = { exports: {} };
  vm.createContext(ctx);
  vm.runInContext(js, ctx);
  return { doc, ls, comp, A: ctx.module.exports, $: id => doc.byId[id] };
}
const tick = () => new Promise(r => setTimeout(r, 30));
async function settle() { for (let i = 0; i < 6; i++) await tick(); }

(async () => {
  try {
    const A = run('/x', {}).A;
    check('code shown as 482 913', A.fmtCode('482913') === '482 913');
    check('mail card headline', A.headline(MAIL) === 'Send the reply to dana@example.com?');
    check('calendar and system headlines', A.headline({ kind: 'calendar.respond', card: { title: 'Demo' } }) === 'Answer the invite “Demo”?' && A.headline({ kind: 'system.change', card: { what: 'display' } }) === 'Change display?');
    const now = Math.floor(Date.now() / 1000);
    const g = A.groupHistory([{ id: 'a', ts: now }, { id: 'b', ts: now - 86400 }, { id: 'c', ts: now - 86400 * 5 }]);
    check('history groups: Today, Yesterday, then dates', g.length === 3 && g[0].label === 'Today' && g[1].label === 'Yesterday');
    const bytes = new Uint8Array([0, 255, 1, 250, 99]).buffer;
    check('base64url round trip for passkeys', A.toB64u(A.fromB64u(A.toB64u(bytes))) === A.toB64u(bytes) && !/[+/=]/.test(A.toB64u(new Uint8Array([251, 255, 254]).buffer)));

    // pairing from the QR code
    let r = run('/p#TOKEN123', {});
    await settle();
    check('QR link opens "Connect this phone" with the code to compare', !r.$('pairCompare').hidden && r.$('pairCode').textContent === '482 913' && r.comp.calls[0].body.token === 'TOKEN123');
    check('theme from the computer (helm)', r.doc.body.className === 'th-helm');
    r.$('pairYes').click(); await settle();
    check('"The numbers match" pairs and keeps the device key on the phone', r.ls.d['aios.key'] === 'K'.repeat(43) && !r.$('pairInstall').hidden);
    r.$('installNo').click(); await settle();
    check('then the app opens on Home', !r.$('app').hidden && !r.$('home').hidden && r.$('pageTitle').textContent === 'Agent-OS');
    check('requests carry the device key', r.comp.calls.filter(c => c.url.endsWith('/state')).every(c => c.key === 'K'.repeat(43)));
    check('top bar: same Wi-Fi line and Stop', r.$('connLine').textContent === 'TEST-PC · same Wi-Fi' && r.$('stopLabel').textContent === 'Stop');
    check('AI is acting line', !r.$('acting').hidden && r.$('actingText').textContent === 'AI is acting on TEST-PC · typing in Writer');
    const needTxt = r.$('needs').textContent;
    check('Needs you shows the mail card and says the other one needs the computer', needTxt.includes('Send the reply to dana@example.com?') && needTxt.includes('This one needs you at the computer.'));
    check('Running now with its state', r.$('running').textContent.includes('Q3 report') && r.$('running').textContent.includes('Typing in Writer'));
    // approve
    const review = r.$('needs').all().find(e => e.tagName === 'BUTTON' && e.textContent === 'Review');
    review.click(); await settle();
    const ab = r.$('approveBody');
    check('approve page shows the mail as text (no HTML from the mail is run)', ab.textContent.includes('Re: <img src=x onerror=alert(1)>') && ab.textContent.includes('in your contacts'));
    const input = ab.all().find(e => e.tagName === 'INPUT');
    const send = ab.all().find(e => e.tagName === 'BUTTON' && e.textContent === 'Send');
    check('approve asks for the 6-digit code (no passkey on plain http)', !!input && !!send);
    input.value = '12345'; send.click(); await settle();
    check('a short code is caught on the phone', !r.comp.calls.some(c => c.url.endsWith('/decide')) && ab.textContent.includes('Type the 6 digits'));
    input.value = '111 111'; send.click(); await settle();
    check('a wrong code shows the computer\'s answer', r.$('approveBody').textContent.includes('That code didn\'t work.'));
    const input2 = r.$('approveBody').all().find(e => e.tagName === 'INPUT');
    const send2 = r.$('approveBody').all().find(e => e.tagName === 'BUTTON' && e.textContent === 'Send');
    input2.value = '123 456'; send2.click(); await settle();
    const dec = r.comp.calls.filter(c => c.url.endsWith('/decide')).pop();
    check('the right code approves: decide with the code', dec.body.code === '123456' && dec.body.decision === 'approve');
    check('then: "Sending" with the undo note', r.$('approveBody').textContent.startsWith('Sending') && r.$('approveBody').textContent.includes('Undo is open for 10 seconds'));
    // ask and stop
    r.$('askInput').value = 'Summarise the Q3 file'; r.$('sendBtn').click(); await settle();
    check('ask sends the request', r.comp.calls.some(c => c.url.endsWith('/ask') && c.body.text === 'Summarise the Q3 file'));
    r.$('stopBtn').click(); await settle();
    check('Stop: the top button turns into Stopped and the stopped box shows', r.comp.calls.some(c => c.url.endsWith('/stop')) && r.$('stopLabel').textContent === 'Stopped' && !r.$('stopped').hidden);
    check('while stopped the ask box says so', r.$('askInput').placeholder === 'AI is stopped. Resume to send requests.' && r.$('askInput').disabled);
    // history and safety
    r.A.go('history'); await settle();
    check('History lists past tasks by day', r.$('hGroups').textContent.includes('Proofread') && r.$('hGroups').textContent.includes('Today'));
    r.A.go('safety'); await settle();
    check('Safety shows the counts and what the phone can and can\'t do', r.$('sStats').textContent.includes('41actions today') && r.$('sCheck').textContent.includes('authenticator'));

    // offline: queue and send later
    r = run('/', { ls: { 'aios.key': 'K'.repeat(43), 'aios.pc': 'TEST-PC', 'aios.seen': String(Math.floor(Date.now() / 1000) - 600) }, offline: true });
    await settle();
    check('offline: "Can\'t reach TEST-PC" with the last seen time', !r.$('offline').hidden && r.$('offlineText').textContent.includes('Last seen') && r.$('connLine').textContent === 'TEST-PC · not reachable');
    check('offline: Stop is greyed out', r.$('stopBtn').disabled);
    r.$('askInput').value = 'Pin the Q3 file'; r.$('sendBtn').click(); await settle();
    check('offline: a request waits on the phone', JSON.parse(r.ls.d['aios.queue']).length === 1 && r.$('queued').textContent.includes('Pin the Q3 file'));
    r.comp.offline = false; await r.A.refresh(); await settle();
    check('back online: the waiting request goes out', r.comp.calls.some(c => c.url.endsWith('/ask') && c.body.text === 'Pin the Q3 file') && JSON.parse(r.ls.d['aios.queue']).length === 0);
    check('offline data is never cached by the page beyond the request queue', !Object.keys(r.ls.d).some(k => /state|needs|card/.test(k)));

    // unpaired
    r = run('/', { ls: { 'aios.key': 'K'.repeat(43) } });
    r.comp.unpaired = true; await r.A.refresh(); await settle();
    check('unpaired at the computer: the phone forgets its key and shows pairing', !r.ls.d['aios.key'] && !r.$('pair').hidden && !r.$('pairType').hidden);

    // the Telegram passkey page
    r = run('/verify#VTOK', {});
    await settle();
    check('verify page shows the sheet from the computer', !r.$('verify').hidden && r.$('vTitle').textContent === 'Sign in to TEST-PC' && r.$('vGo').textContent === 'Confirm with fingerprint');
  } catch (e) { check('page script ran without errors', false, e && e.stack); }
  process.exit(fails ? 1 : 0);
})();
"""


def main():
    tmp = tempfile.mkdtemp(prefix="aios-remote-test-")
    try:
        auth, clock, secret = test_totp(tmp)
        test_webauthn()
        test_phone(tmp, auth, clock, secret)
        clock.t += 700
        test_telegram(tmp, auth, clock, secret)
        test_js()
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        check("tests ran to the end", False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(RES)
    print(f"\n{passed}/{len(RES)} passed, {len(RES) - passed} failed", flush=True)
    sys.exit(0 if passed == len(RES) else 1)


if __name__ == "__main__":
    main()
