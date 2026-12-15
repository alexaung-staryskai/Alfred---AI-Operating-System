"""The task list as the AI reads it (BR-3): grouped the way the desk groups it.

    Needs you (1)
    - Pay the electricity bill | waiting for: Allow reading ~/Bills?
    Didn't finish (2)
    - Install GIMP | stopped: The download failed.
    Running (1)
    - Summarise the Q3 report
    Repeats (2)
    - Morning brief | next run Wed 07:00

A briefing uses only the first two groups (one line each, with why); the rest is there for "what's running?".
Finished one-off answers that wait for you to read them are not listed (they are on the desk already).

Licensed under the Apache License, Version 2.0.
"""
import time

GROUPS = [("needs", "Needs you"), ("didnt", "Didn't finish"), ("running", "Running"), ("repeats", "Repeats")]


def group_of(t):
    st = t.state()
    if st == "needs_you":
        return "needs"
    if st in ("failed", "stopped"):
        return "didnt"
    if st in ("working", "queued"):
        return "running"
    if st == "scheduled":
        return "repeats"
    return ""


def why_not(t):
    """One short line on why a task didn't finish: the step that stopped it, else its last step."""
    if t.status == "stopped":
        for s in reversed(t.steps or []):
            txt = " ".join(str(s.get("text") or "").split())
            if txt.startswith("Stopped"):
                return txt[:120]
    for s in reversed(t.steps or []):
        txt = " ".join(str(s.get("text") or "").split())
        if txt:
            return txt[:120]
    return "it stopped before it finished"


def groups(tasks, skip_id=None, ask_words=None, limit=30):
    """{"needs": [line...], "didnt": [...], "running": [...], "repeats": [...]} newest first."""
    out = {k: [] for k, _ in GROUPS}
    n = 0
    for t in sorted(tasks, key=lambda x: -(x.created or 0)):
        if t.id == skip_id or t.closed:
            continue
        g = group_of(t)
        if not g:
            continue
        line = f"- {t.title[:80]}"
        if g == "needs" and t.request and ask_words:
            line += " | waiting for: " + ask_words(t.request)[:120]
        elif g == "needs":
            line += " | waiting for your answer"
        elif g == "didnt":
            line += f" | {t.status}: " + why_not(t)
        elif g == "repeats":
            if t.next_run and not t.meta.get("routine_paused"):
                line += " | next run " + time.strftime("%a %H:%M", time.localtime(t.next_run))
            elif t.meta.get("routine_paused"):
                line += " | paused"
            if t.status in ("failed", "stopped"):
                line += f" | last run {t.status}: " + why_not(t)
        out[g].append(line)
        n += 1
        if n >= limit:
            break
    return out


def text(gr):
    parts = []
    for k, name in GROUPS:
        if gr[k]:
            parts.append(f"{name} ({len(gr[k])})\n" + "\n".join(gr[k]))
    if not parts:
        return "No other open tasks."
    return ("Your tasks, grouped. For a briefing, give only Needs you and Didn't finish, one line each with why.\n\n"
            + "\n".join(parts))


def closable(tasks):
    """Tasks that didn't finish, as the desk's Didn't finish group lists them: what its "Close all" closes.
    Repeating tasks stay (their state is "scheduled"), and so do tasks in a project (listed under the project)."""
    return [t for t in tasks if not t.closed and t.state() in ("failed", "stopped") and not getattr(t, "project", "")]
