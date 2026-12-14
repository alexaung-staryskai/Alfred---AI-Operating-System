"""Svareon v0.7: Office files the AI writes are real Writer and Calc files, not plain text with the wrong ending.

Before v0.7, write_file wrote plain text, so v0.5 (D-24) refused .docx, .xlsx, .odt and the like rather than save a
file that wouldn't open. Now write_file makes the real thing from what the AI wrote:

  .odt  .docx       a Writer document: "# Heading" lines become headings, "- " lines bullet points, Markdown tables
                    ("| a | b |") real tables, **bold** and *italic* stay bold and italic, other lines paragraphs
  .ods  .xlsx       a Calc sheet: from CSV (comma, semicolon or tab) or a Markdown table; numbers, amounts, percentages
                    and dates are stored as numbers and dates, not text; "## Name" lines start a new sheet
  .csv              a Markdown table or tab-separated rows become comma-separated; CSV is kept as it is
  .pdf              a Writer document turned into PDF by LibreOffice (only when LibreOffice is installed)

How: .odt and .ods are written here in plain Python (an OpenDocument file is a zip of XML), so they need nothing else.
.docx, .xlsx and .pdf are made from that by LibreOffice itself (soffice --headless --convert-to, with a private
profile in a throw-away folder, so it works while you have LibreOffice open); without LibreOffice, .docx and .xlsx are
written here too, in a simpler form that Word, Excel and LibreOffice open. Old formats (.doc, .xls, .ppt) and slides
(.pptx, .odp) are not made: the AI gets a plain sentence that says which formats it can use instead.

All text is escaped as XML; no macros, links to other files or scripts are ever written.

Licensed under the Apache License, Version 2.0.
"""
import csv
import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import date, datetime
from xml.sax.saxutils import escape as _esc

WRITER = (".odt", ".docx")
CALC = (".ods", ".xlsx")
MADE = WRITER + CALC + (".csv", ".pdf")
REFUSED = {".doc": "the old Word format", ".xls": "the old Excel format", ".ppt": "the old PowerPoint format",
           ".pptx": "slides", ".odp": "slides", ".xlsm": "a spreadsheet with macros", ".docm": "a document with macros"}
KIND_WORDS = {".odt": "a Writer document", ".docx": "a Word document", ".ods": "a Calc spreadsheet",
              ".xlsx": "an Excel spreadsheet", ".csv": "a CSV table", ".pdf": "a PDF"}
MAX_CHARS = 2_000_000


class OfficeError(Exception):
    """A file that can't be made; the words say why and what to use instead."""


def handles(ext):
    return ext in MADE or ext in REFUSED


def soffice():
    """LibreOffice's program, or None. AIOS_SOFFICE=none turns it off (tests of the plain-Python way)."""
    o = os.environ.get("AIOS_SOFFICE", "")
    if o == "none":
        return None
    if o:
        return o if os.path.isfile(o) else None
    return shutil.which("soffice") or shutil.which("libreoffice")


def esc(s):
    return _esc(str(s), {'"': "&quot;"}).translate({c: None for c in range(32) if c not in (9, 10, 13)})


# ---------------------------------------------------------------- reading what the AI wrote
TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _cells(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", line)]


def blocks(text):
    """Markdown-ish text -> [("h", level, text) | ("p", text) | ("li", text) | ("table", rows)]."""
    out, para = [], []
    lines = str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")

    def flush():
        if para:
            out.append(("p", " ".join(x.strip() for x in para)))
            para.clear()
    i = 0
    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if not s:
            flush()
            i += 1
            continue
        if TABLE_ROW.match(ln) and i + 1 < len(lines) and TABLE_SEP.match(lines[i + 1]):
            flush()
            rows = [_cells(ln)]
            i += 2
            while i < len(lines) and TABLE_ROW.match(lines[i]):
                rows.append(_cells(lines[i]))
                i += 1
            out.append(("table", rows))
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", s)
        if m:
            flush()
            out.append(("h", min(len(m.group(1)), 3), m.group(2).strip().rstrip("#").strip()))
        elif re.match(r"^([-*•+])\s+", s):
            flush()
            out.append(("li", re.sub(r"^([-*•+])\s+", "", s)))
        elif re.match(r"^\d{1,3}[.)]\s+", s):
            flush()
            out.append(("p", s))
        elif re.match(r"^(-{3,}|\*{3,}|_{3,})$", s):
            flush()
        else:
            para.append(s)
        i += 1
    flush()
    return out


INLINE = re.compile(r"(\*\*[^*\n]+\*\*|__[^_\n]+__|(?<![\w*])\*[^*\n]+\*(?!\w)|(?<![\w_])_[^_\n]+_(?!\w)|`[^`\n]+`)")


def runs(text):
    """'a **b** *c*' -> [("a ", ""), ("b", "b"), (" ", ""), ("c", "i")]."""
    out = []
    for part in INLINE.split(text):
        if not part:
            continue
        if (part.startswith("**") and part.endswith("**")) or (part.startswith("__") and part.endswith("__")):
            out.append((part[2:-2], "b"))
        elif len(part) > 2 and part[0] == part[-1] and part[0] in "*_":
            out.append((part[1:-1], "i"))
        elif len(part) > 2 and part[0] == part[-1] == "`":
            out.append((part[1:-1], ""))
        else:
            out.append((part, ""))
    return out


def plain(text):
    return "".join(t for t, _ in runs(text))


# ---- spreadsheets
_NUM_RE = re.compile(r"^(?P<neg>[-−(])?\s*(?P<cur>[$€£¥]|S\$|US\$)?\s*(?P<n>\d{1,3}(,\d{3})+(\.\d+)?|\d+(\.\d+)?|\.\d+)\s*(?P<pct>%)?\)?$")
_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def cell(v):
    """A cell's text -> ("float", number) | ("percentage", fraction) | ("currency", number, mark) | ("date", date) |
    ("string", text). Codes with leading zeros (007, phone numbers) stay text."""
    s = str(v).strip()
    if not s:
        return ("string", "")
    m = _DATE_RE.match(s)
    if m:
        try:
            return ("date", date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            return ("string", s)
    m = _NUM_RE.match(s)
    if m and not (re.match(r"^0\d", m.group("n")) and "." not in m.group("n")[:2]):
        n = float(m.group("n").replace(",", ""))
        if m.group("neg"):
            if m.group("neg") == "(" and not s.endswith(")"):
                return ("string", s)
            n = -n
        if m.group("pct"):
            return ("percentage", n / 100.0)
        if m.group("cur"):
            return ("currency", n, m.group("cur"))
        return ("float", n)
    return ("string", s)


def _num_text(n):
    return str(int(n)) if float(n).is_integer() and abs(n) < 1e15 else repr(float(n))


def sheets(text):
    """What the AI wrote for a spreadsheet -> [(name, rows)]. CSV (, ; or tab), Markdown tables, '## Name' headings."""
    text = str(text).replace("\r\n", "\n").replace("\r", "\n")
    parts, name, cur = [], "Sheet1", []
    for ln in text.split("\n"):
        m = re.match(r"^#{1,6}\s+(?:Sheet:\s*)?(.+)$", ln.strip())
        if m:
            if any(x.strip() for x in cur):
                parts.append((name, cur))
            name, cur = m.group(1).strip()[:31] or f"Sheet{len(parts) + 1}", []
            continue
        cur.append(ln)
    if any(x.strip() for x in cur) or not parts:
        parts.append((name, cur))
    out, used = [], set()
    for name, lines in parts:
        body = "\n".join(lines).strip("\n")
        rows = None
        tl = [ln for ln in body.split("\n") if ln.strip()]
        if len(tl) >= 2 and TABLE_ROW.match(tl[0]) and TABLE_SEP.match(tl[1]):
            rows = [[plain(c) for c in _cells(ln)] for ln in [tl[0]] + [x for x in tl[2:] if TABLE_ROW.match(x)]]
        else:
            first = tl[0] if tl else ""
            delim = "\t" if "\t" in first else (";" if first.count(";") > first.count(",") else ",")
            rows = [r for r in csv.reader(io.StringIO(body), delimiter=delim)]
            rows = [[c.strip() for c in r] for r in rows if any(c.strip() for c in r)]
        nm = re.sub(r"[\[\]*?:/\\]", " ", name).strip()[:31] or f"Sheet{len(out) + 1}"
        while nm in used:
            nm = (nm[:28] + f" {len(used) + 1}")
        used.add(nm)
        out.append((nm, rows))
    return out


# ---------------------------------------------------------------- OpenDocument (plain Python)
ODF_NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
          'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
          'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
          'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
          'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
          'xmlns:number="urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0" '
          'xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0" '
          'xmlns:dc="http://purl.org/dc/elements/1.1/" office:version="1.3"')


def _odf_zip(mime, content, styles):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), mime, compress_type=zipfile.ZIP_STORED)   # first, not compressed
        z.writestr("content.xml", content, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("styles.xml", styles, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("meta.xml", f'<?xml version="1.0" encoding="UTF-8"?><office:document-meta {ODF_NS}><office:meta>'
                   f'<meta:generator>Svareon</meta:generator><meta:creation-date>{datetime.now().strftime("%Y-%m-%dT%H:%M:%S")}'
                   '</meta:creation-date></office:meta></office:document-meta>', compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("META-INF/manifest.xml",
                   '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest '
                   'xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.3">'
                   f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{mime}"/>'
                   '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
                   '<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>'
                   '<manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>'
                   '</manifest:manifest>', compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


ODT_STYLES = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-styles {ODF_NS}><office:styles>'
              '<style:default-style style:family="paragraph"><style:paragraph-properties fo:margin-bottom="0.2cm"/>'
              '<style:text-properties fo:font-size="11pt"/></style:default-style>'
              '<style:style style:name="Standard" style:family="paragraph" style:class="text"/>'
              '<style:style style:name="Text_20_body" style:display-name="Text body" style:family="paragraph" '
              'style:parent-style-name="Standard" style:class="text"><style:paragraph-properties fo:margin-bottom="0.25cm"/>'
              '</style:style>'
              '<style:style style:name="Heading" style:family="paragraph" style:parent-style-name="Standard" '
              'style:next-style-name="Text_20_body" style:class="text"><style:paragraph-properties fo:margin-top="0.42cm" '
              'fo:margin-bottom="0.21cm" fo:keep-with-next="always"/><style:text-properties fo:font-weight="bold"/></style:style>'
              + "".join(f'<style:style style:name="Heading_20_{n}" style:display-name="Heading {n}" style:family="paragraph" '
                        f'style:parent-style-name="Heading" style:next-style-name="Text_20_body" '
                        f'style:default-outline-level="{n}" style:class="text"><style:text-properties fo:font-size="{sz}"/>'
                        '</style:style>' for n, sz in ((1, "18pt"), (2, "15pt"), (3, "13pt")))
              + '<style:style style:name="List_20_Paragraph" style:display-name="List Paragraph" style:family="paragraph" '
              'style:parent-style-name="Standard"/>'
              '<style:style style:name="Table_20_Contents" style:display-name="Table Contents" style:family="paragraph" '
              'style:parent-style-name="Standard"/>'
              '<style:style style:name="Table_20_Heading" style:display-name="Table Heading" style:family="paragraph" '
              'style:parent-style-name="Table_20_Contents"><style:text-properties fo:font-weight="bold"/></style:style>'
              '<text:list-style style:name="Bullets"><text:list-level-style-bullet text:level="1" text:bullet-char="•">'
              '<style:list-level-properties text:list-level-position-and-space-mode="label-alignment">'
              '<style:list-level-label-alignment text:label-followed-by="listtab" text:list-tab-stop-position="0.635cm" '
              'fo:text-indent="-0.635cm" fo:margin-left="0.635cm"/></style:list-level-properties>'
              '</text:list-level-style-bullet></text:list-style>'
              '</office:styles></office:document-styles>')


def _odt_runs(text):
    out = []
    for t, f in runs(text):
        t = esc(t)
        t = re.sub(r"  +", lambda m: " " + f'<text:s text:c="{len(m.group(0)) - 1}"/>', t)
        out.append(f'<text:span text:style-name="{"B" if f == "b" else "I"}">{t}</text:span>' if f else t)
    return "".join(out)


def odt(text):
    body, ntab = [], 0
    bl = blocks(text)
    i = 0
    while i < len(bl):
        b = bl[i]
        if b[0] == "h":
            body.append(f'<text:h text:style-name="Heading_20_{b[1]}" text:outline-level="{b[1]}">{_odt_runs(b[2])}</text:h>')
        elif b[0] == "p":
            body.append(f'<text:p text:style-name="Text_20_body">{_odt_runs(b[1])}</text:p>')
        elif b[0] == "li":
            items = []
            while i < len(bl) and bl[i][0] == "li":
                items.append(f'<text:list-item><text:p text:style-name="List_20_Paragraph">{_odt_runs(bl[i][1])}</text:p>'
                             '</text:list-item>')
                i += 1
            body.append('<text:list text:style-name="Bullets">' + "".join(items) + "</text:list>")
            continue
        elif b[0] == "table":
            ntab += 1
            rows = b[1]
            ncol = max(len(r) for r in rows)
            x = [f'<table:table table:name="Table{ntab}" table:style-name="Tbl"><table:table-column '
                 f'table:number-columns-repeated="{ncol}"/>']
            for ri, r in enumerate(rows):
                x.append("<table:table-row>")
                for ci in range(ncol):
                    v = r[ci] if ci < len(r) else ""
                    c = cell(plain(v))
                    st = "Table_20_Heading" if ri == 0 else "Table_20_Contents"
                    attr = ""
                    if ri and c[0] in ("float", "currency"):
                        attr = f' office:value-type="float" office:value="{_num_text(c[1])}"'
                    elif ri and c[0] == "percentage":
                        attr = f' office:value-type="percentage" office:value="{_num_text(c[1])}"'
                    x.append(f'<table:table-cell table:style-name="Cell"{attr}><text:p text:style-name="{st}">'
                             f'{_odt_runs(v)}</text:p></table:table-cell>')
                x.append("</table:table-row>")
            x.append("</table:table>")
            body.append("".join(x))
        i += 1
    if not body:
        body.append('<text:p text:style-name="Text_20_body"/>')
    content = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {ODF_NS}><office:automatic-styles>'
               '<style:style style:name="B" style:family="text"><style:text-properties fo:font-weight="bold"/></style:style>'
               '<style:style style:name="I" style:family="text"><style:text-properties fo:font-style="italic"/></style:style>'
               '<style:style style:name="Tbl" style:family="table"><style:table-properties style:width="17cm" '
               'table:align="margins"/></style:style>'
               '<style:style style:name="Cell" style:family="table-cell"><style:table-cell-properties fo:padding="0.1cm" '
               'fo:border="0.5pt solid #808080"/></style:style>'
               '</office:automatic-styles><office:body><office:text>' + "".join(body) +
               '</office:text></office:body></office:document-content>')
    return _odf_zip("application/vnd.oasis.opendocument.text", content, ODT_STYLES)


def ods(text):
    tabs = []
    for name, rows in sheets(text):
        ncol = max([len(r) for r in rows] or [1])
        x = [f'<table:table table:name="{esc(name)}"><table:table-column table:number-columns-repeated="{ncol}"/>']
        for r in rows:
            x.append("<table:table-row>")
            for v in r:
                c = cell(v)
                if c[0] == "float":
                    x.append(f'<table:table-cell office:value-type="float" office:value="{_num_text(c[1])}">'
                             f'<text:p>{esc(v)}</text:p></table:table-cell>')
                elif c[0] == "currency":
                    x.append(f'<table:table-cell table:style-name="money" office:value-type="float" '
                             f'office:value="{_num_text(c[1])}"><text:p>{esc(v)}</text:p></table:table-cell>')
                elif c[0] == "percentage":
                    x.append(f'<table:table-cell table:style-name="pct" office:value-type="percentage" '
                             f'office:value="{_num_text(c[1])}"><text:p>{esc(v)}</text:p></table:table-cell>')
                elif c[0] == "date":
                    x.append(f'<table:table-cell table:style-name="day" office:value-type="date" '
                             f'office:date-value="{c[1].isoformat()}"><text:p>{c[1].isoformat()}</text:p></table:table-cell>')
                elif c[1]:
                    x.append(f'<table:table-cell office:value-type="string"><text:p>{esc(c[1])}</text:p></table:table-cell>')
                else:
                    x.append("<table:table-cell/>")
            x.append("</table:table-row>")
        if not rows:
            x.append("<table:table-row><table:table-cell/></table:table-row>")
        x.append("</table:table>")
        tabs.append("".join(x))
    content = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {ODF_NS}><office:automatic-styles>'
               '<number:number-style style:name="N2"><number:number number:decimal-places="2" number:min-decimal-places="2" '
               'number:min-integer-digits="1" number:grouping="true"/></number:number-style>'
               '<number:percentage-style style:name="P0"><number:number number:decimal-places="0" '
               'number:min-integer-digits="1"/><number:text>%</number:text></number:percentage-style>'
               '<number:date-style style:name="D1"><number:year number:style="long"/><number:text>-</number:text>'
               '<number:month number:style="long"/><number:text>-</number:text><number:day number:style="long"/>'
               '</number:date-style>'
               '<style:style style:name="money" style:family="table-cell" style:data-style-name="N2"/>'
               '<style:style style:name="pct" style:family="table-cell" style:data-style-name="P0"/>'
               '<style:style style:name="day" style:family="table-cell" style:data-style-name="D1"/>'
               '</office:automatic-styles><office:body><office:spreadsheet>' + "".join(tabs) +
               '</office:spreadsheet></office:body></office:document-content>')
    styles = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-styles {ODF_NS}><office:styles>'
              '<style:default-style style:family="table-cell"/></office:styles></office:document-styles>')
    return _odf_zip("application/vnd.oasis.opendocument.spreadsheet", content, styles)


# ---------------------------------------------------------------- Office Open XML (plain Python, without LibreOffice)
CT_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
RELS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFDOC = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"


def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files:
            z.writestr(name, data)
    return buf.getvalue()


def _w_runs(text):
    out = []
    for t, f in runs(text):
        pr = "<w:rPr><w:b/></w:rPr>" if f == "b" else "<w:rPr><w:i/></w:rPr>" if f == "i" else ""
        out.append(f'<w:r>{pr}<w:t xml:space="preserve">{esc(t)}</w:t></w:r>')
    return "".join(out)


def docx(text):
    body = []
    for b in blocks(text):
        if b[0] == "h":
            body.append(f'<w:p><w:pPr><w:pStyle w:val="Heading{b[1]}"/></w:pPr>{_w_runs(b[2])}</w:p>')
        elif b[0] == "p":
            body.append(f"<w:p>{_w_runs(b[1])}</w:p>")
        elif b[0] == "li":
            body.append(f'<w:p><w:pPr><w:pStyle w:val="ListParagraph"/><w:ind w:left="567" w:hanging="283"/></w:pPr>'
                        f'<w:r><w:t xml:space="preserve">•\t</w:t></w:r>{_w_runs(b[1])}</w:p>')
        elif b[0] == "table":
            rows = b[1]
            ncol = max(len(r) for r in rows)
            x = ['<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="5000" w:type="pct"/><w:tblBorders>'
                 + "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="808080"/>'
                           for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
                 + "</w:tblBorders></w:tblPr><w:tblGrid>" + '<w:gridCol w:w="2000"/>' * ncol + "</w:tblGrid>"]
            for ri, r in enumerate(rows):
                x.append("<w:tr>")
                for ci in range(ncol):
                    v = r[ci] if ci < len(r) else ""
                    rr = _w_runs(f"**{plain(v)}**" if ri == 0 and plain(v) else v)
                    x.append(f"<w:tc><w:p>{rr}</w:p></w:tc>")
                x.append("</w:tr>")
            x.append("</w:tbl><w:p/>")
            body.append("".join(x))
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    doc = (f'{CT_HEAD}<w:document {W}><w:body>' + "".join(body) +
           '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" '
           'w:left="1440" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr></w:body></w:document>')
    styles = (f'{CT_HEAD}<w:styles {W}><w:docDefaults><w:rPrDefault><w:rPr><w:sz w:val="22"/></w:rPr></w:rPrDefault>'
              '<w:pPrDefault><w:pPr><w:spacing w:after="120"/></w:pPr></w:pPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
              + "".join(f'<w:style w:type="paragraph" w:styleId="Heading{n}"><w:name w:val="heading {n}"/>'
                        '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/>'
                        f'<w:spacing w:before="240" w:after="120"/><w:outlineLvl w:val="{n - 1}"/></w:pPr><w:rPr><w:b/>'
                        f'<w:sz w:val="{sz}"/></w:rPr></w:style>' for n, sz in ((1, 36), (2, 30), (3, 26)))
              + '<w:style w:type="paragraph" w:styleId="ListParagraph"><w:name w:val="List Paragraph"/>'
              '<w:basedOn w:val="Normal"/></w:style>'
              '<w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/></w:style></w:styles>')
    return _zip([
        ("[Content_Types].xml", f'{CT_HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                                '<Default Extension="xml" ContentType="application/xml"/>'
                                '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
                                'officedocument.wordprocessingml.document.main+xml"/>'
                                '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-'
                                'officedocument.wordprocessingml.styles+xml"/></Types>'),
        ("_rels/.rels", f'{CT_HEAD}<Relationships xmlns="{RELS_NS}"><Relationship Id="rId1" Type="{OFFDOC}" '
                        'Target="word/document.xml"/></Relationships>'),
        ("word/_rels/document.xml.rels", f'{CT_HEAD}<Relationships xmlns="{RELS_NS}"><Relationship Id="rId1" '
                                         'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
                                         'Target="styles.xml"/></Relationships>'),
        ("word/document.xml", doc), ("word/styles.xml", styles)])


def _col_name(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def xlsx(text):
    shs = sheets(text)
    files, wb_sheets, rels, ct = [], [], [], []
    S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    for si, (name, rows) in enumerate(shs, 1):
        x = [f'{CT_HEAD}<worksheet {S}><sheetData>']
        for ri, r in enumerate(rows, 1):
            x.append(f'<row r="{ri}">')
            for ci, v in enumerate(r):
                ref = f"{_col_name(ci)}{ri}"
                c = cell(v)
                if c[0] in ("float", "currency"):
                    sty = ' s="3"' if c[0] == "currency" else ""
                    x.append(f'<c r="{ref}"{sty}><v>{_num_text(c[1])}</v></c>')
                elif c[0] == "percentage":
                    x.append(f'<c r="{ref}" s="1"><v>{_num_text(c[1])}</v></c>')
                elif c[0] == "date":
                    serial = (c[1] - date(1899, 12, 30)).days
                    x.append(f'<c r="{ref}" s="2"><v>{serial}</v></c>')
                elif c[1]:
                    x.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{esc(c[1])}</t></is></c>')
            x.append("</row>")
        x.append("</sheetData></worksheet>")
        files.append((f"xl/worksheets/sheet{si}.xml", "".join(x)))
        wb_sheets.append(f'<sheet name="{esc(name)}" sheetId="{si}" r:id="rId{si}"/>')
        rels.append(f'<Relationship Id="rId{si}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                    f'worksheet" Target="worksheets/sheet{si}.xml"/>')
        ct.append(f'<Override PartName="/xl/worksheets/sheet{si}.xml" ContentType="application/vnd.openxmlformats-'
                  'officedocument.spreadsheetml.worksheet+xml"/>')
    n = len(shs)
    rels.append(f'<Relationship Id="rId{n + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                'styles" Target="styles.xml"/>')
    styles = (f'{CT_HEAD}<styleSheet {S}><numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/></numFmts>'
              '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="9" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
              '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
              '<xf numFmtId="4" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    files += [
        ("[Content_Types].xml", f'{CT_HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                                '<Default Extension="xml" ContentType="application/xml"/>'
                                '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-'
                                'officedocument.spreadsheetml.sheet.main+xml"/>'
                                '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-'
                                'officedocument.spreadsheetml.styles+xml"/>' + "".join(ct) + "</Types>"),
        ("_rels/.rels", f'{CT_HEAD}<Relationships xmlns="{RELS_NS}"><Relationship Id="rId1" Type="{OFFDOC}" '
                        'Target="xl/workbook.xml"/></Relationships>'),
        ("xl/workbook.xml", f'{CT_HEAD}<workbook {S} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/'
                            'relationships"><sheets>' + "".join(wb_sheets) + "</sheets></workbook>"),
        ("xl/_rels/workbook.xml.rels", f'{CT_HEAD}<Relationships xmlns="{RELS_NS}">' + "".join(rels) + "</Relationships>"),
        ("xl/styles.xml", styles)]
    return _zip(files)


def csv_text(text):
    """CSV stays as it is; a Markdown table or tab-separated rows become comma-separated."""
    t = str(text)
    tl = [ln for ln in t.replace("\r\n", "\n").split("\n") if ln.strip()]
    if len(tl) >= 2 and TABLE_ROW.match(tl[0]) and TABLE_SEP.match(tl[1]) or (tl and "\t" in tl[0]):
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        for _name, rows in sheets(t)[:1]:
            for r in rows:
                w.writerow(r)
        return buf.getvalue()
    return t if t.endswith("\n") else t + "\n"


# ---------------------------------------------------------------- LibreOffice's own conversion
FILTERS = {".docx": "docx:MS Word 2007 XML", ".xlsx": "xlsx:Calc MS Excel 2007 XML", ".pdf": "pdf:writer_pdf_Export"}


def convert(src, ext, timeout=120):
    """Turn an .odt/.ods into .docx/.xlsx/.pdf with LibreOffice. -> bytes. Raises OfficeError."""
    prog = soffice()
    if not prog:
        raise OfficeError("LibreOffice isn't installed")
    work = tempfile.mkdtemp(prefix="aios-office-")
    try:
        prof = os.path.join(work, "profile")
        out = os.path.join(work, "out")
        os.makedirs(out)
        env = dict(os.environ, HOME=work, SAL_USE_VCLPLUGIN="svp")
        env.pop("DISPLAY", None)
        env.pop("WAYLAND_DISPLAY", None)
        r = subprocess.run([prog, "--headless", "--norestore", "--nolockcheck", "--nodefault", "--nologo",
                            "-env:UserInstallation=file://" + prof, "--convert-to", FILTERS[ext], "--outdir", out, src],
                           capture_output=True, text=True, timeout=timeout, env=env, cwd=work)
        want = os.path.join(out, os.path.splitext(os.path.basename(src))[0] + ext)
        if not os.path.isfile(want) or os.path.getsize(want) == 0:
            raise OfficeError("LibreOffice couldn't make the file (" + (r.stderr or r.stdout or "no output").strip()[-200:] + ")")
        with open(want, "rb") as f:
            return f.read()
    except subprocess.TimeoutExpired:
        raise OfficeError("LibreOffice took too long to make the file") from None
    except OSError as e:
        raise OfficeError(f"LibreOffice couldn't be started ({e})") from None
    finally:
        shutil.rmtree(work, ignore_errors=True)


def make(path, content, use_lo=None):
    """What write_file saves for this path. -> (bytes, words for the AI and the task's steps). Raises OfficeError."""
    ext = os.path.splitext(path)[1].lower()
    if ext in REFUSED:
        alt = ("a Writer document (.odt or .docx)" if ext in (".doc", ".docm") else
               "a spreadsheet (.ods, .xlsx or .csv)" if ext in (".xls", ".xlsm") else
               "a Writer document (.odt or .docx) with one heading per slide")
        raise OfficeError(f"{ext} files ({REFUSED[ext]}) can't be made here. Save it as {alt} instead.")
    content = str(content or "")
    if len(content) > MAX_CHARS:
        raise OfficeError("That is too much text for one file.")
    lo = soffice() if use_lo is None else (soffice() if use_lo else None)
    if ext == ".csv":
        return csv_text(content).encode("utf-8"), "Saved as a CSV table."
    if ext in (".odt", ".docx", ".pdf"):
        bl = blocks(content)
        counts = (sum(1 for b in bl if b[0] == "h"), sum(1 for b in bl if b[0] in ("p", "li")),
                  sum(1 for b in bl if b[0] == "table"))
        what = ", ".join(f"{n} {w}{'s' if n != 1 else ''}" for n, w in zip(counts, ("heading", "paragraph", "table")) if n)
        data = odt(content)
        how = "made here"
        if ext != ".odt":
            if lo:
                data, how = _via_lo(data, ".odt", ext), "made by LibreOffice"
            elif ext == ".docx":
                data = docx(content)
            else:
                raise OfficeError("A PDF needs LibreOffice, which isn't installed. Save it as .odt or .docx instead.")
        return data, f"Saved as {KIND_WORDS[ext]} ({what or 'empty'}; {how})."
    shs = sheets(content)
    rows = sum(len(r) for _n, r in shs)
    nums = sum(1 for _n, r in shs for row in r for v in row if cell(v)[0] != "string")
    data = ods(content)
    how = "made here"
    if ext == ".xlsx":
        if lo:
            data, how = _via_lo(data, ".ods", ext), "made by LibreOffice"
        else:
            data = xlsx(content)
    sheet_words = f"{len(shs)} sheets, " if len(shs) > 1 else ""
    return data, (f"Saved as {KIND_WORDS[ext]} ({sheet_words}{rows} row{'s' if rows != 1 else ''}, {nums} cell"
                  f"{'s' if nums != 1 else ''} stored as numbers or dates; {how}).")


def _via_lo(data, src_ext, ext):
    work = tempfile.mkdtemp(prefix="aios-office-src-")
    try:
        src = os.path.join(work, "document" + src_ext)
        with open(src, "wb") as f:
            f.write(data)
        return convert(src, ext)
    finally:
        shutil.rmtree(work, ignore_errors=True)
