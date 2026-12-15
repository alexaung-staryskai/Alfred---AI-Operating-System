"""Svareon v0.8: the settings this release adds, in one place.

  Settings > Storage > Memory > Finding notes   memory_match, memory_lookup, memory_hot, memory_words, memory_archive
                                                (memfind.py), the Try an ask box and Reset to defaults
  Settings > Home > The circle on Home          close_after (taskclose.py), which replaces home_days

Every key here is human-only. The desk saves them with POST /api/settings (the desk token, and the password where a key
is protected); the AI has no tool that changes a setting, and the prompt guard refuses and logs any ask to change
them (guard.py SETTINGS_RX, protect.py FAKE_SETTINGS_TOOL). tests/settings08_test.py checks each one.

aiosd.py hooks: SETTING_KEYS.update(settings08.KEYS), CHOICES.update(settings08.CHOICES), settings() adds values(),
and the request handler calls route() first.

Licensed under the Apache License, Version 2.0.
"""
import memfind
import taskclose

KEYS = {"memory_match": str, "memory_lookup": int, "memory_hot": int, "memory_archive": bool, "close_after": int}
CHOICES = {"memory_match": memfind.MODES, "memory_lookup": memfind.LOOKUP_CHOICES, "memory_hot": memfind.HOT_CHOICES,
           "memory_words": memfind.WORDS_CHOICES, "close_after": taskclose.CHOICES}
GUARDED_WORDS = ("memory matching", "finding notes", "notes per task", "looked-up notes", "notes always given",
                 "words given", "search the archive", "close finished tasks", "auto-close", "default prompt")


def values(svc):
    """What GET /api/settings adds."""
    v = memfind.settings(svc.store)
    v["memory_defaults"] = dict(memfind.DEFAULTS)
    v["close_after"] = taskclose.days(svc.store)
    v["close_after_choices"] = [{"days": d, "label": taskclose.WORDS[d]} for d in taskclose.CHOICES]
    return v


def _note_row(svc, c, kept):
    r = c["row"]
    text = " ".join((r["text"] or "").split())
    return {"id": r["id"], "tier": r["tier"], "text": text[:140] + ("..." if len(text) > 140 else ""),
            "why": c.get("line") or "", "kept": kept}


def try_ask(svc, text, overrides=None):
    """Settings' Try an ask box: which notes a task with this ask would get, and why; which were left out, and why.
    It reads only; nothing is saved and nothing is sent to the AI. overrides lets the page try a choice before saving."""
    text = str(text or "")[:2000]
    ov = {}
    for k, v in (overrides or {}).items():
        if k not in memfind.DEFAULTS:
            continue
        if k == "memory_archive":
            ov[k] = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
        elif k == "memory_match":
            if v in memfind.MODES:
                ov[k] = v
        else:
            try:
                v = int(v)
            except (TypeError, ValueError):
                continue
            if v in CHOICES[k]:
                ov[k] = v
    hot, kept, left, over, cfg = svc.memory.pick(text, overrides=ov)
    out = {"settings": cfg, "ignored": memfind.ignored(text), "words": memfind.words(text),
           "meaning": svc.memory.meaning_ready(), "always": [], "used": [], "left_out": []}
    for r in hot:
        t = " ".join((r["text"] or "").split())
        out["always"].append({"id": r["id"], "text": t[:140] + ("..." if len(t) > 140 else ""),
                              "why": "Always in mind (hot)"})
    for c in kept:
        out["used"].append(_note_row(svc, c, True))
    for c in left:
        row = _note_row(svc, c, False)
        row["why"] = c["why"] + (" · " + "Shared words: " + ", ".join(c["words"]) if c.get("words") else "") + \
            (" · Meaning: " + c["meaning"] if c.get("meaning") else "")
        out["left_out"].append(row)
    for r in over:
        out["left_out"].append({"id": r["id"], "tier": r["tier"], "text": " ".join((r["text"] or "").split())[:140],
                                "why": "Over the words given (" + str(cfg["memory_words"]) + ")", "kept": False})
    out["left_out"] = out["left_out"][:12]
    return out


def reset(svc):
    """Reset to defaults (Finding notes). Logged like any settings change."""
    before = memfind.settings(svc.store)
    for k, v in memfind.DEFAULTS.items():
        svc.store.set_setting(k, v)
    changed = [f"{k}: {before[k]} to {v}" for k, v in memfind.DEFAULTS.items() if before[k] != v]
    if changed:
        svc.actions.add(None, "settings.change", "Reset Finding notes to defaults: " + "; ".join(changed)[:230],
                        "\n".join(changed), how="you (Settings)")
    return memfind.settings(svc.store)


def route(h, svc, method, p):
    """The two new desk routes. Returns True when it answered. Both need the desk token (checked before routes run)."""
    if p == "/api/memory/try" and method == "POST":
        b = h.body()
        h.send(200, try_ask(svc, b.get("text", ""), b.get("overrides") or {}))
        return True
    if p == "/api/memory/finding/reset" and method == "POST":
        h.send(200, {"ok": True, "settings": reset(svc)})
        return True
    return False
