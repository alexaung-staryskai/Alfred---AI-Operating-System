"""v0.8: how the AI service runs Svareon's root helpers. No sudo: every helper runs through pkexec, and its polkit
action (overlay/usr/share/polkit-1/actions/org.svareon.system.policy) decides whether the person at the computer types
their own password (installing, a data disk, add-ons, removing apps, NVIDIA) or not (network, time zone, the first
password). The AI's own commands can't start pkexec: the sandbox sets no-new-privileges and the command rules lock it.

  root_argv("aios-install")    -> ["/usr/bin/pkexec", "/opt/aios/bin/aios-install"]
  root_cmd("aios-install")     -> the same as one shell string, for Agent.exec
  refused(returncode, stderr)  -> plain words when pkexec said no, else ""

Restart and shut down go through systemd-logind (`systemctl reboot`), which lets the person at the screen do it.

Licensed under the Apache License, Version 2.0.
"""
import os
import shlex

BIN = "/opt/aios/bin"
PKEXEC = "/usr/bin/pkexec"
HELPERS = ("aios-install", "aios-storage-setup", "aios-nvidia-setup", "aios-addon", "aios-app-remove", "aios-net",
           "aios-timezone", "aios-set-password", "aios-guard-save")
NOT_ALLOWED = ("This needs your password, and the password box was closed or the password wasn't accepted. "
               "Nothing was changed.")


def root_argv(name):
    if name not in HELPERS:
        raise ValueError("unknown helper")
    return [PKEXEC, os.path.join(BIN, name)]


def root_cmd(name, *args):
    return " ".join(shlex.quote(w) for w in root_argv(name) + [str(a) for a in args])


def plain_argv(name):
    """The helper without root, for its read-only answers (status, scan)."""
    if name not in HELPERS:
        raise ValueError("unknown helper")
    return [os.path.join(BIN, name)]


def refused(code, err=""):
    """pkexec's own answers: 126 the password box was closed, 127 not allowed or no password box could open."""
    if code in (126, 127):
        return NOT_ALLOWED
    low = (err or "").lower()
    if "not authorized" in low or "authentication" in low or "polkit" in low:
        return NOT_ALLOWED
    return ""
