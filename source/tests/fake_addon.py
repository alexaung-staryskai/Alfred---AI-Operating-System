#!/usr/bin/env python3
"""A stand-in for /opt/aios/bin/aios-addon (the root helper that installs the voice and screen-reading add-ons).

  fake_addon.py status | install voice|ocr | remove voice|ocr

Its state is a JSON file named by FAKE_ADDON_STATE:
  {"installed": {"voice": false, "ocr": false},
   "files": {"voice": [[source, target], ...], "ocr": [...]},   # install copies source to target (made executable),
                                                                 # remove deletes target, so the programs really appear
   "fail": {"voice": "plain sentence"},                          # the next install or remove of that add-on fails
   "delay": 0.2,                                                 # seconds between progress lines
   "log": [[action, name], ...]}                                 # every call, appended by this program
Output follows the real helper: status prints one JSON object; install and remove print "PROGRESS <n> <words>"
lines and end with "DONE <words>" (exit 0) or "ERROR <sentence>" (exit 1).

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import shutil
import sys
import time

PARTS = {"voice": ["Whisper speech-to-text program", "A voice that reads answers aloud", "A sound converter for voice notes from your phone"],
         "ocr": ["Tesseract text reader (English)"]}
SIZE = {"voice": 182, "ocr": 31}
PATH = os.environ.get("FAKE_ADDON_STATE", "")


def load():
    try:
        with open(PATH) as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    d.setdefault("installed", {})
    d.setdefault("files", {})
    d.setdefault("fail", {})
    d.setdefault("log", [])
    return d


def save(d):
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f)
    os.replace(tmp, PATH)


def main():
    a = sys.argv[1:]
    if not PATH:
        print("ERROR FAKE_ADDON_STATE isn't set.")
        return 1
    d = load()
    d["log"].append(a)
    save(d)
    if a[:1] == ["status"]:
        out = {}
        for n in PARTS:
            inst = bool(d["installed"].get(n))
            out[n] = {"installed": inst, "size_mb": SIZE[n], "parts": PARTS[n], "missing": [] if inst else PARTS[n]}
        print(json.dumps(out))
        return 0
    if len(a) != 2 or a[0] not in ("install", "remove") or a[1] not in PARTS:
        print("ERROR Use: aios-addon status | install voice|ocr | remove voice|ocr")
        return 1
    act, name = a
    delay = float(d.get("delay", 0.2))
    steps = ([(10, "Checking the internet connection"), (35, "Downloading " + PARTS[name][0]),
              (70, "Downloading the rest"), (90, "Setting it up")] if act == "install" else
             [(30, "Removing the programs"), (80, "Freeing the space")])
    for pct, words in steps:
        print(f"PROGRESS {pct} {words}", flush=True)
        time.sleep(delay)
        why = d["fail"].pop(name, None)
        if why:
            save(d)
            print(f"ERROR {why}", flush=True)
            return 1
    for src, dst in d["files"].get(name, []):
        if act == "install":
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            os.chmod(dst, 0o755)
        else:
            try:
                os.unlink(dst)
            except FileNotFoundError:
                pass
    d = load()
    d["installed"][name] = act == "install"
    save(d)
    print("PROGRESS 100 Done", flush=True)
    print("DONE " + (f"{PARTS[name][0].split(' (')[0]} is installed." if act == "install" else "Removed."), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
