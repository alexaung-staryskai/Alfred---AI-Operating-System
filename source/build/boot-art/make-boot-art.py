#!/usr/bin/env python3
"""Make the pictures for Svareon's boot screens from the logo in taskdesk/brand/.

Run it again only when the logo or the colours change; the pictures it makes are kept in the tree:
  build/grub-theme/svareon/           the boot menu (GRUB): logo.png and the teal bar behind the chosen line
  overlay/usr/share/plymouth/themes/svareon/
                                      the start-up and shut-down screen (Plymouth): logo.png, the three dots
                                      and the few words it shows, drawn as pictures so the start-up needs no fonts

The GRUB font (a .pf2 file) is not made here: build-iso.sh makes it with grub-mkfont from DejaVu Sans, the
font the image ships, so the ISO has it in the right format for the GRUB that boots it.

Needs Pillow. Usage: python3 build/boot-art/make-boot-art.py

Licensed under the Apache License, Version 2.0.
"""
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BRAND = os.path.join(HERE, "taskdesk", "brand")
GRUB = os.path.join(HERE, "build", "grub-theme", "svareon")
PLY = os.path.join(HERE, "overlay", "usr", "share", "plymouth", "themes", "svareon")

TEAL = (0x00, 0xBF, 0xA5, 255)
MUTED = (0xA9, 0xB8, 0xCB, 255)        # grey text on midnight: 8.9:1
FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]


def font(size):
    for f in FONTS:
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    raise SystemExit("DejaVu Sans is needed (fonts-dejavu-core)")


def fit(im, width):
    h = round(im.height * width / im.width)
    return im.resize((width, h), Image.LANCZOS)


def words(text, size=22):
    f = font(size)
    l, t, r, b = f.getbbox(text)
    im = Image.new("RGBA", (r - l + 8, b - t + 8), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((4 - l, 4 - t), text, font=f, fill=MUTED)
    return im


def dot(d, colour):
    s = 4                                   # draw big, then shrink, for a smooth edge
    im = Image.new("RGBA", (d * s, d * s), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((0, 0, d * s - 1, d * s - 1), fill=colour)
    return im.resize((d, d), Image.LANCZOS)


def grub():
    os.makedirs(GRUB, exist_ok=True)
    fit(Image.open(os.path.join(BRAND, "svareon-horizontal-dark.png")).convert("RGBA"), 400).save(
        os.path.join(GRUB, "logo.png"), optimize=True)
    # The bar behind the chosen line: nine pieces (corners, edges, middle), rounded corners of 6 pixels.
    r, s = 6, 4
    big = Image.new("RGBA", (r * 2 * s + s, r * 2 * s + s), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius=r * s, fill=TEAL)
    full = big.resize((r * 2 + 1, r * 2 + 1), Image.LANCZOS)
    boxes = {"nw": (0, 0, r, r), "n": (r, 0, r + 1, r), "ne": (r + 1, 0, 2 * r + 1, r),
             "w": (0, r, r, r + 1), "c": (r, r, r + 1, r + 1), "e": (r + 1, r, 2 * r + 1, r + 1),
             "sw": (0, r + 1, r, 2 * r + 1), "s": (r, r + 1, r + 1, 2 * r + 1), "se": (r + 1, r + 1, 2 * r + 1, 2 * r + 1)}
    for k, b in boxes.items():
        full.crop(b).save(os.path.join(GRUB, f"select_{k}.png"), optimize=True)


def plymouth():
    os.makedirs(PLY, exist_ok=True)
    fit(Image.open(os.path.join(BRAND, "svareon-stacked-dark.png")).convert("RGBA"), 380).save(
        os.path.join(PLY, "logo.png"), optimize=True)
    dot(14, TEAL).save(os.path.join(PLY, "dot.png"), optimize=True)
    dot(10, MUTED).save(os.path.join(PLY, "bullet.png"), optimize=True)
    words("Shutting down").save(os.path.join(PLY, "words-shutdown.png"), optimize=True)
    words("Restarting").save(os.path.join(PLY, "words-reboot.png"), optimize=True)
    words("Type the password, then press Enter").save(os.path.join(PLY, "words-password.png"), optimize=True)


if __name__ == "__main__":
    grub()
    plymouth()
    print("made", GRUB, "and", PLY)
