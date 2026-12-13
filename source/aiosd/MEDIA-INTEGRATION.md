# Media integration (voice, meeting notes, reading the screen, vision)

For the lead. Two new modules, both Python stdlib only, Apache-2.0:

| File | What it does |
|---|---|
| `aiosd/voice.py` | `Voice`: speech models (list, choose, download, remove), push-to-talk, meeting notes, voice notes from the phone and Telegram, optional spoken answers, Stop. `make_summariser()` builds the notes callback. |
| `aiosd/ocr.py` | `Ocr`: screenshots (grim + slurp), text with tesseract (TSV: text, word boxes, line boxes). `Vision`: optional small vision model through its own llama-server with `--mmproj`. `ocr.py` imports helpers from `voice.py`. |
| `tests/media_test.py` | 167 checks, `python3 tests/media_test.py`, about 25 s, no hardware needed. |
| `tests/fake_whisper.py`, `fake_recorder.py`, `fake_tesseract.py`, `fake_vision_server.py` | Stand-ins for whisper-cli, pw-record/arecord, tesseract, llama-server with a vision model. |

Nothing in `aiosd.py` was changed. Everything below is for you to paste or adapt.

## 1. What was tested, and what was not

Tested here (Ubuntu host, no sound card, no Wayland session, huggingface.co blocked): every code path with the
fakes, plus the real `/usr/bin/tesseract` 5.3.4 (eng) reading a picture drawn by the test, and real `ffmpeg`
converting OGG/Opus and 48 kHz WAV voice notes. **Not tested**: a real microphone through pw-record or arecord,
real Whisper models in whisper-cli (flags come from whisper.cpp's CLI as I know it; the code retries with basic
flags if an option is refused, and reads JSON, then .txt, then printed output), real grim/slurp in a labwc session,
the real SmolVLM model in llama-server, and espeak-ng speaking aloud. Please run the VM checks in section 9.

## 2. Construction (Service.__init__, the lead's place)

```python
import voice as voicemod          # module names: voice.py, ocr.py (aiosd adds its folder to sys.path)
import ocr as ocrmod

        # ---- v0.5 LEAD: phone, Telegram, voice and vision plug in here.
        notes = voicemod.make_summariser(
            lambda msgs, n: complete_once(msgs, max_tokens=n, temperature=0.2))
        self.voice = voicemod.Voice(
            models_dir(),                                  # speech models live in <models>/voice/
            whisper_bin=os.environ.get("AIOS_WHISPER_BIN", "/opt/aios/whisper/bin/whisper-cli"),
            data_dir=data_dir(),                           # keeps voice.json (chosen model, language, spoken answers)
            summarise=lambda text: notes(guard.clean(text)),   # meeting speech is outside text
            extra_dirs=[SYSTEM_MODELS, IMPORT_DIR])
        self.ocr = ocrmod.Ocr(data_dir=data_dir())       # keeps ocr.json (reading language)
        self.vision = ocrmod.Vision(models_dir(), llama_bin=LLAMA_BIN)
```

Full signatures:

```python
Voice(models_dir, whisper_bin=WHISPER_BIN, data_dir=None, recorder=None, cap_s=120, chunk_s=30, summary_every=3,
      summarise=None, threads=None, espeak_bin=None, catalogue=None, extra_dirs=(), summary_chars=12000,
      ffmpeg=None, gst=None)
  .models() -> {"installed":[{name,file,path,size,size_h,licence,english_only,removable,in_use}],
                "catalogue":[{id,name,short,file,size,size_h,licence,langs,recommended,role,url,installed,download}],
                "current": "Whisper base (English)", "language": "auto", "speak": False,
                "whisper": bool, "recorder": "pw-record"|"arecord"|""}
  .choose(name)              # file name, catalogue id or display name of an installed model
  .download(id) -> dl dict   # {"id","name","state":"starting|downloading|done|error","done","total","speed","error","path"}
  .cancel_download(id); .remove_model(file)
  .set_language("auto"|"en"|"th"...); .set_speak(bool)
  .start() -> {"listening": True, "line": "Listening · Whisper base voice model · stays on this computer", "cap_s": 120}
  .stop() -> {"text": "...", "note": "", "seconds": 3.2}      # blocks while whisper runs; audio deleted
  .cancel() -> {"ok": True}                                    # audio deleted, nothing returned
  .transcribe(wav_path) -> str          # 16 kHz mono WAV; the caller deletes the file
  .transcribe_bytes(audio, mime) -> str # voice notes: WAV as is, anything else through ffmpeg (or GStreamer)
  .start_meeting(title) -> meeting dict; .pause_meeting(); .resume_meeting()
  .end_and_save(folder=None, include_transcript=True)
        -> {"path", "notes", "decisions", "actions", "minutes", "note"}   # default folder ~/Documents/Meetings
  .discard_meeting() -> {"ok": True}    # end without saving, everything deleted
  .speak(text, force=False) -> bool; .stop_speaking()
  .freeze() -> ["listening stopped and the audio deleted", ...]; .unfreeze()
  .state() -> state.voice (section 4); .close()
Every user-facing failure raises voice.VoiceError with a plain sentence.

Ocr(data_dir=None, tesseract="tesseract", grim="grim", slurp="slurp", acting=None, keep_s=600, window_boxes=None,
    scale=2, ocr_threads=2)
  .read_screen(mode, path=None, for_ai=False, lang=None)
        -> {"text","boxes":[{text,x,y,w,h,conf,line}],"lines":[{text,x,y,w,h}],"words","conf","lang",
            "note","shot","mode","path"}       # boxes are in screen pixels
  .capture(mode, path=None, for_ai=False) -> {"id","path","temp","mode","origin","scale","note"}
  .read(path, lang=None, origin=(0,0), scale=1) -> as above without shot/mode
  .shot_path(id); .keep(id, folder=None, name=None) -> saved path (~/Pictures/Screenshots); .forget(id=None)
  .languages() -> ["eng", ...]; .language(); .set_language("eng" | "eng+tha")
  .freeze(); .unfreeze(); .state() -> {"busy","lang","shots"}; .close()
  modes: "area" | "window" | "screen" | "file". Errors: ocr.OcrError; Esc while choosing: ocr.Cancelled (a subclass).

Vision(models_dir, llama_bin=LLAMA_BIN, threads=None, idle_s=180, acting=None, start_timeout=240, catalogue=None, ctx=4096)
  .model() -> {"name","path","mmproj","size"} | None
  .catalogue() -> [{id,name,licence,repo,file,mmproj,size,size_h,role,url,mmproj_url,installed,download}]
  .download(id=None) -> dl dict; .remove_model()
  .describe(path, ask=None) -> {"text", "model"}     # starts llama-server on demand, stops it after idle_s
  .state() -> {"model": "SmolVLM 500M" | "", "running": bool, "download": dl | None}
  .freeze(); .unfreeze(); .stop(); .close()
```

## 3. Stop and Resume

In `Safety.stop()` (backend-core's file; you or they add it) and `Safety.resume()`:

```python
for part in (svc.voice, svc.ocr, svc.vision):
    if part is not None:
        part.freeze()            # resume(): part.unfreeze()
```

What freeze does: push-to-talk recording or transcribing is killed and its audio deleted; a meeting stops recording
at once and shows as paused ("Stop is on, so recording is paused."); chunks already recorded are still turned into
text on this computer, but the chat model writes no notes while Stop is on; Resume at the top does not restart the
microphone (the user presses Resume on the meeting card); espeak-ng is stopped; the vision server is stopped and
describe() refuses; the AI can't take screenshots; screenshots kept for Copy/Save are deleted. `freeze()` never
waits for a model or a transcription, so it is safe to call from the Stop handler.

Also, on service exit: `svc.voice.close(); svc.ocr.close(); svc.vision.close()`. Even after a crash, the next start
deletes audio and screenshots left in `$XDG_RUNTIME_DIR/aios-voice-<pid>-*` and `aios-screen-<pid>-*`.

## 4. State

`state_voice()` and `state_vision()` already call `.state()`. `state.voice` (contract fields plus additive ones):

```json
{"model": "Whisper base (English)", "listening": false, "transcribing": false,
 "line": "Listening · Whisper base voice model · stays on this computer", "listen_s": 0, "cap_s": 120,
 "speak": false, "frozen": false, "downloads": {"whisper-base.en": {"state","done","total","speed","error"}},
 "meeting": null | {"id","title","started","state":"recording|paused|saving","paused","frozen","heard_s",
                    "notes":["..."],"decisions":["..."],"actions":[{"text","who","when"}],
                    "behind": 0, "line": "Let everyone know you are recording. Audio stays on this computer and is deleted once notes are saved.",
                    "error": "", "note": ""}}
```

`state.vision`: `{"model": "SmolVLM 500M" | "", "running": false, "download": null | {...}}`.
For the desk: the mockup's "Moonshine voice model" line must come from `state.voice.line` (Alex chose Whisper);
in body7's card, show `decisions` as notes starting "Decision: ", and actions as `text · who · when`.
`meeting.line` is the sentence under the title (recording, paused, Stop, a microphone problem).

## 5. Endpoints (Handler.do_GET / do_POST)

Map `voicemod.VoiceError` and `ocrmod.OcrError` to 400 with `{"error": str(e)}`, like ValueError today.
These are direct user actions from the desk: no approval card, and the acting light stays off.

```python
            if p == "/api/voice/listen" and method == "POST":
                act = self.body().get("action")
                try:
                    if act == "start":
                        return self.send(200, s.voice.start())
                    if act == "stop":
                        r = s.voice.stop()
                        s.store.log("", "voice.listen", f"{r.get('seconds', 0)} s", "audio deleted")
                        return self.send(200, r)
                    if act == "cancel":
                        return self.send(200, s.voice.cancel())
                except voicemod.VoiceError as e:
                    return self.send(400, {"error": str(e)})
                return self.send(400, {"error": "action must be start, stop or cancel"})
            if p == "/api/voice/meeting" and method == "POST":
                b = self.body()
                act = b.get("action")
                try:
                    if act == "start":
                        return self.send(200, {"meeting": s.voice.start_meeting(b.get("title") or "")})
                    if act == "pause":
                        return self.send(200, {"meeting": s.voice.pause_meeting()})
                    if act == "resume":
                        return self.send(200, {"meeting": s.voice.resume_meeting()})
                    if act == "end":           # "End and save"
                        r = s.voice.end_and_save(include_transcript=b.get("transcript", True) is not False)
                        s.store.log("", "voice.meeting", os.path.basename(r["path"]), "saved, audio deleted")
                        return self.send(200, r)
                    if act == "discard":
                        return self.send(200, s.voice.discard_meeting())
                except voicemod.VoiceError as e:
                    return self.send(400, {"error": str(e)})
                return self.send(400, {"error": "action must be start, pause, resume, end or discard"})
            if p == "/api/voice/models" and method == "GET":
                return self.send(200, {**s.voice.models(), "vision": s.vision.catalogue()})
            if p == "/api/voice/model" and method == "POST":
                b = self.body()
                try:
                    if "language" in b:
                        s.voice.set_language(b["language"])
                    if "speak" in b:
                        s.voice.set_speak(bool(b["speak"]))
                    name = b.get("name") or ""
                    if name and b.get("remove"):
                        s.voice.remove_model(name)
                    elif name and b.get("cancel"):
                        s.voice.cancel_download(name)
                    elif name:
                        try:
                            s.voice.choose(name)        # installed: use it
                        except voicemod.VoiceError:     # not here yet: get it (unknown names raise again)
                            return self.send(200, {"download": s.voice.download(name)})
                except voicemod.VoiceError as e:
                    return self.send(400, {"error": str(e)})
                return self.send(200, s.voice.models())
            if p == "/api/ocr" and method == "POST":
                b = self.body()
                mode, path = b.get("mode") or "area", b.get("path")
                if mode == "file" and s.broker.blocked("file.read", Broker.norm(path or "")):
                    return self.send(400, {"error": "That file is in a protected place, so it isn't read."})
                try:
                    r = s.ocr.read_screen(mode, path=path, lang=b.get("lang"))
                except ocrmod.Cancelled as e:
                    return self.send(200, {"cancelled": True, "text": "", "note": str(e)})
                except ocrmod.OcrError as e:
                    return self.send(400, {"error": str(e)})
                if b.get("describe") and s.vision.model():          # "Describe pictures too"
                    try:
                        r["description"] = s.vision.describe(s.ocr.shot_path(r["shot"]) or r["path"])["text"]
                    except ocrmod.OcrError as e:
                        r["description_error"] = str(e)
                return self.send(200, r)
            if p == "/api/ocr/describe" and method == "POST":
                b = self.body()
                img = s.ocr.shot_path(b.get("shot")) or b.get("path") or ""
                if b.get("path") and s.broker.blocked("file.read", Broker.norm(img)):
                    return self.send(400, {"error": "That file is in a protected place, so it isn't read."})
                try:
                    return self.send(200, s.vision.describe(img, b.get("ask")))
                except ocrmod.OcrError as e:
                    return self.send(400, {"error": str(e)})
            if p == "/api/ocr/save" and method == "POST":            # only when the user asks to keep it
                try:
                    return self.send(200, {"path": s.ocr.keep(self.body().get("shot"))})
                except ocrmod.OcrError as e:
                    return self.send(400, {"error": str(e)})
            if p == "/api/ocr/forget" and method == "POST":           # overlay closed
                return self.send(200, {"ok": s.ocr.forget(self.body().get("shot"))})
            if p == "/api/ocr/vision" and method == "POST":           # "Get it" on the overlay
                act = self.body().get("action", "get")
                if act == "remove":
                    return self.send(200, {"ok": s.vision.remove_model()})
                if act == "cancel":
                    for d in s.vision.downloads.values():
                        d["cancel"] = True
                    return self.send(200, {"ok": True})
                return self.send(200, {"download": s.vision.download()})
```

`resume`, `discard`, `/api/ocr/save`, `/api/ocr/forget`, `/api/ocr/vision` are additive to the contract.
"Copy text" is the desk's own wl-copy of `text`. "Ask what this means" and "Translate" start a task whose request
names the job; put the screen text into it as outside text (next section), not as the user's own words.

Voice notes for the phone and Telegram (both call `self.a.transcribe(audio_bytes, mime)` and expect a string):

```python
    def transcribe(self, audio, mime):          # on the adapter you give phone.py / telegram.py
        try:
            return svc.voice.transcribe_bytes(audio, mime)
        except voicemod.VoiceError as e:
            svc.store.log("", "voice.note", mime, "failed: " + str(e))
            return ""                            # they then say "No words were heard in the voice note."
```

OGG/Opus (Telegram) and WebM/Opus (phone browsers) need `ffmpeg` (or `gst-launch-1.0` with the base and good
plugins) in the image; whisper-cli reads only WAV unless it was built with ffmpeg. Tested here with real ffmpeg.

## 6. AI tools

No AI tool can start the microphone: listening and meetings start only from the desk.

```python
    _fn("read_screen", "Read the text on the user's screen, on this computer. 'what' is 'whole screen' (default), "
        "'area' (the user drags around it) or 'window'. Asks the user each time.",
        {"what": {"type": "string", "enum": ["whole screen", "area", "window"]}}, []),
    _fn("describe_image", "Describe a picture with the small vision model on this computer: a picture file, or "
        "'last' for the screenshot read_screen just took. Needs the user's OK for a file.",
        {"path": S, "question": S}, ["path"]),
```

- Add `"screen.read"` to `EACH_TIME` (a card every time, never a standing grant) and to `ASK_VERBS`
  (`"read the screen"`); add `"read_screen"` and `"describe_image"` to `safety.ACTING_TOOLS` and `"screen.read"` to
  `safety.ACT_KINDS` so Stop refuses them like other acts.
- In `Agent.outside()`, add `"screen"` and `"image"` to the source tuple that always taints, and
  `"screen": "The screen", "image": "A picture"` to the `who` words.
- Add both to `TOOL_WORDS` ("Screen reading", "Vision model") and to the system prompt's tool sentence.

```python
            if name == "read_screen":
                mode = {"area": "area", "window": "window"}.get((args.get("what") or "").lower(), "screen")
                where = {"screen": "the whole screen", "area": "an area you choose", "window": "a window you choose"}[mode]
                task.step(f"Asking to read {where}")
                if not b.ask(task, "screen.read", where, "The model wants to read the text on your screen. "
                             "Nothing is saved.", extra={"card": {"type": "system", "what": "screenshot",
                             "rows": [{"label": "Read", "from": "", "to": where}],
                             "why": "To answer you, the AI needs the text on your screen.",
                             "note": "Reading happens on this computer. Nothing is saved unless you ask.",
                             "allow_minor_box": False}}):
                    return "The user did not allow this."
                try:
                    with self.svc.safety.acting(task, "reading the screen", "screen"):
                        r = self.svc.ocr.read_screen(mode, for_ai=True)
                except ocrmod.Cancelled:
                    return "The user didn't choose anything to read."
                except ocrmod.OcrError as e:
                    return f"Error: {e}"
                task._last_shot = r["shot"]
                self.svc.actions.add(task, "screen.read", f"Read {where} ({r['words']} words)", r["text"][:400],
                                     asked=task._asked)
                body = self.outside(task, "the screen", r["text"] or "(no text found)", source="screen")
                task.add_evidence("the screen", body)
                return body[:TEXT_LIMIT] + (f"\n[{r['note']}]" if r["note"] else "")
            if name == "describe_image":
                pth = args.get("path") or ""
                if pth == "last":
                    img = self.svc.ocr.shot_path(getattr(task, "_last_shot", None))
                    if not img:
                        return "There is no recent screenshot. Use read_screen first."
                else:
                    img = Broker.norm(pth)
                    if not b.ask(task, "file.read", img, "The model wants to look at this picture."):
                        return "The user did not allow this."
                try:
                    with self.svc.safety.acting(task, "looking at a picture", "screen"):
                        r = self.svc.vision.describe(img, args.get("question"))
                except ocrmod.OcrError as e:
                    return f"Error: {e}"
                self.svc.actions.add(task, "image.describe", f"Described {os.path.basename(img)}", r["text"][:400],
                                     asked=task._asked)
                return self.outside(task, "the picture", r["text"], source="image")
```

The `acting` callback on `Ocr`/`Vision` is optional; with `svc.safety.acting(...)` around the call you don't need it.
`for_ai=True` is still required: it makes capture refuse while Stop is on.

## 7. Models for the catalogue

Speech (Whisper, MIT, whisper.cpp ggml files; Alex chose MIT voice models). Already in `voice.SPEECH_MODELS`; the
download is done by `Voice.download()` (not `Library`, whose download insists on the GGUF header; whisper files
start with `lmgg`). Files go to `models_dir()/voice/`, so `Library.installed()` (top folder only) doesn't list them
as chat models, and `protected_paths()` already covers them.

| id | name | file | size | URL |
|---|---|---|---|---|
| whisper-base.en | Whisper base (English), recommended | ggml-base.en.bin | about 148 MB | https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin |
| whisper-base | Whisper base (many languages), recommended | ggml-base.bin | about 148 MB | .../resolve/main/ggml-base.bin |
| whisper-small | Whisper small (many languages) | ggml-small.bin | about 488 MB | .../resolve/main/ggml-small.bin |
| whisper-small.en | Whisper small (English) | ggml-small.en.bin | about 488 MB | .../resolve/main/ggml-small.en.bin |
| whisper-tiny.en | Whisper tiny (English) | ggml-tiny.en.bin | about 78 MB | .../resolve/main/ggml-tiny.en.bin |

Checksums: whisper.cpp's `models/README.md` publishes SHA-1 sums for these files. I remember them as
base.en `137c40403d78fd54d454da0f9bd998f78703390c`, base `465707469ff3a37a2b9b8d8f89f2f99de7299dac`,
small `55356645c2b361a969dfd0ef2c5a50d530afd8d5`, small.en `db8a495a91d927739e50b3fc1cc4c6b8f6c2d022`,
tiny.en `c78c86eb1a8faa21b369bcd33207cc90d64ae9df`, but that is from memory and **not verified** (huggingface.co is
blocked here), so the code does not check them. Verify on a machine that can download before adding a check.
The code checks the file header and the HTTP length.

Vision (optional, Apache-2.0): **SmolVLM 500M Instruct** (HuggingFaceTB, Apache-2.0) as GGUF from
`ggml-org/SmolVLM-500M-Instruct-GGUF`, which llama.cpp's multimodal docs list:

| part | file | size | URL |
|---|---|---|---|
| model | SmolVLM-500M-Instruct-Q8_0.gguf | about 437 MB | https://huggingface.co/ggml-org/SmolVLM-500M-Instruct-GGUF/resolve/main/SmolVLM-500M-Instruct-Q8_0.gguf |
| picture part | mmproj-SmolVLM-500M-Instruct-Q8_0.gguf | about 109 MB | https://huggingface.co/ggml-org/SmolVLM-500M-Instruct-GGUF/resolve/main/mmproj-SmolVLM-500M-Instruct-Q8_0.gguf |

Sizes and exact file names are from memory and not verified; if a name 404s, `Vision.download()` asks the Hugging
Face API for the file ending in `Instruct-Q8_0.gguf` / the mmproj file ending in `Q8_0.gguf` (the same rule
`Library.resolve` uses). No sha256 known. Together about 0.55 GB, not the mockup's 1.1 GB: show
`vision.catalogue()[0]["size_h"]` in "Uses a small vision model, … optional". (The f16 files are about 1 GB
together and slower on a CPU; Q8_0 reads the same.) It describes pictures in English only. Files go to
`models_dir()/vision/` (again out of `Library.installed()`). If you prefer `Library` to own all downloads, give
both files to it with that folder as the destination; `Vision.model()` only needs a model GGUF and an `mmproj*.gguf`
in that folder.

The vision server is a second llama-server: `-m … --mmproj … --host 127.0.0.1 --port <free> -c 4096 -t <≤4>
--no-webui --api-key <random>`. The key means sandboxed commands with network access can't use it. It starts on
the first describe (a few seconds on a CPU) and stops after 3 idle minutes. It needs a llama-server new enough to
take `--mmproj` (multimodal server support arrived in llama.cpp in 2025); check the ISO's build.

## 8. Behaviour the user should know (for docs and the desk)

- Push-to-talk records at most 2 minutes; the answer then says "Recording stopped at 2 minutes, the longest one
  recording can be." Audio is in RAM (`$XDG_RUNTIME_DIR`), deleted as soon as it is text, also on error or cancel.
- Meetings record in 30-second pieces; between pieces there is a gap of roughly a tenth of a second where a word
  can be lost. Each piece is deleted once it is text. Notes are rewritten by the chat model every 3 pieces (about
  every 1.5 minutes) and at the end; they compete with other tasks for the one chat model. Speech recognition has
  no speaker names: "who" in action items is only filled when someone says a name. Long meetings send the model
  the notes so far plus the newest ~12,000 characters.
- If the chat model is not loaded or fails, the notes file still holds the full text, with a plain warning.
- Notes are Markdown in `~/Documents/Meetings/YYYY-MM-DD HHMM <title>.md`, with notes, decisions, action items
  (`- [ ]` lines) and, by default, "What was said" with times.
- Whole screen covers every display. Window: labwc doesn't tell other programs where windows are, so the user
  drags around the window and the overlay says so (`note`). If you ever have window positions, pass
  `Ocr(window_boxes=lambda: [(x, y, w, h, "title"), ...])` and the user just clicks a window.
- Area and window shots are taken at twice the size (`grim -s 2`), which tesseract reads better; boxes are
  returned in screen pixels either way. Screenshots are deleted after 10 minutes, at the next capture, when the
  overlay is closed (`/api/ocr/forget`) or at Stop, unless the user presses Save.
- Reading languages: only the tesseract language packs in the image (English now). `Ocr.set_language("eng+tha")`
  works once `tesseract-ocr-tha` is installed.
- Spoken answers (espeak-ng) are off by default; `Voice.speak(answer)` does nothing until `set_speak(True)`.
- Whisper models sometimes invent a short sentence ("Thank you.") on silence; non-speech markers like
  `[BLANK_AUDIO]` and `(music)` are removed.

## 9. ISO needs and VM checks

Packages: whisper-cli at `/opt/aios/whisper/bin/whisper-cli`, `pipewire-bin` (pw-record) or `alsa-utils`
(arecord), `grim`, `slurp`, `tesseract-ocr` + `tesseract-ocr-eng`, `espeak-ng` (optional), `ffmpeg` (voice notes
from the phone and Telegram), llama-server with `--mmproj`. aiosd must run inside the user's session (it needs
`XDG_RUNTIME_DIR` for PipeWire; a missing `WAYLAND_DISPLAY` is found from the runtime folder).

On a VM with a microphone (or a PipeWire null source) and a downloaded ggml-base.en.bin:
1. `POST /api/voice/listen {"action":"start"}`, speak, `{"action":"stop"}`: words come back; `ls $XDG_RUNTIME_DIR/aios-voice-*` is empty.
2. Meeting for 2 minutes, Pause, Resume, End and save: a notes file appears; no `.wav` is left.
3. Press Stop during a meeting: `pgrep pw-record` finds nothing.
4. `POST /api/ocr {"mode":"screen"}` in the labwc session: text of the screen comes back; area mode shows slurp.
5. Get the vision model, `POST /api/ocr/describe {"shot": "<id>"}`: a description; after 3 minutes `pgrep -f mmproj` is empty.

## 10. Tests

`python3 tests/media_test.py` prints PASS/FAIL lines and `N passed, M failed, N checks`; exit code 0 when all pass.
It needs nothing outside the repository; with `/usr/bin/tesseract` (eng) it also checks real OCR, and with
`ffmpeg` it checks converted voice notes (both skipped with a SKIP line when missing).
