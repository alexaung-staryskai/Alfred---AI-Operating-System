"""Command rules: which commands the AI's run_command tool may run without a card, which ask first, and which never run.

Every command still runs in the command sandbox (aiosd/sandbox.py). These rules only decide whether you are asked
first. They are yours alone: the AI has no tool that changes them, the file lives in the AI's own data folder (which
the sandbox hides and the file tools refuse), and the service's API changes them only with the desk's key.

States: "allow" (Allowed, runs without the card), "ask" (Asks first, the card as always), "block" (Blocked, never run).

A command line is split on |, ||, &&, ; (and, for blocking only, on & ( ) { } ` $( and new lines too, so a blocked
word can't hide in a subshell). Each part's first word decides, after leading VAR=value settings, a path
(/usr/bin/ping -> ping) and quotes are taken off. Wrappers (env, nice, timeout, xargs ...) count as their own word,
and the command they start counts too. A shell's -c '...' text is looked into for blocked words.

  * any word blocked -> blocked
  * every word allowed, and the line is plain (no $, backticks, < > redirects, backslashes, new lines or a background
    &), and the call asks for no writable folders and no network (or it is a read-only network check) -> runs without
    the card
  * otherwise -> the card, exactly as before

A per-command rule beats its group. "Allow once" (from the Safety page) is a pass for one exact command line, good
for 30 minutes and used up by the next identical run_command.

The rules are kept as JSON in <data>/command-rules.json, written atomically. Only differences from the defaults are
stored, so a later Agent-OS with better defaults still applies them where you made no choice.

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import re
import tempfile
import threading
import time

STATES = ("allow", "ask", "block")
STATE_WORDS = {"allow": "Allowed", "ask": "Asks first", "block": "Blocked"}
WORD_RE = re.compile(r"^[A-Za-z0-9._+-]{1,40}$")
ONCE_SECONDS = 30 * 60
# v0.6: words that are always blocked for the AI, whatever the rules say (admin rights can't work in its sandbox anyway).
LOCKED = {"sudo", "su", "pkexec", "doas"}
EXACT_MAX = 2000
FILE_NAME = "command-rules.json"

# Read-only looks that some words only are with these verbs (the same lists as aiosd's READ_ONLY_SUB); with any other
# verb the word belongs to the Admin group, or Power for the power verbs.
LOOK_VERBS = {"systemctl": ("status", "list-units", "is-active", "is-enabled", "list-timers", "show"),
              "apt": ("list", "show", "policy", "search"), "flatpak": ("list", "info", "search"),
              "snap": ("list", "info", "find"), "dpkg": ("-l", "-L", "-s", "--list", "--listfiles", "--status")}
POWER_VERBS = {"systemctl": ("poweroff", "reboot", "halt", "suspend", "hibernate", "hybrid-sleep", "kexec", "rescue",
                             "emergency"),
               "loginctl": ("poweroff", "reboot", "halt", "suspend", "hibernate")}
# Words that start another command: they count, and so does the command after them.
WRAPPERS = {"env", "nice", "nohup", "timeout", "stdbuf", "ionice", "setsid", "time", "xargs", "command", "exec",
            "chrt", "taskset", "unbuffer", "watch", "flock", "sudo", "doas", "pkexec", "su", "busybox"}
SHELLS = {"bash", "sh", "dash", "zsh", "fish", "ksh", "busybox"}

GROUPS = [
    {"id": "look", "name": "Look at the system and files",
     "about": "Commands that only read: list files, show a file, disk space, running programs, the system log.",
     "default": "ask",
     "commands": ["ls", "cat", "head", "tail", "grep", "wc", "sort", "uniq", "cut", "tr", "column", "echo", "find", "tree",
                  "stat", "file", "which", "df", "du", "free", "uname", "uptime", "whoami", "id", "hostname", "lsblk",
                  "lscpu", "lsusb", "lspci", "date", "ps", "top", "pgrep", "journalctl", "dmesg", "printenv", "nproc",
                  "findmnt", "lsof", "timedatectl", "hostnamectl", "sensors", "vmstat", "iostat", "md5sum", "sha256sum",
                  "sleep", "wpctl"],
     "notes": {"wpctl": "sound devices: status only", "sleep": "a minute at most"}},
    {"id": "network", "name": "Network checks",
     "about": "Check the connection: addresses, ping, name lookups. A lookup can carry words out in the name it asks "
              "for, so these ask first unless you choose otherwise.",
     "default": "ask",
     "commands": ["ping", "ip", "ss", "nmcli", "resolvectl", "tracepath", "traceroute", "dig", "host", "nslookup"],
     "notes": {}},
    {"id": "files", "name": "Change files and folders",
     "about": "Copy, move, make, delete, pack and unpack. In the sandbox they only reach folders you mark as writable "
              "on the card.",
     "default": "ask",
     "commands": ["cp", "mv", "mkdir", "touch", "rm", "rmdir", "ln", "chmod", "tar", "zip", "unzip", "gzip", "gunzip",
                  "xz", "unxz", "bzip2", "bunzip2", "zstd", "7z", "sed", "tee", "truncate", "rsync", "rename", "split",
                  "patch", "install"],
     "notes": {}},
    {"id": "programs", "name": "Programs and scripts",
     "about": "Run code: Python, shell scripts, build tools, git. A program can do anything the sandbox lets it, so "
              "allowing one is like allowing every command it might start.",
     "default": "ask",
     "commands": ["python3", "python", "bash", "sh", "dash", "zsh", "node", "npm", "npx", "make", "cmake", "gcc", "g++",
                  "cc", "git", "perl", "ruby", "php", "lua", "java", "go", "cargo", "rustc", "pip", "pip3", "awk",
                  "gawk", "env", "xargs", "nice", "nohup", "timeout", "stdbuf", "ionice", "setsid", "time", "watch"],
     "notes": {"env": "also checks the command it starts", "xargs": "also checks the command it starts",
               "timeout": "also checks the command it starts", "nice": "also checks the command it starts"}},
    {"id": "web", "name": "Downloads and web",
     "about": "Fetch files and pages, or reach other computers. They need the network, which the card shows.",
     "default": "ask",
     "commands": ["curl", "wget", "aria2c", "ssh", "scp", "sftp", "ftp", "nc", "ncat", "netcat", "telnet", "lynx", "w3m"],
     "notes": {}},
    {"id": "admin", "name": "Admin and system changes",
     "about": "Admin rights, installs, services and accounts. They can't work in the sandbox (it has no admin rights), "
              "so they are blocked. Install apps from the Apps page instead.",
     "default": "block",
     "commands": ["sudo", "su", "pkexec", "doas", "systemctl", "apt", "apt-get", "dpkg", "snap", "flatpak", "mount",
                  "umount", "chown", "chgrp", "useradd", "userdel", "usermod", "passwd", "visudo", "modprobe", "insmod",
                  "rmmod", "sysctl", "ufw", "iptables", "nft", "service", "update-grub", "grub-install"],
     "notes": {"systemctl": "status and lists count as looking", "apt": "list, show and search count as looking",
               "flatpak": "list, info and search count as looking", "snap": "list, info and find count as looking",
               "dpkg": "-l and -L count as looking"}},
    {"id": "disks", "name": "Disks",
     "about": "Erase, format or partition disks. One wrong word loses everything on a disk, so they are blocked. "
              "Use the Storage settings instead.",
     "default": "block",
     "commands": ["dd", "mkfs", "fdisk", "cfdisk", "sfdisk", "gdisk", "sgdisk", "parted", "wipefs", "mkswap", "shred",
                  "blkdiscard"],
     "notes": {"mkfs": "and mkfs.ext4, mkfs.vfat and the rest"}},
    {"id": "power", "name": "Power",
     "about": "Shut down or restart the computer. Agent-OS has its own power menu, which asks before tasks stop.",
     "default": "block",
     "commands": ["shutdown", "reboot", "poweroff", "halt", "init", "telinit"],
     "notes": {}},
    {"id": "other", "name": "Everything else",
     "about": "Any command not listed above.",
     "default": "ask", "commands": [], "notes": {}},
]
GROUP_BY_ID = {g["id"]: g for g in GROUPS}
WORD_GROUP = {}
for _g in GROUPS:
    for _w in _g["commands"]:
        WORD_GROUP.setdefault(_w, _g["id"])
# A plain line: nothing that can hide a second command or send output somewhere else.
UNPLAIN = re.compile(r"[$`<>\\\n\r]|(?<![&])&(?![&])")
SPLIT = re.compile(r"\|\||&&|[|;]")
SPLIT_WIDE = re.compile(r"\|\||&&|\$\(|[|;&\n\r(){}`]")


def norm_word(w):
    """The rule word for a command's first word: no quotes, no leading backslash, no path, mkfs.* -> mkfs."""
    w = (w or "").strip().strip("'\"").lstrip("\\")
    if "/" in w:
        w = w.rstrip("/").rsplit("/", 1)[-1]
    if w.startswith("mkfs."):
        w = "mkfs"
    return w


def _shell_split(part):
    """Words of one part, quotes kept together (a light shlex that never fails)."""
    out, cur, q = [], "", ""
    for ch in part:
        if q:
            if ch == q:
                q = ""
            else:
                cur += ch
        elif ch in "'\"":
            q = ch
        elif ch.isspace():
            if cur:
                out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


def _skip_wrapper_args(w, rest):
    """Index in rest of the command a wrapper starts (best effort), or None."""
    i = 0
    takes_value = {"timeout": ("-s", "--signal", "-k", "--kill-after"), "nice": ("-n", "--adjustment"),
                   "ionice": ("-c", "-n", "-p"), "xargs": ("-I", "-n", "-L", "-P", "-d", "-a", "-E", "-s"),
                   "stdbuf": ("-i", "-o", "-e"), "chrt": ("-p",), "taskset": ("-p",), "flock": ("-w", "-E"),
                   "watch": ("-n", "--interval", "-d"), "sudo": ("-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U"),
                   "su": ("-c", "-s", "-g", "-G"), "env": ("-u", "-C", "-S")}.get(w, ())
    while i < len(rest):
        a = rest[i]
        if w == "env" and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", a):
            i += 1
            continue
        if a.startswith("-"):
            i += 2 if a in takes_value else 1
            continue
        if w in ("timeout", "chrt", "taskset", "flock") and (re.match(r"^[\d.]+[smhd]?$", a) or w != "timeout" and i == 0):
            i += 1          # timeout's duration, chrt's priority, taskset's mask, flock's lock file
            continue
        return i
    return None


def _parts(cmd, wide=False):
    return [p for p in (SPLIT_WIDE if wide else SPLIT).split(cmd or "") if p.strip()]


def words_of(cmd, wide=False, _depth=0):
    """[(word, args)] for each command in the line, wrappers and the commands they start included."""
    out = []
    for part in _parts(cmd, wide):
        ws = _shell_split(part.strip())
        while ws and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", ws[0]):
            ws = ws[1:]                     # FOO=1 cmd
        while ws:
            w, rest = norm_word(ws[0]), ws[1:]
            if not w:
                break
            out.append((w, rest))
            if w in SHELLS and _depth < 3:
                # bash -c 'text': look into the text for blocked words too
                for i, a in enumerate(rest):
                    if a == "-c" or (a.startswith("-") and not a.startswith("--") and "c" in a[1:]):
                        if i + 1 < len(rest):
                            out += words_of(rest[i + 1], wide=True, _depth=_depth + 1)
                        break
            if w == "find":
                for i, a in enumerate(rest):
                    if a in ("-exec", "-execdir", "-ok", "-okdir") and i + 1 < len(rest):
                        out.append((norm_word(rest[i + 1]), rest[i + 2:]))
            if w not in WRAPPERS:
                break
            j = _skip_wrapper_args(w, rest)
            if j is None:
                break
            ws = rest[j:]
    return out


def group_of(word, args=()):
    """The group a command belongs to, its verb taken into account (systemctl status looks, systemctl stop changes)."""
    verb = next((a for a in args if not a.startswith("-")), "") if word != "dpkg" else (args[0] if args else "")
    if word in POWER_VERBS and verb in POWER_VERBS[word]:
        return "power"
    if word in LOOK_VERBS:
        return "look" if verb in LOOK_VERBS[word] else "admin"
    return WORD_GROUP.get(word, "other")


def exact_refused(cmd):
    """True when an exact line can't be always allowed: it uses a word that is always blocked."""
    return any(w in LOCKED for w, _ in words_of(cmd, wide=True))


def data_path(data_dir):
    return os.path.join(data_dir, FILE_NAME)


class CommandRules:
    def __init__(self, path, clock=time.time):
        self.path = path
        self.clock = clock
        self.lock = threading.RLock()
        self.groups = {}            # group id -> state, only where it differs from the default
        self.commands = {}          # word -> state
        self.passes = {}            # exact command line -> expiry time (Allow once)
        self.exact = {}             # v0.6: exact command line -> {"state": "allow", "at": time, "from": words} (Always allow)
        self._mtime = None
        self.load_error = ""
        self.load()

    # ---- the file
    def load(self):
        with self.lock:
            try:
                st = os.stat(self.path)
            except OSError:
                self.groups, self.commands, self.exact, self._mtime = {}, {}, {}, None
                return
            if self._mtime == st.st_mtime_ns:
                return
            try:
                with open(self.path, encoding="utf-8") as f:
                    d = json.load(f)
                g = {k: v for k, v in (d.get("groups") or {}).items() if k in GROUP_BY_ID and v in STATES}
                c = {k: v for k, v in (d.get("commands") or {}).items() if WORD_RE.match(str(k)) and v in STATES
                     and not (k in LOCKED and v != "block")}
                e = {}
                for k, v in (d.get("exact") or {}).items():
                    if isinstance(v, dict) and v.get("state") == "allow" and isinstance(k, str) and 0 < len(k) <= EXACT_MAX \
                            and not exact_refused(k):
                        e[k] = {"state": "allow", "at": float(v.get("at") or 0), "from": str(v.get("from") or "")[:80]}
                self.groups, self.commands, self.exact, self.load_error = g, c, e, ""
            except (OSError, ValueError, AttributeError) as e:
                # A damaged file: the defaults hold (nothing is newly allowed), and the reason is shown.
                self.groups, self.commands, self.exact = {}, {}, {}
                self.load_error = f"The command rules file couldn't be read ({type(e).__name__}), so the defaults are in use."
            self._mtime = st.st_mtime_ns

    def save(self):
        with self.lock:
            d = {"version": 2, "groups": dict(sorted(self.groups.items())), "commands": dict(sorted(self.commands.items())),
                 "exact": dict(sorted(self.exact.items()))}
            folder = os.path.dirname(self.path) or "."
            os.makedirs(folder, mode=0o700, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".command-rules.", dir=folder)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(d, f, indent=1)
                    f.flush()
                    os.fsync(f.fileno())
                os.chmod(tmp, 0o600)
                os.replace(tmp, self.path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            try:
                self._mtime = os.stat(self.path).st_mtime_ns
            except OSError:
                self._mtime = None

    # ---- reading the rules
    def group_state(self, gid):
        self.load()
        return self.groups.get(gid, GROUP_BY_ID[gid]["default"])

    def word_state(self, word, args=()):
        """(state, group id, from_command_rule)"""
        self.load()
        gid = group_of(word, args)
        if word in self.commands:
            return self.commands[word], gid, True
        return self.group_state(gid), gid, False

    def decide(self, cmd, writable=False, network=False, net_look=False):
        """{"verdict": "block"|"allow"|"ask", "word", "group", "group_name", "why"}.
        net_look: the line is a read-only check that looks at the network (it runs boxed, read-only, real network)."""
        cmd = (cmd or "").strip()
        self.load()
        if cmd in self.exact and not exact_refused(cmd):
            # Your Always allow for this exact line (v0.6): the words in it don't ask or block, the box still holds.
            plain = words_of(cmd)
            first = plain[0] if plain else ("", ())
            base = {"word": first[0], "group": group_of(*first) if first[0] else "other", "exact": True}
            base["group_name"] = GROUP_BY_ID[base["group"]]["name"]
            if writable:
                return {**base, "verdict": "ask", "why": "it asks to change folders"}
            if network and not net_look:
                return {**base, "verdict": "ask", "why": "it asks for the network"}
            return {**base, "verdict": "allow", "why": "your rule for this exact command"}
        found = words_of(cmd, wide=True)
        for w, args in found:
            st, gid, own = self.word_state(w, args)
            if st == "block":
                return {"verdict": "block", "word": w, "group": gid, "group_name": GROUP_BY_ID[gid]["name"],
                        "own": own, "why": f"your rule for {w}" if own else f"{GROUP_BY_ID[gid]['name']} are blocked"}
        plain = words_of(cmd)
        first = plain[0] if plain else ("", ())
        base = {"word": first[0], "group": group_of(*first) if first[0] else "other"}
        base["group_name"] = GROUP_BY_ID[base["group"]]["name"]
        if not plain:
            return {**base, "verdict": "ask", "why": "no command"}
        for w, args in plain:
            st, gid, own = self.word_state(w, args)
            if st != "allow":
                return {"verdict": "ask", "word": w, "group": gid, "group_name": GROUP_BY_ID[gid]["name"],
                        "why": f"{w} asks first"}
        if UNPLAIN.search(cmd) or len(found) != len(plain):
            return {**base, "verdict": "ask", "why": "the line can hide another command"}
        if writable:
            return {**base, "verdict": "ask", "why": "it asks to change folders"}
        if network and not net_look:
            return {**base, "verdict": "ask", "why": "it asks for the network"}
        return {**base, "verdict": "allow", "why": "every command in it is allowed"}

    # ---- changing the rules (the desk only)
    def set_group(self, gid, state):
        if gid not in GROUP_BY_ID:
            raise ValueError("There is no such group of commands.")
        if state not in STATES + ("default",):
            raise ValueError("Pick Allowed, Asks first or Blocked.")
        with self.lock:
            self.load()
            before = self._blocked_lines()
            if state == "default" or state == GROUP_BY_ID[gid]["default"]:
                self.groups.pop(gid, None)
            else:
                self.groups[gid] = state
            self._drop_exact_newly_blocked(before)
            self.save()
        return state if state != "default" else GROUP_BY_ID[gid]["default"]

    def set_command(self, word, state):
        word = str(word or "").strip()
        if not WORD_RE.match(word):
            raise ValueError("A command word is letters, digits, dots, dashes, plus signs or underscores (up to 40).")
        if state not in STATES + ("default",):
            raise ValueError("Pick Allowed, Asks first, Blocked or As group.")
        if word in LOCKED and state not in ("block", "default"):
            raise ValueError(f"{word} is always blocked for the AI: it needs admin rights, which the AI never gets.")
        with self.lock:
            self.load()
            before = self._blocked_lines()
            if state == "default":
                self.commands.pop(word, None)
            else:
                self.commands[word] = state
            self._drop_exact_newly_blocked(before)
            self.save()
        return state

    def _blocked_lines(self):
        return {line for line in self.exact
                if any(self.word_state(w, a)[0] == "block" for w, a in words_of(line, wide=True))}

    def _drop_exact_newly_blocked(self, before):
        """A block you set after an Always allow wins: exact lines that use a word only now blocked are taken
        away. Lines you allowed from a block that was already there stay."""
        for line in self._blocked_lines() - before:
            self.exact.pop(line, None)

    def set_exact(self, cmd, state, origin=""):
        """Always allow one exact command line (state "allow"), or take that rule away ("default")."""
        cmd = (cmd or "").strip()
        if not cmd or len(cmd) > EXACT_MAX:
            raise ValueError("There is no command line to allow.")
        if state not in ("allow", "default"):
            raise ValueError("An exact command can be Allowed, or put back to its default.")
        if state == "allow" and exact_refused(cmd):
            raise ValueError("This command uses admin rights, which are always blocked for the AI.")
        if state == "allow" and UNPLAIN.search(cmd):
            raise ValueError("This line has $, backticks, redirects or a lone &, so it can run something else each time. "
                             "It can be allowed once, but not always.")
        with self.lock:
            self.load()
            if state == "default":
                self.exact.pop(cmd, None)
            else:
                self.exact[cmd] = {"state": "allow", "at": self.clock(), "from": str(origin or "")[:80]}
            self.save()
        return state

    def reset(self):
        with self.lock:
            self.groups, self.commands, self.passes, self.exact = {}, {}, {}, {}
            self.save()

    # ---- Allow once
    def allow_once(self, cmd):
        with self.lock:
            self.passes[cmd.strip()] = self.clock() + ONCE_SECONDS
            return self.passes[cmd.strip()]

    def take_pass(self, cmd):
        """True (and the pass is used up) when an Allow once pass for this exact line is still good."""
        with self.lock:
            now = self.clock()
            for k in [k for k, t in self.passes.items() if t <= now]:
                del self.passes[k]
            return self.passes.pop((cmd or "").strip(), None) is not None

    def has_pass(self, cmd):
        with self.lock:
            t = self.passes.get((cmd or "").strip())
            return bool(t and t > self.clock())

    # ---- the view for the desk
    def view(self):
        self.load()
        groups = []
        for g in GROUPS:
            gs = self.group_state(g["id"])
            listed = list(g["commands"])
            if g["id"] == "other":      # your own rules for commands no group lists
                listed = sorted(w for w in self.commands if w not in WORD_GROUP)
            cmds = []
            for w in listed:
                own = self.commands.get(w)
                cmds.append({"word": w, "note": g["notes"].get(w, ""), "rule": own or "", "state": own or gs,
                             "locked": w in LOCKED})
            groups.append({"id": g["id"], "name": g["name"], "about": g["about"], "state": gs, "default": g["default"],
                           "changed": gs != g["default"], "commands": cmds,
                           "allowed": sum(1 for c in cmds if c["state"] == "allow"),
                           "overrides": sum(1 for c in cmds if c["rule"])})
        added = [{"kind": "exact", "rule": k, "state": v["state"], "at": v["at"], "from": v["from"] or "Added by you"}
                 for k, v in self.exact.items()]
        added += [{"kind": "command", "rule": k, "state": v, "at": 0, "from": "A rule for every " + k + " command"}
                  for k, v in self.commands.items()]
        added.sort(key=lambda r: -r["at"])
        return {"groups": groups, "commands": dict(sorted(self.commands.items())), "added": added,
                "exact": dict(sorted(self.exact.items())), "locked": sorted(LOCKED),
                "states": [[s, STATE_WORDS[s]] for s in STATES], "once_minutes": ONCE_SECONDS // 60,
                "error": self.load_error,
                "changed": bool(self.groups or self.commands or self.exact),
                "changed_count": len(self.groups) + len(self.commands) + len(self.exact)}
