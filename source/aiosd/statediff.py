"""The desk's state, sent as changes only (v0.8.2, DK-1).

The desk asks GET /api/state?since=<rev> about every 0.7 s. Answering with the whole state each time made the desk
rebuild every page that reads it, so an idle desk kept close to a whole CPU core busy. Now each answer carries a
revision. Asked with the revision it already has, the service sends only the top-level keys whose value changed
("changed") and the keys that went away ("gone"); with nothing new, "changed" holds only the clock and the load
figures, which change every time and which the desk folds in without redrawing. An unknown or empty revision gets
the whole state ("full"), so a desk that started before the service, or after a restart, catches up in one answer.

Revisions are content digests kept for the last few states, shared by every caller: two desks (or a restarted one)
never confuse each other. GET /api/state without ?since answers exactly as before (the phone page and older desks).

Licensed under the Apache License, Version 2.0.
"""
import hashlib
import json
import threading
from collections import OrderedDict

# Keys that change on every read and that the desk shows without needing a redraw of anything else.
VOLATILE = ("time", "load")
# Task fields that tick every second while a task runs. They are left out of the digest, so a running task alone
# doesn't count as a change. The desk counts "elapsed" on from the last answer that carried the tasks; each task's
# "load" comes along in every change answer as "task_load" ({task id: load}), for tasks not yet finished.
TICKING = ("elapsed", "load")
KEEP = 24                      # revisions remembered (about 15 s of changes at the desk's pace, more when idle)

_lock = threading.Lock()
_revs = OrderedDict()          # rev -> {key: digest} (VOLATILE keys left out)
_last = {"rev": ""}


def _digest(v):
    return hashlib.blake2b(json.dumps(v, sort_keys=True, default=str, separators=(",", ":")).encode(),
                           digest_size=8).hexdigest()


def _digest_key(k, v):
    if k == "tasks" and isinstance(v, list):
        v = [{f: x for f, x in t.items() if f not in TICKING} if isinstance(t, dict) else t for t in v]
    return _digest(v)


def _rev_of(dig):
    return hashlib.blake2b("|".join(f"{k}={dig[k]}" for k in sorted(dig)).encode(), digest_size=6).hexdigest()


def reset():
    """Forget every revision (tests)."""
    with _lock:
        _revs.clear()
        _last["rev"] = ""


def answer(state, since):
    """The reply to GET /api/state?since=<since>: {"rev", "full"} or {"rev", "since", "changed", "gone"}."""
    dig = {k: _digest_key(k, v) for k, v in state.items() if k not in VOLATILE}
    rev = _rev_of(dig)
    since = str(since or "")
    with _lock:
        if rev not in _revs:
            _revs[rev] = dig
            while len(_revs) > KEEP:
                _revs.popitem(last=False)
        else:
            _revs.move_to_end(rev)
        _last["rev"] = rev
        old = _revs.get(since) if since else None
    if old is None:
        return {"rev": rev, "full": state}
    changed = {k: state[k] for k in state if k in VOLATILE or old.get(k) != dig.get(k)}
    ticks = {t["id"]: t["load"] for t in (state.get("tasks") or [])
             if isinstance(t, dict) and "id" in t and "load" in t and not t.get("finished")}
    if ticks:
        changed["task_load"] = ticks
    gone = [k for k in old if k not in dig]
    return {"rev": rev, "since": since, "changed": changed, "gone": gone}
