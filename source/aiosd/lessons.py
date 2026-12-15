"""Svareon v0.8 (smarter AI part 4): lessons from failed routes, kept only when the person says Save.

When a route fails for a technical reason (DuckDuckGo asks to check that a person is searching, its page can't be read,
the AI's sandbox isn't working, a news feed can't be read three times in a row, a search finds nothing three times in a
row), Svareon proposes a short lesson: "Skip DuckDuckGo for 24 hours: it asked to check that a person was searching".
Nothing is kept until the person presses Save on the "Save this lesson?" card (Settings > What the AI learned, and a
notice). Dismiss keeps nothing, and the same lesson isn't offered again for 24 hours, so the route is tried next time.

Rules that keep lessons safe:
  - A lesson is data, never an instruction. Its sentence comes from the fixed list below (SENTENCES), filled with the
    route's own name from Svareon's settings, never with model text or text from a page. The person's note is the only
    free text, and it goes through the injection guard: a note that reads like an order is refused.
  - A saved lesson can only make the AI try a route less ("skip it until"), never loosen a policy, a card or the guard.
  - No AI tool can read, add, save, dismiss or clear lessons. The store is in the service's own data folder (the AI and
    its sandbox can't write there) and the API is the desk's own (the guard stops any tool or command aimed at it).
  - A "no" on a card or a policy never makes a lesson: only technical failures do.

File: lessons.json in the service's data folder: {"saved": [...], "waiting": [...], "dismissed": {key: until},
"counts": {route|kind: n}, "history": {route: times saved}}.

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import threading
import time
import uuid

import guard

# Why a route failed -> the fixed sentence (filled with the route's name) and how long the proposed rest is.
SENTENCES = {
    "blocked": "{name} asked to check that a person was searching",
    "unreadable": "{name}'s page could not be read",
    "sandbox": "the AI's sandbox wasn't working, so {name} couldn't be read",
    "empty": "{name} found nothing three times in a row",
    "feed": "the feed {name} could not be read three times in a row",
}
HOURS = {"blocked": 24, "unreadable": 24, "sandbox": 24, "empty": 24, "feed": 6}
CHOICES = (6, 24, 168)             # the card's choices: 6 hours, 24 hours, 7 days
REPEATS = {"empty": 3, "feed": 3}  # failures in a row before a lesson is proposed (others: the first one)
DISMISS_SECS = 24 * 3600
MAX_SAVED = 50
NOTE_MAX = 200


def _hours_words(h):
    return "7 days" if h >= 168 else (f"{h} hours" if h != 1 else "1 hour")


def when_words(t):
    """'14:05' today, else 'Tue 16 Dec, 14:05'."""
    lt, nw = time.localtime(t), time.localtime()
    if lt.tm_yday == nw.tm_yday and lt.tm_year == nw.tm_year:
        return time.strftime("%H:%M", lt)
    return time.strftime("%a %d %b, %H:%M", lt)


class Lessons:
    def __init__(self, path, svc=None):
        self.path = path
        self.svc = svc
        self.lock = threading.RLock()

    # ---- file
    def _read(self):
        try:
            with open(self.path) as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        if not isinstance(d, dict):
            d = {}
        for k, v in (("saved", []), ("waiting", []), ("dismissed", {}), ("counts", {}), ("history", {})):
            if not isinstance(d.get(k), type(v)):
                d[k] = v
        return d

    def _write(self, d):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(d, f)
        os.replace(tmp, self.path)

    @staticmethod
    def _key(route, why):
        return f"{route}|{why}"

    def _log(self, what, detail=""):
        try:
            if self.svc is not None:
                self.svc.actions.add(None, "lesson", what[:300], detail[:600], how="you (Settings)")
        except Exception:  # noqa: BLE001 - the log is best effort here
            pass

    # ---- what the routes ask
    def resting(self, route, now=None):
        """A saved lesson for this route that is still running: {"until", "sentence", "note"} or None."""
        now = now or time.time()
        with self.lock:
            for x in self._read()["saved"]:
                if x.get("route") == route and float(x.get("until", 0)) > now:
                    return {"until": float(x["until"]), "sentence": x.get("sentence", ""), "note": x.get("note", ""),
                            "name": x.get("name", "")}
        return None

    def skipped_words(self, route):
        """'Skipped DuckDuckGo until 14:05: it asked to check that a person was searching (a lesson you saved).'"""
        r = self.resting(route)
        if not r:
            return ""
        return f"Skipped {r['name']} until {when_words(r['until'])}: {r['sentence']} (a lesson you saved)."

    def failed(self, route, name, why, task=None):
        """A technical failure of a route. Counts failures in a row and, when it's time, proposes a lesson (one waiting
        card per route). Returns the waiting lesson, or None. A route that worked calls worked()."""
        if why not in SENTENCES:
            return None
        with self.lock:
            d = self._read()
            k = self._key(route, why)
            n = int(d["counts"].get(k, 0)) + 1
            d["counts"][k] = n
            out = None
            if n >= REPEATS.get(why, 1) and not self._busy(d, route, why):
                times = int(d["history"].get(route, 0))
                hours = HOURS[why] if not times else min(168, HOURS[why] * (3 if times == 1 else 7))
                out = {"id": uuid.uuid4().hex[:10], "route": route, "name": str(name)[:80], "why": why,
                       "sentence": SENTENCES[why].format(name=str(name)[:80]), "hours": hours,
                       "task": getattr(task, "id", "") or "", "task_title": (getattr(task, "title", "") or "")[:120],
                       "t": time.time()}
                d["waiting"] = [x for x in d["waiting"] if x.get("route") != route] + [out]
                d["counts"][k] = 0
            self._write(d)
        if out and self.svc is not None:
            try:
                self.svc.notify(task, f"Save this lesson? Skip {out['name']} for {_hours_words(out['hours'])}: "
                                      f"{out['sentence']}. Nothing is kept until you press Save in Settings, "
                                      "What the AI learned.", kind="info")
            except Exception:  # noqa: BLE001
                pass
        return out

    def worked(self, route):
        with self.lock:
            d = self._read()
            ks = [k for k in d["counts"] if k.startswith(route + "|")]
            if ks:
                for k in ks:
                    d["counts"].pop(k, None)
                self._write(d)

    def _busy(self, d, route, why, now=None):
        """True when a lesson for this route is already saved and running, waiting, or was dismissed lately."""
        now = now or time.time()
        if any(x.get("route") == route and float(x.get("until", 0)) > now for x in d["saved"]):
            return True
        if any(x.get("route") == route for x in d["waiting"]):
            return True
        return float(d["dismissed"].get(self._key(route, why), 0)) > now

    # ---- the person's buttons (Settings > What the AI learned)
    def save(self, lid, hours=None, note=""):
        hours = int(hours) if hours not in (None, "") else None
        if hours is not None and hours not in CHOICES:
            raise ValueError("Pick 6 hours, 24 hours or 7 days.")
        note = " ".join(str(note or "").split())[:NOTE_MAX]
        if note and guard.scan(note):
            raise ValueError("The note reads like an instruction, so it wasn't saved. Write a short plain note instead.")
        with self.lock:
            d = self._read()
            hit = next((x for x in d["waiting"] if x.get("id") == lid), None)
            if not hit:
                raise ValueError("That lesson is no longer waiting.")
            h = hours or int(hit.get("hours") or 24)
            row = {"id": hit["id"], "route": hit["route"], "name": hit["name"], "why": hit["why"],
                   "sentence": SENTENCES[hit["why"]].format(name=hit["name"]), "until": time.time() + h * 3600,
                   "hours": h, "note": note, "t": time.time()}
            d["waiting"] = [x for x in d["waiting"] if x is not hit]
            d["saved"] = ([x for x in d["saved"] if x.get("route") != row["route"]] + [row])[-MAX_SAVED:]
            d["history"][row["route"]] = int(d["history"].get(row["route"], 0)) + 1
            self._write(d)
        self._log(f"Saved a lesson: skip {row['name']} for {_hours_words(h)}", row["sentence"] + (" Note: " + note if note else ""))
        return self.state()

    def dismiss(self, lid):
        with self.lock:
            d = self._read()
            hit = next((x for x in d["waiting"] if x.get("id") == lid), None)
            if not hit:
                raise ValueError("That lesson is no longer waiting.")
            d["waiting"] = [x for x in d["waiting"] if x is not hit]
            d["dismissed"][self._key(hit["route"], hit["why"])] = time.time() + DISMISS_SECS
            d["dismissed"] = {k: v for k, v in d["dismissed"].items() if float(v) > time.time()}
            self._write(d)
        self._log(f"Dismissed a lesson about {hit['name']}", hit["sentence"])
        return self.state()

    def clear(self, lid=None):
        with self.lock:
            d = self._read()
            gone = [x for x in d["saved"] if lid is None or x.get("id") == lid]
            if lid is not None and not gone:
                raise ValueError("No such lesson.")
            d["saved"] = [x for x in d["saved"] if x not in gone]
            self._write(d)
        self._log("Cleared all lessons" if lid is None else f"Cleared the lesson about {gone[0]['name']}",
                  "; ".join(x.get("sentence", "") for x in gone))
        return self.state()

    def state(self):
        now = time.time()
        with self.lock:
            d = self._read()
        saved = []
        for x in sorted(d["saved"], key=lambda x: -float(x.get("t", 0))):
            on = float(x.get("until", 0)) > now
            saved.append({"id": x["id"], "route": x.get("route", ""), "name": x.get("name", ""),
                          "why": x.get("sentence", ""), "until": when_words(float(x.get("until", 0))), "on": on,
                          "note": x.get("note", ""), "hours": x.get("hours", 24)})
        waiting = [{"id": x["id"], "route": x.get("route", ""), "name": x.get("name", ""), "why": x.get("sentence", ""),
                    "hours": x.get("hours", 24), "task": x.get("task_title", ""),
                    "when": when_words(float(x.get("t", now)))} for x in d["waiting"]]
        return {"saved": saved, "waiting": waiting, "choices": list(CHOICES)}

    def http(self, method, path, b):
        """The desk's own routes. The AI's tools never reach the API (protect.py)."""
        if path == "/api/lessons" and method == "GET":
            return 200, self.state()
        if method != "POST":
            return 405, {"error": "use POST"}
        try:
            if path == "/api/lessons/save":
                return 200, self.save(str(b.get("id", "")), b.get("hours"), b.get("note", ""))
            if path == "/api/lessons/dismiss":
                return 200, self.dismiss(str(b.get("id", "")))
            if path == "/api/lessons/clear":
                return 200, self.clear(str(b.get("id", "")))
            if path == "/api/lessons/clear_all":
                return 200, self.clear(None)
        except ValueError as e:
            return 400, {"error": str(e)}
        return 404, {"error": "not found"}
