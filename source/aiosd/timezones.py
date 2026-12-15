"""Time zone: the first-start choice (Welcome) and Settings > Display > Date and time.

The live ISO starts in UTC. GET /api/timezone says which zone the computer uses, the best offline guess for it and the
list to choose from; POST /api/timezone {"zone": "Europe/Berlin"} checks the name against the zone files and sets it
through the root helper /opt/aios/bin/aios-timezone (v0.8: pkexec, polkit org.svareon.timezone; one strict argument). The choice is also
kept in the user's settings, so a computer installed from the live system (aios-install copies the settings) or a live
session with a data disk sets it again at start.

Nothing here uses the network. The guess, in order: the zone you chose before; the computer's own zone when it isn't
UTC (/etc/timezone, then where /etc/localtime points); the one zone of the country in your language setting (LANG
en_GB gives Europe/London; a country with several zones gives no guess); else UTC.

Moved for tests: AIOS_ZONEINFO (the zone files), AIOS_TZ_ROOT (where etc/timezone and etc/localtime are read),
AIOS_TZ_HELPER (the command that sets the zone; it is given "set <zone>" and prints DONE <words> or ERROR <sentence>).

Licensed under the Apache License, Version 2.0.
"""
import os
import re
import shlex
import subprocess
import threading
import time
import zoneinfo

HELPER = "/usr/bin/pkexec /opt/aios/bin/aios-timezone"   # v0.8: no sudo
NAME_RE = re.compile(r"^[A-Za-z0-9_+-]{1,40}(/[A-Za-z0-9_+-]{1,40}){0,2}$")
UTC_NAMES = ("Etc/UTC", "UTC", "Etc/Universal", "Universal", "Etc/Zulu", "Zulu", "Etc/GMT", "GMT", "Etc/UCT", "UCT",
             "Etc/Greenwich", "Greenwich", "GMT0", "GMT+0", "GMT-0", "Etc/GMT0", "Etc/GMT+0", "Etc/GMT-0")

_lock = threading.Lock()
_zones = {"root": None, "list": None, "by": None, "at": 0.0}
_tz = {}


def zone_root():
    return os.environ.get("AIOS_ZONEINFO") or "/usr/share/zoneinfo"


def sys_root():
    return os.environ.get("AIOS_TZ_ROOT") or "/"


def _sys(path):
    return os.path.join(sys_root(), path.lstrip("/"))


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def is_zone_file(name):
    """name is a real zone file under the zone folder (not posix/ or right/, not outside the folder)."""
    if not isinstance(name, str) or not NAME_RE.match(name) or name.split("/")[0] in ("posix", "right"):
        return False
    root = os.path.realpath(zone_root())
    full = os.path.realpath(os.path.join(root, name))
    if not full.startswith(root + os.sep) or not os.path.isfile(full):
        return False
    try:
        with open(full, "rb") as f:
            return f.read(4) == b"TZif"
    except OSError:
        return False


def _tzinfo(name):
    z = _tz.get(name)
    if z is None:
        try:
            with open(os.path.join(zone_root(), name), "rb") as f:
                z = zoneinfo.ZoneInfo.from_file(f, key=name)
        except (OSError, ValueError):
            z = False
        _tz[name] = z
    return z or None


def offset(name, when=None):
    """Seconds east of UTC in that zone now (or at `when`), 0 when it can't be read."""
    import datetime
    z = _tzinfo(name)
    if not z:
        return 0
    t = datetime.datetime.fromtimestamp(when or time.time(), tz=datetime.timezone.utc)
    off = t.astimezone(z).utcoffset()
    return int(off.total_seconds()) if off is not None else 0


def offset_words(sec):
    sign = "+" if sec >= 0 else "-"
    sec = abs(sec)
    return f"UTC{sign}{sec // 3600:02d}:{sec % 3600 // 60:02d}"


def _countries():
    out = {}
    for ln in _read(os.path.join(zone_root(), "iso3166.tab")).splitlines():
        if ln and not ln.startswith("#") and "\t" in ln:
            code, name = ln.split("\t", 1)
            out[code.strip()] = name.strip()
    return out


def zones():
    """The zones to choose from: [{name, city, region, country, cc, note, offset, offset_words}], sorted by name.
    From zone.tab (one row per zone with its country), else tzdata.zi, else the folder itself; Etc/UTC is always in."""
    with _lock:
        root = zone_root()
        if _zones["list"] is not None and _zones["root"] == root and time.time() - _zones["at"] < 600:
            return _zones["list"]
        names = {}
        countries = _countries()
        for ln in _read(os.path.join(root, "zone.tab")).splitlines():
            if not ln or ln.startswith("#"):
                continue
            parts = ln.split("\t")
            if len(parts) >= 3:
                cc = parts[0].strip()
                names[parts[2].strip()] = {"cc": cc, "country": countries.get(cc, cc), "note": parts[3].strip() if len(parts) > 3 else ""}
        if not names:
            for ln in _read(os.path.join(root, "tzdata.zi")).splitlines():
                if ln.startswith("Z "):
                    names[ln.split()[1]] = {"cc": "", "country": "", "note": ""}
        if not names:
            for base, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if d not in ("posix", "right")]
                for fn in files:
                    rel = os.path.relpath(os.path.join(base, fn), root)
                    if "/" in rel and rel.split("/")[0][:1].isupper():
                        names[rel] = {"cc": "", "country": "", "note": ""}
        names.setdefault("Etc/UTC", {"cc": "", "country": "", "note": "Coordinated Universal Time"})
        out, now_ = [], time.time()
        for n in sorted(names):
            if not is_zone_file(n):
                continue
            off = offset(n, now_)
            parts = n.split("/")
            out.append({"name": n, "city": parts[-1].replace("_", " "), "region": parts[0].replace("_", " "),
                        "country": names[n]["country"], "cc": names[n]["cc"], "note": names[n]["note"],
                        "offset": off, "offset_words": offset_words(off)})
        _zones.update(root=root, list=out, by={z["name"]: z for z in out}, at=time.time())
        return out


def system_zone():
    """(zone, where it was read): /etc/timezone first, then where /etc/localtime points. ("", "") when neither says."""
    t = _read(_sys("/etc/timezone")).strip()
    if t and is_zone_file(t):
        return t, "/etc/timezone"
    lt = _sys("/etc/localtime")
    try:
        target = os.readlink(lt)
    except OSError:
        target = ""
    if target:
        full = os.path.normpath(os.path.join(os.path.dirname(lt), target))
        for root in (os.path.realpath(zone_root()), os.path.normpath(zone_root()), "/usr/share/zoneinfo"):
            if full.startswith(root.rstrip("/") + "/"):
                n = full[len(root.rstrip("/")) + 1:]
                if is_zone_file(n):
                    return n, "/etc/localtime"
        m = re.search(r"/zoneinfo/(.+)$", full)
        if m and is_zone_file(m.group(1)):
            return m.group(1), "/etc/localtime"
    return "", ""


def is_utc(name):
    return not name or name in UTC_NAMES


def lang_guess(lang=None):
    """The one zone of the country in the language setting (en_GB.UTF-8 -> Europe/London), or ""."""
    lang = lang if lang is not None else (os.environ.get("LC_ALL") or os.environ.get("LC_TIME") or os.environ.get("LANG") or "")
    m = re.match(r"^[a-z]{2,3}_([A-Z]{2})", lang)
    if not m:
        return ""
    cc = m.group(1)
    by = {z["name"]: z for z in zones()}
    hits = [ln.split("\t")[2].strip() for ln in _read(os.path.join(zone_root(), "zone.tab")).splitlines()
            if not ln.startswith("#") and ln.count("\t") >= 2 and ln.split("\t")[0] == cc]
    hits = [h for h in hits if h in by]
    if hits and len({by[h]["offset"] for h in hits}) == 1:
        return hits[0]      # one zone, or several that keep the same time (zone.tab names the main one first)
    # zone1970.tab names the country first on its main zone's row (DE,DK,... Europe/Berlin; CH,DE,LI Europe/Zurich)
    main = []
    for ln in _read(os.path.join(zone_root(), "zone1970.tab")).splitlines():
        parts = ln.split("\t")
        if len(parts) >= 3 and not ln.startswith("#") and parts[0].split(",")[0] == cc:
            main.append(parts[2].strip())
    return main[0] if len(main) == 1 and is_zone_file(main[0]) else ""


def guess(saved=""):
    """{zone, why}: the best offline guess (see the module's words)."""
    if saved and is_zone_file(saved):
        return {"zone": saved, "why": "You chose it before."}
    cur, where = system_zone()
    if cur and not is_utc(cur):
        return {"zone": cur, "why": "This computer's own setting."}
    lz = lang_guess()
    if lz:
        return {"zone": lz, "why": "From your language setting."}
    return {"zone": "Etc/UTC", "why": "Not set yet: the computer is on UTC, the time with no time zone."}


def label(name):
    zones()
    z = (_zones["by"] or {}).get(name)
    if name in UTC_NAMES:
        return "UTC"
    if z:
        return z["city"] + (", " + z["country"] if z["country"] and z["country"] != z["city"] else "")
    return name.split("/")[-1].replace("_", " ")


def state(store, with_list=True):
    """What GET /api/timezone answers."""
    saved = store.setting("timezone", "") if store else ""
    cur, where = system_zone()
    zone = cur or "Etc/UTC"
    off = offset(zone)
    out = {"zone": zone, "label": label(zone), "read_from": where or "nothing (UTC)", "offset": off,
           "offset_words": offset_words(off), "saved": saved or "", "chosen": bool(store and store.setting("timezone_chosen", False)),
           "guess": guess(saved), "now": time.time(),
           "time_words": time.strftime("%H:%M", time.gmtime(time.time() + off)),
           "can_set": bool(os.environ.get("AIOS_TZ_HELPER")) or os.path.exists("/opt/aios/bin/aios-timezone")}
    out["guess"]["label"] = label(out["guess"]["zone"])
    out["guess"]["offset_words"] = offset_words(offset(out["guess"]["zone"]))
    if with_list:
        out["zones"] = zones()
    return out


def brief(store):
    """The small part /api/state carries, for the desk's clock."""
    cur, _ = system_zone()
    zone = cur or "Etc/UTC"
    return {"zone": zone, "offset": offset(zone), "chosen": bool(store.setting("timezone_chosen", False))}


def run_helper(name, timeout=60):
    """Set the computer's zone with the root helper. Returns (ok, words)."""
    cmd = shlex.split(os.environ.get("AIOS_TZ_HELPER") or HELPER) + ["set", name]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"The time zone couldn't be set: {e}"
    lines = [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]
    last = lines[-1] if lines else ""
    if r.returncode == 0 and last.startswith("DONE"):
        return True, last[4:].strip()
    if last.startswith("ERROR"):
        return False, last[5:].strip()
    err = (r.stderr or "").strip().splitlines()
    if r.returncode in (126, 127) or "not authorized" in (r.stderr or "").lower():
        return False, "The time zone couldn't be set: this computer didn't allow it (the password box was closed)."
    return False, "The time zone couldn't be set" + (": " + err[-1][:200] if err else ".")


def apply(svc, name, how="you (Settings)"):
    """Check the name, set it, remember it, log it. Returns (code, answer)."""
    name = str(name or "").strip()
    if not is_zone_file(name):
        return 400, {"error": "That isn't a time zone this computer knows. Pick one from the list."}
    before, _ = system_zone()
    if before != name:
        ok, words = run_helper(name)
        if not ok:
            return 500, {"error": words}
        after, _ = system_zone()
        if after != name:
            return 500, {"error": "The time zone was set, but the computer still reads " + (after or "UTC") + "."}
    time.tzset()     # this service's own clock (task times, History) reads the new zone at once
    svc.store.set_setting("timezone", name)
    svc.store.set_setting("timezone_chosen", True)
    if before != name:
        try:
            svc.actions.add(None, "settings.change", f"Changed the time zone: {before or 'UTC'} to {name}",
                            f"timezone: {before or 'UTC'} to {name}", how=how)
        except Exception:  # noqa: BLE001
            pass
    off = offset(name)
    t = time.strftime("%H:%M", time.gmtime(time.time() + off))
    return 200, {"ok": True, "zone": name, "label": label(name), "offset": off, "offset_words": offset_words(off),
                 "changed": before != name, "time_words": t,
                 "words": f"Time zone set to {label(name)} ({offset_words(off)}). It's {t} there now."}


def reapply_saved(svc):
    """At start: the zone you chose, set again when the computer reads another (an installed copy, a live session with
    a data disk). Runs only when a choice was made; a failure is only logged."""
    try:
        saved = svc.store.setting("timezone", "")
        if not saved or not svc.store.setting("timezone_chosen", False) or not is_zone_file(saved):
            return
        cur, _ = system_zone()
        if cur == saved:
            return
        ok, words = run_helper(saved)
        if ok:
            time.tzset()
        print(f"time zone: {'set again to' if ok else 'could not set again to'} {saved}: {words}", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"time zone: not set again: {e}", flush=True)


def handle(svc, method, path, body):
    """The /api/timezone routes. Returns (code, answer), or None when the path isn't one of them."""
    if path != "/api/timezone":
        return None
    if method == "GET":
        return 200, state(svc.store)
    if method == "POST":
        b = body() or {}
        if not isinstance(b, dict):
            return 400, {"error": "Send {\"zone\": \"Area/City\"}."}
        how = "you (Welcome)" if b.get("from") == "welcome" else "you (Settings)"
        return apply(svc, b.get("zone", ""), how)
    return 405, {"error": "not allowed"}
