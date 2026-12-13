#!/usr/bin/env python3
"""A stand-in for pw-record and arecord: writes a 16 kHz mono WAV of near silence in real time until it is
stopped (SIGINT or SIGTERM) or, for arecord, until -d seconds have passed. Called through a link named
pw-record or arecord, it takes that program's arguments.
Environment: FAKE_RECORDER_FAIL=1 (no microphone: exits 1 at once), FAKE_RECORDER_LOG (arguments as JSON lines),
FAKE_RECORDER_PIDS (append own pid), FAKE_RECORDER_DIE_AFTER (seconds, then exit 1: microphone unplugged).
Licensed under the Apache License, Version 2.0.
"""
import json
import os
import signal
import struct
import sys
import time
import wave

a = sys.argv[1:]
prog = os.path.basename(sys.argv[0])
if os.environ.get("FAKE_RECORDER_LOG"):
    with open(os.environ["FAKE_RECORDER_LOG"], "a") as f:
        f.write(json.dumps([prog] + a) + "\n")
if os.environ.get("FAKE_RECORDER_PIDS"):
    with open(os.environ["FAKE_RECORDER_PIDS"], "a") as f:
        f.write(f"{os.getpid()}\n")
if os.environ.get("FAKE_RECORDER_FAIL") == "1":
    sys.stderr.write("error: no capture device found (target not found)\n" if "pw" in prog else
                     "arecord: main:831: audio open error: No such file or directory\n")
    sys.exit(1)


def opt(*names, default=None):
    for n in names:
        if n in a:
            return a[a.index(n) + 1]
    return default


if "arecord" in prog:
    rate, ch = int(opt("-r", "--rate", default=8000)), int(opt("-c", "--channels", default=1))
    fmt = opt("-f", "--format", default="U8")
    dur = float(opt("-d", "--duration", default=0))
    assert fmt == "S16_LE" and opt("-t", "--file-type") == "wav", "bad arecord format"
else:
    rate, ch = int(opt("--rate", default=48000)), int(opt("--channels", default=2))
    assert opt("--format") == "s16", "bad pw-record format"
    dur = 0
out = a[-1]
stop = {"now": False}


def handler(sig, frame):
    stop["now"] = True


signal.signal(signal.SIGINT, handler)
signal.signal(signal.SIGTERM, handler)
w = wave.open(out, "wb")
w.setnchannels(ch)
w.setsampwidth(2)
w.setframerate(rate)
t0 = time.time()
die = float(os.environ.get("FAKE_RECORDER_DIE_AFTER") or 0)
block = rate // 20
while not stop["now"]:
    w.writeframes(struct.pack("<%dh" % (block * ch), *([1, -1] * (block * ch // 2))))
    if dur and time.time() - t0 >= dur:
        break
    if die and time.time() - t0 >= die:
        w.close()
        sys.exit(1)
    time.sleep(0.05)
w.close()
