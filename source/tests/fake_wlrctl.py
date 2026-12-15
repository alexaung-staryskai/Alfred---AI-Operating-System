#!/usr/bin/env python3
"""A stand-in for wlrctl (tests/desk08_test.py): the windows come from the JSON file in FAKE_WLR_FILE
([{"app", "title", "minimized", "activated"}]); "toplevel focus|minimize|unminimize|close app_id:X title:Y" changes it
and is noted in FAKE_WLR_LOG. Nothing reaches a real compositor.

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import sys

F, LOG = os.environ["FAKE_WLR_FILE"], os.environ.get("FAKE_WLR_LOG", "")
args = sys.argv[1:]
if LOG:
    with open(LOG, "a") as f:
        f.write(" ".join(args) + "\n")
try:
    ws = json.load(open(F))
except (OSError, ValueError):
    ws = []
if args[:2] == ["toplevel", "list"]:
    want = args[2] if len(args) > 2 else ""
    for w in ws:
        if want == "state:minimized" and not w.get("minimized"):
            continue
        if want == "state:activated" and not w.get("activated"):
            continue
        print(f"{w['app']}: {w['title']}")
    sys.exit(0)
if args[:1] == ["toplevel"] and len(args) >= 3:
    act, m = args[1], dict(a.split(":", 1) for a in args[2:] if ":" in a)
    hit = [w for w in ws if w["app"] == m.get("app_id") and ("title" not in m or w["title"] == m["title"])]
    if not hit:
        sys.exit(1)
    for w in hit:
        if act == "minimize":
            w["minimized"], w["activated"] = True, False
        elif act == "unminimize":
            w["minimized"] = False
        elif act == "focus":
            for o in ws:
                o["activated"] = False
            w["activated"] = True
        elif act == "close":
            ws.remove(w)
    json.dump(ws, open(F, "w"))
    sys.exit(0)
sys.exit(2)
