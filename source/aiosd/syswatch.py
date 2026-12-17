"""v0.8.2: the service's small watcher for memory and logs (bugs MEM-1 and LOG-1).

On an 8 GB computer the AI engine, Firefox and the desk together could use more memory than there is, and with no
swap the kernel's out-of-memory killer stopped the largest program: the AI engine. The image now has compressed swap
in memory (/etc/systemd/zram-generator.conf). This watcher adds:
  * an early warning: every few seconds it reads /proc/meminfo (and the kernel's memory pressure figures,
    /proc/pressure/memory). When the memory still free runs low, the desk shows a plain card that says so and names
    the app using the most, until there is room again;
  * apps go first: the user's apps (Firefox, LibreOffice, Thunderbird, Flatpak and snap apps) are marked as the ones
    the kernel stops first when memory runs out (oom_score_adj APP_ADJ), so the engine and the service keep running.
    A program may always raise its own user's processes' value, and the watcher only ever raises it;
  * log caps: about once a minute the service's logs over 5 MB are trimmed (logcap.py).

Licensed under the Apache License, Version 2.0.
"""
import os
import re
import sys
import threading
import time

import logcap

APP_ADJ = 500
MB = 1024 * 1024
GB = 1024 * MB
# The program file's name -> the app's name in the warning
APP_EXES = {"firefox": "Firefox", "firefox-bin": "Firefox", "firefox-esr": "Firefox",
            "soffice.bin": "LibreOffice", "oosplash": "LibreOffice",
            "thunderbird": "Thunderbird", "thunderbird-bin": "Thunderbird"}
FLATPAK_RE = re.compile(r"app-flatpak-([A-Za-z0-9_.\-]+?)-\d+\.scope")
SNAP_RE = re.compile(r"/snap\.([a-z0-9\-]+)\.")


def read_meminfo(path="/proc/meminfo"):
    """{'MemTotal': bytes, 'MemAvailable': bytes, ...}; {} when unreadable."""
    out = {}
    try:
        with open(path) as f:
            for line in f:
                k, _, v = line.partition(":")
                parts = v.split()
                if parts and parts[0].isdigit():
                    out[k.strip()] = int(parts[0]) * (1024 if len(parts) > 1 and parts[1] == "kB" else 1)
    except OSError:
        pass
    return out


def read_psi(path="/proc/pressure/memory"):
    """{'some': avg10, 'full': avg10} in percent; {} when the kernel has no pressure figures."""
    out = {}
    try:
        with open(path) as f:
            for line in f:
                kind, _, rest = line.partition(" ")
                m = re.search(r"avg10=([\d.]+)", rest)
                if m:
                    out[kind] = float(m.group(1))
    except OSError:
        pass
    return out


def size_words(b):
    return f"{b / GB:.1f} GB" if b >= GB else f"{max(0, b) // MB} MB"


def low_line(total):
    """Below this much available memory, the warning shows: a tenth of the memory, at least 400 MB."""
    return max(400 * MB, total // 10)


def assess(mem, psi, warned=False):
    """Whether memory is running low. Returns None (fine) or {'free', 'total', 'why'}. Once warned, it stays until
    there is half as much room again (so the card doesn't blink on and off)."""
    total, avail = mem.get("MemTotal", 0), mem.get("MemAvailable")
    if not total or avail is None:
        return None
    line = low_line(total)
    full = psi.get("full", 0.0)
    if warned:
        low = avail < line * 3 // 2 or full >= 5.0
    else:
        low = avail < line or full >= 10.0
    if not low:
        return None
    return {"free": avail, "total": total, "why": "pressure" if avail >= line else "low"}


# ---------------------------------------------------------------- the user's apps
def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


def app_name(pid):
    """The app a process belongs to (Firefox, LibreOffice, Thunderbird, a Flatpak or snap app), or ""."""
    try:
        exe = os.path.basename(os.readlink(f"/proc/{pid}/exe"))
    except OSError:
        exe = ""
    if exe in APP_EXES:
        return APP_EXES[exe]
    cg = _read(f"/proc/{pid}/cgroup")
    m = FLATPAK_RE.search(cg)
    if m:
        return m.group(1).split(".")[-1]
    m = SNAP_RE.search(cg)
    if m:
        return m.group(1).capitalize()
    return ""


def scan_apps(adj=APP_ADJ):
    """Raise each app process's oom_score_adj to `adj` (never lower it). Returns ({app: bytes in memory}, raised)."""
    uid, use, raised = os.getuid(), {}, 0
    try:
        pids = [int(n) for n in os.listdir("/proc") if n.isdigit()]
    except OSError:
        return use, raised
    for pid in pids:
        try:
            if os.stat(f"/proc/{pid}").st_uid != uid:
                continue
        except OSError:
            continue
        name = app_name(pid)
        if not name:
            continue
        rss = _read(f"/proc/{pid}/statm").split()
        use[name] = use.get(name, 0) + (int(rss[1]) * os.sysconf("SC_PAGE_SIZE") if len(rss) > 1 else 0)
        try:
            cur = int(_read(f"/proc/{pid}/oom_score_adj").strip() or 0)
            if cur < adj:
                with open(f"/proc/{pid}/oom_score_adj", "w") as f:
                    f.write(str(adj))
                raised += 1
        except (OSError, ValueError):
            pass
    return use, raised


class Watcher:
    def __init__(self, log_paths=(), interval=None):
        self.meminfo = os.environ.get("AIOS_MEMINFO") or "/proc/meminfo"          # tests: a stand-in file
        self.psi = os.environ.get("AIOS_PSI_MEMORY") or "/proc/pressure/memory"
        # The test suites share one build machine: there the warning and the app marks follow a stand-in
        # /proc/meminfo only, so a busy machine doesn't put a memory card on every test's desk.
        self.memory_on = not os.environ.get("AIOS_TEST_MODE") or bool(os.environ.get("AIOS_MEMINFO"))
        self.interval = float(interval or os.environ.get("AIOS_MEMWATCH_INTERVAL") or 5)
        self.log_paths = list(log_paths)
        self.warning = None
        self.apps = {}
        self.lock = threading.Lock()

    def start(self):
        threading.Thread(target=self.loop, name="aios-syswatch", daemon=True).start()

    def loop(self):
        n = 0
        while True:
            try:
                self.tick(apps=n % 3 == 0, logs=n % 12 == 0)
            except Exception as e:  # noqa: BLE001 - the watcher never stops the service
                print(f"aiosd: memory watcher: {e}", file=sys.stderr, flush=True)
            n += 1
            time.sleep(self.interval)

    def tick(self, apps=True, logs=False):
        if logs:
            logcap.trim_all(self.log_paths)
        if not self.memory_on:
            return
        if apps:
            self.apps, _ = scan_apps()
        w = assess(read_meminfo(self.meminfo), read_psi(self.psi), warned=self.warning is not None)
        with self.lock:
            was = self.warning
            if w and not was:
                w["since"] = time.time()
                print(f"aiosd: memory is low ({size_words(w['free'])} free of {size_words(w['total'])})",
                      file=sys.stderr, flush=True)
            elif w:
                w["since"] = was["since"]
            elif was:
                print("aiosd: memory has room again", file=sys.stderr, flush=True)
            self.warning = w

    def public(self):
        """What the desk shows: None, or the card's words."""
        with self.lock:
            w = self.warning
        if not w:
            return None
        if w.get("why") == "pressure":
            text = "The computer is short of memory and programs are waiting for it."
        else:
            text = f"Only {size_words(w['free'])} of {size_words(w['total'])} is free."
        text += " Close apps or browser tabs you aren't using, so the AI engine keeps running."
        big = max(self.apps.items(), key=lambda kv: kv[1], default=None)
        if big and big[1] >= 200 * MB:
            text += f" {big[0]} is using {size_words(big[1])}."
        return {"title": "Memory is nearly full", "text": text, "free": w["free"], "total": w["total"],
                "since": int(w["since"])}
