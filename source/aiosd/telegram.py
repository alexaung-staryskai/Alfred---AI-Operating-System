"""Telegram: reach the computer from a Telegram chat with the user's own bot.

The user makes a bot in Telegram (BotFather) and pastes its key into Settings, Telegram. The
bot runs here and only calls out to Telegram (long polling with getUpdates): no webhook, no
open port. The key is kept with the other keys (cloud.Keys, mode 0600); it is never logged and
never put in the state the desk reads.

  * Linking: the desk asks link() for a one-time code (8 characters, 10 minutes). The user sends
    "/start CODE" (or "/link CODE") to the bot from a private chat. From then on the bot answers
    only that Telegram user id (taken from the message's sender, never a chat title) in that chat,
    and logs anything else as ignored.
  * Sign-in: lasts 1, 12 or 24 hours. When it ends the bot says so, offers a Verify button (a page
    from this computer where a passkey confirms, only when the secure tunnel or https is on) and
    always accepts a 6-digit authenticator code typed in the chat. A code message is deleted at
    once. The bot never asks for a password.
  * Requests from the chat go to adapter.new_request(text, source="telegram"). Answers are short
    unless the user turns that off, or sends "full".
  * Cards that need the user come as messages. Mail, calendar and system cards get buttons; every
    approval needs a fresh code or passkey, even when signed in. Other cards say they need the computer.
  * /stop works even when signed out. /status lists what needs the user and what is running.
  * Network errors back off; Telegram's retry_after is respected.

Licensed under the Apache License, Version 2.0.
"""
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import socket
import ssl
import threading
import time
import urllib.parse
import urllib.request

import totp

API_BASE = "https://api.telegram.org"
KEY_NAME = "telegram_bot"
PHONE_KINDS = ("mail.send", "calendar.respond", "system.change")
LINK_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
LINK_TTL = 600
LINK_MAX_FAILS = 5
CODE_WAIT_S = 600
HELD_MAX = 5
HELD_TTL = 1800
FOLLOW_TTL = 6 * 3600
SHORT_LEN = 300
FULL_LEN = 3900
SIGNIN_HOURS = (1, 12, 24)
STOP_WORDS = ("/stop", "stop", "stop everything", "■ stop everything", "/stop@")
TOKEN_RE = re.compile(r"^\d{3,15}:[A-Za-z0-9_-]{30,64}$")
CODE_ASK = "Send the 6-digit code from your authenticator app. I delete it from this chat as soon as it arrives."
NO_TUNNEL = ("Send the 6-digit code from your authenticator app to confirm this on {pc}.")


class _Retry(Exception):
    def __init__(self, after):
        super().__init__(after)
        self.after = after


class _Fatal(Exception):
    pass


class _NetError(Exception):
    pass


def _hhmm(ts):
    return time.strftime("%H:%M", time.localtime(ts))


def _norm_link(code):
    return re.sub(r"[\s\-]", "", str(code or "")).upper()


def short_text(text, n=SHORT_LEN):
    """(short version, was cut). Cuts at a sentence end when it can."""
    t = re.sub(r"[ \t]+", " ", str(text or "")).strip()
    t = re.sub(r"\n{3,}", "\n\n", t)
    if len(t) <= n:
        return t, False
    cut = t[:n]
    i = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "), cut.rfind(".\n"))
    if i > n // 3:
        return cut[:i + 1], True
    return cut.rsplit(" ", 1)[0] + "...", True


class TelegramBot:
    """The user's Telegram bot. See REMOTE-INTEGRATION.md for the adapter it needs."""

    def __init__(self, adapter, data_dir, api_base=API_BASE, auth=None, phone=None, poll_timeout=25, tick=2.0):
        self.a = adapter
        self.dir = data_dir
        self.api_base = api_base.rstrip("/")
        os.makedirs(data_dir, exist_ok=True)
        self.auth = auth or totp.Authenticator(adapter.keys, os.path.join(data_dir, "totp.json"))
        self.phone = phone
        self.poll_timeout = int(poll_timeout)
        self.tick_s = float(tick)
        self.path = os.path.join(data_dir, "telegram.json")
        self.lock = threading.RLock()
        self._stop = threading.Event()
        self._threads = []
        self._poll_conn = None
        self.status = "stopped"
        self.error = ""
        self.waiting = None          # {"for": "signin"|"approve"|"resume", "key", "exp"}
        self.held = []               # requests sent while signed out: [{"text", "t"}]
        self.followed = {}           # task id -> started ts
        self.last_answer = None      # (title, full text) of the newest answer, for "full"
        self._ignored_log = []
        self._nudged = 0
        self.st = self._load()

    # ------------------------------------------------------------ storage
    def _load(self):
        try:
            with open(self.path) as f:
                d = json.load(f)
            if not isinstance(d, dict):
                d = {}
        except (OSError, ValueError):
            d = {}
        for k, v in (("enabled", False), ("user_id", None), ("chat_id", None), ("username", ""), ("first_name", ""),
                     ("linked_at", None), ("signin_hours", 12), ("signed_in_until", None), ("expiry_told", True),
                     ("short_answers", True), ("offset", 0), ("link", None), ("activity", []), ("cards", {}),
                     ("bot_username", "")):
            d.setdefault(k, v)
        return d

    def _save(self):
        with self.lock:
            tmp = self.path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(self.st, f)
            os.replace(tmp, self.path)

    def _token(self):
        try:
            return str(self.a.keys.get(KEY_NAME) or "")
        except Exception:  # noqa: BLE001
            return ""

    def _pc(self):
        try:
            return str(self.a.computer_name() or "this computer")[:60]
        except Exception:  # noqa: BLE001
            return "this computer"

    def _act(self, text, tone="info"):
        with self.lock:
            self.st["activity"] = (self.st["activity"] + [{"t": int(time.time()), "text": str(text)[:160], "tone": tone}])[-20:]
            self._save()

    def _log_remote(self, what):
        try:
            self.a.log_remote("telegram", what)
        except Exception:  # noqa: BLE001
            pass

    def _ignore(self, uid, why="Message from an unknown account"):
        now = time.time()
        self._ignored_log = [t for t in self._ignored_log if now - t < 60]
        if len(self._ignored_log) >= 20:
            return                                    # a flood is not logged line by line
        self._ignored_log.append(now)
        what = f"{why} (Telegram id {uid})" if uid else why
        try:
            self.a.log_ignored("telegram", what)
        except Exception:  # noqa: BLE001
            pass
        self._act("Ignored: " + why[0].lower() + why[1:], "bad")

    # ------------------------------------------------------------ desktop side
    def public_state(self):
        su = self.st.get("signed_in_until")
        signed = bool(su and su > time.time())
        acct = ""
        if self.st.get("user_id"):
            acct = (self.st.get("first_name") or "") + (f" · @{self.st['username']}" if self.st.get("username") else "")
        return {"available": True, "enabled": bool(self.st.get("enabled")), "linked": bool(self.st.get("user_id")),
                "account": acct.strip(" ·"),
                "linked_at": self.st.get("linked_at"), "signed_in_until": su if signed else None,
                "signin_hours": self.st.get("signin_hours"), "short_answers": bool(self.st.get("short_answers")),
                "has_token": bool(self._token()), "bot": ("@" + self.st["bot_username"]) if self.st.get("bot_username") else "",
                "running": self.running, "status": self.status, "error": self.error,
                "link_pending": bool(self.st.get("link") and self.st["link"]["expires"] > time.time()),
                "totp": self.auth.is_set(), "activity": list(reversed(self.st.get("activity") or []))[:10]}

    def state(self):
        """The contract's state.telegram (the same dict as public_state)."""
        return self.public_state()

    def set_token(self, token):
        """Check a bot key with Telegram (getMe) and save it. A new key unlinks the old chat."""
        token = str(token or "").strip()
        if not TOKEN_RE.match(token):
            return {"ok": False, "error": "That doesn't look like a bot key. Copy the whole key BotFather gave you."}
        try:
            me = self._call("getMe", {}, timeout=20, token=token)
        except _Fatal:
            return {"ok": False, "error": "Telegram didn't accept that bot key."}
        except (_NetError, _Retry, OSError):
            return {"ok": False, "error": "Telegram can't be reached right now. Check the internet connection and try again."}
        was_running = self.running
        if was_running:
            self.stop()
        if token != self._token():
            self.a.keys.set(KEY_NAME, token)
            with self.lock:
                self.st.update({"user_id": None, "chat_id": None, "username": "", "first_name": "", "linked_at": None,
                                "signed_in_until": None, "offset": 0, "link": None, "cards": {}})
        with self.lock:
            self.st["bot_username"] = str((me or {}).get("username") or "")[:64]
            self._save()
        self.error = ""
        if was_running or self.st.get("enabled"):
            self.start()
        return {"ok": True, "bot": "@" + self.st["bot_username"] if self.st["bot_username"] else ""}

    def remove_token(self):
        self.stop()
        self.a.keys.set(KEY_NAME, "")
        self.unlink()

    def configure(self, enabled=None, signin_hours=None, short_answers=None, token=None):
        out = {"ok": True}
        if token:
            r = self.set_token(token)
            if not r.get("ok"):
                return r
        with self.lock:
            if signin_hours is not None:
                h = int(signin_hours)
                if h not in SIGNIN_HOURS:
                    return {"ok": False, "error": "A sign-in lasts 1, 12 or 24 hours."}
                self.st["signin_hours"] = h
                su = self.st.get("signed_in_until")
                if su and su > time.time():
                    # A shorter length takes effect now; a longer one waits for the next check.
                    self.st["signed_in_until"] = min(su, time.time() + h * 3600)
            if short_answers is not None:
                self.st["short_answers"] = bool(short_answers)
            if enabled is not None:
                self.st["enabled"] = bool(enabled)
            self._save()
        if enabled is True:
            ok, why = self.start()
            if not ok:
                out = {"ok": False, "error": why}
        elif enabled is False:
            self.stop()
        return out

    def link(self):
        """A one-time link code (8 characters, 10 minutes). Send "/start CODE" to the bot."""
        code = "".join(secrets.choice(LINK_ALPHABET) for _ in range(8))
        exp = time.time() + LINK_TTL
        with self.lock:
            self.st["link"] = {"hash": hashlib.sha256(code.encode()).hexdigest(), "expires": exp, "fails": 0}
            self._save()
        bot = self.st.get("bot_username")
        return {"code": code, "command": f"/start {code}", "expires": int(exp),
                "deep_link": f"https://t.me/{bot}?start={code}" if bot else ""}

    def unlink(self):
        with self.lock:
            had = self.st.get("user_id")
            self.st.update({"user_id": None, "chat_id": None, "username": "", "first_name": "", "linked_at": None,
                            "signed_in_until": None, "link": None, "cards": {}, "expiry_told": True})
            self.waiting, self.held, self.followed = None, [], {}
            self._save()
        if had:
            self._act("Unlinked by you at the computer", "info")
            self._log_remote("Telegram account unlinked")
        return True

    def sign_out(self):
        with self.lock:
            self.st["signed_in_until"] = None
            self.st["expiry_told"] = True
            self._save()

    def signed_in(self):
        su = self.st.get("signed_in_until")
        return bool(su and su > time.time())

    # ------------------------------------------------------------ life cycle
    @property
    def running(self):
        return any(t.is_alive() for t in self._threads)

    def start(self):
        if self.running:
            return True, ""
        if not self._token():
            self.status, self.error = "stopped", "Add your bot key first."
            return False, self.error
        if not self.st.get("enabled"):
            return False, "Telegram is off."
        self._stop.clear()
        self.status, self.error = "running", ""
        self._threads = [threading.Thread(target=self._poll_loop, name="telegram-poll", daemon=True),
                         threading.Thread(target=self._tick_loop, name="telegram-tick", daemon=True)]
        for t in self._threads:
            t.start()
        return True, ""

    def stop(self):
        self._stop.set()
        c = self._poll_conn
        if c is not None:
            try:
                if c.sock:
                    c.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(timeout=5)
        self._threads = [t for t in self._threads if t.is_alive()]
        if self.status == "running":
            self.status = "stopped"

    def _sleep(self, s):
        return self._stop.wait(s)

    def _poll_loop(self):
        back = 1.0
        while not self._stop.is_set():
            try:
                ups = self._call("getUpdates", {"offset": int(self.st.get("offset") or 0), "timeout": self.poll_timeout,
                                                "allowed_updates": ["message", "callback_query"]},
                                 timeout=self.poll_timeout + 15, poll=True)
                back = 1.0
                if self.status == "waiting":
                    self.status, self.error = "running", ""
                for u in ups or []:
                    if self._stop.is_set():
                        break
                    with self.lock:
                        self.st["offset"] = int(u.get("update_id", 0)) + 1
                        self._save()
                    try:
                        self._update(u)
                    except (_NetError, _Retry, OSError):
                        pass
                    except Exception as e:  # noqa: BLE001
                        if os.environ.get("AIOS_DEBUG"):
                            import traceback
                            traceback.print_exception(e)
            except _Retry as r:
                self.status, self.error = "waiting", f"Telegram asked to wait {int(r.after)} seconds."
                self._sleep(max(1.0, float(r.after)))
            except _Fatal as e:
                self.status, self.error = "error", str(e)
                self._stop.set()
                break
            except (_NetError, OSError, ValueError):
                if self._stop.is_set():
                    break
                self.status, self.error = "waiting", "Telegram can't be reached right now. Trying again."
                self._sleep(back)
                back = min(back * 2, 60.0)

    def _tick_loop(self):
        while not self._stop.wait(self.tick_s):
            try:
                self.tick()
            except (_NetError, _Retry, OSError):
                pass
            except Exception as e:  # noqa: BLE001
                if os.environ.get("AIOS_DEBUG"):
                    import traceback
                    traceback.print_exception(e)

    # ------------------------------------------------------------ Bot API
    def _conn(self, timeout):
        u = urllib.parse.urlsplit(self.api_base)
        host, port = u.hostname, u.port
        if u.scheme == "http":
            return http.client.HTTPConnection(host, port or 80, timeout=timeout), u.path
        ctx = ssl.create_default_context()
        proxy = urllib.request.getproxies().get("https")
        if proxy and not urllib.request.proxy_bypass(host):
            p = urllib.parse.urlsplit(proxy if "://" in proxy else "http://" + proxy)
            c = http.client.HTTPSConnection(p.hostname, p.port or 8080, timeout=timeout, context=ctx)
            c.set_tunnel(host, port or 443)
            return c, u.path
        return http.client.HTTPSConnection(host, port or 443, timeout=timeout, context=ctx), u.path

    def _call(self, method, params, timeout=20, poll=False, token=None):
        tok = token or self._token()
        if not tok:
            raise _Fatal("Add your bot key first.")
        body = json.dumps(params).encode()
        c, prefix = self._conn(timeout)
        if poll:
            self._poll_conn = c
        try:
            try:
                c.request("POST", f"{prefix}/bot{tok}/{method}", body=body,
                          headers={"Content-Type": "application/json", "User-Agent": "Agent-OS"})
                r = c.getresponse()
                raw = r.read(8 * 1024 * 1024)
                code = r.status
            except (OSError, http.client.HTTPException) as e:
                raise _NetError(type(e).__name__) from None       # never the URL: it holds the key
        finally:
            if poll:
                self._poll_conn = None
            c.close()
        try:
            d = json.loads(raw or b"{}")
        except ValueError:
            raise _NetError("bad reply") from None
        if not isinstance(d, dict):
            raise _NetError("bad reply")
        if d.get("ok"):
            return d.get("result")
        params_ = d.get("parameters") if isinstance(d.get("parameters"), dict) else {}
        ec = int(d.get("error_code") or code)
        if ec == 429 or params_.get("retry_after"):
            raise _Retry(float(params_.get("retry_after") or 5))
        if ec in (401, 404):
            raise _Fatal("Telegram refused the bot key. Replace it in Settings, Telegram.")
        if ec == 409:
            raise _NetError("Another program is reading this bot's messages.")
        if ec >= 500:
            raise _NetError("Telegram had a problem")
        return None                     # 400s: a message that can't be edited or deleted any more, and the like

    def _send(self, text, buttons=None, chat=None):
        chat = chat or self.st.get("chat_id")
        if not chat:
            return None
        p = {"chat_id": chat, "text": str(text)[:4000], "link_preview_options": {"is_disabled": True},
             "disable_web_page_preview": True}
        if buttons:
            p["reply_markup"] = {"inline_keyboard": buttons}
        for attempt in range(3):
            try:
                return self._call("sendMessage", p)
            except _Retry as r:
                if attempt == 2 or self._sleep(min(float(r.after), 60.0)):
                    raise
        return None

    def _edit(self, msg_id, text):
        try:
            self._call("editMessageText", {"chat_id": self.st.get("chat_id"), "message_id": msg_id, "text": str(text)[:4000],
                                           "reply_markup": {"inline_keyboard": []}})
        except (_NetError, _Retry):
            pass

    def _delete(self, chat, msg_id):
        for attempt in range(3):
            try:
                self._call("deleteMessage", {"chat_id": chat, "message_id": msg_id})
                return
            except _Retry as r:
                if self._sleep(min(float(r.after), 10.0)):
                    return
            except _NetError:
                if self._sleep(1.0):
                    return

    # ------------------------------------------------------------ updates
    def _is_owner(self, uid, chat_id):
        return bool(self.st.get("user_id")) and uid == self.st["user_id"] and chat_id == self.st.get("chat_id")

    def _update(self, u):
        if isinstance(u.get("callback_query"), dict):
            return self._callback(u["callback_query"])
        m = u.get("message")
        if not isinstance(m, dict):
            return None
        frm = m.get("from") if isinstance(m.get("from"), dict) else {}
        chat = m.get("chat") if isinstance(m.get("chat"), dict) else {}
        uid, cid = frm.get("id"), chat.get("id")
        text = str(m.get("text") or "").strip()
        if frm.get("is_bot"):
            return self._ignore(uid, "Message from another bot")
        with self.lock:
            if not self.st.get("user_id"):
                return self._unlinked(m, uid, cid, chat, frm, text)
            if not self._is_owner(uid, cid):
                return self._ignore(uid)
            return self._owner(m, text)

    def _unlinked(self, m, uid, cid, chat, frm, text):
        lk = self.st.get("link")
        pending = bool(lk and lk["expires"] > time.time())
        cmd = text.split(maxsplit=1)
        if not pending or chat.get("type") != "private" or not cmd or cmd[0].split("@")[0].lower() not in ("/start", "/link"):
            return self._ignore(uid)
        code = _norm_link(cmd[1] if len(cmd) > 1 else "")
        if not code:
            self._send(f"Hi. This bot belongs to {self._pc()}. To link your Telegram account, send the code shown in "
                       "Settings, Telegram on the computer.", chat=cid)
            return None
        if not hmac.compare_digest(hashlib.sha256(code.encode()).hexdigest(), lk["hash"]):
            lk["fails"] = int(lk.get("fails") or 0) + 1
            if lk["fails"] >= LINK_MAX_FAILS:
                self.st["link"] = None
                self._act("Link code cancelled after 5 wrong tries", "bad")
                self._log_remote("Telegram link code cancelled after 5 wrong tries")
            self._save()
            self._ignore(uid, "Wrong link code")
            self._send("That code doesn't match. Check the code in Settings, Telegram on the computer.", chat=cid)
            return None
        self.st.update({"user_id": uid, "chat_id": cid, "username": str(frm.get("username") or "")[:64],
                        "first_name": str(frm.get("first_name") or "")[:64], "linked_at": int(time.time()),
                        "link": None, "signed_in_until": None, "expiry_told": True, "cards": {}})
        self._save()
        who = self.st["first_name"] or "you"
        handle = f" (@{self.st['username']})" if self.st["username"] else ""
        self._act(f"Linked {('@' + self.st['username']) if self.st['username'] else who}", "good")
        self._log_remote(f"Telegram account linked: {who}{handle}, id {uid}")
        self._send(f"Linked to {who}{handle}. The computer now shows the same name, so you can check it is you. "
                   "This bot ignores every other account.")
        self._ask_signin("One last step: confirm {how}, so this chat can act for you.")
        return None

    def _owner(self, m, text):
        code = totp.clean_code(text) if re.fullmatch(r"[\d \-]{6,9}", text or "") else ""
        if code:
            self._delete(self.st["chat_id"], m.get("message_id"))      # first, before anything else
            return self._got_code(code)
        low = text.lower()
        if low in STOP_WORDS or low.startswith("/stop@"):
            return self._do_stop()
        if low.split("@")[0] in ("/start", "/link"):
            self._send(f"This chat is already linked to {self._pc()}. Ask me anything, or send /stop at any time.")
            return None
        if low.split("@")[0] in ("/help",):
            self._send("Ask me anything in plain words. /status shows what needs you and what is running. "
                       "/stop stops everything on the computer. Send \"full\" to see the whole of the last answer.")
            return None
        if not self.signed_in():
            if text and not text.startswith("/"):
                now = time.time()
                self.held = [h for h in self.held if now - h["t"] < HELD_TTL][-(HELD_MAX - 1):] + [{"text": text[:4000], "t": now}]
            elif isinstance(m.get("voice"), dict):
                pass
            self._ask_signin("Verify first, then I'll answer.")
            return None
        if low.split("@")[0] == "/status":
            return self._status()
        if low.split("@")[0] in ("/signout",):
            self.sign_out()
            self._send("Signed out. Stop still works without signing in.")
            return None
        if low in ("full", "/full", "full answer"):
            if not self.last_answer:
                self._send("There is no answer to show yet.")
            else:
                self._send(f"{self.last_answer[0]}\n\n{self.last_answer[1][:FULL_LEN]}")
            return None
        if isinstance(m.get("voice"), dict) and not text:
            return self._voice(m["voice"])
        if not text:
            self._send("I can only read text here.")
            return None
        return self._request(text)

    def _request(self, text):
        snap = self._snapshot()
        if snap.get("frozen"):
            self._send("AI is stopped. Resume to send requests.", [[{"text": "Resume all", "callback_data": "rs"}]])
            return None
        r = self.a.new_request(text[:4000], source="telegram") or {}
        if r.get("error"):
            self._send(str(r["error"])[:300])
            return None
        if r.get("id"):
            self.followed[str(r["id"])] = time.time()
        return None

    def _voice(self, v):
        if not hasattr(self.a, "transcribe"):
            self._send("I can't read voice notes here yet. Type the request instead.")
            return None
        if int(v.get("file_size") or 0) > 4 * 1024 * 1024 or int(v.get("duration") or 0) > 300:
            self._send("That voice note is too long. Keep it under 5 minutes.")
            return None
        f = self._call("getFile", {"file_id": v.get("file_id")})
        path = str((f or {}).get("file_path") or "")
        if not path or ".." in path:
            self._send("That voice note couldn't be fetched from Telegram.")
            return None
        c, prefix = self._conn(60)
        try:
            c.request("GET", f"{prefix}/file/bot{self._token()}/{urllib.parse.quote(path)}")
            r = c.getresponse()
            audio = r.read(4 * 1024 * 1024 + 1)
            ok = r.status == 200 and len(audio) <= 4 * 1024 * 1024
        except (OSError, http.client.HTTPException):
            ok = False
        finally:
            c.close()
        if not ok:
            self._send("That voice note couldn't be fetched from Telegram.")
            return None
        try:
            text = str(self.a.transcribe(audio, str(v.get("mime_type") or "audio/ogg")) or "").strip()
        except ValueError as e:          # the adapter's plain reason (too long, no voice model ...)
            self._send(str(e)[:200] or "The voice note couldn't be turned into words.")
            return None
        except Exception:  # noqa: BLE001
            self._send("The voice note couldn't be turned into words.")
            return None
        if not text:
            self._send("No words were heard in the voice note.")
            return None
        self._send(f"Heard: “{text[:300]}”")
        return self._request(text)

    # ------------------------------------------------------------ checks
    def _verify_url(self, title, line, rows, button, on_done):
        if not self.phone:
            return ""
        try:
            return self.phone.new_verify(title, line, rows, button, on_done, via="Telegram")
        except Exception:  # noqa: BLE001
            return ""

    def _secure(self):
        try:
            return bool(self.phone and self.phone.secure_base() and self.phone.running and self.phone.has_passkeys())
        except Exception:  # noqa: BLE001
            return False

    def _ask_signin(self, lead):
        """Tell the user how to sign in: a Verify button when a passkey page can be used, and the code."""
        hours = int(self.st.get("signin_hours") or 12)
        acct = ("@" + self.st["username"]) if self.st.get("username") else (self.st.get("first_name") or "this account")
        url = self._verify_url(f"Sign in to {self._pc()}", f"Telegram asked to act for you for the next {hours} hours.",
                               [("Telegram account", acct), ("Lasts", f"{hours} hours")], "Confirm with fingerprint",
                               lambda: self._signed_in_by("passkey"))
        if not self.auth.is_set() and not url:
            self._send(lead.format(how="with a 6-digit code") + " First set up an authenticator app in Settings, Telegram "
                       "on the computer, then send its 6-digit code here.")
            return
        btns = []
        if url:
            btns.append([{"text": "Verify on this phone", "url": url}])
        if self.auth.is_set():
            btns.append([{"text": "Use an authenticator code", "callback_data": "code"}])
        self._send(lead.format(how="with your passkey" if url else "with a code from your authenticator app"), btns)

    def _signed_in_by(self, how):
        with self.lock:
            hours = int(self.st.get("signin_hours") or 12)
            self.st["signed_in_until"] = int(time.time() + hours * 3600)
            self.st["expiry_told"] = False
            self._save()
            self._act(f"Verified ({how})", "good")
            self._log_remote(f"Telegram sign-in verified ({how}) for {hours} hours")
            self._send(f"Verified for {hours} hours.")
            self._offer_held()
        return "Verified. You can go back to Telegram."

    def _offer_held(self):
        now = time.time()
        self.held = [h for h in self.held if now - h["t"] < HELD_TTL]
        if not self.held:
            return
        n = len(self.held)
        quoted = "\n".join(f"• {h['text'][:200]}" for h in self.held)
        self._send(f"You asked while signed out:\n{quoted}\n\nSend {'it' if n == 1 else 'them'} now?",
                   [[{"text": "Send it" if n == 1 else f"Send all {n}", "callback_data": "held"},
                     {"text": "Drop", "callback_data": "drop"}]])

    def _got_code(self, code):
        self._send("You sent a code. I deleted it from this chat.")
        w = self.waiting if (self.waiting and self.waiting["exp"] > time.time()) else None
        ok, why = self.auth.verify(code, channel="telegram")
        if not ok:
            self._act("Refused an authenticator code", "bad")
            self._send(why)
            return None
        self.waiting = None
        self._signed_in_by("authenticator code")
        if w and w["for"] == "approve":
            self._approve(w["key"], "authenticator code")
        elif w and w["for"] == "resume":
            self._resume("authenticator code")
        return None

    # ------------------------------------------------------------ callbacks
    def _callback(self, q):
        frm = q.get("from") if isinstance(q.get("from"), dict) else {}
        msg = q.get("message") if isinstance(q.get("message"), dict) else {}
        chat = msg.get("chat") if isinstance(msg.get("chat"), dict) else {}
        data = str(q.get("data") or "")
        try:
            self._call("answerCallbackQuery", {"callback_query_id": q.get("id")})
        except (_NetError, _Retry):
            pass
        with self.lock:
            if not self._is_owner(frm.get("id"), chat.get("id")):
                return self._ignore(frm.get("id"), "Button press from an unknown account")
            if data == "code":
                self.waiting = {"for": "signin", "key": "", "exp": time.time() + CODE_WAIT_S}
                self._send(CODE_ASK)
                return None
            if data == "rs":
                return self._ask_check("resume", "", "Resume all tasks?")
            if data.startswith("ap:"):
                return self._approve_pressed(data[3:])
            if data.startswith("dc:"):
                return self._decline_pressed(data[3:])
            if data.startswith("un:"):
                return self._undo_pressed(data[3:])
            if not self.signed_in():
                self._ask_signin("Verify first, then I'll answer.")
                return None
            if data == "held":
                items, self.held = self.held, []
                for h in items:
                    self._request(h["text"])
                return None
            if data == "drop":
                self.held = []
                self._send("Dropped. Nothing was sent to the computer.")
                return None
        return None

    def _ask_check(self, purpose, key, title, line="", rows=()):
        self.waiting = {"for": purpose, "key": key, "exp": time.time() + CODE_WAIT_S}
        do = (lambda: self._approve(key, "passkey")) if purpose == "approve" else (lambda: self._resume("passkey"))
        button = {"approve": "Approve, confirm with fingerprint", "resume": "Resume, confirm with fingerprint"}[purpose]
        url = self._verify_url(title, line, rows, button, do)
        if url:
            self._send("Confirm on your phone with your passkey. Or send a 6-digit code from your authenticator app; "
                       "I delete it from this chat as soon as it arrives.", [[{"text": "Review and confirm", "url": url}]])
        elif not self.auth.is_set():
            self.waiting = None
            self._send("This needs an authenticator code, and none is set up yet. Set one up in Settings, "
                       "Phone or Telegram on the computer.")
        elif self.phone and not (self.phone.secure_base() and self.phone.running):
            self._send(NO_TUNNEL.format(pc=self._pc()) + " I delete it from this chat as soon as it arrives.")
        else:
            self._send(CODE_ASK)
        return None

    def _card(self, key):
        c = (self.st.get("cards") or {}).get(key)
        if not c or c.get("state") != "open":
            return None, None
        for n in self._snapshot().get("needs") or []:
            r = n.get("request") or {}
            if str(n.get("task")) == c["task"] and str(r.get("id")) == c["req"]:
                return c, n
        return c, None

    def _approve_pressed(self, key):
        c, n = self._card(key)
        if not n:
            self._send("This card was already answered, or its task stopped.")
            return None
        if (n.get("request") or {}).get("kind") not in PHONE_KINDS:
            self._send("This one needs you at the computer.")
            return None
        title, line, rows = _sheet(n)
        return self._ask_check("approve", key, title, line, rows)

    def _approve(self, key, how):
        with self.lock:
            c, n = self._card(key)
            if not n:
                self._send("This card was already answered, or its task stopped, so nothing was approved.")
                return "This card was already answered, so nothing was approved."
            r = n.get("request") or {}
            if r.get("kind") not in PHONE_KINDS:
                self._send("This one needs you at the computer.")
                return "This one needs you at the computer."
            ok = self.a.decide(n["task"], r["id"], "once", source="telegram", **self._via_args(how))
            if not ok:
                self._send("This card was already answered, or its task stopped, so nothing was approved.")
                return "Nothing was approved."
            c["state"] = "approved"
            self._save()
            what = _ask_line(n)
            self._act(f"Approved: {what} ({how})", "good")
            self._log_remote(f"Approved from Telegram ({how}): {n.get('title', '')}"[:300])
            self._edit(c["msg"], f"{_card_text(n, self.st.get('short_answers', True))}\n\nApproved ({how}).")
            btns = [[{"text": "Undo", "callback_data": "un:" + key}]] if (hasattr(self.a, "undo") and r.get("kind") == "mail.send") else None
            tail = " Undo is open for 10 seconds." if btns else ""
            self._send(f"Approved with your {how}. {_done_line(n, self._pc())}{tail}", btns)
            self.followed.setdefault(str(n["task"]), time.time())
        return "Approved. You can go back to Telegram."

    def _via_args(self, check):
        """check for the adapter's decide(), when it takes one (an older adapter doesn't)."""
        try:
            import inspect
            params = inspect.signature(self.a.decide).parameters
        except (TypeError, ValueError):
            return {}
        return {"check": check} if "check" in params else {}

    def _decline_pressed(self, key):
        if not self.signed_in():
            self._ask_signin("Verify first, then I'll answer.")
            return None
        c, n = self._card(key)
        if not n:
            self._send("This card was already answered, or its task stopped.")
            return None
        r = n.get("request") or {}
        if r.get("kind") not in PHONE_KINDS:
            self._send("This one needs you at the computer.")
            return None
        if not self.a.decide(n["task"], r["id"], "deny", source="telegram", **self._via_args("signed in")):
            self._send("This card was already answered, or its task stopped.")
            return None
        c["state"] = "declined"
        self._save()
        self._act(f"Declined: {_ask_line(n)}", "info")
        self._log_remote(f"Declined from Telegram: {n.get('title', '')}"[:300])
        self._edit(c["msg"], f"{_card_text(n, self.st.get('short_answers', True))}\n\nDeclined.")
        self._send(f"Not sent. Nothing left {self._pc()}." if r.get("kind") == "mail.send"
                   else "Declined. Nothing was changed.")
        return None

    def _undo_pressed(self, key):
        if not self.signed_in():
            self._ask_signin("Verify first, then I'll answer.")
            return None
        c = (self.st.get("cards") or {}).get(key)
        if not c or not hasattr(self.a, "undo"):
            return None
        if self.a.undo(c["task"], c["req"], source="telegram"):
            self._send("Undone. The mail wasn't sent, and nothing left the computer.")
            self._log_remote("Undo pressed in Telegram")
        else:
            self._send("It's too late to undo: the 10 seconds have passed.")
        return None

    def _do_stop(self):
        r = self.a.stop(source="telegram") or {}
        self._act("Stop pressed", "info")
        self._log_remote("Stop pressed in Telegram")
        summary = str(r.get("summary") or "").strip()
        self._send(f"Everything is stopped on {self._pc()}." + (f" {summary}" if summary else ""),
                   [[{"text": "Resume all", "callback_data": "rs"}]])
        return None

    def _resume(self, how):
        r = self.a.resume(source="telegram") or {}
        self._act(f"Resumed ({how})", "good")
        self._log_remote(f"Resume pressed in Telegram ({how})")
        summary = str(r.get("summary") or "").strip()
        self._send("Resumed." + (f" {summary}" if summary else ""))
        return "Resumed. You can go back to Telegram."

    def _status(self):
        s = self._snapshot()
        lines = []
        if s.get("frozen"):
            lines.append(f"Everything is stopped on {self._pc()}.")
        needs = s.get("needs") or []
        if needs:
            lines.append("Needs you:")
            lines += [f"• {n.get('title', '')}: {_ask_line(n)}" for n in needs[:8]]
        run = s.get("running") or []
        if run:
            lines.append("Running:")
            lines += [f"• {r.get('title', '')}" + (f" ({r['state']})" if r.get("state") else "") for r in run[:8]]
        if not needs and not run:
            lines.append("Nothing needs you and nothing is running.")
        self._send("\n".join(lines))
        return None

    # ------------------------------------------------------------ the regular check
    def _snapshot(self):
        try:
            return self.a.snapshot() or {}
        except Exception:  # noqa: BLE001
            return {}

    def tick(self):
        """Sign-in expiry, new cards, answers to follow. Runs every couple of seconds on its own thread."""
        with self.lock:
            if not self.st.get("user_id"):
                return
            now = time.time()
            su = self.st.get("signed_in_until")
            if su and su <= now and not self.st.get("expiry_told"):
                self.st["expiry_told"] = True
                self.st["signed_in_until"] = None
                self._save()
                hours = int(self.st.get("signin_hours") or 12)
                self._ask_signin(f"Your sign-in ended at {_hhmm(su)} (it lasts {hours} hour{'s' if hours != 1 else ''}). "
                                 "Your requests wait here until you verify. Stop still works without it.")
            snap = self._snapshot()
            needs = snap.get("needs") or []
            cards = self.st.setdefault("cards", {})
            live = set()
            if self.signed_in():
                for n in needs:
                    r = n.get("request") or {}
                    key = hashlib.sha256(f"{n.get('task')}:{r.get('id')}".encode()).hexdigest()[:12]
                    live.add(key)
                    if key in cards:
                        continue
                    ok = r.get("kind") in PHONE_KINDS
                    text = _card_text(n, self.st.get("short_answers", True))
                    btns = None
                    if ok:
                        a_lbl, d_lbl = _labels(r.get("kind"))
                        btns = [[{"text": a_lbl, "callback_data": "ap:" + key}], [{"text": d_lbl, "callback_data": "dc:" + key}]]
                    m = self._send(text, btns)
                    cards[key] = {"task": str(n.get("task")), "req": str(r.get("id")), "msg": (m or {}).get("message_id"),
                                  "state": "open", "t": int(now), "kind": r.get("kind")}
                    self._save()
            elif needs and now - self._nudged > 3600:
                self._nudged = now
                k = len(needs)
                self._send(f"{k} card{'s' if k != 1 else ''} need{'' if k != 1 else 's'} you on {self._pc()}. Verify to see "
                           f"{'them' if k != 1 else 'it'}. Stop still works without it.")
            else:
                live = {k for k, c in cards.items() if c.get("state") == "open"}
            for key, c in list(cards.items()):
                if c.get("state") == "open" and key not in live and self.signed_in():
                    c["state"] = "elsewhere"
                    if c.get("msg"):
                        self._edit(c["msg"], "Answered on the computer, or its task stopped.")
            if len(cards) > 100:
                for k in sorted(cards, key=lambda k: cards[k].get("t", 0))[:len(cards) - 100]:
                    cards.pop(k, None)
            self._save()
            if self.signed_in():
                self._follow_answers(now)

    def _follow_answers(self, now):
        for tid, since in list(self.followed.items()):
            if now - since > FOLLOW_TTL:
                self.followed.pop(tid, None)
                continue
            try:
                t = self.a.task(tid)
            except Exception:  # noqa: BLE001
                t = None
            if not t:
                self.followed.pop(tid, None)
                continue
            st = t.get("state")
            if st in ("working", "queued", "needs_you", "thinking", "running"):
                continue
            self.followed.pop(tid, None)
            ans = str(t.get("answer") or "").strip()
            title = str(t.get("title") or "")
            if st == "failed":
                ans = ans or "It didn't finish."
            elif st == "stopped":
                ans = ans or "It was stopped."
            if not ans:
                continue
            self.last_answer = (title, ans)
            if self.st.get("short_answers", True):
                s, cut = short_text(ans)
                if cut:
                    s += "\n\n(Short answer. Send \"full\" to see all of it here, or open it on the computer or the phone app.)"
                self._send(s)
            else:
                self._send(ans[:FULL_LEN])


# ---------------------------------------------------------------- card words
def _card(n):
    r = n.get("request") or {}
    c = r.get("card") if isinstance(r.get("card"), dict) else {}
    return r, c


def _labels(kind):
    if kind == "mail.send":
        return "Review and confirm", "Don't send"
    if kind == "calendar.respond":
        return "Approve", "Don't answer"
    return "Approve", "Decline"


def _ask_line(n):
    r, c = _card(n)
    k = r.get("kind")
    if k == "mail.send":
        to = ", ".join(c.get("to") or [])[:120] or "someone"
        return f"send a mail to {to}"
    if k == "calendar.respond":
        return f"answer the invite {c.get('title', '')!r}"[:160]
    if k == "system.change":
        return f"change {c.get('what') or 'a setting'}"
    return str(r.get("reason") or "a question")[:120]


def _card_text(n, short=True):
    r, c = _card(n)
    k = r.get("kind")
    if k == "mail.send":
        to = ", ".join(c.get("to") or []) or "(no one)"
        subj = str(c.get("subject") or "")
        head = f"Send the reply to {to}?" if subj.lower().startswith("re:") else f"Send this mail to {to}?"
        lines = [head]
        if c.get("warning"):
            lines.append(str(c["warning"]))
        elif not c.get("to_known", True):
            lines.append("This address isn't in your contacts.")
        if c.get("payee_warning"):
            lines.append(str(c["payee_warning"]))
        if c.get("cc"):
            lines.append("Cc: " + ", ".join(c["cc"]))
        lines.append(f"Subject: {subj}")
        if c.get("attachments"):
            lines.append("Attached: " + ", ".join(str(a.get("name", "")) for a in c["attachments"][:5]))
        if c.get("body"):
            # The mail itself is always shown, so you never approve a mail you haven't read (short answers: its start).
            body, cut = str(c["body"]), 600 if short else 1500
            lines.append("")
            lines.append(body[:cut].rstrip() + ("…" if len(body) > cut else ""))
            if len(body) > cut:
                lines.append("(The rest is on the computer and on your phone's page.)")
            lines.append("")
        lines.append(f"From {n.get('title', 'a task')}.")
        return "\n".join(lines)
    if k == "calendar.respond":
        ans = {"accept": "Accept", "decline": "Decline", "tentative": "Maybe"}.get(c.get("answer"), str(c.get("answer") or ""))
        lines = [f"Answer the invite “{c.get('title', '')}” with {ans}?", f"When: {c.get('when', '')}",
                 f"From: {c.get('organizer', '')}"]
        if c.get("clash"):
            lines.append(str(c["clash"]) if str(c["clash"]).startswith("Overlaps") else f"Clash: {c['clash']}")
        if c.get("note"):
            lines.append(str(c["note"]))
        return "\n".join(lines)
    if k == "system.change":
        lines = [f"Change {c.get('what_words') or c.get('what') or 'a setting'} on the computer?"]
        for row in (c.get("rows") or [])[:4]:
            frm = f"{row.get('from')} to " if row.get("from") else ""
            lines.append(f"{row.get('label', '')}: {frm}{row.get('to', '')}")
        if c.get("why"):
            lines.append(str(c["why"]))
        if c.get("note"):
            lines.append(str(c["note"]))
        return "\n".join(lines)
    return f"{n.get('title', 'A task')} needs you. This one needs you at the computer."


def _sheet(n):
    """Title, line and rows for the passkey page."""
    r, c = _card(n)
    k = r.get("kind")
    if k == "mail.send":
        rows = [("To", ", ".join(c.get("to") or []))]
        if c.get("attachments"):
            rows.append(("Attachment", ", ".join(str(a.get("name", "")) for a in c["attachments"][:3])))
        body = re.sub(r"\s+", " ", str(c.get("body") or "")).strip()
        return "Send this reply?" if str(c.get("subject", "")).lower().startswith("re:") else "Send this mail?", \
            (str(c.get("subject") or "") + (f". “{body[:160]}”" if body else "")), rows
    if k == "calendar.respond":
        return "Answer this invite?", str(c.get("title") or ""), [("When", str(c.get("when") or "")),
                                                                  ("Answer", str(c.get("answer") or ""))]
    rows = [(str(x.get("label", "")), (f"{x.get('from')} to " if x.get("from") else "") + str(x.get("to", "")))
            for x in (c.get("rows") or [])[:3]]
    return "Change this setting?", str(c.get("why") or ""), rows


def _done_line(n, pc):
    r, c = _card(n)
    k = r.get("kind")
    if k == "mail.send":
        return f"{pc} sends it to {', '.join(c.get('to') or [])} now."
    if k == "calendar.respond":
        return f"{pc} sends your answer now."
    return f"{pc} makes the change now."
