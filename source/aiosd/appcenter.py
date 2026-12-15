"""v0.6 All apps page: every app in one place, with what the AI may do in each.

Three groups, as on the approved mockup:
  os     Svareon's own pages (Home, Calendar, Models, Safety ...). Opening one switches the desk page.
  mine   apps on this computer (the service's APPS list, plus Flathub apps added later).
  ready  curated Flathub apps that can be added. Adding needs the press on the page's Add box, which shows
         the download size, where it comes from and what it asks to reach; the app then runs sandboxed.

"AI can use it" is kept per app in the setting "app_ai" ({id: allow|ask|never}). Every app starts on
"ask" (Alex: "Ask first for all apps"). Apps that run inside Terminal (Terminal, Text editor, System
monitor) have no own choice: what the AI runs there follows Settings > Terminal commands, and opening
them still asks first. The open_app tool reads ai_for() before it opens anything.

Pins (the setting "deck_pins") say which apps show on the Deck.
"""
import os
import re
import subprocess

AI_CHOICES = ("allow", "ask", "never")
TERMINAL_APPS = {"terminal", "editor", "monitor"}
DEFAULT_PINS = ["writer", "firefox"]

# Svareon's own pages: [id, name, detail, icon, desk page]
OS_PAGES = [
    ["home", "Home", "Your agent's start page", "home", "desk"],
    ["calendar", "Calendar", "Events and reminders", "cal", "calendar"],
    ["agentfiles", "Files", "Find files by what is in them", "files", "files"],
    ["memory", "Memory", "What your agent remembers", "memory", "memory"],
    ["models", "Models", "", "model", "models"],
    ["skills", "Skills", "", "skill", "skills"],
    ["routines", "Routines", "Jobs that run by themselves", "routine", "routines"],
    ["tools", "Tools and connections", "", "tools", "tools"],
    ["safety", "Safety", "", "shield", "safety"],
    ["settings", "Settings", "Network, display, safety", "gear", "settings"],
]

# icon and how to tell it is running, for the service's APPS (and the extra curated ones)
EXTRA = {
    "terminal": {"icon": "term", "proc": ["foot"]},
    "files": {"icon": "folder", "proc": ["pcmanfm-qt"]},
    "writer": {"icon": "doc", "proc": ["soffice.bin --writer", "soffice --writer"]},
    "calc": {"icon": "sheet", "proc": ["soffice.bin --calc", "soffice --calc"]},
    "firefox": {"icon": "fox", "proc": ["firefox"]},
    "editor": {"icon": "edit", "proc": ["nano"]},
    "monitor": {"icon": "pulse", "proc": ["htop"]},
    "impress": {"icon": "slides", "proc": ["soffice.bin --impress", "org.libreoffice.LibreOffice"]},
    "thunderbird": {"icon": "mailbox", "proc": ["thunderbird"]},
    "gimp": {"icon": "pic", "proc": ["gimp"]},
    "vlc": {"icon": "play", "proc": ["vlc"]},
    "keepassxc": {"icon": "key", "proc": ["keepassxc"]},
    "inkscape": {"icon": "pen", "proc": ["inkscape"]},
}

# Ready to add, from Flathub: id -> size in MB and what the app asks to reach (from its Flathub permissions)
READY = {
    "firefox": {"size": 110, "reach": "Internet, Downloads folder", "wide": False},
    "impress": {"size": 160, "reach": "All your files", "wide": True},
    "thunderbird": {"size": 120, "reach": "Internet, Downloads folder", "wide": False},
    "gimp": {"size": 310, "reach": "All your files", "wide": True},
    "vlc": {"size": 95, "reach": "Videos and Music folders, Internet", "wide": False},
    "keepassxc": {"size": 40, "reach": "The password file you open", "wide": False},
    "inkscape": {"size": 210, "reach": "All your files", "wide": True},
}


def ai_for(store, app_id):
    """What the AI may do with an app: allow, ask or never. Terminal apps always ask to open."""
    if app_id in TERMINAL_APPS:
        return "ask"
    v = (store.setting("app_ai", {}) or {}).get(app_id, "ask")
    return v if v in AI_CHOICES else "ask"


def _proc_lines():
    """Command lines of running processes (this user's), joined with spaces."""
    out = []
    try:
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as f:
                    raw = f.read(2000)
            except OSError:
                continue
            if raw:
                out.append(raw.replace(b"\0", b" ").decode("utf-8", "replace").strip())
    except OSError:
        pass
    return out


def _running(app_id, lines):
    marks = (EXTRA.get(app_id) or {}).get("proc") or []
    for ln in lines:
        base = os.path.basename(ln.split(" ", 1)[0])
        rest = ln[len(ln.split(" ", 1)[0]):]
        for m in marks:
            if " " in m:
                w, arg = m.split(" ", 1)
                if base == w and arg in rest:
                    return True
            elif base == m or (" " not in m and "." in m and m in ln):
                return True
    return False


def os_detail(app_id):
    """Plain words for the pages whose detail the desk fills in live (model name, skill count)."""
    return {"models": "Download and pick models", "skills": "What the AI knows how to do",
            "tools": "Connect mail, calendar, git and more", "safety": "What the AI did, and what was stopped"}.get(app_id, "")


def listing(svc, curated):
    """GET /api/allapps"""
    store = svc.store
    pins = store.setting("deck_pins", None)
    if not isinstance(pins, list):
        pins = list(DEFAULT_PINS)
    lines = _proc_lines()
    cat = {}
    try:
        import inventory
        for a in inventory.catalogue(svc, inventory.shared(), curated)["apps"]:
            cat[a["id"]] = a
    except Exception:  # noqa: BLE001
        pass
    added = set(store.setting("apps_added", []) or [])
    apps = []
    for i, name, detail, icon, page in OS_PAGES:
        apps.append({"id": i, "name": name, "detail": detail or os_detail(i), "icon": icon, "kind": "os",
                     "page": page, "running": False, "ai": "", "ai_fixed": True, "pinned": i in pins,
                     "source": "Part of Svareon", "can_remove": False,
                     "no_remove": "Part of Svareon, so it can't be removed."})
    for a in curated:
        aid = a["id"]
        c = cat.get(aid, {})
        installed = bool(c.get("installed")) if c else False
        ex = EXTRA.get(aid, {})
        ready = READY.get(aid)
        item = {"id": aid, "name": a["name"], "detail": a.get("detail", ""), "icon": ex.get("icon", "apps"),
                "pinned": aid in pins, "ai": ai_for(store, aid), "ai_fixed": aid in TERMINAL_APPS,
                "installing": c.get("installing", ""), "task": c.get("task", ""), "inv_id": c.get("inv_id", "")}
        if installed:
            is_new = aid in added or (bool(ready) and c.get("inv_id", "").startswith("flatpak:"))
            item.update({"kind": "mine", "running": _running(aid, lines),
                         "source": "Added from Flathub" if is_new else "Came with Svareon",
                         "can_remove": bool(is_new and c.get("inv_id")),
                         "no_remove": "" if is_new else "Came with Svareon, so it can't be removed here. Your files stay yours either way."})
        elif ready or c.get("can_install"):
            r = ready or {"size": 0, "reach": "", "wide": False}
            item.update({"kind": "ready", "running": False, "size_mb": r["size"], "reach": r["reach"], "wide": r["wide"],
                         "source": "Flathub, the Flatpak app store", "can_remove": False, "no_remove": "",
                         "ai": "ask"})
        else:
            continue        # not here and can't be added: leave it out
        if aid == "thunderbird":
            import tbapp
            tbapp.allapps_item(item, installed)     # v0.8: the Snap Store on ARM64
        apps.append(item)
    order = {"os": 0, "mine": 1, "ready": 2}
    apps.sort(key=lambda x: (order[x["kind"]], 0 if x["kind"] == "os" else 1, x["name"].lower()
                             if x["kind"] != "os" else ""))
    counts = {"all": len(apps), "os": sum(1 for a in apps if a["kind"] == "os"),
              "mine": sum(1 for a in apps if a["kind"] == "mine"),
              "running": sum(1 for a in apps if a.get("running")),
              "ready": sum(1 for a in apps if a["kind"] == "ready")}
    return {"apps": apps, "counts": counts, "pins": pins,
            "note": "Every app starts with the AI on Asks first. Apps from Flathub run walled off in their own sandbox."}


def handle(svc, method, path, body, curated):
    """The /api/allapps routes. Returns (code, answer) or None."""
    if not (path == "/api/allapps" or path.startswith("/api/allapps/")):
        return None
    if path == "/api/allapps" and method == "GET":
        return 200, listing(svc, curated)
    m = re.match(r"^/api/allapps/([a-z0-9]{1,30})/(ai|pin|open|add)$", path)
    if not m or method != "POST":
        return 404, {"error": "not found"}
    aid, act = m.group(1), m.group(2)
    try:
        b = body() or {}
    except Exception:  # noqa: BLE001
        b = {}
    known = {a["id"]: a for a in curated}
    osp = {p[0]: p for p in OS_PAGES}
    if aid not in known and aid not in osp:
        return 404, {"error": "No such app."}
    name = known[aid]["name"] if aid in known else osp[aid][1]
    store = svc.store
    if act == "ai":
        v = str(b.get("ai", ""))
        if aid in osp:
            return 400, {"error": "Svareon's own pages have no AI setting."}
        if aid in TERMINAL_APPS:
            return 400, {"error": f"{name} runs in Terminal, so the AI follows your rules in Terminal commands."}
        if v not in AI_CHOICES:
            return 400, {"error": "ai must be allow, ask or never."}
        d = dict(store.setting("app_ai", {}) or {})
        old = d.get(aid, "ask")
        d[aid] = v
        store.set_setting("app_ai", d)
        words = {"allow": "Allowed", "ask": "Asks first", "never": "Never"}
        try:
            svc.actions.add(None, "settings.change", f"All apps: AI use of {name} set to {words[v]}",
                            f"Was {words.get(old, old)}.", how="you")
        except Exception:  # noqa: BLE001
            pass
        return 200, {"ok": True, "id": aid, "ai": v, "was": old}
    if act == "pin":
        on = bool(b.get("on", True))
        pins = store.setting("deck_pins", None)
        pins = list(DEFAULT_PINS) if not isinstance(pins, list) else list(pins)
        if on and aid not in pins:
            pins.append(aid)
        if not on:
            pins = [p for p in pins if p != aid]
        store.set_setting("deck_pins", pins[:24])
        return 200, {"ok": True, "pins": pins[:24]}
    if act == "open":
        if aid in osp:
            return 200, {"page": osp[aid][4]}
        try:
            r = svc.launch(aid)
        except ValueError as e:
            return 400, {"error": str(e)}
        return 200, r
    if act == "add":
        if aid in osp or aid not in known or not known[aid].get("flatpak"):
            return 400, {"error": f"{name} can't be added from Flathub."}
        if not b.get("confirmed"):
            return 400, {"error": "Adding an app needs your press on Add, which shows its size and what it reaches."}
        if getattr(svc, "safety", None) is not None and svc.safety.frozen:
            return 409, {"error": "Svareon is stopped. Press Resume all first."}
        r = svc.launch(aid, confirmed=True)
        if r.get("installing"):
            a = set(store.setting("apps_added", []) or [])
            a.add(aid)
            store.set_setting("apps_added", sorted(a))
        return 200, r
    return 405, {"error": "not allowed"}
