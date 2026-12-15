"""Svareon v0.8 (smarter AI part 3): the live capability sheet.

A short list (about 80 to 150 words) of what the AI can use right now, given to the model after the fixed part of the
system prompt, so it doesn't plan a route that is off: which search services are on and in what order, how many news
feeds are on and their topics, which connections are connected, whether Thunderbird and its add-on and Firefox are on
this computer, and which routes a saved lesson skips until when. It is built from Settings and the service's own state,
with no network and no model call, and kept for 30 seconds. It never holds a key, an address or an account name.

The same facts, in a few words, go on the task card as "What the AI could use: ...".

Licensed under the Apache License, Version 2.0.
"""
import os
import shutil
import time

import lessons as lessonmod
import mailapps
import websearch

CACHE_SECS = 30
_cache = {"t": 0.0, "sheet": "", "short": ""}


def _safe(fn, default):
    try:
        return fn()
    except Exception:  # noqa: BLE001 - a part that can't be read says so instead of failing the task
        return default


def _here(cmds, refs, extra=()):
    """Is an app on this computer? Looked up on PATH and in the Flatpak folders only: no program is run, so building
    the sheet starts nothing (not even "flatpak info")."""
    if any(shutil.which(c) for c in cmds) or any(os.path.exists(x) for x in extra):
        return True
    roots = ("/var/lib/flatpak/app", os.path.join(os.path.expanduser("~"), ".local", "share", "flatpak", "app"))
    return any(os.path.isdir(os.path.join(r, ref)) for r in roots for ref in refs)


def firefox_here():
    return _here(("firefox-esr", "firefox"), ("org.mozilla.firefox",))


def thunderbird_here():
    return _here(("thunderbird",), mailapps.FLATPAK_ALL, (mailapps.SNAP_BIN,))


def build(svc):
    """-> (sheet for the model, short line for the task card)."""
    s = svc.search
    les = getattr(svc, "lessons", None)
    order = _safe(s.order, [])
    chain = _safe(s.chain, [])
    resting = []
    on_names = []
    for sid in chain:
        r = les.resting("search:" + sid) if les else None
        if r:
            resting.append(f"{s.name(sid)} until {lessonmod.when_words(r['until'])}")
        else:
            on_names.append(s.name(sid))
    off = [websearch.SERVICES[x]["name"] for x in websearch.DEFAULT_ORDER if x not in order]
    if on_names:
        search = "Web search: " + ", then ".join(on_names) + "."
    else:
        search = "Web search: off (no search service is switched on and working)."
    if "duckduckgo" not in order:
        search += " DuckDuckGo is off; never use it."
    feeds = [f for f in _safe(s.feeds, []) if f.get("on")]
    for f in feeds:
        r = les.resting("feed:" + str(f.get("id"))) if les else None
        if r:
            resting.append(f"the feed {f.get('name')} until {lessonmod.when_words(r['until'])}")
    topics = sorted({websearch.feed_topic(f) for f in feeds if websearch.feed_topic(f)})
    news = (f"News feeds: {len(feeds)} on" + (f" (topics: {', '.join(topics)})." if topics else ".")) if feeds \
        else "News feeds: none on."
    ff = _safe(firefox_here, False)
    tb = _safe(thunderbird_here, False)
    addon = _safe(lambda: svc.mail.connected(), False) if tb else False
    conns = _safe(lambda: [c["name"] for c in svc.connectors.list() if c.get("connected")], [])
    lines = ["What you can use right now, checked just now. A route that is off or resting is never tried: say that it "
             "is off and how the user can switch it on, instead of trying it.",
             "- " + search,
             "- " + news,
             "- Firefox: " + ("on this computer; read_web_page opens pages in a tab the user sees." if ff
                              else "not on this computer, so pages can only be read as plain text."),
             "- Mail: " + ("Thunderbird with the Svareon add-on connected." if addon else
                           "Thunderbird is here, but its Svareon add-on isn't connected, so mail can't be read." if tb
                           else "Thunderbird isn't on this computer, so mail can't be read."),
             "- Connected services: " + (", ".join(conns) if conns else "none") + "."]
    if resting:
        lines.append("- Resting (a lesson the user saved): " + "; ".join(resting) + ". Don't use them until then.")
    if off and on_names:
        lines.append("- Search services that are off: " + ", ".join(off) + ".")
    short = " · ".join([", ".join(on_names) if on_names else "no web search",
                        f"{len(feeds)} news feed{'s' if len(feeds) != 1 else ''}",
                        "Firefox" if ff else "no Firefox",
                        "Thunderbird" if addon else "no mail"] + conns)
    return "\n".join(lines), short


def sheet(svc, fresh=False):
    """The sheet, kept for 30 seconds (it is read for every task, and costs no network and no model)."""
    if fresh or time.time() - _cache["t"] > CACHE_SECS:
        text, short = build(svc)
        _cache.update(t=time.time(), sheet=text, short=short)
    return _cache["sheet"], _cache["short"]


def changed():
    """Settings changed (a search service, a feed, a lesson): the next task reads the sheet again."""
    _cache["t"] = 0.0
