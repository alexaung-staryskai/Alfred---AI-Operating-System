#!/usr/bin/env python3
"""Time zone tests (aiosd/timezones.py, GET/POST /api/timezone, overlay/opt/aios/bin/aios-timezone).

Part 1: the module on its own: the zone list, name checks, reading the computer's zone from a made-up /etc, the
offline guess (saved choice, the computer's zone, the language's country, UTC) and how the helper's answers are read.
Part 2 (with --base): a running copy of the service (tests/run-timezone-test.sh) whose helper is a stand-in that
writes the made-up /etc: the API, the saved choice, the state the desk's clock reads, the action log, a refusing
helper, and setting the saved zone again at start. Part 3 runs the real root helper, as root only, inside a private
mount namespace over a copy of /etc (the computer's own /etc and time zone are never touched), without timedatectl.

  timezone_test.py --src DIR [--base http://127.0.0.1:7803 --tmp DIR]

Licensed under the Apache License, Version 2.0.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--src", required=True)
ap.add_argument("--base", default="")
ap.add_argument("--tmp", default="")
a = ap.parse_args()
sys.path.insert(0, os.path.join(a.src, "aiosd"))
for k in ("AIOS_TZ_ROOT", "AIOS_TZ_HELPER", "AIOS_ZONEINFO"):
    os.environ.pop(k, None)
import timezones as tzm  # noqa: E402

TOKEN = os.environ.get("AIOS_TOKEN", "")
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
ZI = "/usr/share/zoneinfo"
res = []



def helper_path(src, name):
    """A program from overlay/: in the source tree, or where the ISO installs it (/opt/aios/bin)."""
    p = os.path.join(src, "overlay", "opt", "aios", "bin", name)
    return p if os.path.exists(p) else os.path.join(src, "bin", name)

def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:300]}" if detail and not ok else ""), flush=True)


def make_etc(root, zone=None, link=None, relative=False):
    os.makedirs(os.path.join(root, "etc"), exist_ok=True)
    tzf, ltf = os.path.join(root, "etc/timezone"), os.path.join(root, "etc/localtime")
    for f in (tzf, ltf):
        if os.path.lexists(f):
            os.remove(f)
    if zone is not None:
        open(tzf, "w").write(zone + "\n")
    if link:
        os.symlink(("../usr/share/zoneinfo/" if relative else ZI + "/") + link, ltf)


class Store:
    def __init__(self, d=None):
        self.d = dict(d or {})

    def setting(self, k, default=None):
        return self.d.get(k, default)

    def set_setting(self, k, v):
        self.d[k] = v


if not os.path.isfile(os.path.join(ZI, "Europe/Berlin")):
    print("SKIP: no zone files in /usr/share/zoneinfo (install tzdata)")
    print("RESULT 0/0 passed")
    sys.exit(0)

# ------------------------------------------------------------------ part 1: the module
zs = tzm.zones()
names = {z["name"] for z in zs}
check("the zone list has the real zones with countries and offsets", len(zs) > 300 and {"Europe/Berlin", "Asia/Singapore",
      "America/New_York", "Etc/UTC"} <= names, len(zs))
sg = next(z for z in zs if z["name"] == "Asia/Singapore")
check("each zone has a city, country and an offset in words", sg["city"] == "Singapore" and sg["offset"] == 28800
      and sg["offset_words"] == "UTC+08:00" and sg["country"] == "Singapore", sg)
ny = next(z for z in zs if z["name"] == "America/New_York")
check("underscores become spaces, and a negative offset is written UTC-", ny["city"] == "New York"
      and ny["offset_words"] in ("UTC-05:00", "UTC-04:00") and ny["country"] == "United States", ny)
check("no posix/ or right/ copies, no files that aren't zones", not any(n.split("/")[0] in ("posix", "right") for n in names)
      and "zone.tab" not in names and "posixrules" not in names)
check("a zone name is accepted", tzm.is_zone_file("Europe/Berlin") and tzm.is_zone_file("America/Argentina/Buenos_Aires")
      and tzm.is_zone_file("Etc/UTC"))
bad = ["", "../../etc/passwd", "Europe/../../etc/passwd", "/etc/passwd", "posix/Europe/Berlin", "right/Europe/Berlin",
       "Europe", "Nowhere/City", "zone.tab", "Europe/Berlin\n", "Europe/Berlin; rm -rf /", "-x", None, 5, "a/b/c/d"]
check("names that aren't zones are refused (paths, folders, posix/, odd characters)",
      not any(tzm.is_zone_file(b) for b in bad), [b for b in bad if tzm.is_zone_file(b)])
check("offsets in words", tzm.offset_words(19800) == "UTC+05:30" and tzm.offset_words(-34200) == "UTC-09:30"
      and tzm.offset_words(0) == "UTC+00:00")

with tempfile.TemporaryDirectory() as td:
    os.environ["AIOS_TZ_ROOT"] = td
    make_etc(td, "Europe/Berlin", "Europe/Berlin")
    check("the computer's zone is read from /etc/timezone", tzm.system_zone() == ("Europe/Berlin", "/etc/timezone"), tzm.system_zone())
    make_etc(td, None, "Asia/Tokyo")
    check("else from where /etc/localtime points", tzm.system_zone() == ("Asia/Tokyo", "/etc/localtime"), tzm.system_zone())
    make_etc(td, None, "America/Chicago", relative=True)
    os.makedirs(td + "/usr/share", exist_ok=True)
    os.symlink(ZI, td + "/usr/share/zoneinfo")
    check("a relative link (as timedatectl writes it) is read too", tzm.system_zone()[0] == "America/Chicago", tzm.system_zone())
    make_etc(td, "Not/AZone", None)
    check("nothing usable: no zone (the clock is on UTC)", tzm.system_zone() == ("", ""), tzm.system_zone())

    # the guess, in order
    os.environ["LANG"] = "de_DE.UTF-8"
    make_etc(td, "Etc/UTC", "Etc/UTC")
    check("guess: a saved choice comes first", tzm.guess("Asia/Singapore")["zone"] == "Asia/Singapore")
    make_etc(td, "Asia/Kolkata", "Asia/Kolkata")
    g = tzm.guess("")
    check("guess: then the computer's own zone when it isn't UTC", g["zone"] == "Asia/Kolkata" and "own setting" in g["why"], g)
    make_etc(td, "Etc/UTC", "Etc/UTC")
    g = tzm.guess("")
    check("guess: on UTC, the language's country (de_DE -> Europe/Berlin)", g["zone"] == "Europe/Berlin"
          and "language" in g["why"], g)
    check("guess: a saved name that isn't a zone is ignored", tzm.guess("../../etc/passwd")["zone"] == "Europe/Berlin")
    os.environ["LANG"] = "en_US.UTF-8"
    g = tzm.guess("")
    check("guess: a country with several zones gives no guess: UTC, said plainly", g["zone"] == "Etc/UTC"
          and "UTC" in g["why"], g)
    check("language guesses: one zone, or one main zone", tzm.lang_guess("en_GB.UTF-8") == "Europe/London"
          and tzm.lang_guess("fr_FR") == "Europe/Paris" and tzm.lang_guess("th_TH.UTF-8") == "Asia/Bangkok"
          and tzm.lang_guess("de_DE") == "Europe/Berlin" and tzm.lang_guess("en_AU") == "" and tzm.lang_guess("C.UTF-8") == "")
    os.environ.pop("LANG", None)

    # state: what GET answers
    st = tzm.state(Store({"timezone": "Asia/Singapore", "timezone_chosen": True}))
    check("state: zone, label, offset, saved, chosen, guess and the list", st["zone"] == "Etc/UTC" and st["label"] == "UTC"
          and st["saved"] == "Asia/Singapore" and st["chosen"] and st["guess"]["zone"] == "Asia/Singapore"
          and st["guess"]["label"] == "Singapore" and len(st["zones"]) == len(zs) and st["time_words"], {k: st[k] for k in st if k != "zones"})
    b = tzm.brief(Store())
    check("brief (in /api/state): zone, offset, not chosen", b == {"zone": "Etc/UTC", "offset": 0, "chosen": False}, b)

    # the helper's answers
    fh = os.path.join(td, "helper")
    for body, want in (('echo "DONE Time zone set to $2."', (True, "Time zone set to Europe/Berlin.")),
                       ('echo "ERROR That isn\'t a time zone name."; exit 1', (False, "That isn't a time zone name.")),
                       ('echo "sudo: a password is required" >&2; exit 1', (False, None)),
                       ('exit 3', (False, None))):
        open(fh, "w").write("#!/bin/sh\n" + body + "\n")
        os.chmod(fh, 0o755)
        os.environ["AIOS_TZ_HELPER"] = fh
        ok, words = tzm.run_helper("Europe/Berlin")
        check(f"helper answer read: {body[:40]}", ok == want[0] and (want[1] is None or words == want[1]) and words, (ok, words))
    # v0.8: the helper runs through pkexec (no sudo); pkexec answers 126 when the password box is closed, 127 when not allowed
    open(fh, "w").write("#!/bin/sh\necho \"Error executing command as another user: Not authorized\" >&2; exit 127\n")
    check("not allowed by polkit: the sentence says so", "didn't allow it" in tzm.run_helper("Europe/Berlin")[1],
          tzm.run_helper("Europe/Berlin"))
    os.environ.pop("AIOS_TZ_HELPER", None)
    os.environ.pop("AIOS_TZ_ROOT", None)

# ------------------------------------------------------------------ part 2: the service
if a.base:
    B, T = a.base, a.tmp
    ETC = os.path.join(T, "tzroot")
    CALLS = os.path.join(T, "state", "tz-calls")

    def call(method, path, body=None, token=True):
        data = json.dumps(body).encode() if body is not None else (b"{}" if method == "POST" else None)
        hd = {"Content-Type": "application/json"}
        if token:
            hd["X-AIOS-Token"] = TOKEN
        req = urllib.request.Request(B + path, data=data, method=method, headers=hd)
        try:
            with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
                b = r.read()
                return json.loads(b) if b.strip() else {}
        except urllib.error.HTTPError as e:
            try:
                return {"_code": e.code, **json.loads(e.read() or b"{}")}
            except ValueError:
                return {"_code": e.code}

    def calls():
        return open(CALLS).read().split("\n") if os.path.exists(CALLS) else []

    def wait(pred, secs=20):
        end = time.time() + secs * SCALE
        while time.time() < end:
            v = pred()
            if v:
                return v
            time.sleep(0.3)
        return None

    check("http: needs the token", call("GET", "/api/timezone", token=False).get("_code") == 401)
    g = call("GET", "/api/timezone")
    check("http: GET says the zone in use (UTC on a fresh live system), not chosen, with a guess and the list",
          g.get("zone") == "Etc/UTC" and g.get("chosen") is False and g.get("guess", {}).get("zone") == "Etc/UTC"
          and len(g.get("zones", [])) > 300 and g.get("can_set") is True, {k: g.get(k) for k in g if k != "zones"})
    check("http: GET runs nothing as root", calls() == [] or calls() == [""], calls())
    st = call("GET", "/api/state")
    check("http: /api/state carries the zone for the desk's clock", st.get("tz") == {"zone": "Etc/UTC", "offset": 0, "chosen": False},
          st.get("tz"))
    for bad_name in ("../../etc/passwd", "posix/Europe/Berlin", "Nowhere/City", "", "Europe", "Europe/Berlin\nEtc/UTC"):
        r = call("POST", "/api/timezone", {"zone": bad_name})
        check(f"http: refused, nothing run: {bad_name!r}", r.get("_code") == 400 and "time zone" in r.get("error", "")
              and not [c for c in calls() if c], r)
    r = call("POST", "/api/timezone", {"zone": "Europe/Berlin", "from": "welcome"})
    check("http: POST sets it through the helper, with one strict argument", r.get("ok") and r.get("zone") == "Europe/Berlin"
          and [c for c in calls() if c] == ["set Europe/Berlin"], (r, calls()))
    check("http: the answer says it in words, with the offset and the time there",
          "Berlin" in r.get("words", "") and r.get("offset_words") in ("UTC+01:00", "UTC+02:00") and r.get("time_words"), r)
    check("http: the computer now reads the new zone", open(os.path.join(ETC, "etc/timezone")).read().strip() == "Europe/Berlin"
          and os.readlink(os.path.join(ETC, "etc/localtime")).endswith("/Europe/Berlin"))
    g = call("GET", "/api/timezone")
    check("http: GET: in use, saved and chosen", g.get("zone") == "Europe/Berlin" and g.get("saved") == "Europe/Berlin"
          and g.get("chosen") is True and g.get("guess", {}).get("zone") == "Europe/Berlin", {k: g.get(k) for k in g if k != "zones"})
    st = call("GET", "/api/state")
    check("http: the state's offset follows (the clock updates without a restart)",
          st.get("tz", {}).get("zone") == "Europe/Berlin" and st["tz"]["offset"] in (3600, 7200) and st["tz"]["chosen"], st.get("tz"))
    acts = call("GET", "/api/actions")
    rows = acts.get("actions", acts if isinstance(acts, list) else [])
    hit = [x for x in rows if "time zone" in json.dumps(x)]
    check("http: the change is in the action log as yours", hit and "Etc/UTC to Europe/Berlin" in json.dumps(hit[0])
          and "Welcome" in json.dumps(hit[0]), str(rows)[:400])
    n = len([c for c in calls() if c])
    r = call("POST", "/api/timezone", {"zone": "Europe/Berlin"})
    check("http: the zone already in use: saved, nothing run again", r.get("ok") and not r.get("changed")
          and len([c for c in calls() if c]) == n, (r, calls()))
    # a helper that refuses: a plain sentence, nothing saved
    open(os.path.join(T, "state", "tz-fail"), "w").write("1")
    r = call("POST", "/api/timezone", {"zone": "Asia/Tokyo"})
    check("http: a refusing helper gives its sentence and 500", r.get("_code") == 500 and "couldn't" in r.get("error", ""), r)
    g = call("GET", "/api/timezone")
    check("http: after a refusal nothing changed", g.get("zone") == "Europe/Berlin" and g.get("saved") == "Europe/Berlin", g.get("zone"))
    os.remove(os.path.join(T, "state", "tz-fail"))
    r = call("POST", "/api/timezone", {"zone": "Asia/Singapore"})
    check("http: Settings sets another one", r.get("ok") and r.get("offset") == 28800 and r.get("offset_words") == "UTC+08:00", r)
    check("http: GET/POST only", call("DELETE", "/api/timezone").get("_code") in (404, 405))

    # an installed copy (or a new live boot with a data disk) starts on UTC: the saved zone is set again at start
    make_etc(ETC, "Etc/UTC", "Etc/UTC")
    open(CALLS, "w").write("")
    subprocess.run([os.path.join(T, "stop.sh")], timeout=60 * SCALE)
    ok = subprocess.run([os.path.join(T, "start.sh")], timeout=120 * SCALE).returncode == 0
    check("http: the service starts again", ok)
    got = wait(lambda: "set Asia/Singapore" in calls(), 20)
    check("http: at start, the saved zone is set again", got and open(os.path.join(ETC, "etc/timezone")).read().strip() == "Asia/Singapore",
          calls())
    g = call("GET", "/api/timezone")
    check("http: and the computer reads it", g.get("zone") == "Asia/Singapore" and g.get("chosen"), g.get("zone"))

# ------------------------------------------------------------------ part 3: the real root helper, in a sandbox
helper = helper_path(a.src, "aios-timezone")
check("the helper is executable", os.access(helper, os.X_OK))
if os.geteuid() == 0 and shutil.which("unshare"):
    with tempfile.TemporaryDirectory() as td:
        etc = os.path.join(td, "etc")
        os.makedirs(etc)
        make_etc(td, "Etc/UTC", "Etc/UTC")
        # a PATH without timedatectl, so the helper never reaches the computer's own timedated
        pb = os.path.join(td, "bin")
        os.makedirs(pb)
        for c in ("bash", "sh", "readlink", "head", "ln", "mv", "chmod", "printf", "id", "timeout", "cat", "env"):
            w = shutil.which(c)
            if w:
                os.symlink(w, os.path.join(pb, c))
        script = os.path.join(td, "run.sh")
        open(script, "w").write(f"""set -u
mount --bind {etc} /etc || exit 9
for z in "$@"; do
  out=$(env -i PATH={pb} {helper} $z 2>&1)
  echo "$z|$out|$(readlink /etc/localtime)|$(cat /etc/timezone 2>/dev/null)"
done
""")
        # each argument word-splits into the helper's arguments
        cases = ["set Europe/Berlin", "set ../../etc/passwd", "set posix/Europe/Berlin", "set Nowhere/City", "set",
                 "set Asia/Singapore extra", "set -x", "set zone.tab", "set Europe", "remove Europe/Berlin", "set US/Eastern"]
        before = (os.readlink("/etc/localtime") if os.path.islink("/etc/localtime") else "", open("/etc/timezone").read() if os.path.exists("/etc/timezone") else "")
        r = subprocess.run(["unshare", "-m", "bash", script] + cases, capture_output=True, text=True, timeout=60)
        out = {ln.split("|")[0]: ln.split("|")[1:] for ln in r.stdout.splitlines() if "|" in ln}
        after = (os.readlink("/etc/localtime") if os.path.islink("/etc/localtime") else "", open("/etc/timezone").read() if os.path.exists("/etc/timezone") else "")
        if r.returncode == 9 or not out:
            print("SKIP part 3: no private mount namespace here", r.stderr[:200])
        else:
            o = out.get("set Europe/Berlin", ["", "", ""])
            check("real helper: sets a zone (link and /etc/timezone)", o[0].startswith("DONE") and o[1] == ZI + "/Europe/Berlin"
                  and o[2] == "Europe/Berlin", o)
            refused = [c for c in cases[1:-1] if not out.get(c, [""])[0].startswith("ERROR")]
            check("real helper: refuses paths, posix/, unknown zones, folders, odd arguments", not refused,
                  {c: out.get(c) for c in refused})
            check("real helper: a refused call leaves the zone as it was", all(out.get(c, ["", ""])[1] == ZI + "/Europe/Berlin"
                                                                            for c in cases[1:-1]), out)
            o = out.get("set US/Eastern", ["", "", ""])
            check("real helper: an old alias name works too", o[0].startswith("DONE") and o[2] == "US/Eastern", o)
        check("real helper test: the computer's own /etc/localtime and /etc/timezone are untouched", before == after, (before, after))
    nr = subprocess.run(["setpriv", "--reuid=65534", "--regid=65534", "--clear-groups", helper, "set", "Europe/Berlin"],
                        capture_output=True, text=True, timeout=20) if shutil.which("setpriv") else None
    if nr is not None:
        check("real helper: refuses without administrator rights", nr.returncode != 0 and "administrator" in nr.stdout, nr.stdout)
else:
    print("SKIP part 3: needs root and unshare (runs the real helper in a private mount namespace)")

print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
