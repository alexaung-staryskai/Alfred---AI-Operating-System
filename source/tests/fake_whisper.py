#!/usr/bin/env python3
"""A stand-in for whisper.cpp's whisper-cli, for tests on machines without a real speech model.

Takes whisper-cli's arguments (-m, -f, -l, -t, -nt, -np, -otxt, -oj, -of), checks that the model file exists and
that the audio is a 16 kHz mono 16-bit WAV, and writes <of>.txt and/or <of>.json like the real one.
Environment:
  FAKE_WHISPER_TEXT    the words to "hear" (default "Remind me to call the plumber tomorrow at 9")
  FAKE_WHISPER_SCRIPT  a file with one answer per line; each run takes the next line (counter in <file>.n)
  FAKE_WHISPER_LOG     append this run's arguments as one JSON line
  FAKE_WHISPER_SLEEP   seconds to wait before answering (timeouts)
  FAKE_WHISPER_OLD=1   behave like an old build without -np/-oj: print "error: unknown argument" and exit 0
  FAKE_WHISPER_OUT     txt | json | stdout: the only output written (default: what the flags ask for)
Licensed under the Apache License, Version 2.0.
"""
import json
import os
import sys
import time
import wave

a = sys.argv[1:]
if os.environ.get("FAKE_WHISPER_LOG"):
    with open(os.environ["FAKE_WHISPER_LOG"], "a") as f:
        f.write(json.dumps(a) + "\n")


def opt(*names):
    for n in names:
        if n in a:
            i = a.index(n)
            return a[i + 1] if i + 1 < len(a) else ""
    return None


if os.environ.get("FAKE_WHISPER_OLD") == "1":
    for bad in ("-np", "--no-prints", "-oj", "--output-json"):
        if bad in a:
            sys.stderr.write(f"error: unknown argument: {bad}\nusage: whisper-cli [options] file0 file1 ...\n")
            sys.exit(0)

model, audio, base = opt("-m", "--model"), opt("-f", "--file"), opt("-of", "--output-file")
if not model or not os.path.isfile(model):
    sys.stderr.write(f"whisper_init_from_file_with_params_no_state: failed to open '{model}'\n"
                     "error: failed to initialize whisper context\n")
    sys.exit(3)
try:
    with wave.open(audio, "rb") as w:
        ok = w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2
        secs = w.getnframes() / 16000.0
except (wave.Error, OSError, EOFError, TypeError):
    ok, secs = False, 0
if not ok:
    sys.stderr.write(f"error: failed to read WAV file '{audio}'\n")
    sys.exit(2)

time.sleep(float(os.environ.get("FAKE_WHISPER_SLEEP") or 0))
text = os.environ.get("FAKE_WHISPER_TEXT", "Remind me to call the plumber tomorrow at 9")
sp = os.environ.get("FAKE_WHISPER_SCRIPT")
if sp:
    lines = open(sp).read().splitlines()
    try:
        n = int(open(sp + ".n").read())
    except (OSError, ValueError):
        n = 0
    text = lines[n] if n < len(lines) else "[BLANK_AUDIO]"
    open(sp + ".n", "w").write(str(n + 1))

segs = [s.strip() for s in text.replace(". ", ".\n").splitlines() if s.strip()] or [text]
only = os.environ.get("FAKE_WHISPER_OUT", "")
sys.stderr.write("whisper_init_from_file_with_params_no_state: loading model from '%s'\nsystem_info: n_threads = %s\n"
                 % (model, opt("-t") or "4"))
if base and (only == "txt" or (not only and ("-otxt" in a or "--output-txt" in a))):
    with open(base + ".txt", "w") as f:
        f.write("\n".join(" " + s for s in segs) + "\n")
if base and (only == "json" or (not only and ("-oj" in a or "--output-json" in a))):
    step = max(1, int(secs * 1000 / len(segs)))
    with open(base + ".json", "w") as f:
        json.dump({"systeminfo": "fake", "model": {"type": "base"}, "params": {"language": opt("-l") or "en"},
                   "result": {"language": "en"},
                   "transcription": [{"timestamps": {"from": "00:00:00,000", "to": "00:00:01,000"},
                                      "offsets": {"from": i * step, "to": (i + 1) * step}, "text": " " + s}
                                     for i, s in enumerate(segs)]}, f)
nt = "-nt" in a or "--no-timestamps" in a
for i, s in enumerate(segs):
    print(f" {s}" if nt else f"[00:00:0{i}.000 --> 00:00:0{i + 1}.000]   {s}")
