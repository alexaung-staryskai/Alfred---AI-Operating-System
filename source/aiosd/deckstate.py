"""v0.6 Deck state: wallpaper, Clean layout, closed cards, Arrange board and notes.

Kept in the data folder as deck.json, so the Deck looks the same after a restart or an update.
Only ids, positions, colours, your own notes and the wallpaper choice are kept: nothing from a
task's answer. Your own picture is copied into the data folder (wallpaper/), so removing the
original file later doesn't blank the Deck.

Routes (all need the desk token, like every /api route):
  GET  /api/deck                  the state
  POST /api/deck                  change some keys; the others stay as they are
  GET  /api/deck/pictures         pictures in Pictures, Downloads and Desktop to pick from
  POST /api/deck/picture {path}   copy one in and use it as the wallpaper
  POST /api/deck/shown            v0.7: the Deck is on screen; with "Change the picture every morning" on, the
                                  first one after midnight moves to the next photo
The desk shows the copied picture straight from the data folder (picture_url, a file:// address).

v0.7: eight photos come with Svareon (taskdesk/wallpapers/, made with ChatGPT, see CREDITS.txt there). Wave glow
is the Deck's default; Calm, the v0.6 gradient, stays a choice. Plain, Horizon, Soft dots and Grid still work for
anyone who picked them before.
"""
import json
import os
import re
import shutil
import time

# v0.7: [id, name, file in taskdesk/wallpapers/]
PHOTOS = [("wave-glow", "Wave glow", "01-wave-glow.jpg"), ("swirl", "Swirl", "02-swirl.jpg"),
          ("ribbon", "Ribbon", "03-ribbon.jpg"), ("constellation", "Constellation", "04-constellation.jpg"),
          ("star-arc", "Star arc", "05-star-arc.jpg"), ("orbit", "Orbit", "06-orbit.jpg"),
          ("northern-lights", "Northern lights", "07-northern-lights.jpg"), ("glass-panes", "Glass panes", "08-glass-panes.jpg")]
PHOTO_IDS = tuple(p[0] for p in PHOTOS)
WALLS = PHOTO_IDS + ("calm", "plain", "horizon", "dots", "grid", "picture")
DAY_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
COLOURS = ("card", "yellow", "green", "blue", "pink")
MODES = ("fan", "arrange")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
NOTE_RE = re.compile(r"^note[0-9]{1,6}$")
PIC_EXT = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp"}
PIC_MAX = 25 * 1024 * 1024
BOARD_W, BOARD_H = 1232, 500
CARD_W, CARD_H = 224, 130        # a sticky on the Arrange board; its top-left corner stays on the board
DEFAULT = {"version": 1, "wall": "wave-glow", "picture": "", "clean": False, "mode": "fan", "hidden": [], "restored": [],
           "pos": {}, "col": {}, "notes": [], "snap": True, "labels": False,
           # v0.7: "Change the picture every morning" (off by default) and the day it last changed
           "daily": False, "daily_day": ""}


def _path(data_dir):
    return os.path.join(data_dir, "deck.json")


def load(data_dir):
    d = dict(DEFAULT)
    try:
        with open(_path(data_dir), encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        raw = {}
    if isinstance(raw, dict):
        try:
            d.update(clean(raw, d))
        except ValueError:
            pass
        if isinstance(raw.get("picture"), str):
            d["picture"] = raw["picture"].replace("/", "")[:120]
        if isinstance(raw.get("daily_day"), str) and DAY_RE.match(raw["daily_day"]):
            d["daily_day"] = raw["daily_day"]
    pf = picture_file(data_dir)
    if d["wall"] == "picture" and not pf:
        d["wall"] = DEFAULT["wall"]          # the copy is gone: back to the default wallpaper
    d["picture_url"] = ("file://" + pf + "?v=" + str(int(os.path.getmtime(pf)))) if pf else ""
    d["photos"] = [{"id": i, "name": n, "file": f} for i, n, f in PHOTOS]
    return d


def _ids(v, name, most):
    if not isinstance(v, list) or len(v) > most or not all(isinstance(x, str) and ID_RE.match(x) for x in v):
        raise ValueError(f"{name} must be a list of card ids")
    out, seen = [], set()
    for x in v:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def clean(b, old):
    """Check the keys a POST sends. Raises ValueError with plain words; returns only the keys sent."""
    out = {}
    if "wall" in b:
        if b["wall"] not in WALLS:
            raise ValueError("wall must be one of " + ", ".join(WALLS))
        out["wall"] = b["wall"]
    if "mode" in b:
        if b["mode"] not in MODES:
            raise ValueError("mode must be fan or arrange")
        out["mode"] = b["mode"]
    for k in ("clean", "snap", "labels", "daily"):
        if k in b:
            if not isinstance(b[k], bool):
                raise ValueError(f"{k} must be true or false")
            out[k] = b[k]
    if "hidden" in b:
        out["hidden"] = _ids(b["hidden"], "hidden", 500)
    if "restored" in b:
        out["restored"] = _ids(b["restored"], "restored", 200)
    if "pos" in b:
        p = b["pos"]
        if not isinstance(p, dict) or len(p) > 600:
            raise ValueError("pos must map card ids to [x, y]")
        np = {}
        for k, v in p.items():
            if not ID_RE.match(str(k)) or not isinstance(v, list) or len(v) != 2 or \
                    not all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in v):
                raise ValueError("pos must map card ids to [x, y]")
            np[k] = [int(max(0, min(BOARD_W - CARD_W, v[0]))), int(max(0, min(BOARD_H - CARD_H, v[1])))]
        out["pos"] = np
    if "col" in b:
        c = b["col"]
        if not isinstance(c, dict) or len(c) > 600 or not all(ID_RE.match(str(k)) and v in COLOURS for k, v in c.items()):
            raise ValueError("col must map card ids to card, yellow, green, blue or pink")
        out["col"] = {k: v for k, v in c.items() if v != "card"}
    if "notes" in b:
        n = b["notes"]
        if not isinstance(n, list) or len(n) > 50:
            raise ValueError("notes must be a list of at most 50 notes")
        nn, seen = [], set()
        for x in n:
            if not isinstance(x, dict) or not NOTE_RE.match(str(x.get("id", ""))) or not isinstance(x.get("text", ""), str):
                raise ValueError("each note needs an id like note3 and its text")
            if x["id"] in seen:
                continue
            seen.add(x["id"])
            text = " ".join(x["text"].split())[:200]
            nn.append({"id": x["id"], "text": text})
        out["notes"] = nn
    return out


def save(data_dir, b):
    """Merge the keys sent into deck.json. Returns (code, answer)."""
    if not isinstance(b, dict):
        return 400, {"error": "send the Deck settings to change as an object"}
    if "picture" in b:
        return 400, {"error": "pick your own picture with POST /api/deck/picture"}
    cur = load(data_dir)
    try:
        upd = clean(b, cur)
    except ValueError as e:
        return 400, {"error": str(e)}
    if upd.get("wall") == "picture" and not picture_file(data_dir):
        return 400, {"error": "Pick a picture first."}
    if upd.get("daily") and not cur.get("daily"):
        upd["daily_day"] = today()          # switched on today: the first change is tomorrow morning
    cur.update(upd)
    _write(data_dir, cur)
    return 200, cur


def today():
    """The local date, as the clock shows it."""
    return time.strftime("%Y-%m-%d", time.localtime())


def next_photo(wall):
    """The photo after this one (after the last, the first). From Calm or a pattern: the first photo."""
    if wall in PHOTO_IDS:
        return PHOTO_IDS[(PHOTO_IDS.index(wall) + 1) % len(PHOTO_IDS)]
    return PHOTO_IDS[0]


def shown(data_dir, day=None):
    """The Deck is on screen. With "Change the picture every morning" on, the first show on a new day (after
    midnight, local time) moves to the next photo, once. Your own picture is left alone. Returns (code, state)."""
    cur = load(data_dir)
    day = day or today()
    if not cur.get("daily") or cur.get("daily_day") == day:
        return 200, cur
    if cur.get("wall") != "picture":
        cur["wall"] = next_photo(cur.get("wall"))
    cur["daily_day"] = day
    _write(data_dir, cur)
    out = load(data_dir)
    out["changed"] = cur.get("wall") != "picture"
    return 200, out


def _write(data_dir, d):
    fp = _path(data_dir)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    tmp = fp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({k: d[k] for k in DEFAULT}, f)
    os.replace(tmp, fp)


def _kind(path):
    try:
        with open(path, "rb") as f:
            head = f.read(16)
    except OSError:
        return ""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return ""


def picture_file(data_dir):
    d = os.path.join(data_dir, "wallpaper")
    for ext in ("png", "jpeg", "webp"):
        p = os.path.join(d, "deck." + ext)
        if os.path.isfile(p):
            return p
    return ""


def pictures(home):
    """Pictures you could use: newest first, from Pictures, Downloads and Desktop (not their sub-folders deeper than 2)."""
    out = []
    for sub in ("Pictures", "Downloads", "Desktop"):
        root = os.path.join(home, sub)
        if not os.path.isdir(root):
            continue
        for dp, dns, fns in os.walk(root):
            if dp[len(root):].count(os.sep) >= 2:
                dns[:] = []
            dns[:] = [x for x in dns if not x.startswith(".")]
            for fn in fns:
                if fn.startswith(".") or os.path.splitext(fn)[1].lower() not in PIC_EXT:
                    continue
                fp = os.path.join(dp, fn)
                try:
                    st = os.stat(fp)
                except OSError:
                    continue
                if st.st_size > PIC_MAX or st.st_size < 64:
                    continue
                out.append({"name": fn, "path": fp, "where": os.path.relpath(dp, home), "size": st.st_size, "mtime": int(st.st_mtime)})
            if len(out) > 400:
                break
    out.sort(key=lambda x: -x["mtime"])
    return {"pictures": out[:60], "note": "From your Pictures, Downloads and Desktop folders. PNG, JPEG or WebP, up to 25 MB."}


def use_picture(data_dir, home, path):
    """Copy one of your pictures in and switch the Deck to it. Returns (code, answer)."""
    if not isinstance(path, str) or not path:
        return 400, {"error": "path is needed"}
    real = os.path.realpath(os.path.expanduser(path))
    home_real = os.path.realpath(home)
    if not real.startswith(home_real + os.sep):
        return 400, {"error": "Pick a picture from your own folders."}
    if not os.path.isfile(real):
        return 404, {"error": "That picture isn't there any more."}
    if os.path.getsize(real) > PIC_MAX:
        return 400, {"error": "That picture is over 25 MB. Pick a smaller one."}
    kind = _kind(real)
    if not kind:
        return 400, {"error": "That file isn't a PNG, JPEG or WebP picture."}
    d = os.path.join(data_dir, "wallpaper")
    os.makedirs(d, exist_ok=True)
    for ext in ("png", "jpeg", "webp"):
        try:
            os.remove(os.path.join(d, "deck." + ext))
        except OSError:
            pass
    dest = os.path.join(d, "deck." + kind)
    tmp = dest + ".tmp"
    shutil.copyfile(real, tmp)
    os.replace(tmp, dest)
    cur = load(data_dir)
    cur["wall"] = "picture"
    cur["picture"] = os.path.basename(real)[:120]
    _write(data_dir, cur)
    return 200, load(data_dir)
