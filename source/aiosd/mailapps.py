"""Where Thunderbird lives (v0.8): one list of its names and folders.

The AI's file tools, its sandbox, Thunderbird detection and the Svareon add-on all read this one list, so a future
rename by Mozilla or Flathub is a one-line change here, and tests/mailapps_test.py fails the build if the guard ever
misses a folder named here.

Flathub moved Thunderbird to lowercase names in 2026 (Mozilla's "Install Thunderbird on Linux" page, read 15 Dec 2026):
  org.mozilla.thunderbird_esr   ESR, updated once a year (Svareon's default, Alex's pick on 15 Dec 2026)
  org.mozilla.thunderbird       Release, monthly
  org.mozilla.Thunderbird       the old name used by Svareon v0.7, still found on computers that installed it
Flathub has no ARM64 Thunderbird; on ARM64 Svareon uses the Thunderbird snap (channel esr/stable).

Licensed under the Apache License, Version 2.0.
"""
import os

# Flathub names, in the order Svareon tries to install them (ESR first, then Release). The old name is never
# installed, only found and guarded.
FLATPAK_INSTALL = ("org.mozilla.thunderbird_esr", "org.mozilla.thunderbird")
FLATPAK_OLD = ("org.mozilla.Thunderbird",)
FLATPAK_ALL = FLATPAK_INSTALL + FLATPAK_OLD

SNAP_NAME = "thunderbird"
SNAP_CHANNEL = "esr/stable"
SNAP_BIN = "/snap/bin/thunderbird"

# Folders (relative to the home folder) that hold mail, sign-ins and the profile. The AI never reads, lists or changes
# them: mail reaches the AI only through the add-on (mail_search, mail_read), which keeps the "accounts the AI may
# read" choice.
MAIL_FOLDERS = tuple([".thunderbird"] + [os.path.join(".var", "app", f) for f in FLATPAK_ALL]
                     + [os.path.join("snap", SNAP_NAME)])


def profile_roots(home):
    """Every folder that can hold Thunderbird's profiles.ini, newest Flathub name first."""
    out = [os.path.join(home, ".var", "app", f, ".thunderbird") for f in FLATPAK_ALL]
    out.append(os.path.join(home, ".thunderbird"))                                   # a .deb or a tarball
    out.append(os.path.join(home, "snap", SNAP_NAME, "common", ".thunderbird"))      # the snap (ARM64)
    return out
