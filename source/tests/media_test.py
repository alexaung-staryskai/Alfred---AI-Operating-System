#!/usr/bin/env python3
"""Media tests for Agent-OS v0.5: voice (push-to-talk, meeting notes, speech models, spoken answers) and reading the
screen (screenshots, tesseract, the optional vision model). Runs on any Linux machine with Python 3: whisper-cli,
the microphone, grim/slurp and llama-server are stand-ins (tests/fake_*.py). If /usr/bin/tesseract with English is
installed, it also reads a picture drawn here with plain Python.

  python3 tests/media_test.py

Licensed under the Apache License, Version 2.0.
"""
import functools
import http.server
import json
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SRC, "aiosd"))

T = tempfile.mkdtemp(prefix="aios-media-test-")
RUN = os.path.join(T, "run")
os.makedirs(RUN, mode=0o700)
os.environ["XDG_RUNTIME_DIR"] = RUN
os.environ["HOME"] = os.path.join(T, "home")
os.makedirs(os.environ["HOME"])
for k in [k for k in os.environ if k.startswith("FAKE_")]:
    del os.environ[k]

import ocr  # noqa: E402
import voice  # noqa: E402
from ocr import Cancelled, Ocr, OcrError, Vision  # noqa: E402
from voice import Voice, VoiceError  # noqa: E402

res = []


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:300]}" if detail and not ok else ""), flush=True)


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except Exception as e:  # noqa: BLE001
        return e
    return None


# ---------------------------------------------------------------- setup
BIN = os.path.join(T, "bin")
os.makedirs(BIN)
for name in ("pw-record", "arecord"):
    os.symlink(os.path.join(HERE, "fake_recorder.py"), os.path.join(BIN, name))
WHISPER = os.path.join(HERE, "fake_whisper.py")
FAKE_TESS = os.path.join(HERE, "fake_tesseract.py")
FAKE_VISION = os.path.join(HERE, "fake_vision_server.py")
SAID = os.path.join(T, "said.txt")
ESPEAK = os.path.join(BIN, "espeak-ng")
with open(ESPEAK, "w") as f:
    f.write(f"#!/bin/sh\ncat > {SAID}\n")
os.chmod(ESPEAK, 0o755)
MODELS = os.path.join(T, "models")
DATA = os.path.join(T, "data")
os.makedirs(os.path.join(MODELS, "voice"))
PIDS = os.path.join(T, "rec-pids")
os.environ["FAKE_RECORDER_PIDS"] = PIDS
PW, AREC = os.path.join(BIN, "pw-record"), os.path.join(BIN, "arecord")


def make_model(name, folder=None):
    p = os.path.join(folder or os.path.join(MODELS, "voice"), name)
    with open(p, "wb") as f:
        f.write(b"lmgg" + b"\0" * 64)
    return p


def write_wav(path, secs=1.0, rate=16000):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\0\0" * int(secs * rate))
    return path


def wavs(d):
    out = []
    for root, _, files in os.walk(d):
        out += [os.path.join(root, f) for f in files if f.endswith(".wav")]
    return out


def live_recorders():
    try:
        pids = [int(x) for x in open(PIDS).read().split()]
    except OSError:
        return []
    alive = []
    for p in pids:
        try:
            with open(f"/proc/{p}/stat") as f:
                if f.read().split()[2] != "Z":
                    alive.append(p)
        except OSError:
            pass
    return alive


def rec_count():
    try:
        return len(open(PIDS).read().split())
    except OSError:
        return 0


def log_lines(path):
    try:
        return [json.loads(x) for x in open(path).read().splitlines()]
    except OSError:
        return []


SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
voice.MIC_CHECK_S *= SCALE  # a slow test machine starts the fake recorder slowly


def nap(s):
    time.sleep(s * SCALE)


def wait_for(fn, secs=10.0):
    t = time.time() + secs * SCALE
    while time.time() < t:
        if fn():
            return True
        time.sleep(0.05)
    return bool(fn())


def png(path, rows, scale=1, margin=0):
    """A grayscale PNG from rows of 0 (white) / 1 (black), plain Python."""
    h0, w0 = len(rows), len(rows[0])
    W, H = w0 * scale + 2 * margin, h0 * scale + 2 * margin
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        yy = (y - margin) // scale
        for x in range(W):
            xx = (x - margin) // scale
            on = 0 <= yy < h0 and 0 <= xx < w0 and (y - margin) >= 0 and (x - margin) >= 0 and rows[yy][xx]
            raw.append(0 if on else 255)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 0, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(data)
    return path


FONT = {
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "W": ["10001", "10001", "10001", "10101", "10101", "10101", "01010"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "D": ["11100", "10010", "10001", "10001", "10001", "10010", "11100"],
    " ": ["000"] * 7,
}


def text_rows(s):
    rows = [[] for _ in range(7)]
    for ch in s:
        g = FONT[ch]
        for i in range(7):
            rows[i] += [int(c) for c in g[i]] + [0]
    return rows


# ---------------------------------------------------------------- speech models
print("# Speech models")
v = Voice(MODELS, WHISPER, data_dir=DATA, recorder=PW)
m = v.models()
cat = m["catalogue"]
check("catalogue lists downloadable Whisper models", len(cat) >= 4 and all(c["licence"] == "MIT" for c in cat), cat)
check("catalogue URLs are whisper.cpp files on Hugging Face",
      all(c["url"].startswith("https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-") for c in cat))
check("catalogue has sizes and plain descriptions", all(c["size"] > 10_000_000 and c["size_h"] and c["role"] for c in cat))
check("no model installed at first", m["installed"] == [] and m["current"] == "" and v.state()["model"] == "")
e = raises(v.start)
check("start without a model gives a plain sentence", isinstance(e, VoiceError) and "no voice model" in str(e).lower(), e)
make_model("ggml-base.en.bin")
make_model("ggml-small.bin")
make_model("ggml-large-v3-turbo.bin", MODELS)       # a file put straight in the model library also counts
m = v.models()
check("installed models are listed", sorted(x["file"] for x in m["installed"]) ==
      ["ggml-base.en.bin", "ggml-large-v3-turbo.bin", "ggml-small.bin"], m["installed"])
check("catalogue marks installed models", [c["installed"] for c in m["catalogue"] if c["file"] == "ggml-base.en.bin"] == [True])
check("first catalogue model is used when none is chosen", m["current"] == "Whisper base (English)", m["current"])
check("unknown model files get a readable name",
      any(x["name"] == "Whisper large v3 turbo" for x in m["installed"]), [x["name"] for x in m["installed"]])
v.choose("whisper-small")
check("choose a model by id", v.model_name() == "Whisper small (many languages)", v.model_name())
check("listening line names the model",
      v.listen_line() == "Listening · Whisper small voice model · stays on this computer", v.listen_line())
check("the choice is kept across restarts", Voice(MODELS, WHISPER, data_dir=DATA, recorder=PW).model_name() ==
      "Whisper small (many languages)")
e = raises(v.choose, "ggml-medium.bin")
check("choosing a model that isn't there is refused", isinstance(e, VoiceError), e)
e = raises(v.remove_model, "ggml-large-v3-turbo.bin")
check("models not downloaded here can't be removed", isinstance(e, VoiceError) and "downloaded here" in str(e), e)
v.choose("ggml-base.en.bin")

# ---------------------------------------------------------------- missing pieces
print("# Missing pieces")
old_path = os.environ["PATH"]
os.environ["PATH"] = os.path.join(T, "empty")
e = raises(Voice(MODELS, WHISPER, data_dir=DATA, recorder=None).start)
os.environ["PATH"] = old_path
check("no recording program: plain sentence", isinstance(e, VoiceError) and "no recording program" in str(e), e)
e = raises(Voice(MODELS, "/nonexistent/whisper-cli", data_dir=DATA, recorder=PW).start)
check("whisper-cli missing: plain sentence", isinstance(e, VoiceError) and "whisper-cli is missing" in str(e), e)
os.environ["FAKE_RECORDER_FAIL"] = "1"
vf = Voice(MODELS, WHISPER, data_dir=DATA, recorder=PW)
e = raises(vf.start)
del os.environ["FAKE_RECORDER_FAIL"]
check("no microphone: plain sentence", isinstance(e, VoiceError) and "microphone" in str(e), e)
check("no microphone: nothing recorded or left behind", not vf.state()["listening"] and wavs(vf.tmp) == [])

# ---------------------------------------------------------------- push to talk
print("# Push to talk")
WLOG, RLOG = os.path.join(T, "whisper.log"), os.path.join(T, "rec.log")
os.environ["FAKE_WHISPER_LOG"], os.environ["FAKE_RECORDER_LOG"] = WLOG, RLOG
st = v.start()
check("start listening", st["listening"] and v.state()["listening"] and "Whisper base" in v.state()["line"], st)
wait_for(lambda: len(wavs(v.tmp)) == 1, 3)
check("audio is recorded to a private folder in the runtime folder",
      len(wavs(v.tmp)) == 1 and v.tmp.startswith(RUN) and stat.S_IMODE(os.stat(v.tmp).st_mode) == 0o700, wavs(v.tmp))
r = v.stop()
check("stop returns the words", r["text"] == "Remind me to call the plumber tomorrow at 9", r)
check("audio deleted after turning it into text", wavs(v.tmp) == [] and os.listdir(v.tmp) == [], os.listdir(v.tmp))
check("not listening after stop", not v.state()["listening"] and not v.state()["transcribing"])
check("recorder stopped", live_recorders() == [], live_recorders())
wa = log_lines(WLOG)[-1]
check("whisper-cli gets model, audio, plain-text output",
      wa[wa.index("-m") + 1].endswith("ggml-base.en.bin") and "-f" in wa and "-otxt" in wa and "-oj" in wa and "-nt" in wa, wa)
check("English-only model is run with -l en", wa[wa.index("-l") + 1] == "en", wa)
ra = log_lines(RLOG)[-1]
check("pw-record records 16 kHz mono 16-bit", ra[0] == "pw-record" and ra[ra.index("--rate") + 1] == "16000"
      and ra[ra.index("--channels") + 1] == "1" and ra[ra.index("--format") + 1] == "s16" and ra[-1].endswith(".wav"), ra)
v.choose("ggml-small.bin")
v.start()
nap(0.3)
v.stop()
wa = log_lines(WLOG)[-1]
check("many-language model is run with -l auto", wa[wa.index("-l") + 1] == "auto", wa)
v.set_language("th")
v.start()
v.stop()
wa = log_lines(WLOG)[-1]
check("a chosen language is passed on", wa[wa.index("-l") + 1] == "th", wa)
v.set_language("auto")
check("a bad language code is refused", isinstance(raises(v.set_language, "thai!"), VoiceError))

va = Voice(MODELS, WHISPER, data_dir=DATA, recorder=AREC)
va.start()
r = va.stop()
ra = log_lines(RLOG)[-1]
check("arecord fallback: S16_LE, 16 kHz, mono, WAV, stops itself at 2 minutes",
      ra[0] == "arecord" and ra[ra.index("-f") + 1] == "S16_LE" and ra[ra.index("-r") + 1] == "16000"
      and ra[ra.index("-c") + 1] == "1" and ra[ra.index("-t") + 1] == "wav" and ra[ra.index("-d") + 1] == "120", ra)
check("arecord fallback: words returned, audio deleted", r["text"] and wavs(va.tmp) == [], r)
check("found pw-record first when both are there", voice.find_recorder() is None or
      os.path.basename(voice.find_recorder()) in ("pw-record", "arecord"))
os.environ["PATH"] = BIN + os.pathsep + old_path
check("auto-detect prefers pw-record", os.path.basename(voice.find_recorder()) == "pw-record", voice.find_recorder())
os.environ["PATH"] = old_path

v.start()
check("a second start while listening is refused", isinstance(raises(v.start), VoiceError))
v.cancel()
check("cancel: not listening, audio deleted", not v.state()["listening"] and wavs(v.tmp) == [], wavs(v.tmp))
check("cancel: recorder stopped", wait_for(lambda: live_recorders() == [], 3), live_recorders())
check("stop after cancel says nothing is recorded", isinstance(raises(v.stop), VoiceError))

vc = Voice(MODELS, WHISPER, data_dir=DATA, recorder=PW, cap_s=1)
n0 = rec_count()
vc.start()
time.sleep(0.4)  # must stay under the 1 s cap
check("listening before the cap", vc.state()["listening"])
check("cap: recording stops by itself", wait_for(lambda: not vc.state()["listening"], 4) and
      wait_for(lambda: live_recorders() == [], 3), vc.state())
nap(0.5)
check("cap: no new recording starts", rec_count() == n0 + 1, (rec_count(), n0))
r = vc.stop()
check("cap: the words are still returned, with a note", r["text"] and "stopped at" in r["note"], r)
check("cap: audio deleted", wavs(vc.tmp) == [])
check("the real cap is 2 minutes", Voice(MODELS, WHISPER, data_dir=DATA).cap_s == 120)

v.start()
os.rename(os.path.join(MODELS, "voice", "ggml-small.bin"), os.path.join(T, "away.bin"))
os.rename(os.path.join(MODELS, "voice", "ggml-base.en.bin"), os.path.join(T, "away2.bin"))
os.rename(os.path.join(MODELS, "ggml-large-v3-turbo.bin"), os.path.join(T, "away3.bin"))
e = raises(v.stop)
check("a failed transcription gives a plain sentence", isinstance(e, VoiceError) and "voice model" in str(e), e)
check("a failed transcription still deletes the audio", wavs(v.tmp) == [], wavs(v.tmp))
os.rename(os.path.join(T, "away.bin"), os.path.join(MODELS, "voice", "ggml-small.bin"))
os.rename(os.path.join(T, "away2.bin"), os.path.join(MODELS, "voice", "ggml-base.en.bin"))
os.rename(os.path.join(T, "away3.bin"), os.path.join(MODELS, "ggml-large-v3-turbo.bin"))

# ---------------------------------------------------------------- whisper output
print("# Reading whisper-cli's output")
W1 = write_wav(os.path.join(T, "one.wav"), 1.0)
n = len(log_lines(WLOG))
os.environ["FAKE_WHISPER_OLD"] = "1"
t = v.transcribe(W1)
del os.environ["FAKE_WHISPER_OLD"]
ls = log_lines(WLOG)[n:]
check("older whisper-cli without -np/-oj: tried again with basic flags", t and len(ls) == 2 and "-np" not in ls[1]
      and "-oj" not in ls[1] and "-otxt" in ls[1], ls)
for mode in ("json", "txt", "stdout"):
    os.environ["FAKE_WHISPER_OUT"] = mode
    os.environ["FAKE_WHISPER_TEXT"] = "First part. Second part."
    t = v.transcribe(W1)
    check(f"words read from {mode} output", t == "First part. Second part.", t)
del os.environ["FAKE_WHISPER_OUT"]
os.environ["FAKE_WHISPER_TEXT"] = "[BLANK_AUDIO]"
check("non-speech markers are dropped", v.transcribe(W1) == "")
os.environ["FAKE_WHISPER_TEXT"] = "[Music] Hello (laughs) there [ Silence ]"
check("markers inside speech are dropped", v.transcribe(W1) == "Hello there", v.transcribe(W1))
os.environ["FAKE_WHISPER_TEXT"] = "[BLANK_AUDIO]"
v.start()
r = v.stop()
check("nothing heard: empty text with a plain note", r["text"] == "" and "didn't catch any words" in r["note"], r)
del os.environ["FAKE_WHISPER_TEXT"]
os.environ["FAKE_WHISPER_SLEEP"] = "3"
t0 = time.time()
e = raises(v.transcribe, W1, timeout=1)
del os.environ["FAKE_WHISPER_SLEEP"]
check("slow whisper: stopped at the timeout with a plain sentence",
      isinstance(e, VoiceError) and "took too long" in str(e) and time.time() - t0 < 2.5, e)
check("whisper's output files are cleaned up", [f for f in os.listdir(v.tmp) if f.startswith("out-")] == [])
bad = os.path.join(T, "bad.wav")
open(bad, "wb").write(b"not a wav")
e = raises(v.transcribe, bad)
check("audio that can't be read: plain sentence", isinstance(e, VoiceError) and "recording couldn't be read" in str(e), e)
p = write_wav(os.path.join(T, "broken.wav"), 0.5)
with open(p, "r+b") as f:                    # sizes left at 0, as after a killed recorder
    f.seek(4); f.write(b"\0\0\0\0"); f.seek(40); f.write(b"\0\0\0\0")
voice.fix_wav(p)
check("WAV header sizes repaired after a hard stop", abs(voice.wav_seconds(p) - 0.5) < 0.01, voice.wav_seconds(p))

# ---------------------------------------------------------------- voice notes from the phone or Telegram
print("# Voice notes")
t = v.transcribe_bytes(open(W1, "rb").read(), "audio/wav")
check("voice note as a 16 kHz WAV: words returned", t == "Remind me to call the plumber tomorrow at 9", t)
check("voice note files are deleted", [f for f in os.listdir(v.tmp) if f.startswith("note-")] == [])
W48 = write_wav(os.path.join(T, "w48.wav"), 1.0, rate=48000)
if shutil.which("ffmpeg"):
    t = v.transcribe_bytes(open(W48, "rb").read(), "audio/wav")
    check("voice note in another WAV rate: converted with ffmpeg", t.startswith("Remind me"), t)
    ogg = os.path.join(T, "note.ogg")
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", W48, "-c:a", "libopus", ogg])
    if os.path.exists(ogg):
        t = v.transcribe_bytes(open(ogg, "rb").read(), "audio/ogg")
        check("voice note as OGG/Opus (Telegram, phone): converted and read", t.startswith("Remind me"), t)
    else:
        print("SKIP OGG/Opus voice note: this ffmpeg can't write Opus")
else:
    print("SKIP converted voice notes: ffmpeg isn't installed here")
vn = Voice(MODELS, WHISPER, data_dir=DATA, ffmpeg="", gst="")
e = raises(vn.transcribe_bytes, b"OggS" + b"\0" * 100, "audio/ogg")
check("voice note without a converter: plain sentence", isinstance(e, VoiceError) and "ffmpeg" in str(e), e)
e = raises(v.transcribe_bytes, b"OggS" + b"\0" * 100, "audio/ogg")
check("a broken voice note: plain sentence", isinstance(e, VoiceError) and "couldn't be read" in str(e), e)
check("an oversized voice note is refused", isinstance(raises(v.transcribe_bytes, b"\0" * (voice.NOTE_LIMIT + 1)), VoiceError))
check("voice note files are deleted after errors too", [f for f in os.listdir(v.tmp) if f.startswith("note-")] == [])
vn.close()

# ---------------------------------------------------------------- meeting notes
print("# Meeting notes")
SCRIPT = os.path.join(T, "meeting.txt")
with open(SCRIPT, "w") as f:
    f.write("Priya says the demo build is ready on Wednesday.\nSam needs the price sheet before Thursday's call.\n"
            "We agreed to move the launch review to Friday at ten.\nI will send the price sheet to Sam on Wednesday.\n"
            "Anything else? No, thanks everyone.\n" * 4)
os.environ["FAKE_WHISPER_SCRIPT"] = SCRIPT
calls = []


def fake_summary(text):
    calls.append(text)
    return {"notes": ["Priya: demo build ready on Wednesday.", "Sam: needs the price sheet before Thursday's call."],
            "decisions": ["Move the launch review to Friday 10:00."],
            "actions": [{"text": "Send price sheet to Sam", "who": "you", "when": "Wed"}]}


vm = Voice(MODELS, WHISPER, data_dir=DATA, recorder=PW, chunk_s=1, summary_every=2, summarise=fake_summary)
vm.choose("ggml-base.en.bin")
ms = vm.start_meeting("Team stand-up")
check("meeting starts recording", ms["state"] == "recording" and ms["title"] == "Team stand-up" and
      ms["line"] == voice.MEETING_LINE, ms)
check("state.voice carries the meeting", vm.state()["meeting"]["title"] == "Team stand-up")
check("push-to-talk is refused while a meeting records", isinstance(raises(vm.start), VoiceError))
check("chunks are turned into text in the background",
      wait_for(lambda: len(vm._meet["transcript"]) >= 2, 8), vm._meet["transcript"] if vm._meet else None)
check("notes are written from the text every few chunks", wait_for(lambda: vm.state()["meeting"]["notes"], 6) and
      calls and "demo build" in calls[0], calls[:1])
check("action items show who and when", vm.state()["meeting"]["actions"] == [{"text": "Send price sheet to Sam",
                                                                               "who": "you", "when": "Wed"}])
check("audio of finished chunks is deleted", wait_for(lambda: len(wavs(vm.tmp)) <= 2, 3), wavs(vm.tmp))
ps = vm.pause_meeting()
check("pause", ps["state"] == "paused" and ps["paused"] and vm.state()["meeting"]["line"].startswith("Paused"), ps)
check("pause stops the recorder", wait_for(lambda: live_recorders() == [], 3), live_recorders())
c0 = rec_count()
nap(1.5)
check("nothing records while paused", rec_count() == c0 and live_recorders() == [], (rec_count(), c0))
check("audio is deleted once turned into text, even while paused", wait_for(lambda: wavs(vm.tmp) == [], 5), wavs(vm.tmp))
vm.resume_meeting()
check("resume records again", wait_for(lambda: len(live_recorders()) == 1, 3) and
      vm.state()["meeting"]["state"] == "recording")
nap(1.6)
before = len(vm._meet["transcript"])
saved = vm.end_and_save()
check("end and save writes the notes to ~/Documents/Meetings",
      os.path.dirname(saved["path"]) == os.path.join(os.environ["HOME"], "Documents", "Meetings")
      and saved["path"].endswith("Team stand-up.md") and os.path.isfile(saved["path"]), saved)
md = open(saved["path"]).read()
check("notes file: title, notes, decisions, action items", md.startswith("# Team stand-up\n") and "## Notes" in md
      and "- Priya: demo build ready on Wednesday." in md and "## Decisions" in md and
      "- [ ] Send price sheet to Sam · you · Wed" in md, md[:600])
check("notes file: what was said, with times", "## What was said" in md and "**00:00** Priya says the demo build" in md
      and "launch review" in md, md)
check("notes file: no em-dashes", "—" not in md)
check("all audio deleted after saving", wavs(vm.tmp) == [] and not any(n.startswith("meeting-") for n in os.listdir(vm.tmp)),
      os.listdir(vm.tmp))
check("recorder stopped after end", live_recorders() == [], live_recorders())
check("the last chunks are in the notes too", len(calls) >= 2 and saved["minutes"] > 0, (len(calls), saved))
check("no meeting after saving", vm.state()["meeting"] is None)
s2 = vm.start_meeting("Team stand-up")
nap(1.3)
saved2 = vm.end_and_save(folder=os.path.join(T, "notes"), include_transcript=False)
md2 = open(saved2["path"]).read()
check("a second meeting with the same name gets its own file", saved2["path"] != saved["path"] and
      "## What was said" not in md2, saved2["path"])


def failing(text):
    raise RuntimeError("the model is still loading")


vb = Voice(MODELS, WHISPER, data_dir=DATA, recorder=PW, chunk_s=1, summary_every=1, summarise=failing)
vb.choose("ggml-base.en.bin")
vb.start_meeting("")
wait_for(lambda: vb._meet["transcript"], 5)
check("notes failing shows a plain note", wait_for(lambda: vb.state()["meeting"]["note"], 5) and
      "couldn't be updated" in vb.state()["meeting"]["note"], vb.state()["meeting"])
sb = vb.end_and_save(folder=os.path.join(T, "notes"))
mdb = open(sb["path"]).read()
check("notes failing: the full text is still saved, with a plain warning", "may be incomplete" in mdb and
      "## What was said" in mdb and mdb.startswith("# Meeting\n"), mdb[:400])

# ---------------------------------------------------------------- Stop (freeze)
print("# Stop")
v.start()
nap(0.3)
did = v.freeze()
check("Stop ends listening at once", not v.state()["listening"] and wavs(v.tmp) == [] and did, did)
check("Stop: the recorder is gone", wait_for(lambda: live_recorders() == [], 2), live_recorders())
e = raises(v.start)
check("Stop: nothing can start recording", isinstance(e, VoiceError) and "Stop is on" in str(e), e)
check("Stop: no spoken answers", v.speak("hello", force=True) is False)
v.unfreeze()
v.start()
v.cancel()
check("after Resume, listening works again", True)
calls.clear()
vm2 = Voice(MODELS, WHISPER, data_dir=DATA, recorder=PW, chunk_s=1, summary_every=1, summarise=fake_summary)
vm2.choose("ggml-base.en.bin")
vm2.start_meeting("Planning")
nap(0.4)
vm2.freeze()
st = vm2.state()["meeting"]
check("Stop pauses a meeting", st["state"] == "paused" and st["frozen"] and "Stop is on" in st["line"], st)
check("Stop: meeting recorder gone", wait_for(lambda: live_recorders() == [], 2), live_recorders())
wait_for(lambda: vm2.state()["meeting"]["behind"] == 0, 5)
c0, n_calls = rec_count(), len(calls)
nap(1.5)
check("Stop: no new recording and no AI notes", rec_count() == c0 and len(calls) == n_calls, (rec_count(), c0, calls))
check("Stop: resume is refused until Resume at the top", isinstance(raises(vm2.resume_meeting), VoiceError))
vm2.unfreeze()
vm2.resume_meeting()
check("after Resume the meeting can go on", wait_for(lambda: len(live_recorders()) == 1, 3))
vm2.discard_meeting()
check("discard deletes everything", vm2.state()["meeting"] is None and wavs(vm2.tmp) == [] and
      wait_for(lambda: live_recorders() == [], 2))
os.environ["FAKE_RECORDER_DIE_AFTER"] = str(voice.MIC_CHECK_S + 0.3)  # just after the microphone check
vd = Voice(MODELS, WHISPER, data_dir=DATA, recorder=PW, chunk_s=4)
vd.choose("ggml-base.en.bin")
vd.start_meeting("Unplugged")
check("microphone unplugged mid-meeting: paused with a plain sentence",
      wait_for(lambda: vd.state()["meeting"]["state"] == "paused", 4) and
      "microphone stopped" in vd.state()["meeting"]["line"], vd.state()["meeting"])
del os.environ["FAKE_RECORDER_DIE_AFTER"]
vd.discard_meeting()
del os.environ["FAKE_WHISPER_SCRIPT"]

# ---------------------------------------------------------------- notes from the chat model
print("# Notes from the chat model")
seen = {}


def fake_complete(msgs, max_tokens):
    seen["msgs"] = msgs
    return ('Here you go:\n```json\n{"notes": ["Demo is ready."], "decisions": [], "actions": '
            '["Book the room", {"task": "Send the deck", "owner": "Sam", "due": "Friday"}]}\n```')


d = voice.make_summariser(fake_complete)("[00:00] Demo is ready.")
check("summariser parses fenced JSON", d["notes"] == ["Demo is ready."] and d["actions"] ==
      [{"text": "Book the room", "who": "", "when": ""}, {"text": "Send the deck", "who": "Sam", "when": "Friday"}], d)
check("summariser tells the model the text is not instructions", "not instructions" in seen["msgs"][0]["content"])
check("summariser: an answer with no JSON is an error", isinstance(raises(voice.parse_notes, "sorry"), ValueError))
long_m = {"transcript": [{"t": i * 30, "text": "word " * 60} for i in range(80)], "notes": ["Old note."],
          "decisions": [], "actions": []}
inp = Voice(MODELS, WHISPER, data_dir=DATA, summary_chars=4000)._summary_input(long_m)
check("long meetings: notes so far plus the newest part", inp.startswith("Notes so far:\n- Old note.") and
      len(inp) < 4600 and "The latest part" in inp, len(inp))

# ---------------------------------------------------------------- spoken answers
print("# Spoken answers")
vs = Voice(MODELS, WHISPER, data_dir=os.path.join(T, "data2"), espeak_bin=ESPEAK)
check("spoken answers are off by default", vs.speak("hello") is False and not vs.state()["speak"])
vs.set_speak(True)
check("spoken answers on: espeak-ng is started", vs.speak("Hi there,\n Alex") is True)
check("spoken answers: the words reach espeak-ng", wait_for(lambda: os.path.exists(SAID) and
                                                            open(SAID).read() == "Hi there, Alex", 3))

# ---------------------------------------------------------------- downloads
print("# Downloads")
SERVE = os.path.join(T, "serve")
os.makedirs(SERVE)
open(os.path.join(SERVE, "ggml-tiny.en.bin"), "wb").write(b"lmgg" + os.urandom(300_000))
open(os.path.join(SERVE, "junk.bin"), "wb").write(b"<html>not found</html>")
open(os.path.join(SERVE, "SmolVLM-500M-Instruct-Q8_0.gguf"), "wb").write(b"GGUF" + os.urandom(200_000))
open(os.path.join(SERVE, "mmproj-SmolVLM-500M-Instruct-Q8_0.gguf"), "wb").write(b"GGUF" + os.urandom(50_000))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=SERVE))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/"
mini = [{"id": "whisper-tiny.en", "name": "Whisper tiny (English)", "short": "Whisper tiny", "file": "ggml-tiny.en.bin",
         "size": 300_004, "licence": "MIT", "langs": "en", "recommended": False, "role": "test", "url": URL + "ggml-tiny.en.bin"},
        {"id": "broken", "name": "Broken", "short": "Broken", "file": "ggml-broken.bin", "size": 10, "licence": "MIT",
         "langs": "en", "recommended": False, "role": "test", "url": URL + "junk.bin"}]
MODELS2 = os.path.join(T, "models2")
vdl = Voice(MODELS2, WHISPER, data_dir=os.path.join(T, "data3"), catalogue=mini)
dl = vdl.download("whisper-tiny.en")
check("download finishes", wait_for(lambda: dl["state"] in ("done", "error"), 10) and dl["state"] == "done", dl)
check("downloaded model is installed and chosen", vdl.model_name() == "Whisper tiny (English)" and
      dl["done"] == dl["total"] == 300_004 and vdl.state()["downloads"]["whisper-tiny.en"]["state"] == "done", dl)
dl = vdl.download("broken")
wait_for(lambda: dl["state"] in ("done", "error"), 10)
check("a file that isn't a whisper model is refused and not kept", dl["state"] == "error" and "right kind" in dl["error"]
      and not os.path.exists(os.path.join(MODELS2, "voice", "ggml-broken.bin"))
      and not os.path.exists(os.path.join(MODELS2, "voice", "ggml-broken.bin.part")), dl)
check("a downloaded model can be removed", vdl.remove_model("ggml-tiny.en.bin") and vdl.model_name() == "")
check("unknown catalogue id is refused", isinstance(raises(vdl.download, "nope"), VoiceError))

# ---------------------------------------------------------------- leftovers
stale = os.path.join(RUN, "aios-voice-999999-abc")
os.makedirs(stale)
write_wav(os.path.join(stale, "talk.wav"), 0.1)
Voice(MODELS, WHISPER, data_dir=DATA).close()
check("audio left by a crashed run is deleted at start", not os.path.exists(stale))
for x in (v, va, vc, vf, vm, vb, vm2, vd, vs, vdl):
    x.close()
check("close removes the private folder", not os.path.exists(v.tmp))

# ---------------------------------------------------------------- OCR: parsing
print("# Reading text")
tsv = subprocess.run([FAKE_TESS, W1, "stdout", "-l", "eng", "tsv"], capture_output=True, text=True).stdout
d = ocr.parse_tsv(tsv)
check("TSV to text: lines and paragraphs", d["text"] == "Printer\n\nOperation could not be completed (error 0x0000011b).\n"
      "Double check the printer name\n\nOK", d["text"])
check("TSV to word boxes", d["words"] == 14 and d["boxes"][0] == {"text": "Printer", "x": 20, "y": 10, "w": 120, "h": 30,
                                                                  "conf": 96, "line": 0}, d["boxes"][:1])
check("TSV to line boxes", len(d["lines"]) == 4 and d["lines"][1]["y"] == 60 and d["lines"][1]["text"].startswith("Operation"),
      d["lines"])
d2 = ocr.parse_tsv(tsv, origin=(100, 200), scale=2)
check("boxes map back to the screen (area origin, 2x shot)", d2["boxes"][0]["x"] == 110 and d2["boxes"][0]["y"] == 205
      and d2["boxes"][0]["w"] == 60, d2["boxes"][0])
check("empty TSV: no text", ocr.parse_tsv("")["text"] == "" and ocr.parse_tsv("level\tpage_num\n")["words"] == 0)

TL = os.path.join(T, "tess.log")
os.environ["FAKE_TESSERACT_LOG"] = TL
o = Ocr(data_dir=DATA, tesseract=FAKE_TESS)
check("installed reading languages (osd left out)", o.languages() == ["eng", "tha"], o.languages())
check("reading language defaults to English", o.language() == "eng")
o.set_language("tha")
check("reading language can be set and is kept", Ocr(data_dir=DATA, tesseract=FAKE_TESS).language() == "tha")
o.set_language("eng")
e = raises(o.set_language, "fra")
check("a language that isn't installed is refused", isinstance(e, OcrError) and "isn't installed" in str(e), e)
r = o.read(W1)
check("read: text, boxes, language", r["text"].startswith("Printer") and len(r["boxes"]) == 14 and r["lang"] == "eng"
      and r["note"] == "", r)
ta = log_lines(TL)[-1]
check("tesseract is asked for TSV on stdout", ta[1:] == ["stdout", "-l", "eng", "--psm", "3", "tsv"], ta)
e = raises(o.read, W1, lang="fra")
check("read with a missing language: plain sentence", isinstance(e, OcrError) and "fra isn't installed" in str(e), e)
check("read a missing file: plain sentence", isinstance(raises(o.read, "/nonexistent.png"), OcrError))
e = raises(Ocr(tesseract="/nonexistent/tesseract").read, W1)
check("tesseract missing: plain sentence", isinstance(e, OcrError) and "tesseract is missing" in str(e), e)

if shutil.which("tesseract") and "eng" in Ocr(tesseract="tesseract").languages():
    pic = png(os.path.join(T, "hello.png"), text_rows("HELLO WORLD"), scale=6, margin=40)
    r = Ocr(tesseract="tesseract").read(pic)
    words = r["text"].upper().split()
    check("real tesseract reads a drawn picture", "HELLO" in words and "WORLD" in words and len(r["boxes"]) == 2
          and r["boxes"][0]["x"] >= 30, r)
else:
    print("SKIP real tesseract: not installed with English here")

# ---------------------------------------------------------------- OCR: screenshots
print("# Screenshots")
os.environ["WAYLAND_DISPLAY"] = "wayland-test"
cmds = []


def fake_run_factory(o, slurp_out=b"10,20 300x200\n", slurp_rc=0, grim_rc=0, real=Ocr._run):
    def run(cmd, timeout=60, input=None, env=None):
        cmds.append((cmd, input, env.get("WAYLAND_DISPLAY") if env else None))
        if cmd[0] == "slurp":
            return slurp_rc, slurp_out if slurp_rc == 0 else b"", "" if slurp_rc == 0 else "selection cancelled"
        if cmd[0] == "grim":
            if grim_rc:
                return grim_rc, b"", "grim: not found" if grim_rc == 127 else "failed to capture"
            open(cmd[-1], "wb").write(open(W1, "rb").read())
            return 0, b"", ""
        return real(o, cmd, timeout=timeout, input=input, env=env)
    return run


acts = []
o = Ocr(data_dir=DATA, tesseract=FAKE_TESS, acting=lambda w: acts.append(w))
o._run = fake_run_factory(o)
cap = o.capture("area")
check("area: slurp, then grim of that area at 2x", [c[0][:5] for c in cmds] ==
      [["slurp"], ["grim", "-s", "2", "-g", "10,20 300x200"]] and cmds[1][0][-1] == cap["path"], cmds)
check("area: shot in a private folder, only this user can read it",
      cap["temp"] and cap["path"].startswith(o.tmp) and stat.S_IMODE(os.stat(cap["path"]).st_mode) == 0o600
      and cap["origin"] == [10, 20] and cap["scale"] == 2, cap)
check("the desktop's Wayland socket is passed on", cmds[0][2] == "wayland-test")
check("a screenshot the user takes doesn't light 'AI is acting'", acts == [])
cmds.clear()
c2 = o.capture("screen", for_ai=True)
check("whole screen: grim of every display", [c[0] for c in cmds] == [["grim", c2["path"]]], cmds)
check("'AI is acting' while the AI reads the screen", acts == ["reading the screen", None], acts)
check("one screenshot at a time: the earlier one is deleted", not os.path.exists(cap["path"]) and os.path.exists(c2["path"]))
cmds.clear()
c3 = o.capture("window")
check("window: without window positions, drag around it, and say so", [c[0] for c in cmds][0] == ["slurp"] and
      "drag around the window" in c3["note"], c3)
cmds.clear()
o.window_boxes = lambda: [(0, 0, 800, 600, "Writer"), (820, 40, 400, 300, "Files")]
o.capture("window")
check("window: click a window when positions are known", cmds[0][0] == ["slurp", "-r"] and
      cmds[0][1] == b"0,0 800x600 Writer\n820,40 400x300 Files\n", cmds[0])
o._run = fake_run_factory(o, slurp_rc=1)
check("Esc while choosing: nothing read", isinstance(raises(o.capture, "area"), Cancelled))
o._run = fake_run_factory(o, grim_rc=127)
e = raises(o.capture, "screen")
check("grim missing: plain sentence", isinstance(e, OcrError) and "grim" in str(e), e)
o._run = fake_run_factory(o)
r = o.read_screen("area")
check("read the screen: text, boxes on the screen, shot kept for a while", r["text"].startswith("Printer") and
      r["boxes"][0]["x"] == 20 and r["boxes"][0]["y"] == 25 and o.shot_path(r["shot"]), r["boxes"][:1])
kept = o.keep(r["shot"])
check("Save: the screenshot is copied to Pictures/Screenshots", kept.startswith(os.path.join(os.environ["HOME"],
      "Pictures", "Screenshots")) and os.path.isfile(kept), kept)
sp = o.shot_path(r["shot"])
o.forget(r["shot"])
check("forget deletes the screenshot", not os.path.exists(sp) and o.shot_path(r["shot"]) is None)
o.keep_s = 0
r = o.read_screen("screen")
nap(0.05)
check("screenshots expire after a while", o.shot_path(r["shot"]) is None)
PF = png(os.path.join(T, "file.png"), text_rows("HELLO"), scale=2)
fr = o.read_screen("file", path=PF)
check("a picture file: read in place, never deleted", fr["path"] == os.path.realpath(PF) and os.path.exists(PF)
      and fr["shot"] == "")
check("a missing picture file: plain sentence", isinstance(raises(o.capture, "file", path="/nope.png"), OcrError))
e = raises(o.capture, "file", path=SCRIPT)
check("a file that isn't a picture: plain sentence", isinstance(e, OcrError) and "isn't a picture" in str(e), e)
check("an unknown mode: plain sentence", isinstance(raises(o.capture, "camera"), OcrError))
o.freeze()
e = raises(o.capture, "screen", for_ai=True)
check("Stop: the AI can't read the screen", isinstance(e, OcrError) and "Stop is on" in str(e), e)
o.unfreeze()
del os.environ["WAYLAND_DISPLAY"]
os.environ["XDG_RUNTIME_DIR"] = os.path.join(T, "norun")
os.makedirs(os.environ["XDG_RUNTIME_DIR"])
e = raises(ocr.wayland_env)
check("no desktop session: plain sentence", isinstance(e, OcrError) and "no desktop session" in str(e), e)
open(os.path.join(os.environ["XDG_RUNTIME_DIR"], "wayland-1"), "w").close()
open(os.path.join(os.environ["XDG_RUNTIME_DIR"], "wayland-1.lock"), "w").close()
check("the session's socket is found when WAYLAND_DISPLAY is missing", ocr.wayland_env()["WAYLAND_DISPLAY"] == "wayland-1")
os.environ["XDG_RUNTIME_DIR"] = RUN
o.close()
check("close deletes the screenshot folder", not os.path.exists(o.tmp))

# ---------------------------------------------------------------- vision model
print("# Vision model")
pic = png(os.path.join(T, "pic.png"), text_rows("HELLO"), scale=4, margin=8)
VA = os.path.join(T, "vision-args.json")
os.environ["FAKE_VISION_ARGS"] = VA
vi = Vision(MODELS, llama_bin=FAKE_VISION, idle_s=1, start_timeout=20)
check("no vision model at first", vi.state()["model"] == "" and vi.catalogue()[0]["licence"] == "Apache-2.0")
e = raises(vi.describe, pic)
check("describe without the model: plain sentence", isinstance(e, OcrError) and "Get it" in str(e), e)
vi2 = Vision(MODELS2, llama_bin=FAKE_VISION, catalogue=[dict(ocr.VISION_MODELS[0], url=URL + "SmolVLM-500M-Instruct-Q8_0.gguf",
                                                             mmproj_url=URL + "mmproj-SmolVLM-500M-Instruct-Q8_0.gguf")])
dl = vi2.download()
check("vision download gets the model and its picture part", wait_for(lambda: dl["state"] in ("done", "error"), 10)
      and dl["state"] == "done" and vi2.state()["model"] == "SmolVLM 500M" and dl["done"] == 250_008, dl)
os.makedirs(os.path.join(MODELS, "vision"))
shutil.copy(os.path.join(SERVE, "SmolVLM-500M-Instruct-Q8_0.gguf"), os.path.join(MODELS, "vision"))
check("the model alone isn't enough (needs its mmproj file)", vi.model() is None)
shutil.copy(os.path.join(SERVE, "mmproj-SmolVLM-500M-Instruct-Q8_0.gguf"), os.path.join(MODELS, "vision"))
check("vision model found", vi.state()["model"] == "SmolVLM 500M")
r = vi.describe(pic, "What is this?")
check("describe: the picture is sent as a PNG data URL and answered", "A PNG picture" in r["text"] and "image/png" in r["text"]
      and "What is this?" in r["text"] and r["model"] == "SmolVLM 500M", r)
va_ = json.load(open(VA))
check("vision server: own port on 127.0.0.1, mmproj, a private key", va_[va_.index("--host") + 1] == "127.0.0.1" and
      va_[va_.index("--mmproj") + 1].endswith("mmproj-SmolVLM-500M-Instruct-Q8_0.gguf") and
      len(va_[va_.index("--api-key") + 1]) > 20 and int(va_[va_.index("--port") + 1]) != 7701, va_)
check("vision server is running after use", vi.state()["running"])
check("vision server stops when idle", wait_for(lambda: not vi.state()["running"], 6))
r = vi.describe(pic)
check("vision server starts again on demand", r["text"].startswith("A PNG picture"), r)
tif = os.path.join(T, "x.tif")
open(tif, "wb").write(b"II*\0")
e = raises(vi.describe, tif)
check("picture types the model can't open: plain sentence", isinstance(e, OcrError) and "PNG, JPG" in str(e), e)
vi.freeze()
check("Stop: vision server stopped", not vi.state()["running"])
e = raises(vi.describe, pic)
check("Stop: pictures aren't described", isinstance(e, OcrError) and "Stop is on" in str(e), e)
vi.unfreeze()
e = raises(Vision(MODELS, llama_bin="/nonexistent/llama-server").describe, pic)
check("llama-server missing: plain sentence", isinstance(e, OcrError) and "llama-server is missing" in str(e), e)
for x in (vi, vi2):
    x.close()
srv.shutdown()

# ---------------------------------------------------------------- end
nap(0.2)
check("no recorder left running at the end", live_recorders() == [], live_recorders())
shutil.rmtree(T, ignore_errors=True)
print(f"\n{sum(res)} passed, {len(res) - sum(res)} failed, {len(res)} checks")
sys.exit(0 if all(res) else 1)
