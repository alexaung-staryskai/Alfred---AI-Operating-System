#!/usr/bin/env python3
"""v0.7 Office files: what the AI writes to a .odt, .docx, .ods, .xlsx, .csv or .pdf is a real file of that type.

Part 1 (no service): the plain-Python writers, read back with the same reader the AI uses (filetools.py), and the
words for formats that can't be made. Part 2 (LibreOffice, skipped when soffice isn't installed): LibreOffice makes
.docx, .xlsx and .pdf, and opens every file we wrote with the numbers as numbers. Part 3 (with the service, when
--base is given): write_file asks with a card and saves the real file; slides are refused with a plain sentence.
  office_test.py --src DIR [--base URL --home DIR]
Licensed under the Apache License, Version 2.0.
"""
import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

ap = argparse.ArgumentParser()
ap.add_argument("--src", required=True)
ap.add_argument("--base", default="")
ap.add_argument("--home", default="")
a = ap.parse_args()
sys.path.insert(0, os.path.join(a.src, "aiosd"))
import filetools as ft  # noqa: E402
import officefiles as of  # noqa: E402
import writer  # noqa: E402

SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
res = []
W = tempfile.mkdtemp(prefix="aios-office-test-")


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:600]}" if detail and not ok else ""), flush=True)


def save(name, content, lo=False):
    data, words = of.make(name, content, use_lo=lo)
    p = os.path.join(W, name)
    with open(p, "wb") as f:
        f.write(data)
    return p, words


DOC = """# Quarterly report

Sales grew **12%** this *quarter*.
The second line joins the same paragraph.

## Details
- First point
- Second point with <angle> & "quotes"

| Region | Sales | Share |
|---|---|---|
| North | 1,200 | 40% |
| South | 1800.5 | 60% |
"""
SHEET = 'Region,Sales,Share,Date,Code\nNorth,"1,200",40%,2026-12-01,007\nSouth,1800.5,60%,2026-12-02,A12\nTotal,$3000.50,100%,,\n'

# ---------------------------------------------------------------- 1. the plain-Python way
bl = of.blocks(DOC)
check("headings, paragraphs, bullets and a table are told apart", [b[0] for b in bl] == ["h", "p", "h", "li", "li", "table"]
      and bl[1][1] == "Sales grew **12%** this *quarter*. The second line joins the same paragraph.", bl)
check("bold and italic are kept as such", of.runs("a **b** *c*") == [("a ", ""), ("b", "b"), (" ", ""), ("c", "i")])
check("cells: numbers, amounts, percentages and dates are numbers; codes stay text",
      of.cell("1,200") == ("float", 1200.0) and of.cell("$3000.50") == ("currency", 3000.5, "$") and of.cell("40%") == ("percentage", 0.4)
      and of.cell("2026-12-01")[0] == "date" and of.cell("007") == ("string", "007") and of.cell("A12") == ("string", "A12")
      and of.cell("-5") == ("float", -5.0) and of.cell("(20)") == ("float", -20.0) and of.cell("0.5") == ("float", 0.5))
p, words = save("plain.odt", DOC)
with zipfile.ZipFile(p) as z:
    first = z.infolist()[0]
    ok = first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED and \
        z.read("mimetype") == b"application/vnd.oasis.opendocument.text"
check("the .odt is an OpenDocument file (mimetype first, not compressed)", ok)
txt = ft.read_document(p)
check("the .odt reads back with its headings, bold words and table", "Quarterly report" in txt and "Details" in txt
      and "Sales grew 12% this quarter." in txt and "North\t1,200\t40%" in txt and "South\t1800.5\t60%" in txt, txt)
check("the AI is told what was made", words.startswith("Saved as a Writer document (2 headings, 3 paragraphs, 1 table"), words)
p, words = save("plain.docx", DOC)
txt = ft.read_document(p)
check("without LibreOffice a .docx is still a real Word file", "Quarterly report" in txt and "Sales grew 12% this quarter." in txt
      and "North\t1,200\t40%" in txt and '<angle> & "quotes"' in txt, txt)
p, words = save("plain.ods", SHEET)
txt = ft.read_document(p)
check("the .ods holds numbers as numbers (1,200 is 1200, 40% is 0.4)", "North,1200,0.4,2026-12-01,007" in txt, txt)
check("...and the AI is told how many cells are numbers or dates", "8 cells stored as numbers or dates" in words, words)
with zipfile.ZipFile(p) as z:
    content = z.read("content.xml").decode()
check("...stored with their kind (float, percentage, date), codes as text", 'office:value-type="percentage" office:value="0.4"' in content
      and 'office:date-value="2026-12-01"' in content and '<text:p>007</text:p>' in content
      and 'office:value-type="float" office:value="1200"' in content)
p, words = save("plain.xlsx", SHEET)
txt = ft.read_document(p)
check("without LibreOffice a .xlsx is still a real Excel file, numbers as numbers", "North,1200,0.4,2026-12-01,007" in txt, txt)
p, _w = save("table.ods", "## Costs\n| Item | Amount |\n|---|---|\n| Rent | 1500 |\n\n## People\nName,Age\nAye,34\n")
txt = ft.read_document(p)
check("'## Name' lines make sheets, and a Markdown table is a table", "## Sheet: Costs" in txt and "Rent,1500" in txt
      and "## Sheet: People" in txt and "Aye,34" in txt, txt)
p, _w = save("t.csv", "| a | b |\n|---|---|\n| 1 | x, y |\n")
check("a Markdown table saved as .csv becomes real CSV", open(p).read() == 'a,b\n1,"x, y"\n', open(p).read())
p, _w = save("k.csv", "a;b\n1;2")
check("CSV is kept as written", open(p).read() == "a;b\n1;2\n")
for ext, want in ((".pptx", "slides"), (".doc", "old Word"), (".xls", "old Excel"), (".odp", "slides")):
    try:
        of.make("x" + ext, "hi", use_lo=False)
        ok = False
    except of.OfficeError as e:
        ok = want in str(e) and "instead" in str(e)
    check(f"{ext} is refused with a plain sentence that says what to use instead", ok)
try:
    of.make("x.pdf", "hi", use_lo=False)
    ok = False
except of.OfficeError as e:
    ok = "LibreOffice" in str(e)
check("a PDF without LibreOffice is refused in plain words", ok)
p, _w = save("esc.odt", "Text with \x01 a control character & <tags>")
check("control characters and markup in the text can't break the file", "& <tags>" in ft.read_document(p))
check("a Writer draft asked for as a Word file is saved as .docx", writer.ext_for("draft a memo in Writer as a Word document") == ".docx"
      and writer.ext_for("draft a memo in Writer") == ".odt" and writer.title_for("draft a memo to Ana in Writer as a Word document")
      == "Memo - Ana")

# ---------------------------------------------------------------- 2. with LibreOffice
lo = of.soffice()
if not lo:
    print("SKIP LibreOffice tests: soffice is not installed")
else:
    def lo_convert(src, to):
        out = os.path.join(W, "lo-out")
        os.makedirs(out, exist_ok=True)
        subprocess.run([lo, "--headless", "--norestore", "-env:UserInstallation=file://" + os.path.join(W, "lo-prof"),
                        "--convert-to", to, "--outdir", out, src], capture_output=True, timeout=180 * SCALE)
        base = os.path.splitext(os.path.basename(src))[0]
        hits = [f for f in os.listdir(out) if f.startswith(base + ".")]
        return os.path.join(out, hits[0]) if hits else ""

    t0 = time.time()
    p, words = save("lo.docx", DOC, lo=True)
    txt = ft.read_document(p)
    check("LibreOffice makes the .docx from our Writer file", "made by LibreOffice" in words and "Quarterly report" in txt
          and "North\t1,200\t40%" in txt, (words, txt))
    with zipfile.ZipFile(p) as z:
        doc = z.read("word/document.xml").decode()
    check("...with real headings and bold", 'w:val="Heading1"' in doc and "<w:b/>" in doc)
    p, words = save("lo.xlsx", SHEET, lo=True)
    txt = ft.read_document(p)
    with zipfile.ZipFile(p) as z:
        sh = z.read("xl/worksheets/sheet1.xml").decode()
    check("LibreOffice makes the .xlsx, numbers as numbers", "North,1200,0.4,2026-12-01,007" in txt
          and re.search(r'<c r="B2"[^>]*><v>1200</v>', sh) is not None, (txt, sh[:500]))
    p, words = save("lo.pdf", DOC, lo=True)
    check("LibreOffice makes a PDF", open(p, "rb").read(5) == b"%PDF-" and "made by LibreOffice" in words, words)
    for name, content in (("plain.odt", None), ("plain.docx", None)):
        out = lo_convert(os.path.join(W, name), "txt:Text")
        got = open(out, encoding="utf-8", errors="replace").read() if out else ""
        check(f"LibreOffice opens our {name} with the content", "Quarterly report" in got and "Second point" in got
              and "1800.5" in got, got[:300])
    for name in ("plain.ods", "plain.xlsx"):
        out = lo_convert(os.path.join(W, name), "xlsx" if name.endswith(".ods") else "ods")
        txt = ft.read_document(out) if out else ""
        check(f"LibreOffice opens our {name} with numbers and dates as such", "North,1200,0.4,2026-12-01,007" in txt, txt)
    print(f"(LibreOffice part took {time.time() - t0:.0f} s)")

# ---------------------------------------------------------------- 3. write_file in the service
if a.base:
    TOKEN = os.environ.get("AIOS_TOKEN", "")

    def call(method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(a.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "X-AIOS-Token": TOKEN})
        try:
            with urllib.request.urlopen(req, timeout=120 * SCALE) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            return {"_code": e.code, **json.loads(e.read() or b"{}")}

    def wait(pred, timeout=60):
        t0 = time.time()
        while time.time() - t0 < timeout * SCALE:
            v = pred()
            if v:
                return v
            time.sleep(0.3)

    def seq(*calls):
        return call("POST", "/api/tasks", {"prompt": "SCN seq " + base64.b64encode(json.dumps([list(c) for c in calls]).encode())
                                           .decode()})["id"]

    def run(*calls, decide="once"):
        tid = seq(*calls)
        r = wait(lambda: (lambda t: t.get("request") or (t if t.get("status") in ("done", "failed", "stopped") else None))(
            call("GET", f"/api/tasks/{tid}")), 90)
        card = r if r and "scope" in r else None
        if card:
            call("POST", f"/api/tasks/{tid}/decide", {"request": card["id"], "decision": decide})
        d = wait(lambda: (lambda t: t if t.get("status") in ("done", "failed", "stopped") else None)(call("GET", f"/api/tasks/{tid}")),
                 120)
        return d or {}, card

    docs = os.path.join(a.home, "Documents")
    d, card = run(("write_file", {"path": "~/Documents/report.docx", "content": DOC}))
    p = os.path.join(docs, "report.docx")
    check("write_file of a .docx asks first, with the text on the card", card and card["kind"] == "file.write"
          and "Word document" in card["reason"] and "Quarterly report" in card.get("preview", ""), card)
    check("...and saves a real Word file", os.path.isfile(p) and zipfile.is_zipfile(p) and "Quarterly report" in ft.read_document(p),
          d.get("output", "")[:300])
    check("...and the AI is told what was made", "Saved as a Word document" in d.get("output", ""), d.get("output", "")[:300])
    d, card = run(("write_file", {"path": "~/Documents/sales.ods", "content": SHEET}))
    p = os.path.join(docs, "sales.ods")
    check("write_file of a .ods saves a real Calc sheet", os.path.isfile(p) and "North,1200,0.4" in ft.read_document(p))
    acts = call("GET", "/api/actions?limit=50&q=sales.ods").get("actions", [])
    check("...with Undo in the action log", any(x.get("kind") == "file.write" and x.get("can_undo") for x in acts), acts[:2])
    d, card = run(("write_file", {"path": "~/Documents/deck.pptx", "content": "Slide 1"}))
    check("slides are refused with a plain sentence and no card", card is None and "can't be made here" in d.get("output", "")
          and not os.path.exists(os.path.join(docs, "deck.pptx")), d.get("output", "")[:300])
    d, card = run(("write_file", {"path": "~/Documents/no.xlsx", "content": SHEET}), decide="deny")
    check("saying no saves nothing", not os.path.exists(os.path.join(docs, "no.xlsx")))

shutil.rmtree(W, ignore_errors=True)
print(f"\n{sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
