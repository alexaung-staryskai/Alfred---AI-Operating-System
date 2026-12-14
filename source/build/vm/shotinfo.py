#!/usr/bin/env python3
"""Helpers for display-matrix.sh.

  shotinfo.py convert in.ppm out.png   PPM screendump to PNG
  shotinfo.py info shot.png            "WxH colours=N dark=P%"
  shotinfo.py desk a.png b.png         exit 0 when both look like the same, steady, non-blank desk

"desk" is only a first filter: a screen counts when it is not mostly one colour, has many colours (the desk's
pictures and text, not a text console), has enough edges (text and buttons, not the bare wallpaper, whose smooth
gradient also has many colours) and barely changed in a minute. The pictures are still checked by eye.

Licensed under the Apache License, Version 2.0.
"""
import sys

from PIL import Image, ImageChops, ImageFilter


def stats(p):
    im = Image.open(p).convert("RGB")
    small = im.resize((160, 100))
    cols = len(set(small.getdata()))
    dark = sum(1 for px in small.getdata() if sum(px) < 60) / (160 * 100)
    return im, cols, dark


def edges(im):
    e = im.convert("L").resize((640, 400)).filter(ImageFilter.FIND_EDGES)
    return sum(1 for v in e.getdata() if v > 60) / (640 * 400)


def main():
    cmd = sys.argv[1]
    if cmd == "convert":
        Image.open(sys.argv[2]).save(sys.argv[3])
        return 0
    if cmd == "info":
        im, cols, dark = stats(sys.argv[2])
        print(f"{im.width}x{im.height} colours={cols} dark={dark:.0%}")
        return 0
    if cmd == "desk":
        a, ca, da = stats(sys.argv[2])
        b, cb, db = stats(sys.argv[3])
        if a.size != b.size or min(ca, cb) < 400 or max(da, db) > 0.9:
            return 1
        if min(edges(a), edges(b)) < 0.03:     # only the wallpaper: the desk hasn't drawn yet
            return 1
        diff = ImageChops.difference(a.resize((320, 200)), b.resize((320, 200))).convert("L")
        changed = sum(1 for v in diff.getdata() if v > 40) / (320 * 200)
        return 0 if changed < 0.08 else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
