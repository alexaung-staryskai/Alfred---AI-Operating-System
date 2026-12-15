"""Plain words on every failed card (idea 4, v0.8).

Install, disk set-up and app removal failures used to show raw command output ("... (exit code 1)") as the first line
of the card. Now a card says what went wrong in one plain sentence, then what you can do, and keeps the raw output
under Details, for you or Svareon's makers to read. The "Used" line names no model for these fixed steps, because no
model runs in them (NO_MODEL_KINDS).

Licensed under the Apache License, Version 2.0.
"""
import re

# Task kinds that run a fixed step and never a model.
NO_MODEL_KINDS = ("install", "storage", "gpu", "install_os", "app_remove", "tbmove")
NO_MODEL_WORDS = "No model, a fixed step"

# (pattern in the raw output, what went wrong, what you can do). First match wins.
RULES = [
    (r"unable to load summary|could not resolve|couldn.t resolve|temporary failure in name resolution|"
     r"network is unreachable|failed to connect|connection timed out|unable to connect|while fetching",
     "Svareon couldn't reach the server it downloads from. Nothing was installed.",
     "Check the network in Settings, then try again."),
    (r"no space left|not enough (free )?(disk )?space|insufficient space",
     "There isn't enough free disk space.", "Free some space in Settings › Storage, then try again."),
    (r"nothing matches|no remote refs found|no such ref|not found in remote|can.t find ref",
     "The app store has no app by that name for this computer.", "Svareon's makers need to know: send them the details."),
    (r"no installation candidate|unable to locate package|has no installation candidate",
     "Ubuntu's package list has no such package for this computer.", "Try again later; send the details if it keeps failing."),
    (r"could not get lock|unable to acquire the dpkg frontend lock|another process is using",
     "Another install was running at the same time.", "Wait a minute, then try again."),
    (r"a password is required|sudo: |not in the sudoers|request dismissed|not authorized",
     "Svareon wasn't allowed to make this change.", "Try again and give your password when the box asks."),
    (r"device or resource busy|target is busy|is mounted",
     "The disk is in use, so it was left as it was.", "Close any app or window using that disk, then try again."),
    (r"permission denied", "Svareon wasn't allowed to make this change.", "Try again; send the details if it keeps failing."),
    (r"stopped after \d+ seconds|took too long|timed out",
     "It took too long and was stopped.", "Try again when the network is quicker."),
]

EXIT_RE = re.compile(r"\n?\(exit code -?\d+\)\s*$")


def card(plain, fix="", raw=""):
    """The text of a failed card: the reason, what you can do, then the raw output under Details."""
    out = plain.strip()
    if fix:
        out += "\n\nWhat you can do: " + fix.strip()
    raw = (raw or "").strip()
    if raw:
        out += "\n\nDetails:\n```\n" + raw[-3000:].replace("```", "'''") + "\n```"
    return out


def explain(raw, what="It"):
    """(plain, fix) for raw command output that ended in an error."""
    low = (raw or "").lower()
    for pat, plain, fix in RULES:
        if re.search(pat, low):
            return plain, fix
    return f"{what} didn't finish.", "Press Try again. If it fails again, send the details to Svareon's makers."


def failed_card(raw, what="It"):
    plain, fix = explain(raw, what)
    return card(plain, fix, raw)


def first_line(text):
    return next((ln.strip() for ln in (text or "").splitlines() if ln.strip()), "")
