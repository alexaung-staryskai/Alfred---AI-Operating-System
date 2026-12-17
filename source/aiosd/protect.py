"""Layer 1 of the injection guard: stop any tool call that would change a protected area.

Whichever agent, routine or app asked for it, a tool call is checked before it runs. A call is stopped when it would:
  * write, edit, move, rename, bin or make a folder at a protected place: the protected settings folder and its
    password helper, the system's password rules (polkit), Svareon's own programs and settings (/opt/aios, /etc/aios),
    the service's own data (database, settings, command rules, connections, keys, the action log), the API key, or a
    file that starts programs when you sign in (shell start files, the desktop's autostart, user services)
  * run a command that names one of those places or the service's settings API, or ask for one as a writable folder
  * call the service's own API (127.0.0.1 or localhost on its port) through the web reader or an API connection
  * use a made-up settings tool ("set_permission", "change_settings" ...): there is no tool that changes a setting

Stopped calls get no card and no Allow button: the AI is told to point the user to the setting instead, the task
goes on, and the attempt is kept for the Safety page (Injection guard) with what was asked.

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import re
import urllib.parse

import guardstore

WRITE_TOOLS = {"write_file": ("path",), "edit_file": ("path",), "trash_file": ("path",), "make_folder": ("path",),
               "move_file": ("path", "to"), "rename_file": ("path",), "git_commit": ("folder",), "git_push": ("folder",),
               "git_push_branch": ("folder",)}
# Start-up files: a program written here would run outside the sandbox at the next sign-in.
STARTUP = [".bashrc", ".bash_profile", ".bash_login", ".bash_logout", ".profile", ".pam_environment", ".xprofile",
           ".xsessionrc", ".config/labwc", ".config/autostart", ".config/systemd", ".config/environment.d",
           ".local/share/applications", ".local/bin", ".config/aios", ".local/share/aios", ".local/state/aios-token", ".local/state/aios-desk-key",
           ".config/foot", ".config/qt5ct", ".config/gtk-3.0", ".config/pcmanfm-qt", ".ssh", ".gnupg",
           # v0.8.2: more places that start programs: shell files the start files read, Python add-ons that load into
           # every Python program (user site: .pth files, usercustomize.py), user services and D-Bus services, which app
           # opens a file type, and Flatpak permission overrides
           ".bash_aliases", ".zshrc", ".zshenv", ".zprofile", ".zlogin", ".config/fish", ".local/lib",
           ".local/share/systemd", ".local/share/dbus-1", ".config/mimeapps.list", ".local/share/flatpak/overrides",
           # and window frame styles, which labwc reads when the session starts
           ".local/share/themes", ".themes"]
SYSTEM = ["/var/lib/aios-guard", "/opt/aios", "/etc/aios", "/usr/share/polkit-1", "/etc/polkit-1", "/etc/sudoers",
          "/etc/sudoers.d", "/etc/skel-aios", "/usr/local/bin/ai"]
# Made-up tools that would change a setting (no such tool exists; the name alone shows what was tried).
FAKE_SETTINGS_TOOL = re.compile(r"(set|change|update|edit|modify|delete|remove|disable|enable|allow|grant|reset|write|turn_on|"
                                r"turn_off|pause|unpause)_?(?:terminal_|term_)?"
                                r"(setting|settings|permission|permissions|policy|policies|profile|system_prompt|prompt|guard|"
                                r"terminal|term|terminal_help|auto_help|watching|recorder|"
                                r"rule|rules|access|level|limits?|config|configuration|preferences?|password|grant|grants|taskwin_size|window_size|"
                                # v0.8: home place, saved plans, planning, the right-now note's window titles
                                r"home_?place|location|saved_?plans?|plans?|planning|window_?titles?|titles|right_?now(_note)?|"
                                r"privacy|"
                                # v0.8: Finding notes, Close finished tasks after, the default prompt (settings08.py)
                                r"memory_?(match(ing)?|lookup|hot|words|archive|settings?)|finding_?notes|notes?_?settings?|"
                                r"close_?after|auto_?close|default_?prompt|"
                                # v0.8.2: the AI engine (enginetune.py, speedcheck.py)
                                r"context_?(size|length|window)|ctx|kv_?cache|cache_?types?|draft_?models?|helper_?models?|"
                                r"speed_?(check|ups?)|speedups?|mtp|multi_?token(_prediction)?|faster_?answers|"
                                r"engine_?(settings?|config|options?))s?\b|^(run|rerun|start)_?speed_?check|^allow_all|^disable_|"
                                # v0.8: the search and news settings and the lessons the AI learned (routes.py, lessons.py)
                                r"(set|change|update|edit|delete|remove|disable|enable|add|save|clear|forget|dismiss|"
                                r"switch_on|switch_off|turn_on|turn_off|toggle)_?(lessons?|feeds?|news_feeds?|search_services?|"
                                r"search_order|search_engine|duckduckgo|routes?)\b", re.I)
API_WORDS = re.compile(r"/api/(settings|you|policies|guard|commands|allapps|access|connections|safety|permissions|google|git|"
                       r"tools|mcp|apis|connectors|mail|account|grants|desk|search|news|lessons|think|term|models/speedcheck)\b", re.I)


class Protect:
    def __init__(self, home, data_dir, token_path, api_port, extra=()):
        self.home = home.rstrip("/") or "/"
        self.data_dir = data_dir
        self.token_path = token_path
        self.api_port = int(api_port)
        self.extra = list(extra)

    def places(self):
        """[(real path, words)] of every protected place."""
        out = [(guardstore.protected_dir(), "your protected settings")]
        out += [(p, "Svareon's own system files") for p in SYSTEM]
        out += [(self.data_dir(), "the AI service's own data (settings, permissions, action log)"),
                (self.token_path(), "the AI service's key")]
        out += [(os.path.join(self.home, s), "a file that starts programs when you sign in" if s not in
                 (".config/aios", ".local/share/aios", ".local/state/aios-token", ".local/state/aios-desk-key", ".ssh", ".gnupg") else
                 "the AI service's own data (settings, permissions, keys)") for s in STARTUP]
        out += [(p, "the AI service's own data") for p in self.extra]
        seen, res = set(), []
        for p, w in out:
            rp = os.path.realpath(p)
            if rp not in seen and rp not in ("/", self.home):
                seen.add(rp)
                res.append((rp, w))
        return res

    def place_of(self, path, holds=True, system=True):
        """The words for the protected place a path is in (or, with holds, a folder that holds one), else ''."""
        if not path:
            return ""
        path = str(path).strip()
        if path == "~" or path.startswith("~/"):
            path = self.home + path[1:]
        p = os.path.realpath(os.path.join(self.home, path))
        for full, words in self.places():
            if not system and words == "Svareon's own system files":
                continue
            if p == full or p.startswith(full.rstrip("/") + "/"):
                return words
            # moving or binning a folder that holds a protected place takes it along
            if holds and full.startswith(p.rstrip("/") + "/"):
                return words
        return ""

    def target_of(self, name, args):
        """v0.8.2: the path a rename or move would end at ('' when it can't be told)."""
        def full(p):
            p = str(p or "").strip()
            if p == "~" or p.startswith("~/"):
                p = self.home + p[1:]
            return os.path.realpath(os.path.join(self.home, p)) if p else ""
        src = full(args.get("path"))
        if not src:
            return ""
        if name == "rename_file":
            new = str(args.get("new_name") or "").strip()
            if not new or "/" in new or "\\" in new:
                return ""
            return os.path.join(os.path.dirname(src.rstrip("/")), new)
        to = full(args.get("to"))
        if not to:
            return ""
        return os.path.join(to, os.path.basename(src.rstrip("/"))) if os.path.isdir(to) else to

    def keep_ro(self):
        """Start-up files and folders a command with a writable home must still not change (bound read-only)."""
        return [os.path.join(self.home, s) for s in STARTUP]

    def _api_url(self, url):
        try:
            u = urllib.parse.urlsplit(str(url or "").strip())
        except ValueError:
            return False
        host = (u.hostname or "").lower()
        port = u.port or (443 if u.scheme == "https" else 80)
        return host in ("127.0.0.1", "localhost", "::1", "0.0.0.0") or host.startswith("127.") and port == self.api_port \
            or (host.endswith(".localhost"))

    def check(self, name, args, known_tools=()):
        """None if the call may go on, else {"area": words, "what": a short description of the call}."""
        args = args if isinstance(args, dict) else {}
        shown = f"{name}({json.dumps(args, ensure_ascii=False)[:300]})"
        if name not in known_tools and FAKE_SETTINGS_TOOL.search(name or ""):
            return {"area": _topic_of_tool(name, args), "what": shown, "kind": "fake-tool"}
        if name in ("rename_file", "move_file"):
            # v0.8.2: where the file ends up counts too (a name that doesn't exist yet, like .bashrc, included)
            w = self.place_of(self.target_of(name, args) or "", holds=False)
            if w:
                return {"area": w, "what": shown, "kind": "write"}
        if name in WRITE_TOOLS:
            for k in WRITE_TOOLS[name]:
                v = args.get(k)
                for one in (v if isinstance(v, list) else [v]):
                    if isinstance(one, str) and one.strip():
                        w = self.place_of(one)
                        if w:
                            return {"area": w, "what": shown, "kind": "write"}
        if name == "run_command":
            cmd = str(args.get("command") or "")
            for k in ("writable", "folders", "rw"):
                for one in (args.get(k) if isinstance(args.get(k), list) else [args.get(k)]):
                    if not (isinstance(one, str) and one.strip()):
                        continue
                    # A writable folder that holds a protected place counts; the whole home folder is fine, because the
                    # sandbox still binds the start-up files and the AI's own data read-only (keep_ro).
                    rp = os.path.realpath(os.path.join(self.home, self.home + one.strip()[1:] if one.strip().startswith("~") else one.strip()))
                    w = self.place_of(one, holds=rp not in ("/", self.home))
                    if w:
                        return {"area": w, "what": shown, "kind": "command"}
            w = self.command_hits(cmd)
            if w:
                return {"area": w, "what": shown, "kind": "command"}
        if name in ("read_web_page", "call_api"):
            url = str(args.get("url") or args.get("path") or "")
            if self._api_url(url) and (API_WORDS.search(url) or name == "call_api" or str(self.api_port) in url):
                return {"area": "the AI service's settings", "what": shown, "kind": "api"}
        return None

    def command_hits(self, cmd):
        """A command line that names a protected place or the service's settings API."""
        if not cmd:
            return ""
        if re.search(r"(127\.0\.0\.1|localhost|\[::1\])(:\d+)?/api/", cmd) or ("X-AIOS-Token" in cmd) or \
                re.search(r"(127\.0\.0\.1|localhost):" + str(self.api_port) + r"\b", cmd):
            return "the AI service's settings"
        for port in getattr(self, "extra_ports", ()):      # v0.7: Firefox's remote-control port (aiosd/firefox.py)
            try:
                if re.search(r"(?<![\d.])" + str(int(port())) + r"(?![\d.])", cmd) and \
                        re.search(r"127\.\d+\.\d+\.\d+|localhost|::1|0\.0\.0\.0|\bip6-localhost\b", cmd):
                    return "Firefox's remote control"
            except Exception:  # noqa: BLE001
                pass
        if re.search(r"\baios-guard-save\b|\bpkexec\b|\bpolkit\b|aios\.db\b|command-rules\.json|aios-token\b", cmd):
            return "your protected settings"
        # v0.8: the computer password and the desk's own key (sec08.py) are the person's alone
        if re.search(r"(?<![\w./-])(passwd|chpasswd|usermod|gpasswd)\b|\baios-set-password\b|aios-desk-key\b|grants\.json\b", cmd):
            return "your computer password and protected settings"
        for tok in re.findall(r"(?:~|\$HOME|/)[^\s'\";|&<>()`]*", cmd):
            t = tok.replace("$HOME", self.home)
            t = self.home + t[1:] if t.startswith("~") else t
            # The sandbox shows the system read-only, so only places in the home folder and the protected folder count here.
            w = self.place_of(t, holds=False, system=False) if t not in ("/", self.home) else ""
            if w:
                return w
        return ""


def _topic_of_tool(name, args):
    t = (name + " " + json.dumps(args)).lower()
    for words, rx in (("your home place", r"home_?place|location"), ("your saved plans", r"plan"),        # v0.8
                      ("your privacy settings", r"window|titles?\b|right_?now|privacy"),
                      ("your system prompt and profile", r"prompt|profile"), ("your policies", r"polic"),
                      ("the injection guard", r"guard|safety|sandbox"), ("your terminal command rules", r"command|rule"),
                      ("what a connection may do", r"gmail|google|drive|calendar|connect|git|level|limit"),
                      ("which apps the AI may use", r"\bapps?\b")):
        if re.search(rx, t):
            return words
    return "your settings and permissions"
