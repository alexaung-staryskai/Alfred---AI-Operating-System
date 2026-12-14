#!/usr/bin/env python3
"""Real LibreOffice check for the Writer bridge (aiosd/writer.py Bridge + aiosd/writer_uno.py), on a computer that has
LibreOffice Writer and python3-uno. Runs a private, windowless LibreOffice with its own profile, so your own Writer and
settings are not touched.

  AIOS_UNO_PYTHON=/usr/bin/python3 python3 tests/writer_uno_smoke.py [--src DIR]
Prints "RESULT n/m passed".
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

ap = argparse.ArgumentParser()
ap.add_argument("--src", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
a = ap.parse_args()
T = tempfile.mkdtemp(prefix="aios-uno-")
os.environ.update(AIOS_WRITER_PIPE="aios-smoke-%d" % os.getpid(), AIOS_WRITER_WAIT="60",
                  AIOS_SOFFICE_ARGS=f"--headless --invisible -env:UserInstallation=file://{T}/profile")
sys.path.insert(0, os.path.join(a.src, "aiosd"))
import writer  # noqa: E402

res = []


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:300]}" if detail and not ok else ""), flush=True)


br = writer.Bridge()
try:
    was = subprocess.run(["pgrep", "-f", "soffice.bin"], stdout=subprocess.DEVNULL).returncode == 0
    r = br.call("start", launch=False)
    check("reading never starts Writer", was or (r.get("running") is False
          and subprocess.run(["pgrep", "-f", "soffice.bin"], stdout=subprocess.DEVNULL).returncode != 0), r)
    r = br.call("start")
    check("start opens LibreOffice", r.get("running"), r)
    br.call("new")
    for style, text in (("h1", "Proposal for Harbor Logistics"), ("meta", "From Alex"), ("h2", "Summary"),
                        ("p", "We propose a pilot of the route planner.")):
        br.call("para", style=style)
        br.call("type", text=text)
    out = os.path.join(T, "Proposal.odt")
    br.call("save", path=out)
    check("saved as .odt", zipfile.is_zipfile(out) and "content.xml" in zipfile.ZipFile(out).namelist())
    xml = zipfile.ZipFile(out).read("content.xml").decode()
    check("headings use Writer's own styles", "Heading_20_1" in xml and "Heading_20_2" in xml, xml[-600:])
    try:
        br.call("save", path=out)
        check("save never writes over a file", False)
    except writer.WriterError:
        check("save never writes over a file", True)
    d = br.call("read")
    check("read finds the document in front", d.get("open") and "route planner" in d.get("text", ""), d)
    br.call("insert_top", name=d.get("name"), title="Summary", lines=["One.", "Two."])
    d2 = br.call("read")
    check("insert puts the summary at the top", d2.get("text", "").startswith("Summary"), d2.get("text", "")[:80])
    br.call("close")
finally:
    subprocess.run(["pkill", "-f", f"UserInstallation=file://{T}/profile"])
    shutil.rmtree(T, ignore_errors=True)
n = sum(res)
print(f"RESULT {n}/{len(res)} passed")
sys.exit(0 if n == len(res) else 1)
