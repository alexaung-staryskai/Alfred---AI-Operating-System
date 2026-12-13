#!/usr/bin/env python3
"""Settings, Folders: GET /api/settings lists where things are kept; POST /api/open_folder opens only those, by id.

Run by tests/run-paths-test.sh:
  paths_test.py --base http://127.0.0.1:7790 --home DIR --src DIR --tmp DIR

Licensed under the Apache License, Version 2.0.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", required=True)
ap.add_argument("--home", required=True)
ap.add_argument("--src", required=True)
ap.add_argument("--tmp", required=True)
a = ap.parse_args()
B, H, T, SRC = a.base, a.home, a.tmp, a.src
TOKEN = os.environ.get("AIOS_TOKEN", "")
OPENED = os.path.join(T, "opened.log")
res = []


def call(method, path, body=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(B + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-AIOS-Token": TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            b = r.read()
            return {"_code": r.status, **(json.loads(b) if b.strip() else {})}
    except urllib.error.HTTPError as e:
        try:
            return {"_code": e.code, **json.loads(e.read() or b"{}")}
        except ValueError:
            return {"_code": e.code}


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:400]}" if detail and not ok else ""), flush=True)


def opened():
    try:
        with open(OPENED) as f:
            return [ln.strip() for ln in f if ln.strip()]
    except OSError:
        return []


data = os.path.join(H, ".local/share/aios")
want = {
    "skills_system": os.path.realpath(os.path.join(SRC, "skills")),
    "skills_user": os.path.join(data, "skills"),
    "connectors": os.path.join(data, "secrets"),
    "mcp": os.path.join(data, "connections.json"),
    "memory_notes": os.path.join(H, "Documents", "Memory"),
    "memory_index": os.path.join(data, "aios.db"),
    "models": os.path.join(T, "sys"),
    "data": data,
}

s = call("GET", "/api/settings")
paths = s.get("paths")
check("settings has a list of paths", isinstance(paths, list) and len(paths) >= len(want), s)
rows = {r.get("id"): r for r in (paths or [])}
check("every expected folder is listed", set(want) <= set(rows), sorted(rows))
for pid, p in want.items():
    r = rows.get(pid, {})
    check(f"{pid}: real path {p}", r.get("path") == os.path.realpath(p), r.get("path"))
    check(f"{pid}: has a name, a note and can_open",
          bool(r.get("name")) and bool(r.get("note")) and isinstance(r.get("can_open"), bool), r)
    check(f"{pid}: no ~ and absolute", r.get("path", "").startswith("/") and "~" not in r.get("path", ""), r.get("path"))
check("connectors note says the keys are private", "private" in rows.get("connectors", {}).get("note", ""),
      rows.get("connectors"))
check("built-in skills are read-only", "read-only" in rows.get("skills_system", {}).get("note", "").lower(),
      rows.get("skills_system"))
check("no em-dashes in names or notes", all("—" not in (r.get("name", "") + r.get("note", "")) for r in paths or []))
body = json.dumps(s)
check("no file contents: no connector config or tokens in the answer", "client_secret" not in body
      and "refresh_token" not in body and "access_token" not in body)

# ---- refused: unknown ids, paths, wrong forms
before = len(opened())
for bad in ({"id": "nope"}, {"id": "/etc"}, {"id": H}, {"path": H}, {"id": "../data"}, {"id": ["data"]}, {"id": 5}, {}):
    r = call("POST", "/api/open_folder", bad)
    check(f"open_folder refuses {json.dumps(bad)}", r["_code"] in (400, 404) and not r.get("ok"), r)
r = call("POST", "/api/open_folder", raw=b"[\"data\"]")
check("open_folder refuses a body that isn't an object", r["_code"] in (400, 404) and not r.get("ok"), r)
time.sleep(0.3)
check("nothing was opened for the refused requests", len(opened()) == before, opened())

# ---- accepted: user folders are made if missing; files open their folder
check("memory notes shows as not made yet before it is opened", rows.get("memory_notes", {}).get("exists") is False
      and not os.path.isdir(want["memory_notes"]), rows.get("memory_notes"))
for pid in ("memory_notes", "skills_user", "connectors", "models", "data", "mcp", "memory_index", "skills_system"):
    r = call("POST", "/api/open_folder", {"id": pid})
    folder = os.path.realpath(want[pid]) if pid not in ("mcp", "memory_index") else os.path.realpath(data)
    check(f"open_folder {pid} opens {folder}", r["_code"] == 200 and r.get("ok") and r.get("folder") == folder, r)
    check(f"{pid}: the file manager was asked for that folder", opened()[-1:] == [folder], opened()[-2:])
    check(f"{pid}: the folder exists now", os.path.isdir(folder))
check("connectors folder is private (0700)", (os.stat(want["connectors"]).st_mode & 0o077) == 0)
r = call("GET", "/api/settings")
check("memory notes now shows as made", {x["id"]: x for x in r.get("paths", [])}.get("memory_notes", {}).get("exists") is True)

print(f"\n{sum(res)}/{len(res)} passed", flush=True)
sys.exit(0 if all(res) else 1)
