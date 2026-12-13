#!/usr/bin/env python3
"""A stand-in for tesseract: `--list-langs`, and `tesseract IMG stdout -l LANG [--psm N] tsv` printing fixed TSV
for any picture that exists (a printer error dialog). FAKE_TESSERACT_LOG gets the arguments as JSON lines.
Licensed under the Apache License, Version 2.0.
"""
import json
import os
import sys

a = sys.argv[1:]
if os.environ.get("FAKE_TESSERACT_LOG"):
    with open(os.environ["FAKE_TESSERACT_LOG"], "a") as f:
        f.write(json.dumps(a) + "\n")
if a[:1] == ["--list-langs"]:
    print('List of available languages in "/usr/share/tesseract-ocr/5/tessdata/" (3):')
    print("eng\nosd\ntha")
    sys.exit(0)
img = a[0]
lang = a[a.index("-l") + 1] if "-l" in a else "eng"
if lang not in ("eng", "tha", "eng+tha"):
    sys.stderr.write(f"Error opening data file /usr/share/tesseract-ocr/5/tessdata/{lang}.traineddata\n"
                     f"Failed loading language '{lang}'\nTesseract couldn't load any languages!\n")
    sys.exit(1)
if not os.path.isfile(img):
    sys.stderr.write(f"Error in pixRead: image file not found: {img}\nImage file {img} cannot be read!\n")
    sys.exit(1)
H = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
rows = [H, "1\t1\t0\t0\t0\t0\t0\t0\t800\t300\t-1\t", "2\t1\t1\t0\t0\t0\t20\t10\t120\t30\t-1\t",
        "3\t1\t1\t1\t0\t0\t20\t10\t120\t30\t-1\t", "4\t1\t1\t1\t1\t0\t20\t10\t120\t30\t-1\t",
        "5\t1\t1\t1\t1\t1\t20\t10\t120\t30\t96.1\tPrinter",
        "2\t1\t2\t0\t0\t0\t20\t60\t700\t80\t-1\t"]
line1 = "Operation could not be completed (error 0x0000011b).".split()
line2 = "Double check the printer name".split()
x = 20
for i, w in enumerate(line1, 1):
    rows.append(f"5\t1\t2\t1\t1\t{i}\t{x}\t60\t{len(w) * 12}\t24\t91.5\t{w}")
    x += len(w) * 12 + 10
x = 20
for i, w in enumerate(line2, 1):
    rows.append(f"5\t1\t2\t1\t2\t{i}\t{x}\t90\t{len(w) * 12}\t24\t88\t{w}")
    x += len(w) * 12 + 10
rows.append("5\t1\t3\t1\t1\t1\t700\t250\t40\t30\t95\tOK")
print("\n".join(rows))
