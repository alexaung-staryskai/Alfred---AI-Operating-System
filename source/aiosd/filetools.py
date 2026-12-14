"""File tools: find, move, rename, Trash (with undo), and reading PDF, Word and Excel files.

Everything here only works on paths the caller has already checked with the
permission broker. The Trash follows the freedesktop.org Trash spec, so files the
AI puts there show in the file manager's Trash too and can be restored from either.

Licensed under the Apache License, Version 2.0.
"""
import fnmatch
import os
import re
import shutil
import subprocess
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile

DOC_EXT = (".pdf", ".docx", ".xlsx", ".xlsm", ".odt", ".ods", ".pptx", ".odp", ".xls", ".doc", ".ppt")
SKIP_DIRS = {".git", ".cache", "node_modules", "__pycache__", ".local", ".mozilla", ".var", "snap"}


# ---------------------------------------------------------------- find
def find(root, name="", ext="", text="", days=None, limit=100, max_seen=20000):
    """Files under root whose name matches (glob or words), extension, contents (small text files) and age."""
    root = os.path.realpath(root)
    pats = [p.strip().lower() for p in re.split(r"[,;]", name or "") if p.strip()]
    exts = [("." + e.strip().lstrip(".").lower()) for e in re.split(r"[,; ]", ext or "") if e.strip()]
    since = time.time() - float(days) * 86400 if days else None
    out, seen = [], 0
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not x.startswith("."))
        for f in sorted(files):
            seen += 1
            if seen > max_seen:
                return out, True
            low = f.lower()
            if exts and not any(low.endswith(e) for e in exts):
                continue
            if pats and not any((fnmatch.fnmatch(low, p) if any(c in p for c in "*?[") else
                                 all(w in low for w in p.split())) for p in pats):
                continue
            p = os.path.join(d, f)
            try:
                st = os.stat(p)
            except OSError:
                continue
            if since and st.st_mtime < since:
                continue
            if text:
                if st.st_size > 2_000_000:
                    continue
                try:
                    with open(p, "rb") as fh:
                        raw = fh.read(2_000_000)
                    if b"\x00" in raw[:2000] or text.lower().encode() not in raw.lower():
                        continue
                except OSError:
                    continue
            out.append({"path": p, "size": st.st_size, "modified": st.st_mtime})
            if len(out) >= limit:
                return out, True
    return out, False


# ---------------------------------------------------------------- move, rename
def free_name(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    for i in range(2, 1000):
        cand = f"{base} ({i}){ext}"
        if not os.path.exists(cand):
            return cand
    raise ValueError("Too many files with that name.")


def move(src, dst, exact=False):
    """Move src into the folder dst (made if it is new), or with exact=True to the new path dst.
    Never overwrites: picks 'name (2)'."""
    if not os.path.exists(src):
        raise ValueError(f"{src} doesn't exist.")
    if not exact and not os.path.exists(dst):
        # "Move INV-1001.pdf to Finance/Paid": Paid is a new folder, not a new name for the file,
        # unless the target ends with the file's own extension.
        ext = os.path.splitext(src)[1].lower()
        if not (ext and dst.lower().endswith(ext)):
            os.makedirs(dst, exist_ok=True)
    if os.path.isdir(dst):
        dst = os.path.join(dst, os.path.basename(src.rstrip("/")))
    dst = free_name(dst)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.move(src, dst)
    return dst


def rename(src, new_name):
    new_name = (new_name or "").strip().rstrip(".").strip()     # "Q4 final." is "Q4 final"
    if "/" in new_name or "\\" in new_name or new_name in ("", ".", ".."):
        raise ValueError("A new name can't contain / or \\, and can't be empty.")
    bad = sorted(set(c for c in new_name if c in ':*?"<>|' or ord(c) < 32))
    if bad:
        raise ValueError("A new name can't contain " + " ".join(repr(c) if ord(c) >= 32 else "a control character" for c in bad) +
                         ": Windows, USB drives and shared folders can't hold such a file.")
    def ext(n):     # .tar.gz is one file type
        m = re.search(r"\.tar\.(gz|bz2|xz|zst)$", n, re.I)
        return m.group(0) if m else os.path.splitext(n)[1]
    old_ext = ext(os.path.basename(src.rstrip("/")))
    new_ext = ext(new_name)
    # "v2.0", "Acme Sdn. Bhd" and "3.5% rate" end in a dot and a word, not a file type.
    real_ext = (bool(re.fullmatch(r"\.(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{1,8}", new_ext)) and not re.fullmatch(r"\.\d+", new_ext)
                or new_ext.lower().startswith(".tar."))
    if real_ext and old_ext and new_ext.lower() != old_ext.lower() and not new_ext.lower().startswith(".tar.") \
            and not _known_ext(new_ext):
        real_ext = False               # "FY2026.Q4", "Proposal_v3.final", "Quote.REV2": part of the name, not a file type
    same = {".jpeg": ".jpg", ".tiff": ".tif", ".htm": ".html", ".yml": ".yaml", ".mpeg": ".mpg", ".markdown": ".md", ".txt": ".md"}
    if real_ext and same.get(new_ext.lower(), new_ext.lower()) == same.get(old_ext.lower(), old_ext.lower()):
        old_ext = new_ext              # .jpeg to .jpg is the same kind of file
    if old_ext and not os.path.isdir(src):
        if not real_ext:
            new_name += old_ext        # 'rename report.pdf to March report' keeps .pdf
        elif new_ext.lower() != old_ext.lower():
            raise ValueError(f"Renaming can't turn a {old_ext} file into a {new_ext} file: the contents would stay {old_ext}. "
                             f"Keep {old_ext}, or ask to convert it.")
    return move(src, os.path.join(os.path.dirname(src), new_name), exact=True)


_KNOWN_EXT = set("""
txt md markdown rtf pdf doc docx docm dot dotx odt ott pages xls xlsx xlsm xlsb xltx ods numbers csv tsv ppt pptx pptm pps ppsx odp key
jpg jpeg png gif bmp tif tiff webp heic heif avif svg ico raw cr2 nef psd xcf eps
mp3 m4a aac wav flac ogg opus wma mp4 m4v mov avi mkv webm wmv mpg mpeg 3gp
zip 7z rar tar gz tgz bz2 xz zst iso img dmg exe msi deb rpm apk appimage
json xml yaml yml toml ini cfg conf log sql db sqlite html htm css js ts jsx tsx py sh bash ps1 bat qml c h cpp hpp java go rs rb php pl
ics vcf eml msg mbox epub mobi gguf safetensors bak tmp srt vtt ttf otf woff woff2 ipynb
""".split())


def _known_ext(e):
    """A file type people or apps use, so a name ending in it means that type. '.ai', '.com' or '.me' at the end of a
    name ('Pitch for Securiti.ai') is part of the name."""
    return e.lower().lstrip(".") in _KNOWN_EXT


# ---------------------------------------------------------------- Trash
def trash_dir(home):
    return os.path.join(home, ".local/share/Trash")


def trash(path, home):
    """Put a file or folder in the user's Trash. Returns (trashed path, info path)."""
    t = trash_dir(home)
    files, info = os.path.join(t, "files"), os.path.join(t, "info")
    os.makedirs(files, exist_ok=True)
    os.makedirs(info, exist_ok=True)
    name = os.path.basename(path.rstrip("/"))
    dest = free_name(os.path.join(files, name))
    iname = os.path.join(info, os.path.basename(dest) + ".trashinfo")
    with open(iname, "w") as f:
        f.write("[Trash Info]\nPath=" + urllib.parse.quote(os.path.abspath(path)) +
                "\nDeletionDate=" + time.strftime("%Y-%m-%dT%H:%M:%S") + "\n")
    shutil.move(path, dest)
    return dest, iname


# ---------------------------------------------------------------- documents
def _xml_text(data, tags):
    root = ET.fromstring(data)
    out, para = [], []
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag in tags["text"] and el.text:
            para.append(el.text)
        if tag in tags.get("tab", ()):
            para.append("\t")
        if tag in tags.get("br", ()):
            para.append("\n")
        if tag in tags["para"]:
            if para:
                out.append("".join(para))
            para = []
    if para:
        out.append("".join(para))
    return out


def _docx(path):
    with zipfile.ZipFile(path) as z:
        data = z.read("word/document.xml")
        # Invoices often carry their bank details in the header or footer, so those are read too.
        extra = [(n, z.read(n)) for n in sorted(z.namelist()) if re.match(r"word/(header|footer)\d*\.xml$", n)]
    root = ET.fromstring(data)
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

    def ptext(p):
        return "".join((r.text or "") if r.tag == ns + "t" else ("\t" if r.tag == ns + "tab" else
                       ("\n" if r.tag in (ns + "br", ns + "cr") else "")) for r in p.iter())

    lines = []

    def walk(el):
        for ch in el:
            if ch.tag == ns + "p":
                lines.append(ptext(ch))
            elif ch.tag == ns + "tbl":
                # A table row is one line, cells separated by tabs, so amounts stay next to their labels.
                for tr in ch.iter(ns + "tr"):
                    cells = []
                    for tc in tr.iter(ns + "tc"):
                        cells.append(" ".join(ptext(p) for p in tc.iter(ns + "p")).strip())
                        # A merged cell keeps the columns after it in place.
                        span = tc.find(ns + "tcPr/" + ns + "gridSpan")
                        try:
                            cells += [""] * (min(int(span.get(ns + "val")), 50) - 1) if span is not None else []
                        except (TypeError, ValueError):
                            pass
                    lines.append("\t".join(cells))
                lines.append("")
            elif ch.tag in (ns + "body", ns + "sdt", ns + "sdtContent"):
                walk(ch)

    walk(root)
    seen = set()
    for name, xml in extra:
        before = len(lines)
        try:
            walk(ET.fromstring(xml))
        except ET.ParseError:
            continue
        part = "\n".join(x for x in lines[before:] if x.strip()).strip()
        del lines[before:]
        if part and part not in seen:
            seen.add(part)
            lines.append(f"\n[{'Header' if 'header' in name else 'Footer'}]\n{part}")
    return "\n".join(lines).strip()


def _col(ref):
    m = re.match(r"[A-Z]{1,3}", ref or "")
    n = 0
    for ch in (m.group(0) if m else "A"):
        n = n * 26 + ord(ch) - 64
    return min(n - 1, 16383)      # Excel's last column is XFD; a bigger reference would make a huge row


# Built-in Excel number formats that are dates or times.
_DATE_IDS = set(range(14, 23)) | {45, 46, 47} | set(range(27, 37)) | set(range(50, 59))


def _is_date_format(code):
    code = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", code or "").lower()
    return bool(re.search(r"[dy]|m{1,5}(?![^;]*[hs])", code)) and not re.fullmatch(r"[0#.,%e+\- ]*", code)


def _serial_date(v, base1904=False):
    import datetime as dt
    f = float(v)
    if not (0 < f < 2958466):
        return None
    d = dt.datetime(1904, 1, 1) if base1904 else dt.datetime(1899, 12, 30)
    d += dt.timedelta(days=f)
    if abs(f - round(f)) < 1e-9:
        return d.strftime("%Y-%m-%d")
    return d.strftime("%Y-%m-%d %H:%M")


def _date_styles(z, ns):
    """Indexes of the cell styles that show a date, from xl/styles.xml."""
    if "xl/styles.xml" not in z.namelist():
        return set()
    st = ET.fromstring(z.read("xl/styles.xml"))
    custom = {}
    for nf in st.iter(ns + "numFmt"):
        custom[int(nf.get("numFmtId", "0"))] = nf.get("formatCode", "")
    out = set()
    money = {}
    xfs = st.find(ns + "cellXfs")
    for i, xf in enumerate(xfs if xfs is not None else []):
        fid = int(xf.get("numFmtId", "0"))
        if fid in _DATE_IDS or (fid in custom and _is_date_format(custom[fid])):
            out.add(i)
        elif fid in custom:
            cur = _format_currency(custom[fid])
            if cur:
                money[i] = cur
    _date_styles.money = money
    return out


def _format_currency(code):
    """The currency a number format shows, e.g. '"S$"#,##0.00' -> 'S$', '[$RM-43E]#,##0' -> 'RM'."""
    m = re.search(r"\[\$([^\]-]+)", code or "")
    if m and m.group(1).strip():
        return m.group(1).strip()
    m = re.search(r'"([^"]*?(S\$|RM|Rp|IDR|SGD|MYR|USD|THB|PHP|VND|US\$|\$|€|£|¥|฿|₱|₫)[^"]*?)"', code or "")
    if m:
        return m.group(1).strip()
    m = re.search(r"(?<![\\\w])(€|£|¥|฿|₱|₫)", code or "")
    return m.group(1) if m else ""


def _xlsx(path, max_rows=20000):
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(ns + "si"):
                shared.append("".join(t.text or "" for t in si.iter(ns + "t")))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        pr = wb.find(ns + "workbookPr")
        base1904 = pr is not None and pr.get("date1904") in ("1", "true")
        _date_styles.money = {}
        dates = _date_styles(z, ns)
        money = getattr(_date_styles, "money", {}) or {}
        rels = {}
        if "xl/_rels/workbook.xml.rels" in z.namelist():
            for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")):
                rels[r.get("Id")] = r.get("Target").lstrip("/").replace("xl/", "")
        out = []
        for i, sh in enumerate(wb.iter(ns + "sheet")):
            target = rels.get(sh.get(rel), f"worksheets/sheet{i + 1}.xml")
            try:
                data = z.read("xl/" + target)
            except KeyError:
                continue
            rows = []
            for row in ET.fromstring(data).iter(ns + "row"):
                cells = {}
                nextcol = 0
                for c in row.iter(ns + "c"):
                    # The cell reference is optional: without it, a cell is the one after the last.
                    k = _col(c.get("r")) if c.get("r") else nextcol
                    nextcol = k + 1
                    v = c.find(ns + "v")
                    t = c.get("t")
                    f = c.find(ns + "f")
                    if t == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter(ns + "t"))
                    elif v is None:
                        if f is not None and f.text:
                            # A formula the file never saved a result for (made by a program, not opened in Excel).
                            cells[k] = f"={f.text} (no saved value)"
                        continue
                    elif t == "s":
                        val = shared[int(v.text)]
                    elif t == "b":
                        val = "TRUE" if v.text == "1" else "FALSE"
                    else:
                        val = (v.text or "").strip()
                        num = _xl_num(val)
                        st = int(c.get("s")) if (c.get("s") or "").isdigit() else None
                        if num is not None and st in dates:
                            val = _serial_date(num, base1904) or num
                        elif num is not None and st in money:
                            # The currency is only in the cell's format: keep it, so S$ and RM are never added together.
                            val = money[st] + " " + num
                        elif num is not None:
                            val = num
                    cells[k] = val
                if cells:
                    rows.append(",".join(_csv(cells.get(k, "")) for k in range(max(cells) + 1)))
                if len(rows) >= max_rows:
                    rows.append(f"[... more rows not read: the sheet has more than {max_rows} rows ...]")
                    break
            hid = " (hidden sheet: not shown in Excel, check whether it belongs in a total)" if sh.get("state") in ("hidden", "veryHidden") else ""
            out.append(f"## Sheet: {sh.get('name')}{hid}\n" + "\n".join(rows))
        return "\n\n".join(out)


def _xl_num(v):
    """A number as Excel shows it: 15 significant digits, no float noise (0.1+0.2), no E-notation; else None."""
    if not re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?", v or ""):
        return None
    import decimal
    try:
        f = float(v)
    except ValueError:
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    d = decimal.Decimal(format(f, ".15g"))
    out = format(d, "f")
    if "." in out:
        out = out.rstrip("0").rstrip(".")
    return "0" if out in ("-0", "") else out


def _csv(v):
    v = str(v)
    return '"' + v.replace('"', '""') + '"' if any(c in v for c in ',"\n') else v


def _odf(path):
    with zipfile.ZipFile(path) as z:
        data = z.read("content.xml")
    if path.lower().endswith(".ods"):
        return _ods(data)
    return _odt_text(data)


def _odt_text(data):
    """Writer text: one line per paragraph or heading, a table row as cells separated by tabs. The words after a bold
    part, a link or a run of spaces sit in the XML tail, so they are read too (they used to be dropped)."""
    root = ET.fromstring(data)

    def local(el):
        return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""

    def ptext(el):
        out = [el.text or ""]
        for ch in el:
            t = local(ch)
            if t == "s":
                try:
                    out.append(" " * min(max(1, int(next((v for k, v in ch.attrib.items() if k.endswith("}c")), 1))), 200))
                except ValueError:
                    out.append(" ")
            elif t == "tab":
                out.append("\t")
            elif t == "line-break":
                out.append("\n")
            elif t not in ("note", "annotation"):
                out.append(ptext(ch))
            out.append(ch.tail or "")
        return "".join(out)

    lines = []

    def walk(el):
        for ch in el:
            t = local(ch)
            if t in ("p", "h"):
                lines.append(ptext(ch))
            elif t == "table":
                for tr in ch.iter():
                    if local(tr) == "table-row":
                        lines.append("\t".join(" ".join(ptext(p) for p in tc.iter() if local(p) in ("p", "h")).strip()
                                               for tc in tr if local(tc) == "table-cell"))
                lines.append("")
            elif t in ("body", "text", "section", "list", "list-item", "list-header", "frame", "text-box"):
                walk(ch)

    walk(root)
    return "\n".join(lines).strip()


def _ods(data, max_rows=20000):
    """A LibreOffice Calc sheet as CSV lines under '## Sheet:' headings, like an Excel file."""
    T = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
    X = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
    O = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
    root = ET.fromstring(data)

    def text_of(cell):
        parts = []
        for p in cell.iter(X + "p"):
            bits = []
            for el in p.iter():
                if el.tag == X + "s":
                    bits.append(" " * int(el.get(X + "c") or 1))
                elif el.tag == X + "tab":
                    bits.append("\t")
                if el.text and el.tag in (X + "p", X + "span", X + "a"):
                    bits.append(el.text)
                if el.tail and el is not p:
                    bits.append(el.tail)
            parts.append("".join(bits))
        return "\n".join(parts)
    out = []
    for tbl in root.iter(T + "table"):
        rows = []
        for row in tbl.iter(T + "table-row"):
            cells = []
            for c in row:
                if c.tag not in (T + "table-cell", T + "covered-table-cell"):
                    continue
                n = min(int(c.get(T + "number-columns-repeated") or 1), 1024)
                vt = c.get(O + "value-type")
                if vt in ("float", "currency", "percentage"):
                    num = _xl_num(c.get(O + "value") or "")
                    val = num if num is not None else text_of(c)
                    if vt == "currency" and c.get(O + "currency") and num is not None:
                        val = c.get(O + "currency") + " " + num
                elif vt == "date":
                    val = (c.get(O + "date-value") or text_of(c))[:16].replace("T", " ")
                elif vt == "boolean":
                    val = "TRUE" if c.get(O + "boolean-value") == "true" else "FALSE"
                else:
                    val = text_of(c)
                cells += [val] * n
            while cells and not str(cells[-1]).strip():
                cells.pop()
            reps = min(int(row.get(T + "number-rows-repeated") or 1), 1000)
            if cells:
                rows += [",".join(_csv(v) for v in cells)] * reps
            if len(rows) >= max_rows:
                rows.append(f"[... more rows not read: the sheet has more than {max_rows} rows ...]")
                break
        if rows:
            out.append(f"## Sheet: {tbl.get(T + 'name') or len(out) + 1}\n" + "\n".join(rows))
    return "\n\n".join(out)


def _pptx(path):
    out = []
    with zipfile.ZipFile(path) as z:
        slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                        key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)))
        for i, n in enumerate(slides, 1):
            ps = _xml_text(z.read(n), {"text": ("t",), "para": ("p",)})
            out.append(f"## Slide {i}\n" + "\n".join(p for p in ps if p.strip()))
    return "\n\n".join(out)


def _pdf(path):
    if not shutil.which("pdftotext"):
        raise ValueError("Reading PDF files needs pdftotext (poppler-utils), which is missing.")
    r = subprocess.run(["pdftotext", "-layout", "-q", path, "-"], capture_output=True, timeout=120)
    text = r.stdout.decode("utf-8", "replace")
    if r.returncode != 0 and not text:
        raise ValueError("That PDF couldn't be read (it may be damaged or password-protected).")
    if not text.strip():
        raise ValueError("That PDF has no text layer (it is probably a scan). Reading scans comes in a later version.")
    pages = text.split("\f")
    return "\n".join(f"[page {i}]\n{p.strip()}" for i, p in enumerate(pages, 1) if p.strip())


ZIP_LIMIT = 200 * 1024 * 1024      # unpacked size of an Office file's parts; a real document is far below this


def _zip_ok(path):
    """Refuse a packed file that would unpack to a huge size (a 'zip bomb')."""
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        total = sum(i.file_size for i in infos)
        packed = sum(i.compress_size for i in infos) or 1
        if len(infos) > 20000 or total > ZIP_LIMIT or (total > 20 * 1024 * 1024 and total / packed > 200):
            raise ValueError("That file would unpack to " + f"{total / 1048576:.0f} MB" +
                             ", far more than a real document, so I didn't open it.")


def read_document(path):
    """Text of a PDF, Word, Excel, OpenDocument or PowerPoint file. Raises ValueError with a plain reason."""
    low = path.lower()
    try:
        if low.endswith((".docx", ".xlsx", ".xlsm", ".odt", ".ods", ".odp", ".pptx")):
            _zip_ok(path)
        if low.endswith(".pdf"):
            return _pdf(path)
        if low.endswith(".docx"):
            return _docx(path)
        if low.endswith((".xlsx", ".xlsm")):
            return _xlsx(path)          # .xlsm macros are never run: only the cell values are read
        if low.endswith((".xls", ".doc", ".ppt")):
            raise ValueError("That is an old Office format (" + low.rsplit(".", 1)[1] + "), which I can't read. Save it as "
                             ".xlsx, .docx or .pptx (in LibreOffice: File > Save As) and ask again.")
        if low.endswith((".odt", ".ods", ".odp")):
            return _odf(path)
        if low.endswith(".pptx"):
            return _pptx(path)
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise ValueError("That file looks damaged, so it couldn't be read.") from None
    raise ValueError("Not a PDF, Word, Excel or OpenDocument file.")


def is_document(path):
    return path.lower().endswith(DOC_EXT)


# Currency marks that may stand before or after an amount. Anything else glued to digits (INV-1001, A12) is a code.
_CUR = (r"(US\$|S\$|HK\$|A\$|NT\$|RM|Rp|Php|PHP|USD|SGD|MYR|IDR|THB|VND|PHP|EUR|GBP|JPY|CNY|RMB|HKD|AUD|INR|KRW|TWD|P(?=\s?\d)|"
        r"baht|ringgit|rupiah|dong|peso|\$|€|£|¥|₹|฿|₱|₫|₩)")
_NUM = re.compile(r"^(?P<p1>\()?\s*(?P<c1>" + _CUR + r")?\s*(?P<p2>\()?\s*(?P<s>[-−])?\s*(?P<c2>" + _CUR + r")?\s*(?P<n>\d[\d.,' ]*)\s*"
                  r"(?P<c3>" + _CUR + r")?\s*(?P<p3>\))?\s*(?P<s2>-)?$", re.I)
# A row that is itself a total (left out of the sums and compared). Short cells only, so a description like
# "Total fees refunded to client ABC for March" stays an ordinary row.
# The whole cell must be the total word (with at most a currency or "for March"), so a payee called
# "Total Petroleum" or "Sum Kee Trading" stays an ordinary row.
_TOTAL_WORD = re.compile(r"^\s*(((grand|sub|net|overall)[\s-]*)?totals?|sum|jumlah( keseluruhan| besar| semua| kecil)?|"
                         r"tổng( cộng| số)?|รวม(ทั้งสิ้น)?|kabuuan|合计|合計|總計|总计|小计|小計)"
                         r"(\s+(amount|due|payable|for\s+[\w ]{1,20}|[A-Za-z]{3}|\(.{0,20}\)))?\s*[:.]?\s*$", re.I)
_SUB_WORD = re.compile(r"^\s*(sub[\s-]*total|小计|小計)", re.I)
_ID_HEAD = re.compile(r"\b(id|no|nos|number|num|code|phone|tel|mobile|hp|fax|zip|post ?code|postal|year|date|invoice|inv|account|acct|"
                      r"ref|reference|nric|ic|sku|ean|upc|serial|order|po|batch|pin)\b|#", re.I)
_AMOUNT_HEAD = re.compile(r"amount|amt|total|price|cost|value|qty|quantity|sales|revenue|debit|credit|tax|gst|vat|fee|paid|"
                          r"due|payable|receivable|income|expense|profit|margin|net|gross|units|hours|rate|discount|jumlah|harga|"
                          r"withdrawal|deposit|tiền|kredit|debet|nilai|halaga|nominal|biaya|bayaran|thành tiền", re.I)
# A column named for a code, even with an amount word in it: "Tax Invoice No", "GST Code", "Cost Centre".
_ID_TAIL = re.compile(r"\b(id|no|nos|number|num|code|ref|reference|account|acct|a/c|centre|center|#)\.?\s*$", re.I)
# Per-unit columns: adding up prices or rates means nothing.
_UNIT_HEAD = re.compile(r"\b(unit\s*price|price\s*per|rate|per\s+unit|harga\s+satuan|đơn giá|unit cost)\b", re.I)
# A running balance is never summed: each row already holds the total so far.
_BALANCE_HEAD = re.compile(r"\b(balance|running|cumulative|baki|saldo|số dư)\b|余额|餘額", re.I)
_CCY_HEAD = re.compile(r"^\s*(currency|ccy|curr|cur|mata ?uang|matawang|tiền tệ|货币|幣別|币种)\s*$", re.I)
_NIL = re.compile(r"^\s*([-–—]|nil|n/?a)\s*$", re.I)
_DRCR = re.compile(r"^(?P<a>.*?)\s*(?:\b|(?<=\d))(?P<t>dr|cr|db)\.?\s*$|^\s*(?P<t2>dr|cr|db)\.?\s+(?P<b>.*)$", re.I)
_CUR_NAMES = {"$": "$", "€": "EUR", "£": "GBP", "¥": "JPY/CNY", "₹": "INR", "฿": "THB", "BAHT": "THB", "₱": "PHP", "₫": "VND",
              "DONG": "VND", "₩": "KRW", "RM": "MYR", "RINGGIT": "MYR", "RP": "IDR", "RUPIAH": "IDR", "S$": "SGD", "US$": "USD",
              "HK$": "HKD", "A$": "AUD", "NT$": "TWD", "PESO": "PHP", "P": "PHP"}


def _cur_name(c):
    c = (c or "").upper().replace("PHP", "₱").replace("RMB", "CNY")
    return _CUR_NAMES.get(c, c)


def _parse_amount(v, comma_decimal):
    """'1,234.50' / '(1 234,50)' / 'S$ 12' / 'S$(25.00)' / '12 RM' -> (Decimal, currency or ''), or None for codes, dates and text.

    comma_decimal: 1.234,50 style (dot or space for thousands, comma for decimals), as in Indonesia, Vietnam and much of Europe."""
    import decimal
    v = v.replace("\u00a0", " ").replace("\u202f", " ").replace("\u2009", " ").strip()
    m = _NUM.match(v)
    if not m:
        return None
    n = m.group("n").strip().replace("'", "")
    if " " in n and not re.fullmatch(r"\d{1,3}( \d{3})+([.,]\d+)?", n):
        return None                       # 9123 4567: a phone number, not an amount
    n = n.replace(" ", "")
    cur = _cur_name(m.group("c1") or m.group("c2") or m.group("c3"))
    if comma_decimal:
        if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?|\d+(,\d+)?", n):
            n = n.replace(".", "").replace(",", ".")
        else:
            return None
    else:
        if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?|\d+(\.\d+)?", n):
            n = n.replace(",", "")
        else:
            return None
    if (m.group("p1") or m.group("p2")) and not m.group("p3") or (m.group("p3") and not (m.group("p1") or m.group("p2"))):
        return None
    try:
        d = decimal.Decimal(n)
    except decimal.InvalidOperation:
        return None
    neg = bool(m.group("p1") or m.group("p2")) or m.group("s") or m.group("s2")
    return (-d if neg else d), cur


def _comma_decimal_column(vals, sep, head):
    """Whether a column writes 1.234,50 (or 250.000 meaning two hundred and fifty thousand)."""
    eu = us = 0
    dotk = []
    for v in vals:
        c = re.sub(r"[^\d.,]", "", v)
        if re.fullmatch(r"\d{1,3}(\.\d{3})+,\d+|\d+,\d{1,2}", c):
            eu += 1
        elif re.fullmatch(r"\d{1,3}(,\d{3})+\.\d+|\d+\.\d{1,2}|\d+\.\d{4,}|\d{1,3}(,\d{3})+", c):
            us += 1
        elif re.fullmatch(r"\d{1,3}(\.\d{3})+", c):
            dotk.append(c)
    if eu or us:
        return eu > us
    if not dotk:
        return False
    # Only 250.000-style cells: thousands if two dot groups (12.500.000), the currency writes no cents (Rp, VND),
    # or the file is semicolon-separated as in Indonesia and Europe.
    joined = " ".join(vals) + " " + head
    return (any(c.count(".") >= 2 for c in dotk) or sep == ";" or
            bool(re.search(r"\b(rp|idr|vnd|rupiah|dong|đ)\b|₫", joined, re.I)))


def _find_header(rows):
    """Index of the header row: title lines like 'Bank statement March 2026' or 'Account: 123' above it are skipped."""
    width = max(len([c for c in r if c.strip()]) for r in rows[:15])
    for i, r in enumerate(rows[:15]):
        cells = [c.strip() for c in r if c.strip()]
        words = [c for c in cells if not re.fullmatch(r"[\d\s.,()$%-]+", c)]
        if len(cells) >= max(2, width - 1) and len(words) >= max(2, len(cells) - 1):
            return i
    return 0


_WORDISH = re.compile(r"[^\d\s.,()$%-]")


def _mend_commas(r, want, head=()):
    """Join an amount that a comma split into cells (1,200.00 not in quotes) back together, while the row is too wide.

    Only when the join is the one reading that fits: the joined cell must sit under an amount column, and two joins
    that overlap (100,500,000: is it 100,500 and 000, or 100 and 500,000?) mean the row is left as it is."""
    r = list(r)
    while len(r) > want and not r[-1].strip():
        r.pop()                         # a trailing comma, as many exports write
    left_pat = r"(\(?[^\d\s,]{0,4}\s?[-−]?\(?)?\d{1,3}(,\d{3})*"
    right_pat = r"\d{3}(\.\d+)?\)?(\s*(cr|dr|db))?-?"
    while len(r) > want:
        cands = [i for i in range(len(r) - 1)
                 if re.fullmatch(left_pat, r[i].strip()) and re.fullmatch(right_pat, r[i + 1].strip(), re.I)]
        if not cands or cands[0] + 1 in cands:
            break
        i = cands[0]
        label = head[i].strip() if i < len(head) else ""
        money = (_AMOUNT_HEAD.search(label) and not re.search(r"\b(qty|quantity|units?|pcs|count|no\.?)\b|số lượng|\bsl\b", label, re.I)) \
            or re.search(r"\((rm|s\$|\$|usd|sgd|myr|idr|php|thb|vnd|rp)\)", label, re.I)
        if not money:
            break
        r[i:i + 2] = [r[i].strip() + "," + r[i + 1].strip()]
        _mend_commas.joined += 1
    return r


_mend_commas.joined = 0


def _two_row_head(rows, hi):
    """Column names written over two rows ('Q1' above 'Sales' and 'Cost'): returns (names, first data row) or None."""
    def words_only(r):
        cells = [c.strip() for c in r if c.strip()]
        return cells and all(_WORDISH.search(c) and len(c) <= 30 for c in cells)

    def join(top, sub):
        names, carry = [], ""
        for k in range(max(len(top), len(sub))):
            t = top[k].strip() if k < len(top) else ""
            b = sub[k].strip() if k < len(sub) else ""
            if t:
                carry = t
            elif not b:
                carry = ""
            g = t or (carry if k else "")
            names.append(b if not g or g == b else (g if not b else f"{g} {b}"))
        return names
    def grouped(top):
        # A group label row: labels that repeat ("Q1,Q1") or are followed by blanks ("Q1,,Q2,"), at least two of them.
        cells = [c.strip() for c in top]
        filled = [c for c in cells if c]
        if len(filled) < 2:
            return False
        dup = len(set(filled)) < len(filled)
        gap = any(cells[k] and k + 1 < len(cells) and not cells[k + 1] for k in range(len(cells)))
        return dup or gap
    nxt = rows[hi + 1] if hi + 1 < len(rows) else None
    if (nxt and hi + 2 < len(rows) and words_only(nxt) and len([c for c in nxt if c.strip()]) >= 2
            and not (nxt[0].strip() if nxt else "") and grouped(rows[hi])):
        return join(rows[hi], nxt), hi + 2
    if hi >= 1 and rows[hi - 1] and (not rows[hi - 1][0].strip() or not rows[hi][0].strip()) and words_only(rows[hi - 1]) \
            and grouped(rows[hi - 1] + [""]):
        top = rows[hi - 1]
        if len([c for c in top if c.strip()]) < len([c for c in rows[hi] if c.strip()]):
            return join(top, rows[hi]), hi + 1
    return None


def column_totals(text, cut=False):
    """Exact sums of the amount columns in CSV text or a spreadsheet read by read_document ('## Sheet:' blocks).

    Worked out with exact decimals here, so a total never depends on the AI adding up. Rows that are themselves
    totals are left out and compared; columns of codes, dates, phone numbers, IDs and running balances are skipped;
    a column with more than one currency is not added up, or is totalled per currency when a Currency column says
    which; 1.234,50 and 250.000 style numbers are read as the file writes them; '-' is nil; DR and CR are kept
    apart. `cut` says the file was not read to the end. Returns plain text, or ''."""
    import csv as _csv_mod
    blocks = re.split(r"^## Sheet: (.*)$", text, flags=re.M)
    sheets = [("", blocks[0])] if len(blocks) == 1 else [(blocks[i], blocks[i + 1]) for i in range(1, len(blocks) - 1, 2)]
    out = []
    for name, body in sheets:
        raw_lines = body.strip("\n").split("\n")
        part_cut = cut or any(ln.startswith("[... more rows") for ln in raw_lines)
        lines = [ln for ln in raw_lines if ln.strip() and not ln.startswith("[... more rows")]
        if len(lines) < 2:
            continue
        sample = "\n".join(lines[:8])
        counts = {c: sample.count(c) for c in ("\t", ";", ",")}
        sep = max(counts, key=lambda c: (counts[c], c == ","))
        rows = list(_csv_mod.reader(lines, delimiter=sep))
        hi = _find_header(rows)
        head, start, two_row = rows[hi], hi + 1, False
        tr = _two_row_head(rows, hi)
        if tr:
            head, start, two_row = tr[0], tr[1], True
        hw = len(head)
        mended = 0
        wide = 0
        for j in range(start, len(rows)):
            if len(rows[j]) > hw:
                _mend_commas.joined = 0
                fixed = _mend_commas(rows[j], hw, head)
                mended += _mend_commas.joined
                rows[j] = fixed
                if len(rows[j]) > hw and any(c.strip() for c in rows[j][hw:]):
                    wide += 1
        data = rows[start:]
        if not data:
            continue
        if wide:
            out.append((f"Sheet {name}:\n" if name else "") +
                       f"- Not added up: {wide} row{'s have' if wide != 1 else ' has'} more cells than there are column names, "
                       "most likely an amount like 1,200.00 written without quotes, so the columns don't line up. "
                       "Check the file by hand, or save it again with the amounts in quotes.")
            continue
        width = max(len(r) for r in rows[start - 1:])

        def is_total(r):
            return r and any(len(c.strip()) <= 40 and _TOTAL_WORD.match(c) for c in r)
        total_rows = [r for r in data if is_total(r)]
        grand_rows = [r for r in total_rows if not any(_SUB_WORD.match(c) for c in r)]
        plain_rows = [r for r in data if not is_total(r)]
        ccy_col = next((k for k, h in enumerate(head) if _CCY_HEAD.match(h)), None)
        cols, skipped_cols, balance_cols = [], [], []
        for k in range(width):
            if k == ccy_col:
                continue
            label = head[k].strip() if k < len(head) and head[k].strip() else f"column {k + 1}"
            cells = [(r[k].strip(), r) for r in plain_rows if k < len(r) and r[k].strip()]
            nil = sum(1 for v, _ in cells if _NIL.match(v))
            cells = [(v, r) for v, r in cells if not _NIL.match(v)]
            if not cells:
                continue
            # DR / CR marks are kept apart: which one is "minus" depends on whose books these are.
            tags = []
            for i, (v, r) in enumerate(cells):
                dm = _DRCR.match(v)
                if dm and (dm.group("t") or dm.group("t2")) and re.search(r"\d", v):
                    t = (dm.group("t") or dm.group("t2")).upper().replace("DB", "DR")
                    cells[i] = ((dm.group("a") if dm.group("t") else dm.group("b")).strip(), r)
                    tags.append(t)
                else:
                    tags.append("")
            vals = [v for v, _ in cells]
            eu = _comma_decimal_column(vals, sep, label)
            parsed = [_parse_amount(v, eu) for v in vals]
            good = [i for i, p in enumerate(parsed) if p is not None]
            amountish = _AMOUNT_HEAD.search(label) or re.fullmatch(
                r"(dr|cr|q[1-4]|h[12]|fy\s?\d{2,4}|(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*)(\s.*)?", label, re.I)
            need = 1 if amountish else 2
            # A "-" or "nil" cell counts toward the column being a column of amounts (it is a zero).
            if len(good) + nil < need or len(good) < int(len(vals) * 0.8):
                dates = sum(1 for v in vals if re.fullmatch(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}|\d{1,2}\s+[A-Za-z]{3,9}\.?\s+\d{2,4}|"
                                                         r"[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{2,4}", v))
                if dates >= max(1, len(vals) // 2) or re.search(r"\bdate\b|\bdated\b|\bon\b", label, re.I) and not good:
                    skipped_cols.append(label)      # a date column ("Due date", "Date paid"): skipped, no warning
                    continue
                if _AMOUNT_HEAD.search(label) and not _ID_TAIL.search(label) and (good or len(vals) >= 2):
                    bad = next((v for i, v in enumerate(vals) if parsed[i] is None), "")
                    cols.append(f"- {label}: not added up, because {len(vals) - len(good)} of {len(vals)} cells couldn't be "
                                f"read as amounts (for example {bad[:30]!r}). Check this column by hand.")
                continue
            if _ID_HEAD.search(label) and not _AMOUNT_HEAD.search(label) or _ID_TAIL.search(label) or _UNIT_HEAD.search(label):
                skipped_cols.append(label)
                continue
            if sum(1 for v in vals if re.fullmatch(r"0\d+", v)) > len(vals) // 2:     # 00123: codes, not amounts
                skipped_cols.append(label)
                continue
            if _BALANCE_HEAD.search(label):
                balance_cols.append(label)
                continue
            head_cur = ""
            hm = re.search(r"\(([^)]*)\)", label)
            if hm:
                hp = _parse_amount(hm.group(1) + " 1", False)
                head_cur = hp[1] if hp else ""
            nums = [(parsed[i][0], parsed[i][1] or head_cur, tags[i], cells[i][1]) for i in good]
            left = len(vals) - len(nums)
            tail = f" ({left} cells not numbers, left out)" if left else ""
            if nil:
                tail += f" ({nil} cells marked '-' or nil, counted as zero)"

            def fmt(d):
                return f"{d:,}"
            crdr_note = ""
            if any(tags[i] for i in good) and not all(tags[i] for i in good) and {tags[i] for i in good if tags[i]} == {"CR"} \
                    and not any(parsed[i][0] < 0 for i in good if not tags[i]):
                # A statement that marks only credits: the plain amounts are its debits.
                n_plain = sum(1 for i in good if not tags[i])
                for i in good:
                    if not tags[i]:
                        tags[i] = "DR"
                nums = [(d, c, tags[good[j]], r) for j, (d, c, _, r) in enumerate(nums)]
                crdr_note = f" ({n_plain} row{'s' if n_plain != 1 else ''} with no CR mark taken as DR)"
            if any(tags[i] for i in good):
                if not all(tags[i] for i in good):
                    cols.append(f"- {label}: not added up, because some amounts say DR or CR and others say neither")
                    continue
                curs = sorted({c for _, c, _, _ in nums if c})
                if len(curs) > 1:
                    cols.append(f"- {label}: not added up, because it mixes currencies ({', '.join(curs)})")
                    continue
                unit = (" " + curs[0]) if curs else ""
                dr = sum(d for d, _, t, _ in nums if t == "DR")
                cr = sum(d for d, _, t, _ in nums if t == "CR")
                net = dr - cr
                cols.append(f"- {label}: debits (DR) {fmt(dr)}{unit}, credits (CR) {fmt(cr)}{unit}, net {fmt(abs(net))}{unit} "
                            f"{'DR' if net > 0 else 'CR' if net < 0 else ''} over {len(nums)} rows".replace("  over", " over") + crdr_note + tail)
                continue
            if ccy_col is not None:
                by = {}
                for d, c, _, r in nums:
                    rc = r[ccy_col].strip().upper() if ccy_col < len(r) and r[ccy_col].strip() else ""
                    rc = _cur_name(rc) if rc else c
                    if c and rc and c != rc:
                        rc = "?"
                    by.setdefault(rc or "no currency", []).append(d)
                if len(by) > 1:
                    parts = "; ".join(f"{c} {fmt(sum(ds))} over {len(ds)} row{'s' if len(ds) != 1 else ''}" for c, ds in sorted(by.items()))
                    line = f"- {label}: {parts} (totalled per currency, from the {head[ccy_col].strip()} column)"
                    if "?" in by:
                        line += " (? = the amount's own currency mark differs from its Currency cell)"
                    own = [_parse_amount(r[k], eu) for r in (grand_rows or total_rows) if k < len(r) and r[k].strip()]
                    own = [o[0] for o in own if o]
                    if own:
                        line += (f" (the sheet's own total row says {fmt(own[-1])}, which adds different currencies together, "
                                 "so it means nothing as one number)")
                    cols.append(line + tail)
                    continue
                only = next(iter(by))
                nums = [(d, (only if only != "no currency" else c), t, r) for d, c, t, r in nums]
            curs = sorted({c for _, c, _, _ in nums if c})
            if len(curs) > 1:
                cols.append(f"- {label}: not added up, because it mixes currencies ({', '.join(curs)})")
                continue
            total = sum(d for d, _, _, _ in nums)
            unit = (" " + curs[0]) if curs else ""
            line = f"- {label}: total {fmt(total)}{unit} over {len(nums)} row{'s' if len(nums) != 1 else ''}" + tail
            bare_n = sum(1 for _, c, _, _ in nums if not c)
            if curs and bare_n:
                line += f" ({bare_n} row{'s' if bare_n != 1 else ''} had no currency mark and were taken as {curs[0]})"
            if total_rows:
                own = [_parse_amount(r[k], eu) for r in (grand_rows or total_rows) if k < len(r) and r[k].strip()]
                own = [o[0] for o in own if o]
                if own:
                    diff = own[-1] - total
                    line += (" (matches the sheet's own total row)" if diff == 0 else
                             f" (the sheet's own total row says {fmt(own[-1])}, which is {fmt(abs(diff))} "
                             f"{'more' if diff > 0 else 'less'})")
                if not grand_rows:
                    subs = [_parse_amount(r[k], eu) for r in total_rows if k < len(r) and r[k].strip()]
                    subs = [o[0] for o in subs if o]
                    if subs and sum(subs) != total:
                        line += f" (the sheet's subtotals add up to {fmt(sum(subs))})"
            cols.append(line)
        if cols or balance_cols:
            note = ""
            if two_row:
                note += " The column names were written over two rows and were read together (for example '" + next((h for h in head if " " in h.strip()), head[-1]).strip()[:40] + "')."
            if mended:
                note += (f" {mended} amount{'s' if mended != 1 else ''} like 1,200.00 had no quotes around "
                         f"{'them' if mended != 1 else 'it'}, so the comma split {'them' if mended != 1 else 'it'}; "
                         f"{'they were' if mended != 1 else 'it was'} joined back.")
            titles = hi - (1 if two_row and start == hi + 1 else 0)
            if titles:
                note += (" The line above the column names was read as a title and skipped." if titles == 1 else
                         f" The {titles} lines above the column names were read as a title and skipped.")
            if total_rows:
                note += " Total and subtotal rows in the sheet were left out of these sums."
            if balance_cols:
                note += (" Not added up because each row is a running balance: " + ", ".join(balance_cols[:4]) +
                         ". Its last row is the closing balance.")
            if skipped_cols:
                note += " Not added up (codes, dates or numbers that aren't amounts): " + ", ".join(skipped_cols[:6]) + "."
            if part_cut:
                note += " Only the rows read are included: the file was cut, so these are not totals of the whole file."
            out.append((f"Sheet {name}:\n" if name else "") + "\n".join(cols[:20]) + (("\n" + note.strip()) if note else ""))
    if not out:
        return ""
    return "[Exact column totals worked out by Svareon, not by the AI. Use these numbers for totals.]\n" + "\n".join(out)
