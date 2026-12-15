#!/usr/bin/env python3
"""v0.8 safety check: every Thunderbird mail folder is closed to the AI's file tools and its sandbox.

Fails if a folder named in aiosd/mailapps.py is missing from the guard (SENSITIVE / protected_paths), if reading,
listing, writing or moving inside any of them is not refused, or if the add-on doesn't look for profiles in them.
Runs with no service:  python3 tests/mailapps_test.py
Licensed under the Apache License, Version 2.0.
"""
import os
import sys
import tempfile

home = tempfile.mkdtemp(prefix="aios-mailapps-")
os.environ["HOME"] = home
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "aiosd"))
import aiosd  # noqa: E402
import mailapps  # noqa: E402
import mailbridge  # noqa: E402

ok = bad = 0


def check(name, cond):
    global ok, bad
    if cond:
        ok += 1
    else:
        bad += 1
        print("FAIL", name)


class Dummy:
    svc = type("S", (), {"protect": None})()
    norm = staticmethod(aiosd.Broker.norm)


names = ["org.mozilla.thunderbird_esr", "org.mozilla.thunderbird", "org.mozilla.Thunderbird"]
for n in names:
    check(f"{n} in the install/guard list", n in mailapps.FLATPAK_ALL)
check("ESR is tried first", mailapps.FLATPAK_INSTALL[0] == "org.mozilla.thunderbird_esr")
check("the old name is never installed", "org.mozilla.Thunderbird" not in mailapps.FLATPAK_INSTALL)
prot = aiosd.protected_paths()
for f in mailapps.MAIL_FOLDERS:
    check(f"{f} in SENSITIVE", f in aiosd.SENSITIVE)
    full = os.path.realpath(os.path.join(home, f))
    check(f"{f} in protected_paths", full in prot)
    # make the folder exist with a mail file in it, as a real install would
    os.makedirs(os.path.join(full, "p1.default", "Mail"), exist_ok=True)
    for kind in ("file.read", "file.list", "file.write", "file.move", "file.trash", "file.mkdir"):
        for scope in (f, "~/" + f, os.path.join(f, "p1.default", "Mail", "Inbox")):
            check(f"{kind} {scope} refused", aiosd.Broker.blocked(Dummy(), kind, scope))
    # a symlink in an open folder that points into the mail folder is refused too
    link = os.path.join(home, "Documents", "mail-" + os.path.basename(f))
    os.makedirs(os.path.dirname(link), exist_ok=True)
    os.symlink(full, link)
    check(f"link to {f} refused", aiosd.Broker.blocked(Dummy(), "file.read", link))
# moving or binning a folder that holds a mail folder is refused
check("moving ~/.var refused", aiosd.Broker.blocked(Dummy(), "file.move", ".var"))
check("binning ~/snap refused", aiosd.Broker.blocked(Dummy(), "file.trash", "snap"))
check("an ordinary file stays open", not aiosd.Broker.blocked(Dummy(), "file.read", "Documents/notes.txt"))
# the add-on looks for profiles in every folder
mb = mailbridge.MailBridge.__new__(mailbridge.MailBridge)
mb.home = home
roots = mb.profile_roots()
for n in names:
    check(f"add-on looks in {n}", os.path.join(home, ".var", "app", n, ".thunderbird") in roots)
check("add-on looks in the snap", os.path.join(home, "snap", "thunderbird", "common", ".thunderbird") in roots)
check("add-on looks in ~/.thunderbird", os.path.join(home, ".thunderbird") in roots)
# every profile root is inside a guarded folder
for r in roots:
    check(f"profile root {r} guarded", aiosd.Broker.blocked(Dummy(), "file.read", r))
print(f"mailapps: {ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
