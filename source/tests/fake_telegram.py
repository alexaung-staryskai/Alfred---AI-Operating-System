#!/usr/bin/env python3
"""A stand-in for Telegram's Bot API, for tests only (nothing here talks to Telegram).

  fake_telegram.py [--port N] [--token TOKEN ...]

Bot API methods (POST or GET /bot<TOKEN>/<method>, JSON or form parameters):
  getMe, getUpdates (offset, timeout: waits up to timeout seconds for an update), sendMessage,
  editMessageText, deleteMessage, answerCallbackQuery, getFile; GET /file/bot<TOKEN>/<path>.
  An unknown token answers 401 like Telegram does.

Control endpoints for a test (JSON):
  POST /control/message   {from_id, chat_id?, text?, username?, first_name?, chat_type?, voice?: {file_id, ...}}
                          -> {"update_id", "message_id"}
  POST /control/callback  {from_id, chat_id?, message_id, data} -> {"update_id", "id"}
  POST /control/fail      {method, code: 429|500|409|401, retry_after?, times?}: the next calls fail
  POST /control/file      {file_id, path, data_b64}
  POST /control/reset
  GET  /control/sent      -> {"sent": [...], "edited": [...], "deleted": [...], "answered": [...], "calls": [[method, t], ...]}

Used in-process by remote_test.py through the FakeTelegram class.

Licensed under the Apache License, Version 2.0.
"""
import argparse
import base64
import json
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeTelegram:
    def __init__(self, tokens=("123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij",), port=0, username="aios_test_bot"):
        self.tokens = set(tokens)
        self.username = username
        self.cv = threading.Condition()
        self.reset()
        self.srv = ThreadingHTTPServer(("127.0.0.1", port), self._handler())
        self.srv.daemon_threads = True
        self.port = self.srv.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = None

    def reset(self):
        with self.cv:
            self.updates = []
            self.next_update = 1
            self.next_msg = 1000
            self.sent, self.edited, self.deleted, self.answered, self.calls = [], [], [], [], []
            self.fails = {}
            self.files = {}

    def start(self):
        self.thread = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        with self.cv:
            self.cv.notify_all()
        self.srv.shutdown()
        self.srv.server_close()

    # ---- test side
    def message(self, from_id, text=None, chat_id=None, username="", first_name="", chat_type="private", voice=None):
        with self.cv:
            mid = self.next_msg
            self.next_msg += 1
            m = {"message_id": mid, "date": int(time.time()),
                 "from": {"id": from_id, "is_bot": False, "first_name": first_name or f"User{from_id}", "username": username},
                 "chat": {"id": chat_id if chat_id is not None else from_id, "type": chat_type,
                          **({"title": "A group"} if chat_type != "private" else {})}}
            if text is not None:
                m["text"] = text
            if voice:
                m["voice"] = voice
            uid = self._push({"message": m})
            return {"update_id": uid, "message_id": mid}

    def callback(self, from_id, message_id, data, chat_id=None):
        with self.cv:
            qid = f"cb{self.next_update}"
            uid = self._push({"callback_query": {"id": qid, "from": {"id": from_id, "is_bot": False, "first_name": "x"},
                                                 "message": {"message_id": message_id,
                                                             "chat": {"id": chat_id if chat_id is not None else from_id,
                                                                      "type": "private"}},
                                                 "data": data}})
            return {"update_id": uid, "id": qid}

    def fail(self, method, code=429, retry_after=None, times=1):
        with self.cv:
            self.fails[method] = {"code": code, "retry_after": retry_after, "times": times}

    def _push(self, body):
        uid = self.next_update
        self.next_update += 1
        self.updates.append(dict(body, update_id=uid))
        self.cv.notify_all()
        return uid

    def snapshot(self):
        with self.cv:
            return {"sent": list(self.sent), "edited": list(self.edited), "deleted": list(self.deleted),
                    "answered": list(self.answered), "calls": list(self.calls)}

    def wait_sent(self, pred, timeout=8.0, start=0):
        """Wait until a sent message (from index start on) matches pred; returns it or None."""
        end = time.time() + timeout
        with self.cv:
            while True:
                for m in self.sent[start:]:
                    if pred(m):
                        return m
                left = end - time.time()
                if left <= 0:
                    return None
                self.cv.wait(min(left, 0.2))

    # ---- Bot API
    def api(self, token, method, p):
        with self.cv:
            self.calls.append([method, time.time()])
            if token not in self.tokens:
                return 401, {"ok": False, "error_code": 401, "description": "Unauthorized"}
            f = self.fails.get(method)
            if f and f["times"] > 0:
                f["times"] -= 1
                out = {"ok": False, "error_code": f["code"], "description": "fake failure"}
                if f.get("retry_after"):
                    out["parameters"] = {"retry_after": f["retry_after"]}
                return f["code"], out
        if method == "getMe":
            return 200, {"ok": True, "result": {"id": 999, "is_bot": True, "first_name": "Agent-OS", "username": self.username}}
        if method == "getUpdates":
            off = int(p.get("offset") or 0)
            to = min(float(p.get("timeout") or 0), 30.0)
            end = time.time() + to
            with self.cv:
                self.updates = [u for u in self.updates if u["update_id"] >= off]
                while not self.updates and time.time() < end:
                    self.cv.wait(min(0.2, max(0.0, end - time.time())))
                return 200, {"ok": True, "result": list(self.updates[:100])}
        if method == "sendMessage":
            with self.cv:
                mid = self.next_msg
                self.next_msg += 1
                m = {"message_id": mid, "chat_id": p.get("chat_id"), "text": p.get("text", ""),
                     "reply_markup": p.get("reply_markup"), "t": time.time()}
                self.sent.append(m)
                self.cv.notify_all()
            return 200, {"ok": True, "result": {"message_id": mid, "chat": {"id": p.get("chat_id")}, "text": p.get("text", "")}}
        if method == "editMessageText":
            with self.cv:
                self.edited.append({"chat_id": p.get("chat_id"), "message_id": p.get("message_id"), "text": p.get("text", ""),
                                    "reply_markup": p.get("reply_markup")})
                self.cv.notify_all()
            return 200, {"ok": True, "result": True}
        if method == "deleteMessage":
            with self.cv:
                self.deleted.append({"chat_id": p.get("chat_id"), "message_id": p.get("message_id"), "t": time.time()})
                self.cv.notify_all()
            return 200, {"ok": True, "result": True}
        if method == "answerCallbackQuery":
            with self.cv:
                self.answered.append(p.get("callback_query_id"))
            return 200, {"ok": True, "result": True}
        if method == "getFile":
            fid = p.get("file_id")
            if fid not in self.files:
                return 400, {"ok": False, "error_code": 400, "description": "file not found"}
            return 200, {"ok": True, "result": {"file_id": fid, "file_path": self.files[fid][0]}}
        return 404, {"ok": False, "error_code": 404, "description": "Not Found: method not found"}

    def _handler(self):
        fake = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send(self, code, obj, raw=None, ctype="application/json"):
                body = raw if raw is not None else json.dumps(obj).encode()
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    # The bot closed a long poll on purpose (stop()): nothing to answer.
                    self.close_connection = True

            def _params(self):
                u = urllib.parse.urlsplit(self.path)
                p = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
                n = int(self.headers.get("Content-Length") or 0)
                if n:
                    raw = self.rfile.read(n)
                    if (self.headers.get("Content-Type") or "").startswith("application/json"):
                        p.update(json.loads(raw or b"{}"))
                    else:
                        p.update({k: v[0] for k, v in urllib.parse.parse_qs(raw.decode()).items()})
                return u.path, p

            def do_GET(self):
                self.route()

            def do_POST(self):
                self.route()

            def route(self):
                path, p = self._params()
                if path.startswith("/control/"):
                    what = path[len("/control/"):]
                    if what == "message":
                        return self._send(200, fake.message(p["from_id"], p.get("text"), p.get("chat_id"), p.get("username", ""),
                                                            p.get("first_name", ""), p.get("chat_type", "private"), p.get("voice")))
                    if what == "callback":
                        return self._send(200, fake.callback(p["from_id"], p["message_id"], p["data"], p.get("chat_id")))
                    if what == "fail":
                        fake.fail(p["method"], int(p.get("code", 429)), p.get("retry_after"), int(p.get("times", 1)))
                        return self._send(200, {"ok": True})
                    if what == "file":
                        fake.files[p["file_id"]] = (p["path"], base64.b64decode(p["data_b64"]))
                        return self._send(200, {"ok": True})
                    if what == "reset":
                        fake.reset()
                        return self._send(200, {"ok": True})
                    if what == "sent":
                        return self._send(200, fake.snapshot())
                    return self._send(404, {"error": "no such control"})
                if path.startswith("/file/bot"):
                    rest = path[len("/file/bot"):]
                    tok, _, fpath = rest.partition("/")
                    if tok not in fake.tokens:
                        return self._send(401, {"ok": False})
                    for fid, (fp, data) in fake.files.items():
                        if fp == urllib.parse.unquote(fpath):
                            return self._send(200, None, raw=data, ctype="application/octet-stream")
                    return self._send(404, {"ok": False})
                if path.startswith("/bot"):
                    tok, _, method = path[4:].partition("/")
                    code, obj = fake.api(tok, method, p)
                    return self._send(code, obj)
                return self._send(404, {"ok": False, "error_code": 404, "description": "Not Found"})

        return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8791)
    ap.add_argument("--token", action="append")
    a = ap.parse_args()
    f = FakeTelegram(tokens=a.token or ("123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij",), port=a.port)
    print(f"fake Telegram on {f.base}", flush=True)
    f.srv.serve_forever()


if __name__ == "__main__":
    main()
