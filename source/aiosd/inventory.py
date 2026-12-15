"""Apps inventory: what is installed on this computer, who installed it, what it runs as and what it reaches.

Everything is read offline from the records the system keeps anyway (no network, no package manager call):
  * /var/lib/dpkg/status            installed packages, versions, sizes, dependencies, Essential and Priority
  * /var/lib/dpkg/info/<pkg>.list   the files each package put on the disk
  * /var/lib/apt/extended_states    Auto-Installed: 1 means "pulled in as a dependency"
  * /var/log/apt/history.log*       whether apt installed it from a .deb file (or nothing did: dpkg -i)
  * /opt/aios/base-packages.txt     the packages baked into the Svareon image (build/build-iso.sh writes it);
                                    anything else was added later, by you
  * /var/lib/flatpak/app, ~/.local/share/flatpak/app   Flatpak apps and the [Context] permissions in their metadata
  * .desktop files                  names, icons and the command that opens an app
  * /etc/passwd, /etc/group         who is in which group (sudo, video, render, audio, input, netdev...)
  * os.stat                         owner, group and permissions of the paths shown

The record roots can be moved for tests: Inventory(root=..., home=...) or AIOS_INV_ROOT / AIOS_INV_HOME /
AIOS_INV_USER / AIOS_INV_AGENT_USER / AIOS_BASE_PACKAGES. The scan is cached until one of the records changes.

Removing an app never happens here: remove_task_meta() only describes the card, and run_remove() runs the removal
after the OK on that card, through the root helper /opt/aios/bin/aios-app-remove (sudoers.d/aios) for system
packages. Apps that came with Svareon, Essential and required packages are refused.

Licensed under the Apache License, Version 2.0.
"""
import glob
import gzip
import json
import os
import re
import shlex
import stat
import threading
import time
import uuid

BASE_LIST = "/opt/aios/base-packages.txt"
REMOVE_HELPER = "/opt/aios/bin/aios-app-remove"
PROTECTED_NAMES = re.compile(r"^(aios|agent-os)([-.].*)?$")

# Kernel parts an app can reach, and the group that unlocks each one.
KERNEL = {
    "fs": {"label": "File systems", "sub": "owner · group · others", "groups": [],
           "access": "File owner, group and everyone else (the permissions on each file)",
           "note": "Reading and writing files on your disks (ext4)."},
    "net": {"label": "Network", "sub": "no group needed", "groups": ["netdev"],
            "access": "No group needed to connect out; group netdev may change Wi-Fi and wired settings",
            "note": "Wi-Fi, wired and internet connections."},
    "gfx": {"label": "Graphics", "sub": "groups: video, render", "groups": ["video", "render"], "dev": "/dev/dri",
            "access": "Groups video and render (/dev/dri)",
            "note": "The screen and the graphics card (DRM). The desktop session also hands it to the apps it starts."},
    "snd": {"label": "Sound", "sub": "group: audio", "groups": ["audio"], "dev": "/dev/snd",
            "access": "Group audio (/dev/snd), or the desktop session's sound service",
            "note": "Speakers and microphone (ALSA, through PipeWire)."},
    "input": {"label": "Input devices", "sub": "group: input", "groups": ["input"], "dev": "/dev/input",
              "access": "Group input (/dev/input)",
              "note": "Keyboards, mice and touch screens read directly. Ordinary apps get keys from the desktop instead."},
    "cam": {"label": "Camera", "sub": "group: video", "groups": ["video"], "dev": "/dev/video*",
            "access": "Group video (/dev/video*)", "note": "Webcams and other video capture devices."},
    "box": {"label": "Sandbox", "sub": "Flatpak and the AI's commands", "groups": [],
            "access": "Set up by Flatpak or bubblewrap (no group)",
            "note": "Walls around Flatpak apps and the AI's commands (namespaces and seccomp)."},
    "mem": {"label": "CPU and memory", "sub": "capped for the AI", "groups": [],
            "access": "Capped for the AI by Svareon",
            "note": "Where local models run. Svareon caps what the AI may use so the desktop stays smooth."},
}
KERNEL_ORDER = ["fs", "net", "gfx", "snd", "input", "cam", "box", "mem"]

# Libraries worth naming. Each app shows the few it uses (depth 2 of its dependencies), by kind.
LIBS = [
    # id, label, package name pattern, kind, kernel parts, note
    ("gtk4", "GTK 4", r"^libgtk-4-1", "toolkit", ["gfx"], "Draws windows and buttons for GTK 4 apps."),
    ("gtk3", "GTK 3", r"^libgtk-3-0", "toolkit", ["gfx"], "Draws windows and buttons for GTK apps."),
    ("qt6", "Qt 6", r"^libqt6gui6", "toolkit", ["gfx"], "Draws windows for Qt apps, the Svareon desk among them."),
    ("qt5", "Qt 5", r"^libqt5gui5", "toolkit", ["gfx"], "Draws windows for older Qt apps."),
    ("mesa", "Mesa", r"^(libgl1-mesa-dri|mesa-libgallium|libegl-mesa0|libglx-mesa0)$", "gfxdrv", ["gfx"],
     "Graphics drivers that turn drawing commands into pixels."),
    ("nss", "NSS", r"^libnss3$", "net", ["net"], "Handles secure web connections and certificates."),
    ("openssl", "OpenSSL", r"^libssl3", "net", ["net"], "Encrypts connections (HTTPS, TLS)."),
    ("gnutls", "GnuTLS", r"^libgnutls30", "net", ["net"], "Encrypts connections (HTTPS, TLS)."),
    ("curl", "curl", r"^libcurl(3|4)", "net", ["net"], "Downloads from the internet."),
    ("pipewire", "PipeWire", r"^libpipewire-0\.3-0", "snd", ["snd"], "Sound and microphone through the desktop's sound service."),
    ("pulse", "PulseAudio client", r"^libpulse0$", "snd", ["snd"], "Plays and records sound through the sound service."),
    ("alsa", "ALSA library", r"^libasound2", "snd", ["snd"], "Talks to the sound card."),
    ("libinput", "libinput", r"^libinput10", "input", ["input"], "Reads keyboards, mice and touch pads."),
    ("v4l", "Video4Linux", r"^libv4l-0", "cam", ["cam"], "Reads webcams."),
    ("bwrap", "bubblewrap", r"^bubblewrap$", "box", ["box"], "Builds the sandbox the AI's commands run in."),
    ("python", "Python 3", r"^python3\.\d+$", "lang", ["fs", "net"], "Runs programs written in Python."),
    ("glibc", "glibc", r"^libc6$", "base", ["fs"], "The base C library almost every program on the system uses."),
]
LIB_BY_ID = {x[0]: x for x in LIBS}
KIND_ORDER = ["toolkit", "gfxdrv", "net", "snd", "input", "cam"]

NOTABLE_GROUPS = ["sudo", "admin", "wheel", "audio", "video", "render", "input", "netdev", "dialout", "plugdev",
                  "lpadmin", "bluetooth", "kvm", "docker"]
SUDO_GROUPS = ("sudo", "admin", "wheel")

# Paths inside a package that say little about where the app lives.
GENERIC = ("/usr/share/doc", "/usr/share/man", "/usr/share/locale", "/usr/share/icons", "/usr/share/applications",
           "/usr/share/metainfo", "/usr/share/appdata", "/usr/share/lintian", "/usr/share/pixmaps", "/usr/share/bug",
           "/usr/share/mime", "/usr/share/menu", "/usr/share/info", "/usr/share/bash-completion", "/usr/share/zsh",
           "/usr/share/fish", "/usr/share/help", "/usr/share/glib-2.0", "/usr/share/dbus-1", "/usr/lib/systemd",
           "/usr/share/polkit-1", "/etc")

FILE_WORDS = {7: "read, change and run", 6: "read and change", 5: "read and run", 4: "read", 3: "change and run",
              2: "change", 1: "run", 0: "nothing"}
DIR_WORDS = {7: "see, add and open files", 6: "see and add files", 5: "see and open files", 4: "see the names",
             3: "add and open files", 2: "add files", 1: "open files", 0: "nothing"}

FLATPAK_FS = {"home": "your whole home folder", "host": "all files on the computer", "host-os": "the system files",
              "host-etc": "the system settings (/etc)", "xdg-download": "Downloads", "xdg-documents": "Documents",
              "xdg-pictures": "Pictures", "xdg-music": "Music", "xdg-videos": "Videos", "xdg-desktop": "Desktop",
              "xdg-config": "app settings in ~/.config", "xdg-data": "app data in ~/.local/share",
              "xdg-run": "the session's runtime folder"}


def human(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return (f"{n:.0f} {u}" if u in ("B", "KB") or n >= 100 else f"{n:.1f} {u}").replace(".0 ", " ")
        n /= 1024
    return ""


def short_version(v):
    """2.39-0ubuntu8.4 -> 2.39, 4:24.2.7-0ubuntu0.24.04.7 -> 24.2.7"""
    v = str(v or "")
    v = v.split(":", 1)[1] if re.match(r"^\d+:", v) else v
    v = re.split(r"[-+~]", v)[0]
    m = re.match(r"^(\d+(?:\.\d+){0,2})", v)
    return m.group(1) if m else v


def day_words(ts):
    if not ts:
        return ""
    return time.strftime("%d %b %Y", time.localtime(ts)).lstrip("0")


def perm_words(mode, is_dir, owner, group):
    m = stat.S_IMODE(mode)
    words = DIR_WORDS if is_dir else FILE_WORDS
    o, g, e = (m >> 6) & 7, (m >> 3) & 7, m & 7
    extra = ""
    if m & stat.S_ISUID:
        extra = f" · runs with {owner}'s rights (setuid)"
    elif m & stat.S_ISGID and not is_dir:
        extra = f" · runs with group {group}'s rights (setgid)"
    return (f"{m & 0o777:03o} · owner {owner}: {words[o]} · group {group}: {words[g]} · everyone else: {words[e]}"
            + extra)


def parse_depends(s):
    """'a (>= 1), b | c:any' -> [['a'], ['b', 'c']]"""
    out = []
    for grp in (s or "").split(","):
        alts = []
        for a in grp.split("|"):
            a = a.strip()
            if not a:
                continue
            name = re.split(r"[\s(\[<]", a, 1)[0].split(":", 1)[0]
            if name:
                alts.append(name)
        if alts:
            out.append(alts)
    return out


def read_text(path, limit=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(limit) if limit else f.read()
    except OSError:
        return ""


def parse_ini(text):
    """Sections of a .desktop or Flatpak metadata file -> {section: {key: value}} (no locale keys)."""
    out, cur = {}, None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            cur = out.setdefault(line[1:-1], {})
            continue
        if cur is None or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        if "[" in k:
            continue
        cur.setdefault(k, v.strip())
    return out


class Inventory:
    def __init__(self, root=None, home=None, base_list=None, user=None, agent_user=None, kernel=None):
        self.root = root or os.environ.get("AIOS_INV_ROOT") or "/"
        self.home = home or os.environ.get("AIOS_INV_HOME") or os.path.expanduser("~")
        self.base_path = base_list or os.environ.get("AIOS_BASE_PACKAGES") or self.p(BASE_LIST)
        self._user = user or os.environ.get("AIOS_INV_USER") or ""
        self._agent = agent_user or os.environ.get("AIOS_INV_AGENT_USER") or ""
        self._kernel = kernel
        self.lock = threading.Lock()
        self._cache, self._sig, self._checked = None, None, 0.0
        self._sizes = {}

    # ---- paths
    def p(self, path):
        """A system path under the record root."""
        return os.path.join(self.root, path.lstrip("/")) if self.root != "/" else path

    def h(self, rel):
        return os.path.join(self.home, rel)

    def tilde(self, path):
        return "~" + path[len(self.home):] if path == self.home or path.startswith(self.home.rstrip("/") + "/") else path

    def rooted(self, path):
        """A path under the record root, whether or not it already has the root in front."""
        if self.root != "/" and (path + "/").startswith(self.root.rstrip("/") + "/"):
            return path
        return self.p(path)

    def shown(self, a):
        """An app entry as the desk gets it: paths as the user reads them."""
        a = dict(a)
        a["path"] = dict(a.get("path") or {})
        if a["path"].get("full"):
            a["path"]["full"] = self.display(a["path"]["full"])
        if a.get("desktop"):
            a["desktop"] = self.display(a["desktop"])
        return a

    def display(self, path):
        """A path as the user reads it: the root prefix taken off, the home folder as ~."""
        if self.root != "/" and path.startswith(self.root.rstrip("/") + "/"):
            path = "/" + path[len(self.root.rstrip("/")) + 1:]
        return self.tilde(path)

    def kernel_version(self):
        if self._kernel:
            return self._kernel
        v = read_text(self.p("/proc/sys/kernel/osrelease")).strip()
        if not v and self.root == "/":
            v = os.uname().release
        m = re.match(r"^(\d+\.\d+)", v)
        return m.group(1) if m else (v or "")

    # ---- cache
    def signature(self):
        sig = []
        for path in (self.p("/var/lib/dpkg/status"), self.p("/var/lib/apt/extended_states"), self.base_path,
                     self.p("/etc/group"), self.p("/var/lib/flatpak/app"), self.h(".local/share/flatpak/app"),
                     self.p("/usr/share/applications"), self.p("/opt/aios")):
            try:
                st = os.stat(path)
                sig.append((path, st.st_mtime_ns, st.st_size))
            except OSError:
                sig.append((path, 0, 0))
        return tuple(sig)

    def invalidate(self):
        with self.lock:
            self._cache, self._sig = None, None

    def scan(self, fresh=False):
        with self.lock:
            nowt = time.time()
            if self._cache is not None and not fresh and nowt - self._checked < 5:
                return self._cache
            sig = self.signature()
            self._checked = nowt
            if self._cache is not None and not fresh and sig == self._sig:
                return self._cache
            t0 = time.time()
            data = self._scan()
            data["scan_ms"] = int((time.time() - t0) * 1000)
            self._cache, self._sig = data, sig
            return data

    # ---- records
    def read_status(self):
        pk = {}
        text = read_text(self.p("/var/lib/dpkg/status"))
        for block in text.split("\n\n"):
            if not block.strip():
                continue
            f, last = {}, None
            for line in block.split("\n"):
                if not line:
                    continue
                if line[0] in " \t":
                    if last == "Description" and "_long" not in f:
                        f["_long"] = line.strip()
                    continue
                k, _, v = line.partition(":")
                last = k
                if k in ("Package", "Status", "Priority", "Essential", "Installed-Size", "Version", "Architecture",
                         "Depends", "Pre-Depends", "Provides", "Description", "Maintainer", "Homepage", "Section",
                         "Source", "Recommends"):
                    f[k] = v.strip()
            name = f.get("Package")
            if not name or not f.get("Status", "").endswith(" installed"):
                continue
            pk[name] = {
                "name": name, "version": f.get("Version", ""), "arch": f.get("Architecture", ""),
                "priority": f.get("Priority", ""), "essential": f.get("Essential", "") == "yes",
                "size": int(f.get("Installed-Size") or 0) * 1024, "summary": f.get("Description", ""),
                "maintainer": f.get("Maintainer", ""), "homepage": f.get("Homepage", ""), "section": f.get("Section", ""),
                "source": f.get("Source", "").split(" ")[0] or name,
                "depends": parse_depends(f.get("Pre-Depends", "")) + parse_depends(f.get("Depends", "")),
                "provides": [a[0] for a in parse_depends(f.get("Provides", ""))]}
        return pk

    def read_auto(self):
        auto = set()
        for block in read_text(self.p("/var/lib/apt/extended_states")).split("\n\n"):
            m = re.search(r"^Package:\s*(\S+)", block, re.M)
            if m and re.search(r"^Auto-Installed:\s*1", block, re.M):
                auto.add(m.group(1))
        return auto

    def read_base(self):
        """(set of names, found). Lines: a package name (pkg or pkg:arch, a version after a space is fine),
        or flatpak:<app id>. # starts a comment."""
        try:
            with open(self.base_path, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            return set(), False
        out = set()
        for ln in lines:
            ln = ln.split("#", 1)[0].strip()
            if not ln:
                continue
            w = ln.split()[0]
            out.add(w if w.startswith("flatpak:") else w.split(":", 1)[0])
        return out, True

    def read_history(self):
        """apt's own log: packages apt installed, those it installed from a .deb file on the disk, and those a person
        asked for (an entry with Requested-By is someone's sudo apt; the image build has none)."""
        seen, from_file = set(), set()
        self._requested = set()
        files = sorted(glob.glob(self.p("/var/log/apt/history.log*")), reverse=True)
        for path in files:
            try:
                if path.endswith(".gz"):
                    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
                        text = f.read()
                else:
                    text = read_text(path)
            except (OSError, EOFError):
                continue
            for entry in text.split("\n\n"):
                cmd = re.search(r"^Commandline:\s*(.*)$", entry, re.M)
                debs = cmd and re.findall(r"(?:^|\s)\S*?([a-z0-9][a-z0-9+.-]*)_[^\s/]*\.deb\b", cmd.group(1))
                local = bool(cmd and re.search(r"\.deb(\s|$)", cmd.group(1)))
                asked = bool(re.search(r"^Requested-By:", entry, re.M))
                for m in re.finditer(r"^(Install|Reinstall):\s*(.*)$", entry, re.M):
                    for name, extra in re.findall(r"([a-z0-9][a-z0-9+.-]*):[a-z0-9]+ \(([^)]*)\)", m.group(2)):
                        seen.add(name)
                        if asked and "automatic" not in extra:
                            self._requested.add(name)
                        if local and "automatic" not in extra:
                            from_file.add(name)
                for d in debs or []:
                    from_file.add(d)
        return seen, from_file, bool(files)

    def read_groups(self):
        """{group: set(members)}, {gid: name}, {uid: (name, gid, home)}"""
        groups, gids, users = {}, {}, {}
        for ln in read_text(self.p("/etc/group")).splitlines():
            parts = ln.split(":")
            if len(parts) >= 4:
                groups[parts[0]] = {x for x in parts[3].split(",") if x}
                try:
                    gids[int(parts[2])] = parts[0]
                except ValueError:
                    pass
        for ln in read_text(self.p("/etc/passwd")).splitlines():
            parts = ln.split(":")
            if len(parts) >= 6:
                try:
                    users[int(parts[2])] = (parts[0], int(parts[3]), parts[5])
                except ValueError:
                    pass
        return groups, gids, users

    def list_file(self, pkg, arch=""):
        d = self.p("/var/lib/dpkg/info")
        for n in (f"{pkg}.list", f"{pkg}:{arch}.list" if arch else None):
            if n and os.path.isfile(os.path.join(d, n)):
                return os.path.join(d, n)
        hits = glob.glob(os.path.join(d, glob.escape(pkg) + ":*.list"))
        return hits[0] if hits else ""

    def desktop_owners(self):
        """{desktop file path: package} from every .list file (only lines under share/applications are kept)."""
        out = {}
        d = self.p("/var/lib/dpkg/info")
        try:
            names = os.listdir(d)
        except OSError:
            return out
        for n in names:
            if not n.endswith(".list"):
                continue
            try:
                with open(os.path.join(d, n), "rb") as f:
                    b = f.read()
            except OSError:
                continue
            if b"/share/applications/" not in b:
                continue
            pkg = n[:-5].split(":", 1)[0]
            for line in b.decode("utf-8", "replace").split("\n"):
                if line.endswith(".desktop") and "/share/applications/" in line:
                    out[line] = pkg
        return out

    def read_desktop(self, path):
        d = parse_ini(read_text(path, 65536)).get("Desktop Entry") or {}
        if d.get("Type", "Application") != "Application":
            return None
        return {"file": path, "name": d.get("Name", ""), "generic": d.get("GenericName", ""), "comment": d.get("Comment", ""),
                "icon": d.get("Icon", ""), "exec": d.get("Exec", ""), "terminal": d.get("Terminal", "") == "true",
                "hidden": d.get("NoDisplay", "") == "true" or d.get("Hidden", "") == "true",
                "categories": [c for c in d.get("Categories", "").split(";") if c]}

    def stat_words(self, path, groups=None):
        """Owner, group, mode and the plain words for one path (None if it isn't there)."""
        try:
            st = os.stat(path)
        except OSError:
            try:
                st = os.lstat(path)
            except OSError:
                return None
        g = groups or self._groups_cache()
        owner = g[2].get(st.st_uid, (str(st.st_uid),))[0]
        grp = g[1].get(st.st_gid, str(st.st_gid))
        isdir = stat.S_ISDIR(st.st_mode)
        return {"owner": owner, "group": grp, "mode": f"{stat.S_IMODE(st.st_mode) & 0o777:03o}",
                "perm": f"{owner}:{grp} {stat.S_IMODE(st.st_mode) & 0o777:03o}", "dir": isdir,
                "words": perm_words(st.st_mode, isdir, owner, grp), "mtime": int(st.st_mtime)}

    def _groups_cache(self):
        c = self._cache
        return c["_groups"] if c and "_groups" in c else self.read_groups()

    def dir_size(self, path, cap=60000):
        """(bytes, files) for a folder, cached by its mtime. Stops counting after `cap` files."""
        try:
            key = (path, os.stat(path).st_mtime_ns)
        except OSError:
            return 0, 0
        if key in self._sizes:
            return self._sizes[key]
        total = files = 0
        for top, dirs, names in os.walk(path):
            for n in names:
                try:
                    total += os.lstat(os.path.join(top, n)).st_size
                except OSError:
                    pass
                files += 1
            if files > cap:
                break
        self._sizes[key] = (total, files)
        return total, files

    # ---- accounts
    def accounts(self, groups):
        grp, gids, users = groups
        me = self._user
        if not me:
            if self.root == "/":
                try:
                    import pwd
                    me = pwd.getpwuid(os.getuid()).pw_name
                except (KeyError, ImportError):
                    me = os.environ.get("USER", "you")
            else:
                me = next((u[0] for u in users.values() if u[2] == self.home), "") or os.environ.get("USER", "you")
        agent = self._agent or me

        def groups_of(name):
            prim = next((gids.get(u[1]) for u in users.values() if u[0] == name), None)
            out = [g for g, mem in grp.items() if name in mem]
            if prim and prim not in out:
                out.insert(0, prim)
            return out

        def sub_of(gl):
            notable = [g for g in NOTABLE_GROUPS if g in gl]
            return ", ".join(notable[:4]) + (f" +{len(notable) - 4}" if len(notable) > 4 else "") if notable else "no extra groups"

        mg, ag = groups_of(me), groups_of(agent)
        me_sudo = any(g in mg for g in SUDO_GROUPS)
        same = agent == me
        home_st = self.stat_words(self.home, groups)
        home_line = self.display(self.home) + (f" · {home_st['perm']}" if home_st else "")
        data = self.p("/var/lib/aios")
        data_st = self.stat_words(data, groups)
        acc = {
            "me": {"label": f"{me} (you)", "sub": sub_of(mg), "title": me, "kicker": "Your account", "user": me,
                   "groups": mg, "sudo": me_sudo,
                   "rows": [["Groups", ", ".join(mg) or me], ["Admin (sudo)", "Yes, after your password" if me_sudo else "No"],
                            ["Home folder", home_line]],
                   "note": "Apps you start run as you, so they can read everything in your home folder."},
            "sbx": {"label": f"{me}, sandboxed", "sub": "no extra groups", "title": f"{me}, in a sandbox",
                    "kicker": "Sandboxed account", "user": me, "groups": [], "sudo": False,
                    "rows": [["Runs as", f"{me}, inside a Flatpak sandbox"], ["Groups", f"{me} only, the rest are dropped"],
                             ["Can see", "What each app's permissions allow (see its details)"]],
                    "note": "A sandboxed app sees only what its permissions allow, not your whole home folder."},
            "agent": {"label": f"{agent} (AI agent)" if not same else "AI agent", "sub": "sandboxed · no sudo",
                      "title": "AI agent" + ("" if same else f" ({agent})"), "kicker": "AI agent account", "user": agent,
                      "groups": ag, "sudo": False,
                      "rows": [["Account", (f"{agent}, the same account as you; the AI's commands run in a sandbox"
                                            if same else agent)],
                               ["Groups", ", ".join(ag) or agent if not same else "Dropped inside the sandbox"],
                               ["Admin (sudo)", "No. Installs and removals use Svareon helpers, each after your OK on a card"],
                               ["Its data", self.display(data) + (f" · {data_st['perm']}" if data_st else "")
                                + " and ~/.local/share/aios"]],
                      "note": "The AI agent reaches your files only through folders you share with it and the "
                              "approval cards. Model files and its own keys are never open to its file tools."},
        }
        return acc

    # ---- the scan
    def _scan(self):
        groups = self.read_groups()
        status = self.read_status()
        auto = self.read_auto()
        base, have_base = self.read_base()
        seen, from_file, have_hist = self.read_history()
        provides = {}
        for n, p in status.items():
            for v in p["provides"]:
                provides.setdefault(v, set()).add(n)
        oldest = 0
        if not have_base:
            # No list of what the image shipped: what was installed within two days of the oldest package came
            # with the system, along with Essential, required, important and standard packages.
            ms = []
            for n, p in status.items():
                lf = self.list_file(n, p["arch"])
                if lf:
                    try:
                        ms.append(os.stat(lf).st_mtime)
                    except OSError:
                        pass
            oldest = min(ms) if ms else 0

        def came_with(name, p):
            if have_base:
                return name in base
            if p["essential"] or p["priority"] in ("required", "important", "standard"):
                return True
            if name in self._requested:
                return False
            lf = self.list_file(name, p["arch"])
            try:
                return bool(oldest) and os.stat(lf).st_mtime < oldest + 2 * 86400
            except OSError:
                return True

        # desktop entries, by package
        owners = self.desktop_owners()
        by_pkg = {}
        for path, pkg in owners.items():
            full = self.p(path)
            if pkg in status and os.path.isfile(full):
                de = self.read_desktop(full)
                if de and de["name"]:
                    by_pkg.setdefault(pkg, []).append(de)

        resolve_cache = {}

        def resolve(name):
            if name in status:
                return name
            pv = provides.get(name)
            return sorted(pv)[0] if pv else None

        def lib_hits(pkg):
            """Notable libraries among the package's dependencies, depth 2: {lib id: depth}."""
            if pkg in resolve_cache:
                return resolve_cache[pkg]
            hits, frontier, seen_p = {}, [pkg], {pkg}
            for depth in (0, 1, 2):
                nxt = []
                for q in frontier:
                    for lib in LIBS:
                        if re.match(lib[2], q) and lib[0] not in hits:
                            hits[lib[0]] = (depth, q)
                    if depth == 2:
                        continue
                    for grp in status.get(q, {}).get("depends", []):
                        r = next((x for x in (resolve(a) for a in grp) if x), None)
                        if r and r not in seen_p:
                            seen_p.add(r)
                            nxt.append(r)
                frontier = nxt
            resolve_cache[pkg] = hits
            return hits

        deps_used = {}

        def dep_entry(lib_id, pkg_name):
            lib = LIB_BY_ID[lib_id]
            p = status.get(pkg_name, {})
            ver = short_version(p.get("version", ""))
            if lib_id not in deps_used:
                lf = self.list_file(pkg_name, p.get("arch", ""))
                path = ""
                if lf:
                    for line in read_text(lf).splitlines():
                        if re.search(r"\.so(\.\d+)*$", line) or (lib_id in ("python", "bwrap") and "/bin/" in line):
                            path = line
                            break
                deps_used[lib_id] = {"id": lib_id, "label": f"{lib[1]} {ver}".strip() if lib_id in ("glibc", "python") else lib[1],
                                     "pkg": pkg_name, "version": p.get("version", ""), "path": path,
                                     "note": lib[5], "kernel": lib[4]}
            return lib_id

        def deb_chains(pkg, user):
            hits = lib_hits(pkg)
            chosen = []
            for kind in KIND_ORDER:
                cands = sorted((h[0], i, lid) for i, (lid, h) in enumerate(hits.items()) if LIB_BY_ID[lid][3] == kind)
                if cands:
                    chosen.append(cands[0][2])
            chosen = chosen[:3]
            if "glibc" in hits:
                chosen.append("glibc")
            elif "python" in hits and len(chosen) < 4:
                chosen.append("python")
            chains = []
            for lid in chosen:
                dep_entry(lid, hits[lid][1])
                for k in LIB_BY_ID[lid][4]:
                    chains.append([user, lid, k, 1])
            if not chains:
                deps_used.setdefault("self", {"id": "self", "label": "No shared libraries", "pkg": "", "version": "",
                                              "path": "", "note": "It uses only its own files.", "kernel": ["fs"]})
                chains.append([user, "self", "fs", 1])
            return chains

        apps = []
        listed = set()
        for name, p in sorted(status.items()):
            des = [d for d in by_pkg.get(name, []) if not d["hidden"]]
            system = came_with(name, p)
            is_auto = name in auto
            if not des and (system or is_auto or name.startswith("lib") or p["section"] in ("libs", "oldlibs", "kernel")):
                continue
            listed.add(name)
            main = None
            if des:
                main = next((d for d in des if os.path.basename(d["file"])[:-8] in (name,) or
                             os.path.basename(d["file"]).lower().endswith("." + name.lower() + ".desktop")), None) or sorted(
                    des, key=lambda d: d["name"])[0]
            if have_hist and name in from_file:
                source = ".deb file"
            elif have_hist and not system and not is_auto and name not in seen:
                source = ".deb file"      # nothing in apt's log installed it: dpkg -i
            else:
                source = "apt"
            by = "system" if system else ("dependency" if is_auto else "you")
            lf = self.list_file(name, p["arch"])
            try:
                when = int(os.stat(lf).st_mtime) if lf else 0
            except OSError:
                when = 0
            essential = p["essential"] or p["priority"] == "required"
            entry = {"id": "deb:" + name, "pkg": name, "kind": "app" if des else "tool",
                     "name": main["name"] if main else name, "summary": p["summary"], "version": p["version"],
                     "ver": short_version(p["version"]) or p["version"], "source": source, "by": by,
                     "by_words": {"system": "Came with Svareon", "dependency": "Came with another app",
                                  "you": "You installed"}[by],
                     "system": system, "essential": essential, "size": p["size"], "size_h": human(p["size"]),
                     "installed_at": when, "date": day_words(when), "arch": p["arch"],
                     "desktop": main["file"] if main else "", "icon": main["icon"] if main else "",
                     "exec": main["exec"] if main else "", "terminal": bool(main and main["terminal"]),
                     "also": [d["name"] for d in des if d is not main][:6], "homepage": p["homepage"],
                     "chains": deb_chains(name, "me")}
            entry["path"] = self._deb_main_path(name, p["arch"], entry["exec"], groups)
            apps.append(entry)

        # Flatpak apps, system-wide and yours
        for scope, top in (("system", self.p("/var/lib/flatpak")), ("user", self.h(".local/share/flatpak"))):
            for appid in sorted(os.listdir(os.path.join(top, "app"))) if os.path.isdir(os.path.join(top, "app")) else []:
                e = self._flatpak(scope, top, appid, base, groups, deps_used)
                if e:
                    apps.append(e)

        # Svareon itself: the desk and the AI service in /opt/aios
        aios_dir = self.p("/opt/aios")
        if os.path.isdir(aios_dir):
            ver = read_text(os.path.join(aios_dir, "VERSION")).strip()
            chains = []
            for lid, pk, user, ks in (("qt6", r"^libqt6gui6", "me", ["gfx"]), ("python", r"^python3\.\d+$", "agent", ["fs", "net"]),
                                      ("bwrap", r"^bubblewrap$", "agent", ["box"]), ("pipewire", r"^libpipewire-0\.3-0", "agent", ["snd"])):
                hit = next((n for n in sorted(status) if re.match(pk, n)), None)
                if hit:
                    dep_entry(lid, hit)
                    for k in ks:
                        chains.append([user, lid, k, 1])
            if not chains:
                deps_used.setdefault("self", {"id": "self", "label": "No shared libraries", "pkg": "", "version": "",
                                              "path": "", "note": "It uses only its own files.", "kernel": ["fs"]})
                chains = [["me", "self", "fs", 1], ["agent", "self", "fs", 1]]
            st_ = self.stat_words(aios_dir, groups)
            apps.append({"id": "aios:agent-os", "pkg": "", "kind": "app", "name": "Svareon desk and AI service",
                         "summary": "The desk you are using and the AI service behind it.", "version": ver, "ver": ver,
                         "source": "Svareon", "by": "system", "by_words": "Came with Svareon", "system": True,
                         "essential": True, "size": 0, "size_h": "", "installed_at": st_["mtime"] if st_ else 0,
                         "date": day_words(st_["mtime"]) if st_ else "", "arch": "", "desktop": "", "icon": "",
                         "exec": "", "terminal": False, "also": [], "homepage": "", "chains": chains,
                         "path": {"full": aios_dir, "short": self.display(aios_dir), "perm": st_["perm"] if st_ else "",
                                  "words": st_["words"] if st_ else ""}})

        for a in apps:
            a["installed"] = True                                   # older desks read these two
            a["detail"] = a["source"] + (" · " + a["size_h"] if a["size_h"] else "")
            a["removable"], a["why_not"] = self._removable(a)
            a["can_open"] = bool(a["exec"]) or a["source"] == "Flatpak"
            a["meta"] = a["detail"]
        apps.sort(key=lambda a: (a["name"].lower(), a["id"]))
        acc = self.accounts(groups)
        users_used = {c[0] for a in apps for c in a["chains"]}
        kv = self.kernel_version()
        kern = {}
        for k in KERNEL_ORDER:
            d = dict(KERNEL[k])
            d["id"] = k
            d["in_groups"] = [g for g in d["groups"] if g in acc["me"]["groups"]]
            kern[k] = d
        return {"apps": apps, "users": {k: v for k, v in acc.items() if k in users_used or k == "me"},
                "users_all": acc, "deps": deps_used, "kernel": kern, "kernel_version": kv,
                "base_list": {"found": have_base, "path": self.display(self.base_path), "count": len(base)},
                "packages": len(status), "checked": int(time.time()), "_status": status, "_groups": groups,
                "_base": base, "_auto": auto, "_provides": provides}

    def _deb_main_path(self, name, arch, exec_line, groups):
        lf = self.list_file(name, arch)
        lines = [ln for ln in read_text(lf).splitlines() if ln and ln != "/."] if lf else []
        parents = {os.path.dirname(ln) for ln in lines}
        files = [ln for ln in lines if ln not in parents]
        counts = {}
        for ln in files:
            if any(ln == g or ln.startswith(g + "/") for g in GENERIC):
                continue
            parts = ln.split("/")
            depth = 5 if len(parts) > 5 and "-linux-" in parts[3] else 4     # /usr/lib/x86_64-linux-gnu/vlc
            key = "/".join(parts[:depth]) if len(parts) > depth and parts[1] in ("usr", "opt") else "/".join(parts[:3])
            if parts[1] == "usr" and parts[2] in ("bin", "sbin", "games"):
                key = ln
            counts[key] = counts.get(key, 0) + 1
        best = max(counts.items(), key=lambda kv: (kv[1], -len(kv[0])))[0] if counts else ""
        binp = ""
        if exec_line:
            try:
                cmd = shlex.split(exec_line)[0]
            except ValueError:
                cmd = exec_line.split()[0] if exec_line.split() else ""
            if cmd.startswith("/"):
                binp = cmd
            else:
                binp = next((ln for ln in files if ln.endswith("/bin/" + cmd)), "")
        if not binp:
            bins = sorted(ln for ln in files if re.match(r"^/usr/s?bin/", ln))
            binp = next((ln for ln in bins if os.path.basename(ln) == name), "") or \
                next((ln for ln in bins if os.path.basename(ln).startswith(name.split("-")[0])), "") or (bins[0] if bins else "")
        if not best or (counts.get(best, 0) < 3 and binp):
            best = binp or best or (files[0] if files else "")
        st_ = self.stat_words(self.p(best), groups) if best else None
        short = best if len(best) <= 26 else "…/" + best.rstrip("/").split("/")[-1]
        return {"full": best, "short": short, "perm": st_["perm"] if st_ else "", "words": st_["words"] if st_ else "",
                "files": len(files), "bin": binp if binp != best else ""}

    def _flatpak(self, scope, top, appid, base, groups, deps_used):
        root = os.path.join(top, "app", appid)
        cands = [os.path.join(root, "current", "active")] + sorted(glob.glob(os.path.join(root, "*", "*", "active"))) + \
            sorted(glob.glob(os.path.join(root, "*", "*", "*")))
        dep = next((c for c in cands if os.path.isfile(os.path.join(c, "metadata"))), None)
        if not dep:
            return None
        meta = parse_ini(read_text(os.path.join(dep, "metadata")))
        appsec = meta.get("Application") or {}
        ctx = meta.get("Context") or {}
        name, icon = appid, appid
        de = None
        for d in sorted(glob.glob(os.path.join(dep, "export", "share", "applications", "*.desktop"))):
            de = self.read_desktop(d)
            if de and de["name"]:
                name, icon = de["name"], de["icon"] or appid
                break
        ver = ""
        mi = read_text(os.path.join(dep, "files", "share", "metainfo", appid + ".metainfo.xml"), 200000) or \
            read_text(os.path.join(dep, "files", "share", "appdata", appid + ".appdata.xml"), 200000)
        m = re.search(r"<release[^>]*\bversion=\"([^\"]+)\"", mi)
        if m:
            ver = m.group(1)
        size, nfiles = self.dir_size(os.path.join(dep, "files"))
        try:
            when = int(os.stat(dep).st_mtime)
        except OSError:
            when = 0
        runtime = appsec.get("runtime", "")
        rparts = runtime.split("/")
        rname, rbranch = rparts[0], (rparts[2] if len(rparts) > 2 else "")
        rlabel = {"org.freedesktop.Platform": "Freedesktop", "org.gnome.Platform": "GNOME runtime",
                  "org.kde.Platform": "KDE runtime"}.get(rname, rname.split(".")[-2] if rname.count(".") >= 2 else rname)
        rid = "rt:" + rname + "/" + rbranch
        if runtime and rid not in deps_used:
            deps_used[rid] = {"id": rid, "label": f"{rlabel} {rbranch}".strip(), "pkg": "Flatpak runtime " + rname,
                              "version": rbranch, "path": self.display(os.path.join(top, "runtime", rname)),
                              "note": "Flatpak apps bring their own libraries in a runtime, kept apart from the system ones.",
                              "kernel": []}
        shared = set(x for x in ctx.get("shared", "").split(";") if x)
        sockets = set(x for x in ctx.get("sockets", "").split(";") if x)
        devices = set(x for x in ctx.get("devices", "").split(";") if x)
        fsys = [x for x in ctx.get("filesystems", "").split(";") if x]
        ks = ["box"]
        if "dri" in devices or "all" in devices or sockets & {"x11", "wayland", "fallback-x11"}:
            ks.append("gfx")
        if "network" in shared:
            ks.append("net")
        if "pulseaudio" in sockets:
            ks.append("snd")
        if "all" in devices or "input" in devices:
            ks.append("input")
        if "all" in devices:
            ks.append("cam")
        ks.append("fs")
        chains = [["sbx", rid if runtime else "", k, 1] for k in ks]
        may = []
        if fsys:
            words = []
            for fpath in fsys:
                key, _, mode = fpath.partition(":")
                key = key.split("/", 1)[0] if key.startswith("xdg-") else key
                w = FLATPAK_FS.get(key, key.replace("~", "your home"))
                words.append(w + (" (read only)" if mode == "ro" else ""))
            may.append(["Files", ", ".join(words), "ok"])
        else:
            may.append(["Files", "Only its own folder", "no"])
        may.append(["Internet", "Yes" if "network" in shared else "No", "ok" if "network" in shared else "no"])
        may.append(["Sound and microphone", "Yes" if "pulseaudio" in sockets else "No", "ok" if "pulseaudio" in sockets else "no"])
        may.append(["Screen", "Wayland" + (" and X11 (it can see other X11 windows)" if "x11" in sockets else "")
                    if "wayland" in sockets else ("X11 (it can see other X11 windows)" if sockets & {"x11", "fallback-x11"} else "No"),
                    "ok" if sockets & {"x11", "wayland", "fallback-x11"} else "no"])
        may.append(["Devices", "All (camera, USB...)" if "all" in devices else ("Graphics card" if "dri" in devices else "No"),
                    "ok" if devices else "no"])
        system = ("flatpak:" + appid) in base
        st_ = self.stat_words(root, groups)
        more = []
        udata = self.h(".var/app/" + appid)
        us = self.stat_words(udata, groups)
        if us:
            more.append(f"{self.display(udata)} · {us['perm']} · your data for it")
        exp = os.path.join(top, "exports", "bin", appid)
        es = self.stat_words(exp, groups)
        if es:
            more.append(f"{self.display(exp)} · {es['perm']}")
        return {"id": "flatpak:" + appid, "pkg": appid, "kind": "app", "name": name, "summary": (de or {}).get("comment", ""),
                "version": ver, "ver": ver, "source": "Flatpak", "scope": scope, "by": "system" if system else "you",
                "by_words": "Came with Svareon" if system else "You installed", "system": system, "essential": False,
                "size": size, "size_h": human(size) if size else "", "installed_at": when, "date": day_words(when),
                "arch": appsec.get("name", ""), "desktop": de["file"] if de else "", "icon": icon,
                "exec": "flatpak run " + appid, "terminal": False, "also": [], "homepage": "", "chains": chains,
                "flatpak": {"runtime": runtime, "may": may, "scope": scope, "filesystems": fsys, "shared": sorted(shared),
                            "sockets": sorted(sockets), "devices": sorted(devices)},
                "path": {"full": root, "short": "…/" + appid, "perm": st_["perm"] if st_ else "",
                         "words": st_["words"] if st_ else "", "files": nfiles, "more": more}}

    # ---- removal
    def _removable(self, a):
        if a["source"] == "Svareon":
            return False, "Part of Svareon, so it can't be removed here."
        if a["system"]:
            return False, "Came with Svareon, so it can't be removed here."
        if a.get("essential"):
            return False, "The system needs it to start, so it can't be removed."
        if PROTECTED_NAMES.match(a["pkg"] or ""):
            return False, "Part of Svareon, so it can't be removed here."
        return True, ""

    def removal_plan(self, app_id, fresh=False):
        """What removing an app would take with it, and whether that is allowed."""
        data = self.scan(fresh=fresh)
        a = next((x for x in data["apps"] if x["id"] == app_id), None)
        if not a:
            return {"ok": False, "why": "That app isn't installed (any more).", "app": None}
        ok, why = self._removable(a)
        plan = {"ok": ok, "why": why, "app": a, "also": [], "stays": []}
        if not ok:
            return plan
        if a["source"] == "Flatpak":
            rid = next((c[1] for c in a["chains"] if c[1]), "")
            if rid:
                plan["stays"] = [data["deps"].get(rid, {}).get("label", rid) + " (shared Flatpak runtime)"]
            plan["command"] = ["flatpak", a["pkg"], a.get("scope", "system")]
            return plan
        status, base = data["_status"], data["_base"]
        prov = data["_provides"]
        gone = {a["pkg"]}
        changed = True
        while changed:
            changed = False
            for n, p in status.items():
                if n in gone:
                    continue
                for grp in p["depends"]:
                    def alive(x):
                        if x in status and x not in gone:
                            return True
                        return any(q not in gone for q in prov.get(x, ()))
                    if any(x in gone or (prov.get(x) and prov[x] <= gone) for x in grp) and not any(alive(x) for x in grp):
                        gone.add(n)
                        changed = True
                        break
        blockers = sorted(n for n in gone if n != a["pkg"] and (n in base or status[n]["essential"]
                                                                or status[n]["priority"] == "required"
                                                                or PROTECTED_NAMES.match(n)))
        if blockers:
            plan["ok"] = False
            plan["why"] = ("Other parts of Svareon need it (" + ", ".join(blockers[:4]) +
                           (f" and {len(blockers) - 4} more" if len(blockers) > 4 else "") + "), so it can't be removed here.")
            return plan
        names = {x["pkg"]: x["name"] for x in data["apps"] if x["pkg"]}
        plan["also"] = sorted(names.get(n, n) for n in gone if n != a["pkg"])
        mine = {c[1] for c in a["chains"] if c[1]}
        others = {c[1] for x in data["apps"] if x["id"] != a["id"] for c in x["chains"]}
        plan["stays"] = [data["deps"][d]["label"] for d in sorted(mine & others) if d in data["deps"]]
        plan["command"] = ["deb", a["pkg"]]
        return plan

    def remove_task_meta(self, app_id):
        """The card for removing an app, or an error sentence. Nothing is removed here."""
        plan = self.removal_plan(app_id, fresh=True)
        if not plan["ok"]:
            return None, plan["why"]
        a = plan["app"]
        rows = [{"label": "Remove", "from": "", "to": a["name"]},
                {"label": "Version", "from": "", "to": f"{a['ver'] or a['version']} · {a['source']}"}]
        if plan["also"]:
            rows.append({"label": "Also removes", "from": "", "to": ", ".join(plan["also"][:8])
                         + (f" and {len(plan['also']) - 8} more" if len(plan["also"]) > 8 else "")})
        if plan["stays"]:
            rows.append({"label": "Stays", "from": "", "to": ", ".join(plan["stays"][:6]) + " (other apps use them)"})
        note = ("Your own files for it (settings and documents in your home folder) stay. "
                + ("It needs administrator rights, which Svareon's removal helper has." if plan["command"][0] == "deb"
                   or plan["command"][-1] == "system" else ""))
        card = {"type": "system", "what": "app_remove", "what_words": f"remove {a['name']}", "rows": rows,
                "why": "You pressed Remove on the Apps page.", "note": note.strip()}
        return {"app": a["id"], "name": a["name"], "plan_command": plan["command"], "card": card,
                "also": plan["also"], "stays": plan["stays"]}, ""

    def remove_argv(self, command):
        """The command that removes, from a plan. AIOS_APP_REMOVE replaces the helper in tests."""
        helper = os.environ.get("AIOS_APP_REMOVE") or ""
        if command[0] == "flatpak" and command[2] == "user":
            if helper:
                return f"{shlex.quote(helper)} flatpak-user {shlex.quote(command[1])}"
            return f"flatpak uninstall --user -y --noninteractive {shlex.quote(command[1])}"
        kind = "deb" if command[0] == "deb" else "flatpak"
        if helper:
            return f"{shlex.quote(helper)} {kind} {shlex.quote(command[1])}"
        return f"/usr/bin/pkexec {REMOVE_HELPER} {kind} {shlex.quote(command[1])}"   # v0.8: no sudo; asks for your password

    # ---- what the desk asks for
    def public(self, data=None):
        data = data or self.scan()
        apps = data["apps"]
        you = sum(1 for a in apps if a["by"] == "you")
        return {"apps": [self.shown(a) for a in apps], "users": data["users"], "deps": data["deps"], "kernel": data["kernel"],
                "kernel_version": data["kernel_version"], "base_list": data["base_list"], "packages": data["packages"],
                "checked": data["checked"], "scan_ms": data.get("scan_ms", 0),
                "summary": {"apps": len(apps), "you": you, "system": len(apps) - you}}

    def detail(self, app_id):
        data = self.scan()
        a = next((x for x in data["apps"] if x["id"] == app_id), None)
        if not a:
            return None
        groups = data["_groups"]
        d = self.shown(a)
        paths = []
        pth = a["path"]
        if pth.get("full"):
            st_ = self.stat_words(self.rooted(pth["full"]), groups)
            paths.append({"path": self.display(pth["full"]), "perm": st_["perm"] if st_ else "", "words": st_["words"] if st_ else "",
                          "note": "where it is installed"})
        more = list(pth.get("more", []))
        if a["source"] not in ("Flatpak", "Svareon"):
            if pth.get("bin"):
                bs = self.stat_words(self.p(pth["bin"]), groups)
                if bs:
                    more.append(f"{pth['bin']} · {bs['perm']} · the command that starts it")
            lf = self.list_file(a["pkg"], a["arch"])
            etc = [ln for ln in read_text(lf).splitlines() if ln.startswith("/etc/") and ln.count("/") >= 3] if lf else []
            if etc:
                top = "/".join(etc[0].split("/")[:3])
                es = self.stat_words(self.p(top), groups)
                if es:
                    more.append(f"{top} · {es['perm']} · system settings")
            for rel in (".config/" + a["pkg"], ".local/share/" + a["pkg"]):
                us = self.stat_words(self.h(rel), groups)
                if us:
                    more.append(f"{self.display(self.h(rel))} · {us['perm']} · your settings for it")
        if a["source"] == "Svareon":
            for path, note in ((self.p("/var/lib/aios"), "agent data, only the agent's account"),
                               (self.h(".local/share/aios"), "your tasks, memory and keys")):
                s2 = self.stat_words(path, groups)
                if s2:
                    more.append(f"{self.display(path)} · {s2['perm']} · {note}")
        d["more"] = more[:6]
        d["files"] = pth.get("files", 0)
        if a["source"] == "Svareon" and not a["size"]:
            size, n = self.dir_size(self.p("/opt/aios"))
            d["size"], d["size_h"], d["files"] = size, human(size), n
        d["paths"] = paths
        users = data["users_all"]
        d["runs_as"] = [users[u]["label"] for u in dict.fromkeys(c[0] for c in a["chains"]) if u in users]
        d["uses"] = [data["deps"][c[1]]["label"] for c in a["chains"] if c[1] in data["deps"]]
        d["uses"] = list(dict.fromkeys(d["uses"]))
        d["kernel_parts"] = list(dict.fromkeys(KERNEL[c[2]]["label"] for c in a["chains"]))
        d["note"] = ("Runs in a sandbox with its own runtime, so it cannot read your files unless you allow it."
                     if a["source"] == "Flatpak" else
                     "The desk runs as you; the AI service's commands run in a sandbox." if a["source"] == "Svareon" else
                     "Uses the shared system libraries, which update with Ubuntu security fixes.")
        plan = self.removal_plan(app_id) if a["removable"] else {"ok": False, "why": a["why_not"], "also": [], "stays": []}
        d["remove"] = {"ok": plan["ok"], "why": plan["why"], "also": plan.get("also", []), "stays": plan.get("stays", [])}
        return d

    def open_argv(self, app_id):
        a = next((x for x in self.scan()["apps"] if x["id"] == app_id), None)
        if not a:
            return None, "That app isn't installed (any more)."
        if a["source"] == "Flatpak":
            return ["flatpak", "run", a["pkg"]], a["name"]
        if not a["exec"]:
            return None, f"{a['name']} has no window to open; it is used from the terminal."
        try:
            argv = shlex.split(a["exec"])
        except ValueError:
            return None, f"{a['name']} can't be opened: its start command can't be read."
        argv = [x for x in argv if not re.fullmatch(r"%[fFuUdDnNickvm]", x)]
        argv = [x.replace("%%", "%") for x in argv]
        if not argv:
            return None, f"{a['name']} can't be opened: it has no start command."
        if a["terminal"]:
            argv = ["foot", "-e"] + argv
        return argv, a["name"]

    # ---- AI models
    def models(self, installed=None, runtime=None, voice=None, cloud=None, perm=None, model_dirs=None):
        """Each model the AI service can use, what it runs as and what it may do (from the permission map)."""
        perm = perm or {}
        runtime = runtime or {}
        if installed is None:
            installed = []
            for dd in model_dirs or []:
                for n in sorted(os.listdir(dd)) if os.path.isdir(dd) else []:
                    if n.endswith(".gguf"):
                        pth = os.path.join(dd, n)
                        installed.append({"path": pth, "name": re.sub(r"\.gguf$", "", n).replace("_", " "), "file": n,
                                          "size": os.path.getsize(pth), "kind": "embed" if "embed" in n.lower() or
                                          "minilm" in n.lower() else "chat", "in_use": False, "drafting": False,
                                          "removable": True})
        voice = voice or []
        groups = self.read_groups()
        always = [g for g in perm.get("grants", []) if g.get("level") == "always"]
        sys_models = perm.get("system_models", "")
        user_models = perm.get("models_dir", "")
        each = set(perm.get("each_time", []))

        def grant_words(prefix):
            sc = sorted({self.tilde(str(g.get("scope", ""))) for g in always if str(g.get("kind", "")).startswith(prefix)})
            return sc

        files_ok = grant_words("file.read")
        web_ok = grant_words("web.")
        tool_may = [
            ["Read your files", ("Folders you allowed always: " + ", ".join(files_ok[:3]) + "; others ask first")
             if files_ok else "Asks first, for each folder or file", "ok" if files_ok else "ask"],
            ["Internet", "Web search and pages you allowed always" if web_ok else "Asks first (web search and pages)",
             "ok" if web_ok else "ask"],
            ["Run commands", ("In the sandbox, asks each time" if perm.get("sandbox", True)
                              else "Asks each time; the sandbox is off in Settings") if "command.run" in each else
             "In the sandbox, asks first", "ask"],
            ["Send mail or messages", "Asks each time" if "mail.send" in each else "Asks first", "ask"],
            ["Change settings", ("Volume and brightness without asking; the rest asks each time" if perm.get("allow_minor")
                                 else "Asks each time") if "system.change" in each else "Asks first", "ask"],
            ["Model files and its own keys", "Never: protected places are not offered", "no"],
            ["Admin (sudo)", "Never", "no"]]
        none_may = [["Read your files", "No", "no"], ["Internet", "No", "no"], ["Run commands", "No", "no"],
                    ["Send mail or messages", "No", "no"], ["Change settings", "No", "no"], ["Admin (sudo)", "Never", "no"]]
        llama_dir = perm.get("llama_dir") or self.p("/opt/aios/llama")
        deps = {
            "llama": {"id": "llama", "label": "llama.cpp", "pkg": "Svareon llama.cpp (built for this computer)",
                      "path": self.display(llama_dir), "note": "Runs local models on the processor, no graphics card needed.",
                      "kernel": ["mem", "fs"]},
            "whisper": {"id": "whisper", "label": "whisper.cpp", "pkg": "Svareon voice add-on",
                        "path": self.display(self.p("/opt/aios/whisper")), "note": "Turns speech into text on this computer.",
                        "kernel": ["mem", "snd"]},
            "https": {"id": "https", "label": "HTTPS (OpenSSL)", "pkg": "Python ssl, libssl3",
                      "path": "/usr/lib/python3/ssl", "note": "Sends requests to the cloud service, encrypted.",
                      "kernel": ["net"]},
        }
        out = []
        for m in installed:
            pth = m["path"]
            st_ = self.stat_words(pth, groups)
            lic = m.get("licence") or ("Apache-2.0" if re.search(r"qwen|minilm", m["file"], re.I) else "")
            q = re.search(r"(Q\d)_", m["file"], re.I)
            bits = (q.group(1)[1:] + "-bit") if q else ""
            role, chains, may, note = "", [], tool_may, ""
            if m.get("kind") == "embed":
                role, may = "meaning search", [["Read your files", "No: it only turns text into numbers", "no"]] + none_may[1:]
                chains = [["agent", "llama", "mem", 1]]
                note = "Turns text into numbers for meaning search in memory and skills. It has no tools."
            elif m.get("drafting") or (re.search(r"0\.8b", m["file"], re.I) and runtime.get("draft")):
                role, may = "draft", none_may
                chains = [["agent", "llama", "mem", 1]]
                note = ("Guesses the next few words so the main model answers faster. It has no tools, so it cannot "
                        "act on its own.")
            else:
                role = "main" if m.get("in_use") else "chat"
                chains = [["agent", "llama", "mem", 3 if m.get("in_use") else 2], ["agent", "llama", "fs", 1]]
                note = ("The main model. It plans and answers. Everything it does goes in the action log, and Stop "
                        "freezes it." if m.get("in_use") else
                        "A chat model you can switch to in Models. It would get the same permissions as the main model.")
            came = bool(sys_models) and pth.startswith(sys_models.rstrip("/") + "/")
            out.append({"id": "model:" + m["file"], "model": True, "name": m["name"] + (f" ({role})" if role in ("main", "draft") else ""),
                        "role": role, "ver": " · ".join(x for x in (bits, lic) if x) or "GGUF",
                        "version": m["file"], "source": "On this PC", "by": "system" if came else "you",
                        "by_words": "Came with Svareon" if came else "You added", "system": came,
                        "size": m["size"], "size_h": human(m["size"]), "date": day_words(st_["mtime"]) if st_ else "",
                        "chains": chains, "may": may, "note": note,
                        "sub": {"main": "tools ask first", "chat": "tools ask first", "draft": "drafts words only",
                                "meaning search": "no tools"}.get(role, ""),
                        "path": {"full": self.display(pth), "short": "…/" + re.sub(r"\.gguf$", "", m["file"])[:22],
                                 "perm": st_["perm"] if st_ else "", "words": st_["words"] if st_ else "", "files": 1},
                        "file_rule": ("read-only to the agent" + (", only an admin can change it" if st_ and st_["owner"] == "root"
                                                                 else ", its file tools never open it")),
                        "removable": False, "why_not": "Remove models in Models.", "can_open": False,
                        "user_dir": bool(user_models) and pth.startswith(user_models.rstrip("/") + "/")})
        for v in voice:
            st_ = self.stat_words(v["path"], groups)
            out.append({"id": "model:" + v["file"], "model": True, "name": v["name"] + (" (voice)" if v.get("in_use") else ""),
                        "role": "voice", "ver": " · ".join(x for x in ("Whisper", v.get("licence", "")) if x),
                        "version": v["file"], "source": "On this PC", "by": "you" if v.get("removable", True) else "system",
                        "by_words": "You added" if v.get("removable", True) else "Came with Svareon",
                        "system": not v.get("removable", True), "size": v["size"], "size_h": human(v["size"]),
                        "date": day_words(st_["mtime"]) if st_ else "",
                        "chains": [["agent", "whisper", "mem", 1], ["agent", "whisper", "snd", 1]],
                        "may": [["Microphone", "Only while you hold Talk", "ask"]] + none_may[:3] + [none_may[-1]],
                        "note": "Turns your voice into text on this computer. Nothing you say leaves the computer.",
                        "sub": "mic while you hold Talk",
                        "path": {"full": self.display(v["path"]), "short": "…/" + v["file"][:22], "perm": st_["perm"] if st_ else "",
                                 "words": st_["words"] if st_ else "", "files": 1},
                        "file_rule": "read-only to the agent, its file tools never open it",
                        "removable": False, "why_not": "Remove voice models in Settings, AI vision and voice.", "can_open": False})
        for pv in (cloud or {}).get("providers", []):
            if not pv.get("has_key"):
                continue
            keyfile = perm.get("keys_path") or self.h(".local/share/aios/keys.json")
            st_ = self.stat_words(keyfile, groups)
            active = (cloud or {}).get("active") == pv["id"]
            out.append({"id": "cloud:" + pv["id"], "model": True, "name": pv["name"].split(" (")[0] + " (cloud)",
                        "role": "cloud", "ver": pv.get("model") or "Your own key", "version": pv.get("model") or "",
                        "source": "Cloud", "by": "you", "by_words": "You added", "system": False, "size": 0,
                        "size_h": "key only", "date": day_words(st_["mtime"]) if st_ else "",
                        "chains": [["agent", "https", "net", 2]],
                        "may": [["Sends out", ("Your request and any file you attach, after you OK it"
                                               if (cloud or {}).get("ask_files", True) else "Your request and attached files"), "ask"]]
                        + tool_may[:5] + [tool_may[-1]],
                        "note": ("In use now. " if active else "Used only when you pick cloud mode. ")
                        + "Its key is in your home folder and only your account can read it.",
                        "sub": "sends requests out",
                        "path": {"full": self.display(keyfile), "short": self.display(keyfile)[-24:], "perm": st_["perm"] if st_ else "",
                                 "words": st_["words"] if st_ else "", "files": 1},
                        "file_rule": "only your account can read the key",
                        "removable": False, "why_not": "Remove the key in Settings, Cloud.", "can_open": False})
        rank = {"main": 0, "chat": 1, "draft": 2, "meaning search": 3, "voice": 4, "cloud": 5}
        out.sort(key=lambda m: (rank.get(m["role"], 9), m["name"].lower()))
        acc = self.accounts(groups)
        used = {k for m in out for k in (c[1] for c in m["chains"])}
        kern = {k: dict(KERNEL[k], id=k, in_groups=[g for g in KERNEL[k]["groups"] if g in acc["me"]["groups"]])
                for k in KERNEL_ORDER}
        you = sum(1 for m in out if m["by"] == "you")
        return {"models": out, "users": {"agent": acc["agent"]}, "deps": {k: v for k, v in deps.items() if k in used},
                "kernel": kern, "kernel_version": self.kernel_version(),
                "summary": {"models": len(out), "you": you, "system": len(out) - you}, "checked": int(time.time())}

    # ---- export (SBOM)
    def export(self, folder, version="", models=None, name=None):
        """A CycloneDX 1.5 list of everything installed, written to `folder`. Returns the path."""
        data = self.scan(fresh=True)
        os_id = "ubuntu"
        osr = parse_ini("[x]\n" + read_text(self.p("/etc/os-release"))).get("x", {})
        os_id = (osr.get("ID") or os_id).strip('"')
        listed = {a["pkg"]: a for a in data["apps"] if a["pkg"] and a["source"] != "Flatpak"}
        comps = []
        for n, p in sorted(data["_status"].items()):
            a = listed.get(n)
            by = ("Svareon" if n in data["_base"] else "dependency" if n in data["_auto"] else "you") \
                if data["base_list"]["found"] else (a["by"] if a else ("dependency" if n in data["_auto"] else "unknown"))
            ver = p["version"]
            purl = f"pkg:deb/{os_id}/{n}@{ver.replace(':', '%3A')}" + (f"?arch={p['arch']}" if p["arch"] else "")
            comps.append({"type": "application" if a else "library", "bom-ref": purl, "name": n, "version": ver,
                          "purl": purl, "description": p["summary"][:200],
                          "properties": [{"name": "aios:source", "value": a["source"] if a else "apt"},
                                         {"name": "aios:installed-by", "value": by},
                                         {"name": "aios:installed-size", "value": str(p["size"])}]})
        for a in data["apps"]:
            if a["source"] == "Flatpak":
                comps.append({"type": "application", "bom-ref": a["id"], "name": a["pkg"], "version": a["version"],
                              "description": a["name"],
                              "properties": [{"name": "aios:source", "value": "Flatpak"},
                                             {"name": "aios:installed-by", "value": "Svareon" if a["system"] else "you"},
                                             {"name": "aios:flatpak-runtime", "value": a["flatpak"]["runtime"]}]})
        for m in models or []:
            comps.append({"type": "machine-learning-model", "bom-ref": m["id"], "name": m["version"] or m["name"],
                          "version": m.get("ver", ""), "description": m["name"],
                          "properties": [{"name": "aios:source", "value": m["source"]},
                                         {"name": "aios:installed-by", "value": "Svareon" if m["system"] else "you"}]})
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        bom = {"bomFormat": "CycloneDX", "specVersion": "1.5", "serialNumber": "urn:uuid:" + str(uuid.uuid4()), "version": 1,
               "metadata": {"timestamp": stamp,
                            "tools": {"components": [{"type": "application", "name": "Svareon Apps inventory",
                                                      "version": version}]},
                            "component": {"type": "operating-system", "name": "Svareon", "version": version,
                                          "bom-ref": "agent-os",
                                          "description": (osr.get("PRETTY_NAME") or "").strip('"')}},
               "components": comps}
        os.makedirs(folder, exist_ok=True)
        fname = name or time.strftime("svareon-apps-%Y-%m-%d-%H%M%S.cdx.json")
        path = os.path.join(folder, fname)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(bom, f, indent=1)
        os.replace(tmp, path)
        return path, len(comps)


def service_models(svc, consts):
    """Plain data for Inventory.models() from the running service (its library, runtime, voice, cloud and grants).
    consts: ALWAYS_OK, EACH_TIME, models_dir, system_models, keys_path, llama_dir from aiosd."""
    installed = svc.library.installed()
    try:
        runtime = svc.runtime.info()
    except Exception:  # noqa: BLE001
        runtime = {}
    voice = []
    try:
        if getattr(svc, "voice", None) is not None and hasattr(svc.voice, "installed"):
            voice = svc.voice.installed()
    except Exception:  # noqa: BLE001
        voice = []
    try:
        cloud = svc.cloud_state()
    except Exception:  # noqa: BLE001
        cloud = {}
    try:
        grants = [{"kind": g["kind"], "scope": g["scope"], "level": g["level"]} for g in svc.broker.active()]
    except Exception:  # noqa: BLE001
        grants = []
    st = svc.store.setting
    perm = {"always_ok": list(consts.get("always_ok", [])), "each_time": list(consts.get("each_time", [])),
            "grants": grants, "sandbox": bool(st("sandbox", True)), "allow_minor": bool(st("allow_minor_system", False)),
            "models_dir": consts.get("models_dir", ""), "system_models": consts.get("system_models", ""),
            "keys_path": consts.get("keys_path", ""), "llama_dir": consts.get("llama_dir", "")}
    return {"installed": installed, "runtime": runtime, "voice": voice, "cloud": cloud, "perm": perm}


def run_remove(agent, task, inv):
    """The removal task: the card first, then (only after your OK) the removal itself."""
    svc = agent.svc
    meta = task.meta
    name = meta.get("name", "the app")
    card = meta.get("card") or {}
    preview = "\n".join(f"{r['label']}: {r['to']}" for r in card.get("rows", []))
    task.step(f"Asking to remove {name}")
    if not svc.broker.ask(task, "system.change", f"remove {name}", "You asked to remove this app.", preview=preview,
                          by_user=True, extra={"options": ["once", "deny"], "card": card}):
        task.output = f"{name} was left as it was."
        return agent.finish(task, "done")
    # The records may have changed while the card waited: check again before anything happens.
    plan = inv.removal_plan(meta.get("app", ""), fresh=True)
    if not plan["ok"]:
        task.output = f"Not removed: {plan['why']}"
        return agent.finish(task, "done")
    if svc.safety.frozen:
        task.output = "Not removed: Svareon is stopped (Stop all)."
        return agent.finish(task, "done")
    task.status = "running"
    cmd = inv.remove_argv(plan["command"])
    out = agent.exec(task, cmd, timeout=1800)
    ok = out.rstrip().endswith("(exit code 0)")
    inv.invalidate()
    try:
        svc.actions.add(task, "app.remove", f"{'Removed' if ok else 'Tried to remove'} {name}"[:300], out[-1500:],
                        asked=True, how="you (on the card)")
    except Exception:  # noqa: BLE001
        pass
    if ok:
        task.output = f"{name} is removed.\n\n" + out[-3000:]
    else:
        import failplain        # v0.8 idea 4: the reason first, the raw output under Details
        task.output = failplain.failed_card(out, f"Removing {name}").replace(f"Removing {name} didn't finish.",
                                                                            f"{name} wasn't removed.", 1)

    return agent.finish(task, "done" if ok else "failed")


def catalogue(svc, inv, curated=None):
    """GET /api/apps/catalogue: the curated apps the service knows (aiosd APPS, the v0.4 Apps page's list) with whether
    each is on this computer, can be installed from Flathub, or is being installed. Installing goes through
    POST /api/launch, which starts a task that waits for your OK on the Desk. curated: aiosd's APPS (for the Flatpak ids)."""
    try:
        base = svc.apps()
    except Exception:  # noqa: BLE001
        base = []
    try:
        have = {a["id"] for a in inv.scan()["apps"]}
    except Exception:  # noqa: BLE001
        have = set()
    flat = {a["id"]: a.get("flatpak", "") for a in (curated or []) if isinstance(a, dict) and a.get("id")}
    busy = {}
    try:
        with svc.lock:
            tasks = list(svc.tasks.values())
        for t in tasks:
            if t.kind == "install" and t.status in ("queued", "thinking", "needs_you", "running"):
                busy[t.meta.get("app", "")] = {"task": t.id, "status": t.status}
    except Exception:  # noqa: BLE001
        pass
    out = []
    for a in base:
        ref = flat.get(a["id"], "")
        installed = bool(a.get("installed")) or (bool(ref) and "flatpak:" + ref in have)
        b = busy.get(a["name"])
        out.append({"id": a["id"], "name": a["name"], "detail": a.get("detail", ""), "installed": installed,
                    "can_install": bool(a.get("can_install")) and not installed, "flatpak": ref,
                    "source": "Flathub" if ref else "Comes with Svareon",
                    "inv_id": ("flatpak:" + ref) if ref and "flatpak:" + ref in have else "",
                    "installing": (b or {}).get("status", ""), "task": (b or {}).get("task", "")})
    missing = [a for a in out if not a["installed"]]
    return {"apps": out, "not_installed": len(missing), "can_install": sum(1 for a in missing if a["can_install"]),
            "note": "Installs come from Flathub and run sandboxed. Each one waits for your OK on the Desk first."}


_SHARED = None
_SHARED_LOCK = threading.Lock()


def shared():
    """The service's one Inventory (record roots from the environment)."""
    global _SHARED
    with _SHARED_LOCK:
        if _SHARED is None:
            _SHARED = Inventory()
        return _SHARED


def handle(svc, method, path, body, consts):
    """The /api/apps routes. Returns (code, answer), or None when the path isn't one of them.
    body: a function that reads the request's JSON body. consts: see service_models(), plus home and version."""
    import urllib.parse
    path = urllib.parse.unquote(path)
    if not (path == "/api/apps" or path.startswith("/api/apps/")):
        return None
    inv = shared()
    if method in ("POST", "DELETE"):
        try:
            body()          # read what was sent, even when nothing in it is needed
        except Exception:  # noqa: BLE001
            pass
    if path == "/api/apps" and method == "GET":
        return 200, inv.public()
    if path == "/api/apps/models" and method == "GET":
        return 200, inv.models(**service_models(svc, consts))
    if path == "/api/apps/catalogue" and method == "GET":
        return 200, catalogue(svc, inv, consts.get("apps"))
    if path == "/api/apps/export" and method == "POST":
        home = consts.get("home") or os.path.expanduser("~")
        try:
            models = inv.models(**service_models(svc, consts))["models"]
        except Exception:  # noqa: BLE001
            models = []
        out, n = inv.export(os.path.join(home, "Documents"), consts.get("version", ""), models)
        shown = "~" + out[len(home):] if out.startswith(home.rstrip("/") + "/") else out
        try:
            svc.store.log("", "apps.export", shown, f"{n} parts, CycloneDX 1.5")
        except Exception:  # noqa: BLE001
            pass
        return 200, {"ok": True, "path": out, "shown": shown, "components": n, "format": "CycloneDX 1.5 JSON"}
    m = re.match(r"^/api/apps/([a-z]+:[A-Za-z0-9._+:-]{1,200}?)(/open|/remove)?$", path)
    if not m:
        return 404, {"error": "not found"}
    app_id, act = m.group(1), m.group(2) or ""
    if not act and method == "GET":
        d = inv.detail(app_id)
        return (200, d) if d else (404, {"error": "That app isn't installed (any more)."})
    if act == "/open" and method == "POST":
        argv, name = inv.open_argv(app_id)
        if not argv:
            return 400, {"error": name}
        try:
            svc.start_app({"id": re.sub(r"[^A-Za-z0-9._-]", "_", app_id), "name": name}, argv, "opened by you (Apps)")
        except (ValueError, OSError) as e:
            return 400, {"error": str(e)}
        return 200, {"opened": app_id, "name": name}
    if act == "/remove" and method == "POST":
        meta, why = inv.remove_task_meta(app_id)
        if not meta:
            return 403, {"error": why, "refused": True}
        if getattr(svc, "safety", None) is not None and svc.safety.frozen:
            return 409, {"error": "Svareon is stopped. Press Resume all first."}
        t = svc.new_task(f"Remove {meta['name']}", "app_remove", meta)
        return 200, {"task": t.id, "asks_first": True, "card": meta["card"]}
    return 405, {"error": "not allowed"}
