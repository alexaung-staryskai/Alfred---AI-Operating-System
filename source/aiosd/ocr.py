"""Read the screen for Agent-OS: screenshots (grim + slurp on Wayland), text with tesseract, and an optional small
vision model that describes pictures (llama.cpp's llama-server with --mmproj), all on this computer.

  * capture(mode): "area" (drag with slurp), "window" (pick a window when the desktop can say where windows are,
    otherwise drag around it), "screen" (every display), "file" (a picture the user chose).
  * Screenshots go to a private folder in RAM and are deleted after a few minutes, on forget(), or at the next
    capture, unless the user asks to keep one (keep()).
  * read(path): text and word boxes from `tesseract <img> stdout tsv`.
  * Vision.describe(path, ask): starts its own llama-server on a free local port when needed (with a random key so
    other programs can't use it), sends the picture as a data URL to /v1/chat/completions, and stops it when idle.
  * acting(what) is called with "reading the screen" while a screenshot is taken for the AI, and with None after.

Python standard library only. Licensed under the Apache License, Version 2.0. See LICENSE.
"""
import base64
import glob
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid

from voice import GGUF_MAGIC, VoiceError, fetch, human, private_dir, remove

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".pnm", ".pbm", ".pgm", ".ppm", ".tif", ".tiff", ".webp", ".gif")
VISION_EXT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".bmp": "image/bmp", ".gif": "image/gif"}
LLAMA_BIN = os.environ.get("AIOS_LLAMA_BIN", "/opt/aios/llama/bin/llama-server")
FILE_LIMIT = 40 * 1024 * 1024

# Optional vision model (Apache-2.0). Files are taken from the repo by exact name; if a name changed upstream, the
# file whose name ends with `pattern` (or `mmproj_pattern`) is used instead.
VISION_MODELS = [
    {"id": "smolvlm-500m", "name": "SmolVLM 500M", "licence": "Apache-2.0", "repo": "ggml-org/SmolVLM-500M-Instruct-GGUF",
     "file": "SmolVLM-500M-Instruct-Q8_0.gguf", "pattern": "Instruct-Q8_0.gguf", "size": 437_000_000,
     "mmproj": "mmproj-SmolVLM-500M-Instruct-Q8_0.gguf", "mmproj_pattern": "Q8_0.gguf", "mmproj_size": 109_000_000,
     "role": "Describes pictures and screenshots in English. Small and quick enough for any computer here."},
]
for _v in VISION_MODELS:
    _v["url"] = f"https://huggingface.co/{_v['repo']}/resolve/main/{_v['file']}"
    _v["mmproj_url"] = f"https://huggingface.co/{_v['repo']}/resolve/main/{_v['mmproj']}"
    assert _v["licence"] in ("Apache-2.0", "MIT"), _v["id"]


class OcrError(Exception):
    """A plain sentence the desk can show as it is."""


class Cancelled(OcrError):
    pass


def wayland_env():
    """The environment grim and slurp need. A service started outside the desktop may lack WAYLAND_DISPLAY: then
    the session's socket is looked up in the runtime folder."""
    env = dict(os.environ)
    run = env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    env["XDG_RUNTIME_DIR"] = run
    if env.get("WAYLAND_DISPLAY"):
        return env
    socks = sorted(p for p in glob.glob(os.path.join(run, "wayland-*")) if not p.endswith(".lock"))
    if not socks:
        raise OcrError("I can't see the screen from here: no desktop session was found.")
    env["WAYLAND_DISPLAY"] = os.path.basename(socks[0])
    return env


def parse_tsv(tsv, origin=(0, 0), scale=1.0, min_conf=0):
    """tesseract's TSV to {"text", "boxes", "lines", "words", "conf"}. Boxes are in screen pixels when origin and
    scale say where the picture came from (a screenshot taken at scale 2 of the area starting at origin)."""
    rows = [r.split("\t") for r in (tsv or "").splitlines() if r.strip()]
    if not rows:
        return {"text": "", "boxes": [], "lines": [], "words": 0, "conf": 0}
    head = rows[0]
    if "level" in head and "text" in head:
        idx = {k: i for i, k in enumerate(head)}
        rows = rows[1:]
    else:
        idx = {k: i for i, k in enumerate(["level", "page_num", "block_num", "par_num", "line_num", "word_num",
                                           "left", "top", "width", "height", "conf", "text"])}
    ox, oy = origin
    sc = float(scale or 1)
    words, lines, order = [], {}, []
    for r in rows:
        try:
            if int(r[idx["level"]]) != 5:
                continue
            conf = float(r[idx["conf"]])
            text = r[idx["text"]].strip() if len(r) > idx["text"] else ""
            key = (int(r[idx["page_num"]]), int(r[idx["block_num"]]), int(r[idx["par_num"]]), int(r[idx["line_num"]]))
            x, y, w, h = (int(r[idx[k]]) for k in ("left", "top", "width", "height"))
        except (ValueError, IndexError, KeyError):
            continue
        if conf < 0 or not text or conf < min_conf:
            continue
        b = {"text": text, "x": round(ox + x / sc), "y": round(oy + y / sc), "w": round(w / sc), "h": round(h / sc),
             "conf": round(conf), "line": 0}
        if key not in lines:
            lines[key] = []
            order.append(key)
        lines[key].append(b)
        words.append(b)
    out_lines, text_parts, prev = [], [], None
    for n, key in enumerate(order):
        ws = lines[key]
        for b in ws:
            b["line"] = n
        lt = " ".join(b["text"] for b in ws)
        x0, y0 = min(b["x"] for b in ws), min(b["y"] for b in ws)
        x1, y1 = max(b["x"] + b["w"] for b in ws), max(b["y"] + b["h"] for b in ws)
        out_lines.append({"text": lt, "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0})
        if prev is not None and key[:3] != prev[:3]:
            text_parts.append("")        # a new paragraph or block
        text_parts.append(lt)
        prev = key
    conf = round(sum(b["conf"] for b in words) / len(words)) if words else 0
    return {"text": "\n".join(text_parts).strip(), "boxes": words, "lines": out_lines, "words": len(words), "conf": conf}


GEOM = re.compile(r"^\s*(-?\d+),(-?\d+)\s+(\d+)x(\d+)")


class Ocr:
    def __init__(self, data_dir=None, tesseract="tesseract", grim="grim", slurp="slurp", acting=None, keep_s=600,
                 window_boxes=None, scale=2, ocr_threads=2):
        self.data_dir = data_dir
        self.tesseract, self.grim, self.slurp = tesseract, grim, slurp
        self.acting = acting
        self.keep_s = keep_s
        self.window_boxes = window_boxes    # optional: () -> [(x, y, w, h, label)] of open windows
        self.scale = scale                   # area and window shots are taken larger, which tesseract reads better
        self.ocr_threads = ocr_threads
        self.tmp = private_dir("aios-screen-")
        self.lock = threading.RLock()
        self.shots = {}                      # id -> {"path", "taken", "origin", "scale"}
        self.busy = ""
        self.frozen = False
        self.settings = {"lang": "eng"}
        self._load()

    # ---- settings
    def _spath(self):
        return os.path.join(self.data_dir, "ocr.json") if self.data_dir else None

    def _load(self):
        try:
            with open(self._spath()) as f:
                d = json.load(f)
            if isinstance(d.get("lang"), str):
                self.settings["lang"] = d["lang"]
        except (OSError, TypeError, ValueError):
            pass

    def _save(self):
        if not self._spath():
            return
        try:
            os.makedirs(self.data_dir, exist_ok=True)
            with open(self._spath() + ".new", "w") as f:
                json.dump(self.settings, f)
            os.replace(self._spath() + ".new", self._spath())
        except OSError:
            pass

    def _run(self, cmd, timeout=60, input=None, env=None):
        """Run a program; returns (returncode, stdout bytes, stderr text). Tests replace this."""
        try:
            r = subprocess.run(cmd, input=input, capture_output=True, timeout=timeout, env=env)
        except FileNotFoundError:
            return 127, b"", f"{cmd[0]}: not found"
        except subprocess.TimeoutExpired:
            return 124, b"", "timed out"
        return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace")

    def languages(self):
        rc, out, err = self._run([self.tesseract, "--list-langs"], timeout=20)
        if rc == 127:
            return []
        langs = []
        for ln in (out.decode("utf-8", "replace") + "\n" + err).splitlines():
            ln = ln.strip()
            if re.fullmatch(r"[A-Za-z_]{3,}(?:_[a-z]+)?", ln) and ln != "osd":
                langs.append(ln)
        return sorted(set(langs))

    def language(self):
        return self.settings["lang"]

    def set_language(self, lang):
        lang = (lang or "eng").strip()
        have = self.languages()
        missing = [x for x in lang.split("+") if x not in have]
        if not lang or missing:
            raise OcrError(f"Reading {', '.join(missing) or 'that language'} isn't installed on this computer.")
        self.settings["lang"] = lang
        self._save()
        return lang

    # ---- screenshots
    def capture(self, mode, path=None, for_ai=False, output=None):
        """Take a screenshot or accept a picture file. Returns {"id", "path", "temp", "mode", "origin", "scale",
        "note"}. Raises Cancelled when the user pressed Esc instead of choosing."""
        if self.frozen and for_ai:
            raise OcrError("Stop is on, so the screen isn't read.")
        mode = (mode or "").lower()
        if mode == "file":
            return self._file(path)
        if mode not in ("area", "window", "screen"):
            raise OcrError("Choose what to read: an area, a window, the whole screen or a picture file.")
        self._expire()
        env = wayland_env()
        if for_ai and self.acting:
            self.acting("reading the screen")
        try:
            with self.lock:
                self.busy = "capturing"
            sid = uuid.uuid4().hex[:10]
            out = os.path.join(self.tmp, f"shot-{sid}.png")
            note, origin, scale = "", (0, 0), 1
            if mode == "screen":
                cmd = [self.grim] + (["-o", output] if output else []) + [out]
            else:
                geom, note = self._choose(mode, env)
                m = GEOM.match(geom)
                if not m:
                    raise OcrError("The chosen area couldn't be understood, so nothing was read.")
                origin, scale = (int(m.group(1)), int(m.group(2))), self.scale
                cmd = [self.grim, "-s", str(scale), "-g", f"{m.group(1)},{m.group(2)} {m.group(3)}x{m.group(4)}", out]
            rc, _, err = self._run(cmd, timeout=30, env=env)
            if rc == 127:
                raise OcrError("Screenshots aren't possible: the screenshot program (grim) is missing.")
            if rc != 0 or not os.path.isfile(out):
                remove(out)
                raise OcrError("The screenshot didn't work." + (f" ({' '.join(err.split())[:200]})" if err.strip() else ""))
            os.chmod(out, 0o600)
            with self.lock:
                for old in list(self.shots):        # one screenshot at a time is kept, unless saved
                    self.forget(old)
                self.shots[sid] = {"path": out, "taken": time.time(), "origin": origin, "scale": scale}
            return {"id": sid, "path": out, "temp": True, "mode": mode, "origin": list(origin), "scale": scale,
                    "note": note}
        finally:
            with self.lock:
                self.busy = ""
            if for_ai and self.acting:
                self.acting(None)

    def _choose(self, mode, env):
        """slurp: the user drags an area, or clicks one of the boxes given on its input (windows)."""
        note, stdin = "", None
        cmd = [self.slurp]
        if mode == "window":
            boxes = []
            if self.window_boxes:
                try:
                    boxes = [b for b in (self.window_boxes() or []) if len(b) >= 4 and b[2] > 0 and b[3] > 0]
                except Exception:  # noqa: BLE001
                    boxes = []
            if boxes:
                stdin = "".join(f"{int(b[0])},{int(b[1])} {int(b[2])}x{int(b[3])}"
                                f"{(' ' + str(b[4]).replace(chr(10), ' ')[:60]) if len(b) > 4 else ''}\n" for b in boxes).encode()
                cmd = [self.slurp, "-r"]
            else:
                note = "This desktop doesn't tell apps where windows are, so drag around the window you want."
        rc, out, err = self._run(cmd, timeout=180, input=stdin, env=env)
        if rc != 0 and stdin is not None and re.search(r"invalid option|unknown option|usage", err, re.I):
            rc, out, err = self._run([self.slurp], timeout=180, input=stdin, env=env)   # an older slurp without -r
        if rc == 127:
            raise OcrError("Choosing an area isn't possible: the area picker (slurp) is missing. "
                           "Use Whole screen instead.")
        if rc != 0:
            raise Cancelled("Nothing was chosen, so nothing was read.")
        return out.decode("utf-8", "replace").strip(), note

    def _file(self, path):
        p = os.path.realpath(os.path.expanduser(path or ""))
        if not path or not os.path.isfile(p):
            raise OcrError("That picture file wasn't found.")
        if not p.lower().endswith(IMAGE_EXT):
            raise OcrError("That file isn't a picture I can read. Try a PNG or JPG.")
        if os.path.getsize(p) > FILE_LIMIT:
            raise OcrError("That picture is too large to read (more than 40 MB).")
        return {"id": "", "path": p, "temp": False, "mode": "file", "origin": [0, 0], "scale": 1, "note": ""}

    def _expire(self):
        with self.lock:
            for sid, s in list(self.shots.items()):
                if time.time() - s["taken"] > self.keep_s:
                    self.forget(sid)

    def shot_path(self, sid):
        self._expire()
        s = self.shots.get(sid or "")
        return s["path"] if s else None

    def forget(self, sid=None):
        """Delete a screenshot (or all of them)."""
        with self.lock:
            ids = [sid] if sid else list(self.shots)
            for i in ids:
                s = self.shots.pop(i, None)
                if s:
                    remove(s["path"])
        return True

    def keep(self, sid, folder=None, name=None):
        """The user asked to save the screenshot: copy it to ~/Pictures/Screenshots (or folder)."""
        src = self.shot_path(sid)
        if not src:
            raise OcrError("That screenshot is gone; screenshots are deleted after a few minutes unless saved.")
        folder = os.path.expanduser(folder or "~/Pictures/Screenshots")
        os.makedirs(folder, exist_ok=True)
        base = re.sub(r"[^\w\- ]+", "", name or "").strip() or time.strftime("Screenshot %Y-%m-%d %H%M%S")
        dest = os.path.join(folder, base + ".png")
        n = 2
        while os.path.exists(dest):
            dest = os.path.join(folder, f"{base} ({n}).png")
            n += 1
        shutil.copyfile(src, dest)
        return dest

    # ---- text
    def read(self, path, lang=None, origin=(0, 0), scale=1):
        """Text from a picture: {"text", "boxes", "lines", "words", "conf", "lang", "note"}."""
        lang = lang or self.language()
        if not os.path.isfile(path or ""):
            raise OcrError("That picture file wasn't found.")
        with self.lock:
            self.busy = "reading"
        try:
            env = dict(os.environ, OMP_THREAD_LIMIT=str(self.ocr_threads))
            rc, out, err = self._run([self.tesseract, path, "stdout", "-l", lang, "--psm", "3", "tsv"], timeout=120, env=env)
        finally:
            with self.lock:
                self.busy = ""
        if rc == 127:
            raise OcrError("Reading text isn't possible: tesseract is missing on this computer.")
        if rc == 124:
            raise OcrError("Reading the text took too long, so I stopped. Try a smaller area.")
        if rc != 0:
            if re.search(r"Failed loading language|Error opening data file", err):
                raise OcrError(f"Reading {lang} isn't installed on this computer.")
            if re.search(r"pixRead|Unsupported image|Error in pix|Image file .* cannot be read|cannot read", err, re.I):
                raise OcrError("That picture couldn't be opened. Try a PNG or JPG.")
            raise OcrError("Reading the text didn't work." + (f" ({' '.join(err.split())[:200]})" if err.strip() else ""))
        d = parse_tsv(out.decode("utf-8", "replace"), origin, scale)
        d["lang"] = lang
        d["note"] = ("No text was found there." if not d["text"] else
                     "Some words may be wrong: the text was hard to read." if d["conf"] < 55 else "")
        return d

    def read_screen(self, mode, path=None, for_ai=False, lang=None):
        """capture() and read() in one: {"text", "boxes", "lines", "shot", "mode", "note", ...}. The screenshot is
        kept (as "shot") a few minutes for describe, Copy or Save, then deleted."""
        cap = self.capture(mode, path=path, for_ai=for_ai)
        try:
            d = self.read(cap["path"], lang=lang, origin=cap["origin"], scale=cap["scale"])
        except OcrError:
            if cap["temp"]:
                self.forget(cap["id"])
            raise
        d["shot"] = cap["id"]
        d["mode"] = cap["mode"]
        d["path"] = "" if cap["temp"] else cap["path"]
        d["note"] = " ".join(x for x in (cap["note"], d["note"]) if x)
        return d

    def freeze(self):
        self.frozen = True
        self.forget()

    def unfreeze(self):
        self.frozen = False

    def state(self):
        return {"busy": self.busy, "lang": self.language(), "shots": len(self.shots)}

    def close(self):
        self.forget()
        shutil.rmtree(self.tmp, ignore_errors=True)


# ---------------------------------------------------------------- the optional vision model
def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Vision:
    def __init__(self, models_dir, llama_bin=LLAMA_BIN, threads=None, idle_s=180, acting=None, start_timeout=240,
                 catalogue=None, ctx=4096):
        self.folder = os.path.join(models_dir, "vision")
        self.llama_bin = llama_bin
        self.threads = threads or max(1, min(4, (os.cpu_count() or 2)))
        self.idle_s, self.start_timeout, self.ctx = idle_s, start_timeout, ctx
        self.acting = acting
        self.catalogue_list = catalogue or VISION_MODELS
        self.lock = threading.RLock()
        self.proc, self.port, self.key, self.last_used, self.log = None, None, None, 0.0, None
        self.frozen = False
        self.downloads = {}
        self.tmp = private_dir("aios-vision-")

    def model(self):
        """{"name", "path", "mmproj"} of the vision model on this computer, or None."""
        try:
            names = sorted(n for n in os.listdir(self.folder) if n.endswith(".gguf"))
        except OSError:
            return None
        proj = [n for n in names if n.lower().startswith("mmproj")]
        main = [n for n in names if not n.lower().startswith("mmproj")]
        if not proj or not main:
            return None
        c = next((x for x in self.catalogue_list if x["file"] == main[0]), None)
        return {"name": c["name"] if c else re.sub(r"\.gguf$", "", main[0]), "path": os.path.join(self.folder, main[0]),
                "mmproj": os.path.join(self.folder, proj[0]),
                "size": sum(os.path.getsize(os.path.join(self.folder, n)) for n in (main[0], proj[0]))}

    def catalogue(self):
        m = self.model()
        out = []
        for c in self.catalogue_list:
            d = dict(c)
            d["size"] = c["size"] + c["mmproj_size"]
            d["size_h"] = human(d["size"])
            d["installed"] = bool(m and os.path.basename(m["path"]) == c["file"])
            d["download"] = self.downloads.get(c["id"])
            out.append(d)
        return out

    def state(self):
        m = self.model()
        return {"model": m["name"] if m else "", "running": bool(self.proc and self.proc.poll() is None),
                "download": next(({k: v[k] for k in ("state", "done", "total", "speed", "error")}
                                  for v in self.downloads.values()), None)}

    def download(self, cid=None):
        c = next((x for x in self.catalogue_list if x["id"] == (cid or self.catalogue_list[0]["id"])), None)
        if not c:
            raise OcrError("That vision model isn't in the list.")
        with self.lock:
            cur = self.downloads.get(c["id"])
            if cur and cur["state"] in ("starting", "downloading"):
                return cur
            dl = {"id": c["id"], "name": c["name"], "state": "starting", "done": 0,
                  "total": c["size"] + c["mmproj_size"], "speed": 0, "error": ""}
            self.downloads[c["id"]] = dl

        def get(url, repo, pattern, fname, dest_name):
            dest = os.path.join(self.folder, dest_name)
            try:
                return fetch(url, dest, dl, magic=GGUF_MAGIC)
            except urllib.error.HTTPError as e:
                if e.code != 404 or not repo:
                    raise
            real = hf_resolve(repo, pattern, mmproj=fname.lower().startswith("mmproj"))
            base = url.rsplit("/", 1)[0]
            return fetch(f"{base}/{real}", os.path.join(self.folder, real), dl, magic=GGUF_MAGIC)

        def run():
            try:
                os.makedirs(self.folder, exist_ok=True)
                dl["total_after"] = c["mmproj_size"]
                get(c["url"], c.get("repo"), c["pattern"], c["file"], c["file"])
                dl["done_before"], dl["total_after"] = dl["done"], 0
                get(c["mmproj_url"], c.get("repo"), c["mmproj_pattern"], c["mmproj"], c["mmproj"])
                dl["state"] = "done"
            except Exception as e:  # noqa: BLE001
                dl["state"] = "error"
                dl["error"] = str(e) if isinstance(e, (VoiceError, OcrError)) else f"The download didn't finish: {e}"
        threading.Thread(target=run, daemon=True).start()
        return dl

    def remove_model(self):
        self.stop()
        m = self.model()
        if not m:
            return False
        remove(m["path"])
        remove(m["mmproj"])
        return True

    # ---- the server
    def _start(self):
        m = self.model()
        if not m:
            raise OcrError("Describing pictures needs the small vision model. Press Get it to download it; "
                           "it stays on this computer.")
        if not (os.path.isfile(self.llama_bin) and os.access(self.llama_bin, os.X_OK)):
            raise OcrError("Describing pictures isn't possible: llama-server is missing on this computer.")
        self.port, self.key = free_port(), secrets.token_urlsafe(24)
        self.log = os.path.join(self.tmp, "vision.log")
        cmd = [self.llama_bin, "-m", m["path"], "--mmproj", m["mmproj"], "--host", "127.0.0.1", "--port", str(self.port),
               "-c", str(self.ctx), "-t", str(self.threads), "--no-webui", "--api-key", self.key]
        with open(self.log, "wb") as lf:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=lf, stderr=subprocess.STDOUT,
                                         start_new_session=True)
        t_end = time.time() + self.start_timeout
        while time.time() < t_end:
            if self.proc.poll() is not None:
                why = self._log_tail()
                self.proc = None
                raise OcrError("The vision model couldn't start." + (f" ({why})" if why else ""))
            if self.frozen:
                self.stop()
                raise OcrError("Stop is on, so the picture isn't described.")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.3)
        else:
            self.stop()
            raise OcrError("The vision model took too long to start, so I stopped it.")
        self.last_used = time.time()
        threading.Thread(target=self._idle_watch, args=(self.proc,), daemon=True).start()

    def _log_tail(self):
        try:
            with open(self.log, "rb") as f:
                return " ".join(f.read()[-300:].decode("utf-8", "replace").split())[-200:]
        except (OSError, TypeError):
            return ""

    def _idle_watch(self, proc):
        while proc.poll() is None:
            time.sleep(min(5, max(0.2, self.idle_s / 4)))
            with self.lock:
                if self.proc is not proc:
                    return
                if not getattr(self, "_busy", False) and time.time() - self.last_used > self.idle_s:
                    self.stop()
                    return

    def stop(self):
        # No lock here: Stop must work even while a picture is being described.
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGTERM)
                p.wait(5)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        if self.log:
            remove(self.log)

    def describe(self, path, ask=None, max_tokens=400, timeout=300):
        """What the picture shows, in words: {"text", "model"}. The picture never leaves this computer."""
        if self.frozen:
            raise OcrError("Stop is on, so the picture isn't described.")
        p = os.path.realpath(os.path.expanduser(path or ""))
        if not os.path.isfile(p):
            raise OcrError("That picture file wasn't found.")
        ext = os.path.splitext(p)[1].lower()
        if ext not in VISION_EXT:
            raise OcrError("Only PNG, JPG, BMP and GIF pictures can be described.")
        if os.path.getsize(p) > FILE_LIMIT:
            raise OcrError("That picture is too large to describe (more than 40 MB).")
        with self.lock:
            self._busy = True
            try:
                if not (self.proc and self.proc.poll() is None):
                    self._start()
                with open(p, "rb") as f:
                    url = f"data:{VISION_EXT[ext]};base64," + base64.b64encode(f.read()).decode()
                body = {"messages": [{"role": "user", "content": [
                    {"type": "text", "text": (ask or "Describe this picture in a few plain sentences. "
                                              "If it has text, say what the text is about.")[:2000]},
                    {"type": "image_url", "image_url": {"url": url}}]}],
                    "max_tokens": max_tokens, "temperature": 0.1, "stream": False}
                req = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/chat/completions",
                                             data=json.dumps(body).encode(), method="POST",
                                             headers={"Content-Type": "application/json",
                                                      "Authorization": f"Bearer {self.key}"})
                try:
                    with urllib.request.urlopen(req, timeout=timeout) as r:
                        d = json.load(r)
                except urllib.error.HTTPError as e:
                    msg = e.read()[:300].decode("utf-8", "replace")
                    raise OcrError("The vision model couldn't describe that picture." +
                                   (f" ({' '.join(msg.split())[:160]})" if msg else ""))
                except (urllib.error.URLError, OSError, ValueError) as e:
                    raise OcrError(f"The vision model didn't answer ({e}).")
                text = ((d.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                m = self.model()
                return {"text": text.strip(), "model": m["name"] if m else ""}
            finally:
                self.last_used = time.time()
                self._busy = False

    def freeze(self):
        self.frozen = True
        self.stop()

    def unfreeze(self):
        self.frozen = False

    def close(self):
        self.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


def hf_resolve(repo, pattern, mmproj=False, timeout=30):
    """The file in a Hugging Face repo whose name ends with pattern (and starts with mmproj, or not)."""
    api = f"https://huggingface.co/api/models/{repo}"
    with urllib.request.urlopen(urllib.request.Request(api, headers={"User-Agent": "aios"}), timeout=timeout) as r:
        info = json.load(r)
    for s in info.get("siblings", []):
        f = s.get("rfilename", "")
        if "/" not in f and f.endswith(pattern) and f.lower().startswith("mmproj") == mmproj:
            return f
    raise OcrError(f"No file ending in {pattern} was found in {repo}.")
