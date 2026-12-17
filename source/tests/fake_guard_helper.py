#!/usr/bin/env python3
"""Test stand-in for `pkexec /opt/aios/bin/aios-guard-save <area>`: it plays the system password box, then runs the real
helper (overlay/opt/aios/bin/aios-guard-save) without root, on the throw-away folder in AIOS_GUARD_TEST_DIR.

What the "person" does at the password box is read from <AIOS_GUARD_TEST_DIR>/.password (one word, default "approve"):
  approve   the right password: the real helper saves
  cancel    the box is closed: exit 126, as pkexec does
  wrong     a wrong password three times: exit 127, as pkexec does
  slow      wait 2 seconds, then approve (to see "waiting for the password box")
Each box is recorded as one line in <AIOS_GUARD_TEST_DIR>/.boxes ("<area> <answer>"), so a test can count them.

Used only with AIOS_TEST_MODE=1 (see aiosd/guardstore.py). Licensed under the Apache License, Version 2.0.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REAL = os.path.join(HERE, "..", "overlay", "opt", "aios", "bin", "aios-guard-save")
if not os.path.isfile(REAL):        # v0.8.2 (bug GT-1): on an installed system (/opt/aios/tests) there is no overlay
    REAL = os.path.join(HERE, "..", "bin", "aios-guard-save")


def main():
    d = os.environ.get("AIOS_GUARD_TEST_DIR")
    if not d or os.environ.get("AIOS_TEST_MODE") != "1" or len(sys.argv) != 2:
        sys.stderr.write("fake_guard_helper: test use only\n")
        return 2
    os.makedirs(d, exist_ok=True)
    try:
        with open(os.path.join(d, ".password"), encoding="utf-8") as f:
            answer = f.read().strip() or "approve"
    except OSError:
        answer = "approve"
    with open(os.path.join(d, ".boxes"), "a", encoding="utf-8") as f:
        f.write(f"{sys.argv[1]} {answer}\n")
    if answer == "cancel":
        return 126
    if answer == "wrong":
        return 127
    if answer == "slow":
        time.sleep(2)
    data = sys.stdin.buffer.read()
    env = {k: v for k, v in os.environ.items() if k != "PKEXEC_UID"}
    r = subprocess.run([sys.executable, "-I", REAL, sys.argv[1]], input=data, env=env)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
