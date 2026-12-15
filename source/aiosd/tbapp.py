"""Thunderbird on this computer (v0.8): find it, start it, get it, and tell the Mail page what is really going on.

Where Thunderbird comes from depends on the chip (Alex's picks on 15 Dec 2026: ESR, and ARM64 route A):
  Intel and AMD (amd64)  Flathub. Svareon first asks Flathub whether the edition exists for this computer
                         (flatpak remote-info), so it never runs an install that can't work: ESR
                         (org.mozilla.thunderbird_esr) first, Release (org.mozilla.thunderbird) only if Flathub lacks ESR.
  ARM64                  Flathub has no ARM64 Thunderbird under any name, so Get Thunderbird uses the Thunderbird snap on
                         the esr/stable channel. snapd is kept out of the image by the apt pin /etc/apt/preferences.d/no-snap;
                         the root helper /opt/aios/bin/aios-thunderbird-snap (run through pkexec, so the system password box
                         asks first) lets apt install snapd alone through a short-lived allow file, keeps the no-snap pin in
                         place the whole time, keeps the Firefox and Thunderbird snap stand-in packages blocked, then runs
                         `snap install thunderbird --channel=esr/stable`.

Every name and folder comes from mailapps.py. A Thunderbird found under any name, as Flatpak, snap or .deb, counts as
installed, and its own profile folder is where the Svareon add-on goes.

The Mail page's state (fix part 10) is one of: missing, no_addon, closed, starting (Thunderbird started less than
ADDON_WAIT_S ago, the add-on may still be loading), addon_off (Thunderbird is running but the add-on hasn't checked in:
it needs a restart or turning on, read from the profile's extensions.json) and connected.

Briefings and routines never offer installs (bug BR-1): see unattended(). A failed install task closes itself once the
app is installed: see close_failed_installs().

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import threading
import time

import mailapps

ADDON_ID = "svareon-mail@svareon.org"
ADDON_WAIT_S = 60           # after Thunderbird starts, the add-on gets this long to check in
FLATHUB_REPO = "https://dl.flathub.org/repo/flathub.flatpakrepo"
SNAP_HELPER = "/opt/aios/bin/aios-thunderbird-snap"
PKEXEC = "/usr/bin/pkexec"
CACHE_S = 5.0

_lock = threading.Lock()
_cache = {"t": 0.0, "v": None}


def _testing():
    return os.environ.get("AIOS_TEST_MODE") == "1"


# ---------------------------------------------------------------- this computer
def arch():
    """amd64 or arm64 (tests may set AIOS_TB_ARCH)."""
    if _testing() and os.environ.get("AIOS_TB_ARCH"):
        return os.environ["AIOS_TB_ARCH"]
    m = platform.machine().lower()
    if m in ("aarch64", "arm64"):
        return "arm64"
    if m in ("x86_64", "amd64"):
        return "amd64"
    return m


def route():
    """How Get Thunderbird works on this computer: flatpak (Intel/AMD) or snap (ARM64, route A)."""
    return "snap" if arch() == "arm64" else "flatpak"


def snap_bin():
    if _testing() and os.environ.get("AIOS_SNAP_BIN"):
        return os.environ["AIOS_SNAP_BIN"]
    return mailapps.SNAP_BIN


def ensure_snap_path(env=None):
    """Put /snap/bin on the service's PATH (bug BR-1: v0.7's service couldn't see a snap Thunderbird). Added at the end,
    so a program of the same name elsewhere still wins as before."""
    env = os.environ if env is None else env
    d = os.path.dirname(snap_bin())
    parts = [p for p in (env.get("PATH") or "").split(os.pathsep) if p]
    if d not in parts:
        env["PATH"] = os.pathsep.join(parts + [d])
    return env["PATH"]


def flatpak_has(ref):
    try:
        r = subprocess.run(["flatpak", "info", ref], capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
        return r.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def invalidate():
    with _lock:
        _cache["t"], _cache["v"] = 0.0, None


def find(fresh=False):
    """Where Thunderbird is: {kind: flatpak|snap|deb, ref, cmd, old} or None. A program on PATH wins (as in v0.7),
    then the snap, then each Flathub name (ESR, Release, the old v0.7 name)."""
    with _lock:
        cached = _cache["v"] if (not fresh and time.time() - _cache["t"] < CACHE_S) else False
    if cached is not False:
        # Only the Flatpak answer (a slow command) is kept; a program file that came or went is seen at once.
        if cached is None and not (shutil.which("thunderbird") or os.path.exists(snap_bin())):
            return None
        if cached and (cached["kind"] == "flatpak" or os.path.exists(cached["cmd"][0])) and \
                (cached["kind"] != "flatpak" or not shutil.which("thunderbird")):
            return cached
    out = None
    sb = snap_bin()
    p = shutil.which("thunderbird")
    if p:
        snapdir = os.path.dirname(sb)
        kind = "snap" if (os.path.dirname(p) == snapdir or os.path.realpath(p).startswith("/snap/")) else "deb"
        out = {"kind": kind, "ref": mailapps.SNAP_NAME if kind == "snap" else "", "cmd": [p], "old": False}
    elif os.path.exists(sb):
        out = {"kind": "snap", "ref": mailapps.SNAP_NAME, "cmd": [sb], "old": False}
    else:
        for ref in mailapps.FLATPAK_ALL:
            if flatpak_has(ref):
                out = {"kind": "flatpak", "ref": ref, "cmd": ["flatpak", "run", ref], "old": ref in mailapps.FLATPAK_OLD}
                break
    with _lock:
        _cache["t"], _cache["v"] = time.time(), out
    return out


def installed():
    return find() is not None


def launch_cmd():
    f = find()
    return list(f["cmd"]) if f else None


def profile_root(found, home):
    """The folder that holds profiles.ini for this Thunderbird."""
    if not found:
        return ""
    if found["kind"] == "flatpak":
        return os.path.join(home, ".var", "app", found["ref"], ".thunderbird")
    if found["kind"] == "snap":
        return os.path.join(home, "snap", mailapps.SNAP_NAME, "common", ".thunderbird")
    return os.path.join(home, ".thunderbird")


# ---------------------------------------------------------------- is it running?
def _proc_dir():
    return (os.environ.get("AIOS_PROC") if _testing() else None) or "/proc"


def _boot_ticks():
    try:
        with open("/proc/uptime") as f:
            up = float(f.read().split()[0])
        return up, os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError):
        return None, 100


def running():
    """{"pid", "age"} of this user's Thunderbird (Flatpak, snap or .deb), or None. age: seconds since it started."""
    pd = _proc_dir()
    uid = os.getuid()
    best = None
    try:
        pids = [p for p in os.listdir(pd) if p.isdigit()]
    except OSError:
        return None
    up, hz = _boot_ticks()
    for pid in pids:
        base = os.path.join(pd, pid)
        try:
            if os.stat(base).st_uid != uid:
                continue
            with open(os.path.join(base, "comm")) as f:
                comm = f.read().strip()
            with open(os.path.join(base, "cmdline"), "rb") as f:
                argv0 = f.read().split(b"\0")[0].decode("utf-8", "replace")
        except (OSError, ValueError):
            continue
        name0 = os.path.basename(argv0)
        if not (comm.startswith("thunderbird") or name0.startswith("thunderbird")):
            continue
        age = None
        try:
            with open(os.path.join(base, "stat")) as f:
                st = f.read()
            start = int(st.rsplit(")", 1)[1].split()[19])
            if up is not None:
                age = max(0.0, up - start / float(hz))
        except (OSError, ValueError, IndexError):
            pass
        if best is None or (age is not None and (best["age"] is None or age > best["age"])):
            best = {"pid": int(pid), "age": age}
    return best


# ---------------------------------------------------------------- the add-on in the profile
def addon_state(profile_dir):
    """What Thunderbird made of the add-on file: on, off (turned off in Add-ons and Themes), not_loaded (the file is
    there but Thunderbird hasn't started since, so it hasn't seen it) or missing."""
    if not profile_dir:
        return "missing"
    xpi = os.path.join(profile_dir, "extensions", ADDON_ID + ".xpi")
    if not os.path.isfile(xpi):
        return "missing"
    try:
        with open(os.path.join(profile_dir, "extensions.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return "not_loaded"
    for a in d.get("addons") or []:
        if isinstance(a, dict) and a.get("id") == ADDON_ID:
            if a.get("active") and not a.get("userDisabled"):
                return "on"
            return "off"
    return "not_loaded"


TURN_ON_STEPS = ["Quit Thunderbird fully and start it again, so it finds the add-on.",
                 "In Thunderbird, open the ≡ menu, then Add-ons and Themes, then Extensions.",
                 "Turn on Svareon mail bridge. If Thunderbird shows a box about a new add-on, press Enable or Add there.",
                 "Leave Thunderbird open: the Mail page says Connected within a minute."]


def mail_state(svc):
    """Fix part 10: the Mail page's state in plain words, from the real Thunderbird process and the add-on's file."""
    mb = svc.mail
    f = find()
    run = running() if f else None
    prof = mb.addon_profile() if hasattr(mb, "addon_profile") else ""
    ad = addon_state(prof) if mb.installed() else "missing"
    if not f:
        state, words = "missing", "Thunderbird isn't on this computer yet."
    elif not mb.installed():
        state, words = "no_addon", "Thunderbird is here. Add the Svareon add-on so the AI can read the accounts you tick."
    elif mb.connected():
        state, words = "connected", "Connected: Thunderbird is open and the add-on is talking to Svareon."
    elif not run:
        state, words = "closed", ("Thunderbird is closed. A task that needs mail asks: \"Open Thunderbird so I can read "
                                  "your mail?\" with an Open button.")
    elif run.get("age") is not None and run["age"] < ADDON_WAIT_S and ad != "off":
        state, words = "starting", "Thunderbird is starting. The add-on checks in within a minute."
    else:
        state = "addon_off"
        words = ("Thunderbird is open, but the Svareon add-on isn't turned on yet." if ad != "not_loaded" else
                 "Thunderbird is open, but it hasn't loaded the Svareon add-on yet. Restart Thunderbird.")
    return {"state": state, "words": words, "kind": (f or {}).get("kind", ""), "ref": (f or {}).get("ref", ""),
            "old": bool(f and f.get("old")), "running": bool(run), "route": route(), "arch": arch(),
            "addon_state": ad, "addon_folder": prof, "turn_on": TURN_ON_STEPS if state == "addon_off" else []}


# ---------------------------------------------------------------- briefings and routines never offer installs (BR-1)
def unattended(task):
    """A routine run, a reminder, a triggered run or a briefing: these never start an install. They say the app isn't
    set up and point to the Mail page; installs start only from your own ask, the Mail page or All apps."""
    if task is None:
        return False
    meta = getattr(task, "meta", None) or {}
    if getattr(task, "schedule", None) or getattr(task, "trigger", None) or meta.get("routine") or meta.get("reminder"):
        return True
    try:
        if task.unattended():
            return True
    except Exception:  # noqa: BLE001
        pass
    skills = (getattr(task, "used", None) or {}).get("skills") or set()
    if any("brief" in str(s).lower() for s in skills):
        return True
    return bool(re.search(r"\bbriefing\b", str(getattr(task, "title", "") or ""), re.I))


SETUP_LINE = {"thunderbird": "Mail: Thunderbird isn't set up. Get it on the Mail page in Tools and connections.",
              "firefox": "Firefox isn't set up. Get it on the All apps page."}


def not_set_up(task, app_id, name):
    line = SETUP_LINE.get(app_id, f"{name} isn't set up. Get it on the All apps page.")
    task.step(line)
    return line


# ---------------------------------------------------------------- a failed install closes itself once the app is here
def close_failed_installs(svc, app_name):
    """Close every failed (or stopped) install task for this app, with a note, now that the app is installed."""
    closed = []
    with svc.lock:
        tasks = list(svc.tasks.values())
    for t in tasks:
        if (t.kind == "install" and t.meta.get("app") == app_name and t.status in ("failed", "stopped")
                and not t.closed):
            t.step(f"Closed by itself: {app_name} is installed now.")
            try:
                svc.close_task(t, how="Svareon (the app is installed now)", logged="Closed a failed install",
                               note=f"{app_name} is installed now", because=f"{app_name} is installed now",
                               revoke_how="Svareon (app installed)")
            except Exception:  # noqa: BLE001
                t.closed, t.closed_at = True, time.time()
            closed.append(t.id)
    return closed


# ---------------------------------------------------------------- getting Thunderbird
class InstallError(Exception):
    def __init__(self, plain, fix="", raw=""):
        super().__init__(plain)
        self.plain, self.fix, self.raw = plain, fix, raw


def snap_helper_cmd():
    if _testing() and os.environ.get("AIOS_TB_SNAP_CMD"):
        return os.environ["AIOS_TB_SNAP_CMD"].split()
    return [PKEXEC, SNAP_HELPER]


def install_words():
    """What the Get Thunderbird card says on this computer."""
    if route() == "snap":
        return {"route": "snap", "title": "Get Thunderbird from the Snap Store?",
                "detail": ("Flathub has no Thunderbird for this computer's chip (ARM64), so Svareon adds the Thunderbird "
                           "ESR snap from Canonical's Snap Store, and snapd, the service that runs snaps. Your system "
                           "password box asks once. About 300 MB."),
                "source": "Snap Store (Thunderbird ESR, esr/stable)"}
    return {"route": "flatpak", "title": "Get Thunderbird from Flathub?",
            "detail": "About 120 MB. It can reach the internet and your Downloads folder.",
            "source": "Flathub, the Flatpak app store"}


def allapps_item(item, installed):
    """All apps (appcenter.listing): Thunderbird's source words on this computer. On ARM64 it comes from the Snap Store,
    which Svareon's remove button doesn't handle (it removes Flatpak apps and packages only)."""
    f = find() if installed else None
    if f and f["kind"] == "snap":
        item.update({"source": "Added from the Snap Store", "can_remove": False,
                     "no_remove": "Added from the Snap Store, which Svareon can't remove apps from yet. Your mail stays "
                                  "in Thunderbird's own folder either way."})
    elif not installed and route() == "snap":
        item.update({"source": "The Snap Store (Thunderbird ESR); Flathub has none for ARM64", "size_mb": 300})
    return item


def install_meta(edition="esr", confirmed=False):
    edition = "release" if str(edition).lower() == "release" else "esr"
    r = route()
    words = ("snap install thunderbird --channel=" + mailapps.SNAP_CHANNEL) if r == "snap" else \
        ("flatpak install --user flathub " + (mailapps.FLATPAK_INSTALL[0] if edition == "esr" else mailapps.FLATPAK_INSTALL[1]))
    return {"app": "Thunderbird", "confirmed": bool(confirmed), "tb": True, "edition": edition, "route": r,
            "command": words}


def _stream(task, argv, timeout, on_line=None, env=None):
    """Run argv (not in the sandbox: it installs for you), line by line. Stop on the task ends it."""
    try:
        p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             text=True, errors="replace", start_new_session=True, env=env)
    except OSError as e:
        return 127, f"{argv[0]}: {e}"
    try:
        task.pgids.append(p.pid)
    except Exception:  # noqa: BLE001
        pass
    lines = []
    t0 = time.time()

    def reader():
        for ln in p.stdout:
            lines.append(ln.rstrip("\n"))
            if on_line:
                try:
                    on_line(ln.rstrip("\n"))
                except Exception:  # noqa: BLE001
                    pass
    th = threading.Thread(target=reader, daemon=True)
    th.start()
    while p.poll() is None:
        if getattr(task, "cancelled", False) or time.time() - t0 > timeout:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except OSError:
                pass
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except OSError:
                    pass
            break
        time.sleep(0.2)
    th.join(5)
    rc = p.returncode if p.returncode is not None else -1
    if time.time() - t0 > timeout and rc != 0:
        lines.append(f"(stopped after {timeout} seconds)")
    return rc, "\n".join(lines)


def _flathub_reach_error(out):
    o = out.lower()
    return any(w in o for w in ("unable to load summary", "could not resolve", "couldn't resolve", "network",
                                "timeout", "timed out", "while fetching", "unable to connect", "failed to connect"))


def get_flatpak(task, edition="esr"):
    """Flathub route: check, then install. Returns the ref installed. Raises InstallError in plain words."""
    rc, out = _stream(task, ["flatpak", "remote-add", "--user", "--if-not-exists", "flathub", FLATHUB_REPO], 120)
    if rc != 0:
        raise InstallError("Svareon couldn't set up Flathub, so nothing was installed.",
                           "Check the network in Settings, then try again.", out)
    order = list(mailapps.FLATPAK_INSTALL) if edition != "release" else list(reversed(mailapps.FLATPAK_INSTALL))
    found, raws = None, []
    for ref in order:
        label = "ESR" if ref.endswith("_esr") else "Release"
        rc, out = _stream(task, ["flatpak", "remote-info", "--user", "flathub", ref], 120)
        raws.append(f"$ flatpak remote-info --user flathub {ref}\n{out}")
        if rc == 0:
            found = ref
            task.step(f"Flathub has Thunderbird {label} for this computer")
            break
        if _flathub_reach_error(out):
            raise InstallError("Svareon couldn't reach Flathub. Nothing was installed.",
                               "Check the network in Settings, then try again.", "\n".join(raws))
        task.step(f"Flathub has no Thunderbird {label} for this computer")
    if not found:
        raise InstallError("Flathub has no Thunderbird for this computer, so nothing was installed.",
                           "On Intel and AMD computers this shouldn't happen: run the Flathub check "
                           "(aios-check-flathub) and tell Svareon's makers what it says.", "\n".join(raws))
    task.step(f"Installing Thunderbird from Flathub ({found})")
    rc, out = _stream(task, ["flatpak", "install", "-y", "--user", "--noninteractive", "flathub", found], 1800)
    if rc != 0:
        if getattr(task, "cancelled", False):
            raise InstallError("The install was stopped, so Thunderbird wasn't added.", "Press Try again to start over.", out)
        if _flathub_reach_error(out):
            raise InstallError("Svareon couldn't reach Flathub. Nothing was installed.",
                               "Check the network in Settings, then try again.", out)
        if "space" in out.lower():
            raise InstallError("There isn't enough free disk space for Thunderbird.",
                               "Free some space in Settings › Storage, then try again.", out)
        raise InstallError("Flathub didn't finish installing Thunderbird.", "Try again in a minute.", out)
    return found


def get_snap(task):
    """ARM64 route A: the root helper behind the system password box."""
    task.step("Asking for your system password to add snapd and the Thunderbird ESR snap")
    seen = []

    def on_line(ln):
        if ln.startswith("PROGRESS "):
            words = ln.split(" ", 2)[2] if len(ln.split(" ", 2)) > 2 else ""
            if words:
                task.step(words)
        seen.append(ln)
    rc, out = _stream(task, snap_helper_cmd() + ["install"], 3600, on_line)
    err = next((ln[6:] for ln in reversed(out.splitlines()) if ln.startswith("ERROR ")), "")
    if rc == 126:
        raise InstallError("The password box was closed, so nothing was installed.", "Press Try again when you're ready.", out)
    if rc == 127 and not err:
        raise InstallError("The system password wasn't accepted, so nothing was installed.", "Press Try again.", out)
    if rc != 0:
        if getattr(task, "cancelled", False):
            raise InstallError("The install was stopped, so Thunderbird wasn't added.", "Press Try again to start over.", out)
        raise InstallError(err or "Adding the Thunderbird snap didn't finish.",
                           "Check the network in Settings, then try again.", out)
    return mailapps.SNAP_NAME


def sandbox_check():
    """Fix part 12: does the AI's sandbox (bwrap) still start? '' when it does, else the error line."""
    bw = shutil.which("bwrap") or "/usr/bin/bwrap"
    if not os.path.exists(bw):
        return ""
    try:
        r = subprocess.run([bw, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--unshare-pid", "--", "true"],
                           capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
    except Exception as e:  # noqa: BLE001
        return str(e)
    if r.returncode == 0:
        return ""
    return (r.stderr or r.stdout or f"exit code {r.returncode}").strip().splitlines()[-1][:200]


def run_install(agent, task):
    """The install task for Thunderbird (aiosd Agent.run_install hands it here when task.meta['tb'])."""
    import failplain
    svc = agent.svc
    task.model = ""                     # a fixed install step: no model runs
    r = task.meta.get("route") or route()
    where = "the Snap Store" if r == "snap" else "Flathub"
    if task.meta.get("confirmed"):
        task.step(f"Installing Thunderbird from {where} (you pressed Get Thunderbird)")
        task._asked, task._how = True, "you (Get Thunderbird)"
        svc.actions.add(task, "app.install", f"Installing Thunderbird from {where}", task.meta.get("command", "")[:1000],
                        asked=True, how="you (Get Thunderbird)")
    else:
        task.step(f"Asking to install Thunderbird from {where}")
        why = install_words()["detail"]
        if not svc.broker.ask(task, "app.install", task.meta.get("command", ""), f"Install Thunderbird from {where}. {why}",
                              by_user=True):
            task.output = "Thunderbird was not installed."
            return agent.finish(task, "done")
    task.status = "running"
    try:
        if r == "snap":
            got = get_snap(task)
        else:
            got = get_flatpak(task, task.meta.get("edition", "esr"))
    except InstallError as e:
        task.output = failplain.card(e.plain, e.fix, e.raw)
        svc.actions.add(task, "app.install", "Thunderbird wasn't installed", e.plain, asked=True, how=task._how or "you")
        return agent.finish(task, "failed")
    invalidate()
    ensure_snap_path()
    lines = [f"Thunderbird is installed ({'the ESR snap' if r == 'snap' else got})."]
    bad = sandbox_check()
    if bad:
        task.step(f"The AI's sandbox doesn't start: {bad}")
        lines.append("The AI's sandbox isn't working after this change, so DuckDuckGo and the news feeds can't be read. "
                     "Restart the computer; if it still fails, the sandbox check in Settings › Safety says what to do.")
    else:
        task.step("Checked: the AI's sandbox still works")
    lines.append("Next: open Thunderbird, add your mail account, then add the Svareon add-on on the Mail page in "
                 "Tools and connections.")
    task.output = "\n\n".join(lines)
    closed = close_failed_installs(svc, "Thunderbird")
    if closed:
        task.step(f"Closed {len(closed)} earlier install task{'s' if len(closed) != 1 else ''} that didn't finish")
    agent.finish(task, "done")


# ---------------------------------------------------------------- idea 6: move from the old Flathub name
def move_plan(home):
    """What moving from org.mozilla.Thunderbird to the ESR name would do, or None when there's nothing to move."""
    f = find()
    if not f or f["kind"] != "flatpak" or not f.get("old"):
        return None
    new = mailapps.FLATPAK_INSTALL[0]
    old_dir = os.path.join(home, ".var", "app", f["ref"], ".thunderbird")
    new_dir = os.path.join(home, ".var", "app", new, ".thunderbird")
    return {"old": f["ref"], "new": new, "from": old_dir, "to": new_dir, "has_profile": os.path.isdir(old_dir),
            "target_busy": os.path.exists(new_dir) and bool(os.listdir(new_dir))}


def run_move(agent, task, home, mailbridge_obj):
    """Idea 6, only ever after your OK on the card that names both folders: install the ESR name, move the profile
    folder, point the add-on at its new place, and remove the old app (its mail now lives in the new folder)."""
    import failplain
    svc = agent.svc
    task.model = ""
    plan = move_plan(home)
    if not plan:
        task.output = "There is nothing to move: Thunderbird isn't installed under the old name."
        return agent.finish(task, "done")
    if running():
        task.output = failplain.card("Thunderbird is open, so its folder can't be moved now.",
                                     "Quit Thunderbird, then press Try again.", "")
        return agent.finish(task, "failed")
    if plan["target_busy"]:
        task.output = failplain.card("The new Thunderbird folder already holds a profile, so nothing was moved.",
                                     "Open Thunderbird under its new name and check your accounts there.", plan["to"])
        return agent.finish(task, "failed")
    if not svc.broker.ask(task, "mail.move", f"{plan['from']} → {plan['to']}",
                          "Move Thunderbird to its new Flathub name? Svareon installs Thunderbird ESR "
                          f"({plan['new']}), moves your mail folder from {plan['from']} to {plan['to']}, and then removes "
                          f"the old app ({plan['old']}). Your mail and accounts move with it.",
                          preview=f"From: {plan['from']}\nTo: {plan['to']}", by_user=True,
                          extra={"options": ["once", "deny"]}):
        task.output = "Nothing was moved. Thunderbird stays as it is."
        return agent.finish(task, "done")
    task.status = "running"
    task._asked, task._how = True, "you (Move on the Mail page)"
    try:
        got = get_flatpak(task, "esr")
    except InstallError as e:
        task.output = failplain.card(e.plain + " Your mail folder wasn't touched.", e.fix, e.raw)
        return agent.finish(task, "failed")
    if plan["has_profile"]:
        os.makedirs(os.path.dirname(plan["to"]), exist_ok=True)
        try:
            os.rename(plan["from"], plan["to"])
        except OSError as e:
            task.output = failplain.card("Thunderbird ESR is installed, but your mail folder couldn't be moved.",
                                         "Your mail is still in the old folder; the old Thunderbird still works.", str(e))
            return agent.finish(task, "failed")
        task.step(f"Moved your mail folder to {plan['to']}")
        try:
            mailbridge_obj.moved_profile(plan["from"], plan["to"])
        except Exception:  # noqa: BLE001
            pass
    rc, out = _stream(task, ["flatpak", "uninstall", "-y", "--user", "--noninteractive", plan["old"]], 600)
    if rc == 0:
        task.step(f"Removed the old app {plan['old']}")
    else:
        task.step(f"The old app {plan['old']} stays installed (it may be installed for every account)")
    invalidate()
    svc.actions.add(task, "app.install", f"Moved Thunderbird to {got}", f"{plan['from']} → {plan['to']}", asked=True,
                    how="you (Move on the Mail page)")
    task.output = (f"Thunderbird now runs as {got}, and your mail folder moved with it. Open Thunderbird: your accounts "
                   "are there as before.")
    agent.finish(task, "done")
