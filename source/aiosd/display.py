#!/usr/bin/env python3
"""Screen resolution and scale, through wlr-randr (labwc is a wlroots compositor).

  display.py auto     apply the saved choice, or pick a sensible mode (run at session start)
  display.py list     print the outputs and modes as JSON

The saved choice lives in ~/.config/aios/display.json:
  {"Virtual-1": {"mode": "1920x1080", "scale": 1.0}}
Without one, each output gets its largest mode up to 1920x1080 (a VM's preferred mode is
often 1024x768 or 1280x800, which looks blurry and cramped).
"""
import json
import time
import os
import re
import shutil
import subprocess
import sys

CONF = os.path.join(os.path.expanduser("~"), ".config", "aios", "display.json")
MAX_AUTO = (1920, 1080)
SCALES = [1.0, 1.25, 1.5, 1.75, 2.0]


def parse(text):
    """wlr-randr 0.3 text output -> [{name, desc, enabled, modes:[{w,h,hz,current,preferred}], scale}]."""
    outs, cur, in_modes = [], None, False
    for line in text.splitlines():
        if line and not line.startswith(" "):
            m = re.match(r'^(\S+)\s*(?:"(.*)")?', line)
            cur = {"name": m.group(1), "desc": (m.group(2) or "").strip(), "enabled": True, "modes": [], "scale": 1.0}
            outs.append(cur)
            in_modes = False
            continue
        if cur is None:
            continue
        s = line.strip()
        if s.startswith("Modes:"):
            in_modes = True
            continue
        mm = re.match(r"^(\d+)x(\d+) px, ([\d.]+) Hz(?: \((.*)\))?", s)
        if in_modes and mm:
            flags = mm.group(4) or ""
            cur["modes"].append({"w": int(mm.group(1)), "h": int(mm.group(2)), "hz": round(float(mm.group(3)), 2), "rate": mm.group(3),
                                 "current": "current" in flags, "preferred": "preferred" in flags})
            continue
        in_modes = False
        if s.startswith("Enabled:"):
            cur["enabled"] = s.split(":", 1)[1].strip() == "yes"
        elif s.startswith("Scale:"):
            try:
                cur["scale"] = round(float(s.split(":", 1)[1]), 2)
            except ValueError:
                pass
    for o in outs:
        # one entry per size (best refresh rate), largest first
        best = {}
        for m in o["modes"]:
            k = (m["w"], m["h"])
            if k not in best or m["current"] or (m["hz"] > best[k]["hz"] and not best[k]["current"]):
                best[k] = m
        o["modes"] = sorted(best.values(), key=lambda m: (m["w"] * m["h"], m["hz"]), reverse=True)
        c = next((m for m in o["modes"] if m["current"]), None)
        o["current"] = f"{c['w']}x{c['h']}" if c else ""
    return outs


def run(args, timeout=10):
    if not shutil.which("wlr-randr"):
        raise RuntimeError("wlr-randr is not installed")
    try:
        r = subprocess.run(["wlr-randr"] + args, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError("the screen took too long to answer") from None
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "wlr-randr failed").strip().splitlines()[-1][:200])
    return r.stdout


def outputs():
    """While the screen is changing mode, wlr-randr can briefly answer with nothing or fail;
    try again a few times so Settings never shows an empty screen list."""
    err = None
    for i in range(4):
        try:
            outs = parse(run([]))
            if outs:
                return outs
        except RuntimeError as e:
            err = e
        time.sleep(0.5 * (i + 1))
    if err:
        raise err
    return []


# Simple VM display cards keep the picture in a fixed block of video memory. A mode that
# needs more than about half of it (two 32-bit buffers, plus room) shows a black screen, for example
# 1920x1080 on QEMU's standard VGA with 16 MB. Their memory size is the card's first PCI region.
SMALL_VRAM_DRIVERS = ("bochs-drm", "bochs", "cirrus", "cirrus-qemu", "vboxvideo", "qxl", "vmwgfx")
DRM = "/sys/class/drm"


def vram_limit():
    """Bytes of video memory on a simple VM display card, or None when unknown or not such a card."""
    try:
        cards = sorted(c for c in os.listdir(DRM) if re.match(r"^card\d+$", c))
    except OSError:
        return None
    for c in cards:
        dev = os.path.join(DRM, c, "device")
        try:
            drv = os.path.basename(os.path.realpath(os.path.join(dev, "driver")))
            if drv not in SMALL_VRAM_DRIVERS:
                continue
            with open(os.path.join(dev, "resource"), encoding="ascii") as f:
                start, end = (int(x, 16) for x in f.readline().split()[:2])
            if end > start:
                return end - start + 1
        except (OSError, ValueError):
            continue
    return None


def auto_mode(o, vram=None):
    fit = [m for m in o["modes"] if m["w"] <= MAX_AUTO[0] and m["h"] <= MAX_AUTO[1]]
    if vram:
        fit = [m for m in fit if m["w"] * m["h"] * 4 * 2 <= vram * 0.9]  # 1920x1080 on 16 MB was black, 1680x1050 worked
        if not fit:
            pref = [m for m in o["modes"] if m.get("preferred")]
            return pref[0] if pref else None
    fit.sort(key=lambda m: (m["w"] * m["h"], m.get("hz") or 0), reverse=True)
    return fit[0] if fit else (o["modes"][-1] if o["modes"] else None)


def load():
    try:
        with open(CONF, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(d):
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    tmp = CONF + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    os.replace(tmp, CONF)


def apply(name, mode=None, scale=None):
    """Set one output's mode ("1920x1080") and/or scale. Raises ValueError for bad input."""
    o = next((x for x in outputs() if x["name"] == name), None)
    if not o:
        raise ValueError("No such screen.")
    args = ["--output", name]
    if mode:
        m = re.match(r"^(\d{3,5})x(\d{3,5})$", str(mode))
        hit = m and next((x for x in o["modes"] if x["w"] == int(m.group(1)) and x["h"] == int(m.group(2))), None)
        if not hit:
            raise ValueError("That resolution isn't offered by this screen.")
        args += ["--mode", f"{hit['w']}x{hit['h']}@{hit.get('rate') or hit['hz']}Hz"]
    if scale is not None:
        try:
            sc = float(scale)
        except (TypeError, ValueError):
            raise ValueError("Scale must be a number.") from None
        if sc not in SCALES:
            raise ValueError("Scale must be one of " + ", ".join(f"{x:g}" for x in SCALES) + ".")
        args += ["--scale", f"{sc:g}"]
    if len(args) == 2:
        return o
    try:
        run(args)
    except RuntimeError:
        if mode:  # some drivers want the size without the rate
            run([a if not a.endswith("Hz") else a.split("@")[0] for a in args])
        else:
            raise
    return next((x for x in outputs() if x["name"] == name), o)


def wait_for(name, mode, seconds=45):
    """On a slow (emulated) VM the new mode can take a while to show. Wait for it, so the desk
    that starts next opens at the final size."""
    end = time.time() + seconds
    while time.time() < end:
        try:
            o = next((x for x in outputs() if x["name"] == name), None)
            if o and o["current"] == mode:
                return True
        except RuntimeError:
            pass
        time.sleep(1)
    return False


def auto():
    saved = load()
    done = []
    for o in outputs():
        if not o["enabled"] or not o["modes"]:
            continue
        want = saved.get(o["name"]) or {}
        mode = want.get("mode")
        if not mode or not any(f"{m['w']}x{m['h']}" == mode for m in o["modes"]):
            am = auto_mode(o, vram_limit())
            mode = f"{am['w']}x{am['h']}" if am else None
        scale = want.get("scale")
        try:
            apply(o["name"], None if mode == o["current"] else mode, scale if scale not in (None, o["scale"]) else None)
            if mode and mode != o["current"]:
                wait_for(o["name"], mode)
            done.append(f"{o['name']} {mode} scale {scale or o['scale']:g}")
        except (RuntimeError, ValueError) as e:
            done.append(f"{o['name']} unchanged ({e})")
    return done


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    try:
        if cmd == "auto":
            print("; ".join(auto()) or "no screens")
        else:
            print(json.dumps(outputs(), indent=1))
    except Exception as e:  # noqa: BLE001
        print(f"display: {e}", file=sys.stderr)
        sys.exit(1)
