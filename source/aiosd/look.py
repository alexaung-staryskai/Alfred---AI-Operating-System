"""v0.7 look: themes, the welcome screen choice and the Deck's built-in wallpapers.

Themes: Default (light), HUD, Helm and Aurora (midnight blue, emerald teal, champagne gold).
A new computer (a data folder with no settings yet) starts on Aurora; a computer that ran an
older version keeps what it had, which was Default when nothing was picked.

These are plain screen preferences, not protected settings: changing them never asks for the
password (docs/SECURITY-v0.7.md, "the settings that are not protected").

Licensed under the Apache License, Version 2.0. See LICENSE.
"""

THEMES = ("default", "hud", "helm", "aurora")
NAMES = {"default": "Default", "hud": "HUD", "helm": "Helm", "aurora": "Aurora"}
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
    t = NEW_INSTALL_THEME if fresh else OLD_INSTALL_THEME
    store.set_setting("theme", t)
    return t


def theme(store):
    t = store.setting("theme", NEW_INSTALL_THEME)
    return t if t in THEMES else OLD_INSTALL_THEME
