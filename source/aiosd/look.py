"""v0.7 look: themes, the welcome screen choice and the Deck's built-in wallpapers.

Themes: Default (light), Helm and Aurora (midnight blue, emerald teal, champagne gold).
v0.8.2: the HUD theme is gone. A saved "hud" still loads and becomes Default at the next start.
A new computer (a data folder with no settings yet) starts on Aurora; a computer that ran an
older version keeps what it had, which was Default when nothing was picked.

These are plain screen preferences, not protected settings: changing them never asks for the
password (docs/SECURITY-v0.7.md, "the settings that are not protected").

Licensed under the Apache License, Version 2.0. See LICENSE.
"""

THEMES = ("default", "helm", "aurora")
NAMES = {"default": "Default", "helm": "Helm", "aurora": "Aurora"}
RETIRED = {"hud": "default"}      # v0.8.2: themes that were taken out, and the one they become
NEW_INSTALL_THEME = "aurora"
OLD_INSTALL_THEME = "default"     # what a computer from v0.6 or older showed when nothing was picked


def settle_theme(store, fresh):
    """Write the theme once, the first time v0.7 starts on this data folder.

    fresh: True when the settings database did not exist before this start (a new install, or
    the live stick without a data disk). Returns the theme now saved.
    """
    cur = store.setting("theme", None)
    if cur in THEMES:
        return cur
    if cur in RETIRED:                # v0.8.2: someone on HUD moves to Default, once
        store.set_setting("theme", RETIRED[cur])
        return RETIRED[cur]
    t = NEW_INSTALL_THEME if fresh else OLD_INSTALL_THEME
    store.set_setting("theme", t)
    return t


def normalize(t):
    """A theme name as saved or asked for, with a retired theme turned into the one that replaced it."""
    t = str(t or "").strip().lower()
    return RETIRED.get(t, t)


def theme(store):
    t = normalize(store.setting("theme", NEW_INSTALL_THEME))
    return t if t in THEMES else OLD_INSTALL_THEME
