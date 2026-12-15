"""Svareon v0.8: finished tasks close themselves (Settings > Home > The circle on Home > Close after).

A finished one-off task with no new activity for the chosen number of days (1, 3 or 7; 3 by default; or Never) closes
on its own, as if you had pressed Mark done: it leaves the Home circle and moves to History, where you can open and
reopen it. Opening it in the task window or writing in it starts the days again, and its card says when it will close.

Never closed this way: a task that needs your decision or OK, a routine (repeating or triggered), a reminder, a task
waiting on a "Remember this?" card, a pinned task, and anything still working.

v0.8 has one picker for this. It replaces v0.7's "Show finished tasks from" (1, 2, 3, 7 or 30 days): on the first start
after the upgrade, the old choice moves to the nearest new one: 1 stays 1, 2 or 3 become 3, 7 or 30 become 7.

The setting is human-only, like every other: only the desk's Settings page changes it, and the prompt guard refuses and
logs an ask to change it (guard.py, protect.py).

Licensed under the Apache License, Version 2.0.
"""
import threading
import time
import traceback

CHOICES = (1, 3, 7, 0)              # 0 is Never
DEFAULT = 3
FROM_V07 = {1: 1, 2: 3, 3: 3, 7: 7, 30: 7}
WORDS = {1: "1 day", 3: "3 days", 7: "7 days", 0: "Never"}
EVERY_S = 600                       # how often the service looks


def migrate(store):
    """First start of v0.8: the v0.7 Home window choice becomes the Close after choice. Returns (old, new) or None."""
    if store.setting("close_after", None) is not None:
        return None
    old = store.setting("home_days", None)
    try:
        new = FROM_V07.get(int(old), DEFAULT) if old is not None else DEFAULT
    except (TypeError, ValueError):
        new = DEFAULT
    store.set_setting("close_after", new)
    if old is not None:
        store.set_setting("close_after_from_v07", old)
    return old, new


def days(store):
    try:
        d = int(store.setting("close_after", DEFAULT))
    except (TypeError, ValueError):
        return DEFAULT
    return d if d in CHOICES else DEFAULT


def last_activity(t):
    """The newest of: finished, your last message, the last time you opened it."""
    turns = [x.get("t") or 0 for x in (getattr(t, "turns", None) or []) if isinstance(x, dict)]
    return max([getattr(t, "finished", 0) or 0, getattr(t, "created", 0) or 0, (t.meta or {}).get("touched") or 0] + turns)


def _remember_waits(t):
    """Still showing "Remember this?" (homemap.asking: the question lapses after a while)."""
    import homemap      # here, not at the top: homemap imports this module
    return homemap.asking(t)


def eligible(t):
    """A finished one-off task that can close on its own."""
    m = t.meta or {}
    if t.kind != "ask" or t.closed or t.schedule or t.trigger or m.get("reminder") or m.get("routine"):
        return False
    if getattr(t, "pinned", False) or getattr(t, "request", None) or _remember_waits(t):
        return False
    return t.status == "done" and t.state() == "ready"


def closes_at(store, t):
    """When this task closes by itself (seconds since 1970), or None."""
    d = days(store)
    if not d or not eligible(t):
        return None
    return last_activity(t) + d * 86400


def closes_words(store, t, now=None):
    at = closes_at(store, t)
    if not at:
        return ""
    now = now or time.time()
    left = at - now
    if left <= 3600:
        return "Closes itself within the hour if you don't open it. Then it's in History."
    if left < 86400:
        return "Closes itself today if you don't open it. Then it's in History."
    return "Closes itself on " + time.strftime("%A", time.localtime(at)) + " if you don't open it. Then it's in History."


def sweep(svc, now=None):
    """Close every task whose days are up. Returns the closed tasks' ids."""
    now = now or time.time()
    d = days(svc.store)
    if not d:
        return []
    done = []
    for t in list(svc.tasks.values()):
        at = closes_at(svc.store, t)
        if not at or now < at:
            continue
        try:
            w = WORDS.get(d, f"{d} days")
            svc.close_task(t, how="Svareon (your setting: close finished tasks after " + w + ")",
                           logged="Closed a finished task after " + w + " with no activity",
                           note="closed by itself after " + w + " with no activity",
                           because="it closed by itself after " + w, revoke_how="Svareon (closed by itself)",
                           kind="task.autoclose")
            t.meta["auto_closed"] = now
            svc.save_conv(t)
            done.append(t.id)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    return done


def loop(svc):
    while True:
        try:
            sweep(svc)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        time.sleep(EVERY_S)


def start(svc):
    try:
        migrate(svc.store)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    threading.Thread(target=loop, args=(svc,), name="task-autoclose", daemon=True).start()
