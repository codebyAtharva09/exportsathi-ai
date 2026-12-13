"""Turn any uploaded file (PDF, Excel/CSV, Word, image/scan, email, text) into text + tables.

Every reader returns an IngestResult so the extractor works the same way for every format.
"""
from __future__ import annotations

import csv
import email
import io
import math
import re
import logging
from dataclasses import dataclass, field
from email import policy
from pathlib import Path

from . import extractor, layout

log = logging.getLogger(__name__)

PDF_EXT = {".pdf"}
EXCEL_EXT = {".xlsx", ".xlsm", ".xls", ".csv"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
EMAIL_EXT = {".eml"}
TEXT_EXT = {".txt", ".md"}
WORD_EXT = {".docx"}
MAX_UNPACKED = 300 * 1024 * 1024
ZIP_BASED = {".xlsx": "xl/workbook.xml", ".xlsm": "xl/workbook.xml", ".docx": "word/document.xml"}
MAGIC = {".pdf": (b"%PDF",), ".xls": (b"\xd0\xcf\x11\xe0",), ".png": (b"\x89PNG",), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",),
         ".tif": (b"II*\x00", b"MM\x00*"), ".tiff": (b"II*\x00", b"MM\x00*"), ".bmp": (b"BM",)}
TEXTLIKE = {".csv", ".txt", ".md", ".eml"}


def check_file(filename: str, data: bytes) -> str | None:
    """Reason a file must not be accepted (None = fine). Looks at the content, not just the extension."""
    ext = Path(filename or "").suffix.lower()
    name = filename or "file"
    known = PDF_EXT | EXCEL_EXT | IMAGE_EXT | EMAIL_EXT | TEXT_EXT | WORD_EXT
    if ext not in known:
        return f"{name}: file type '{ext or 'none'}' is not supported. Send PDF, Excel, CSV, Word (.docx), e-mail (.eml), text or an image."
    if not data:
        return f"{name} is empty."
    if ext in MAGIC and not data.startswith(MAGIC[ext]):
        return f"{name} is not a real {ext[1:].upper()} file (its content does not match the extension)."
    if ext == ".webp" and not (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        return f"{name} is not a real WEBP file (its content does not match the extension)."
    if ext in ZIP_BASED:
        import zipfile

        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = set(z.namelist())
                if ZIP_BASED[ext] not in names:
                    return f"{name} is not a valid {ext[1:].upper()} file (required part {ZIP_BASED[ext]} is missing)."
                if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                    return f"{name} would unpack to more than 300 MB and was refused."
                if z.testzip() is not None:
                    return f"{name} is damaged (checksum error inside the archive)."
        except zipfile.BadZipFile:
            return f"{name} is damaged or not a real {ext[1:].upper()} file."
    if ext in TEXTLIKE and b"\x00" in data[:4096]:
        return f"{name} looks like a binary file, not {ext[1:]} text."
    return None


@dataclass
class Attachment:
    filename: str
    data: bytes


@dataclass
class IngestResult:
    source_format: str
    text: str = ""
    tables: list[list[list[str]]] = field(default_factory=list)  # list of tables -> rows -> cells
    attachments: list[Attachment] = field(default_factory=list)
    used_ocr: bool = False
    warnings: list[str] = field(default_factory=list)
    sections: list[tuple[str, str, list]] = field(default_factory=list)  # (page or sheet, text, tables) of a file with several
    decimal_comma: bool = False  # a ';'-separated CSV is what spreadsheets in decimal-comma locales save


def detect_format(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext in PDF_EXT:
        return "pdf"
    if ext in EXCEL_EXT:
        return "excel"
    if ext in IMAGE_EXT:
        return "image"
    if ext in EMAIL_EXT:
        return "email"
    if ext in WORD_EXT:
        return "word"
    return "text"


def ingest(filename: str, data: bytes, ocr_enabled: bool = True) -> IngestResult:
    fmt = detect_format(filename)
    try:
        if fmt == "pdf":
            return _pdf(data, ocr_enabled)
        if fmt == "excel":
            return _excel(filename, data)
        if fmt == "image":
            return _image(data) if ocr_enabled else IngestResult("image", warnings=["OCR disabled"])
        if fmt == "email":
            return _email(data)
        if fmt == "word":
            return _docx(data)
        return IngestResult("text", text=data.decode("utf-8", errors="ignore"))
    except Exception as exc:  # never crash an upload; surface the reason instead
        log.exception("ingest failed for %s", filename)
        why = "The file is password protected. Remove the password and upload it again." if "password" in f"{type(exc).__name__} {exc}".lower() else \
            "The file is damaged or incomplete and could not be read."
        return IngestResult(fmt, warnings=[why])


# ---------------------------------------------------------------- several documents in one file
def _title(text: str) -> str | None:
    hit = extractor.title_of(text)
    return hit[0] if hit else None


def split_documents(filename: str, res: IngestResult) -> list[tuple[str, IngestResult]]:
    """[(name, content)]: one entry per document when a PDF or workbook holds, say, an invoice and then a packing list."""
    groups: list[tuple[str | None, list]] = []
    for sec in res.sections:
        kind = _title(sec[1])
        if not groups or (kind and groups[-1][0] and kind != groups[-1][0]):
            groups.append((kind, [sec]))
        else:
            groups[-1] = (groups[-1][0] or kind, [*groups[-1][1], sec])
    if len({k for k, _ in groups if k}) < 2:
        return [(filename, res)]
    stem, ext = Path(filename).stem, Path(filename).suffix
    out = []
    for _, secs in groups:
        where = secs[0][0] if len(secs) == 1 else f"{secs[0][0]} to {secs[-1][0].split(' ', 1)[1]}"
        out.append((f"{stem} ({where}){ext}", IngestResult(res.source_format, text="\n".join(s[1] for s in secs).strip(), tables=[t for s in secs for t in s[2]],
                                                           used_ocr=res.used_ocr, warnings=list(res.warnings), decimal_comma=res.decimal_comma)))
    return out


# ---------------------------------------------------------------- PDF
def _pdf(data: bytes, ocr_enabled: bool) -> IngestResult:
    import pdfplumber

    res = IngestResult("pdf")
    texts: list[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for pno, page in enumerate(pdf.pages, 1):
            texts.append(page.extract_text() or "")
            first = len(res.tables)
            ruled = []
            for tbl in page.extract_tables() or []:
                rows = [[(c or "").strip() for c in row] for row in tbl if row and any(c for c in row)]
                if rows:
                    ruled.append(rows)
            res.tables += ruled
            if not any(len(extractor._map_header(r)) >= 3 for t in ruled for r in t[:20]):  # table without ruling lines: read it from the page layout
                res.tables += extractor.tables_from_text(_cell_lines(page))
            try:  # a boxed form whose boxes are not table cells (scans with a text layer, forms without ruling lines)
                res.tables += layout.read_page(page)
            except Exception:  # never lose a document over the layout reading
                log.exception("layout reading failed on page %s", pno)
            res.sections.append((f"page {pno}", texts[-1], res.tables[first:]))
    res.text = "\n".join(texts).strip()
    if len(res.text) < 40 and ocr_enabled:  # scanned PDF: rasterise and OCR
        import fitz

        doc = fitz.open(stream=data, filetype="pdf")
        ocr_texts, ocr_tables = [], []
        for page in doc:
            pix = page.get_pixmap(dpi=220)
            t, tb = _ocr_full(pix.tobytes("png"))
            ocr_texts.append(t)
            ocr_tables.append(tb)
        res.text = "\n".join(ocr_texts).strip()
        res.tables = [t for tb in ocr_tables for t in tb]
        res.sections = [(f"page {i}", t, tb) for i, (t, tb) in enumerate(zip(ocr_texts, ocr_tables), 1)]
        res.used_ocr = True
    return res


def _cell_lines(page) -> str:
    """Text of a page as lines whose columns are separated by two spaces, found from word positions (for tables drawn without ruling lines)."""
    words = sorted(page.extract_words(x_tolerance=1.5), key=lambda w: (w["top"], w["x0"]))
    lines: list[list[dict]] = []
    for w in words:
        if lines and abs(w["top"] - lines[-1][0]["top"]) <= 0.5 * (w["bottom"] - w["top"]):
            lines[-1].append(w)
        else:
            lines.append([w])
    rows = []  # each row: list of [x0, x1, text]
    for ln in lines:
        cells: list[list] = []
        for w in sorted(ln, key=lambda w: w["x0"]):
            if cells and w["x0"] - cells[-1][1] <= 0.7 * (w["bottom"] - w["top"]):
                cells[-1][1], cells[-1][2] = w["x1"], cells[-1][2] + " " + w["text"]
            else:
                cells.append([w["x0"], w["x1"], w["text"]])
        if rows and all(re.fullmatch(r"\(.{1,12}\)", c[2]) for c in cells):  # a unit wrapped under its column title: "(KGS)"
            for x0, x1, t in cells:
                tgt = min(rows[-1], key=lambda c: abs((c[0] + c[1]) / 2 - (x0 + x1) / 2))
                tgt[2] += " " + t
            continue
        rows.append(cells)
    return "\n".join("  ".join(c[2] for c in r) for r in rows)


# ---------------------------------------------------------------- Excel / CSV
def _excel(filename: str, data: bytes) -> IngestResult:
    import pandas as pd

    res = IngestResult("excel")
    if filename.lower().endswith(".csv"):
        rows_, res.decimal_comma = _csv_rows(data)
        sheets = {"Sheet1": rows_}
    else:
        sheets = {k: df.fillna("").values.tolist() for k, df in pd.read_excel(io.BytesIO(data), sheet_name=None, header=None, dtype=str).items()}
    lines: list[str] = []
    for sheet, raw in sheets.items():
        start = len(lines)
        rows = [[str(c).strip() for c in r] for r in raw]
        rows = [r for r in rows if any(r)]
        if rows:
            res.tables.append(rows)
        for r in rows:
            cells = [c for c in r if c]
            lines.append("  ".join(cells))
        if rows:
            res.sections.append((f"sheet {sheet}", "\n".join(lines[start:]), [rows]))
    res.text = "\n".join(lines)
    return res


def _csv_rows(data: bytes) -> tuple[list[list[str]], bool]:
    """CSV with whatever delimiter (comma, semicolon, tab, pipe) and rows of different length, as exporters' spreadsheets save them."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    sample = text.splitlines()[:40]

    def score(d: str) -> int:
        lens = [len(r) for r in csv.reader(sample, delimiter=d) if len(r) > 1]
        return max((lens.count(n) * n for n in set(lens)), default=0)

    delim = max(",;\t|", key=score)
    return [r for r in csv.reader(io.StringIO(text), delimiter=delim)], delim == ";"


# ---------------------------------------------------------------- Word
def _docx(data: bytes) -> IngestResult:
    """Paragraphs and tables in document order; table rows become both text lines and table rows for the extractor."""
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(io.BytesIO(data))
    res, lines = IngestResult("word"), []
    for child in d.element.body.iterchildren():
        if child.tag.endswith("}p"):
            t = Paragraph(child, d).text.strip()
            if t:
                lines.append(t)
        elif child.tag.endswith("}tbl"):
            rows = [[c.text.strip() for c in r.cells] for r in Table(child, d).rows]
            rows = [r for r in rows if any(r)]
            if rows:
                res.tables.append(rows)
                lines += ["  ".join(dict.fromkeys(c for c in r if c)) for r in rows]
    res.text = "\n".join(lines)
    return res


# ---------------------------------------------------------------- Images (OCR)
_ocr_engine = None


def _engine():
    global _ocr_engine
    if _ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR

        _ocr_engine = RapidOCR()
    return _ocr_engine


def _read(img):
    """Text boxes of a picture that may be tilted, sideways or upside down: straighten it first when the text lines say so."""
    import numpy as np

    result, _ = _engine()(np.asarray(img))
    wide = [pts for pts, txt, *_ in result or [] if len(str(txt)) >= 6]
    if len(wide) < 3:
        return img, result or []
    side = lambda a, b: ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5  # noqa: E731
    if sorted(side(p[0], p[1]) / max(side(p[1], p[2]), 1) for p in wide)[len(wide) // 2] < 0.7:  # text runs down the page
        img = img.rotate(90, expand=True)
        result, _ = _engine()(np.asarray(img))
    else:
        tilt = sorted(math.degrees(math.atan2(p[1][1] - p[0][1], p[1][0] - p[0][0])) for p in wide)[len(wide) // 2]
        if 0.8 < abs(tilt) < 30:
            img = img.rotate(tilt, expand=True, fillcolor="white")
            result, _ = _engine()(np.asarray(img))
    heads = [pts[0][1] / img.height for pts, txt, *_ in result or [] if _title(str(txt))]
    if heads and min(heads) > 0.6:  # the document's own title is at the bottom
        img = img.rotate(180)
        result, _ = _engine()(np.asarray(img))
    return img, result or []


def _ocr_bytes(img: bytes) -> str:
    return _ocr_full(img)[0]


def _ocr_full(img: bytes) -> tuple[str, list]:
    """(text, layout tables) of a picture: the text in reading order, and the form read from the boxes' positions."""
    from PIL import Image, ImageOps

    pic, result = _read(ImageOps.exif_transpose(Image.open(io.BytesIO(img))).convert("RGB"))
    if not result:
        return "", []
    tables = []
    try:
        tables = layout.read_words(*layout.ocr_words(result, pic.width))
    except Exception:  # never lose a document over the layout reading
        log.exception("layout reading of a picture failed")
    return _rows_text(result), tables


def _rows_text(result) -> str:
    # cluster boxes into rows by vertical centre, then read each row left-to-right
    boxes = []
    for pts, txt, *_ in result:
        ys = [p[1] for p in pts]
        boxes.append(((min(ys) + max(ys)) / 2, min(p[0] for p in pts), max(ys) - min(ys), txt))
    boxes.sort(key=lambda b: b[0])
    rows: list[list] = []
    for b in boxes:
        if rows and abs(b[0] - sum(r[0] for r in rows[-1]) / len(rows[-1])) <= max(8, 0.5 * b[2]):
            rows[-1].append(b)
        else:
            rows.append([b])
    return "\n".join("  ".join(t for *_, t in sorted(r, key=lambda b: b[1])) for r in rows)


def _image(data: bytes) -> IngestResult:
    text, tables = _ocr_full(data)
    return IngestResult("image", text=text, tables=tables, used_ocr=True)


# ---------------------------------------------------------------- Email
def _email(data: bytes) -> IngestResult:
    msg = email.message_from_bytes(data, policy=policy.default)
    res = IngestResult("email")
    header = f"From: {msg.get('From', '')}\nTo: {msg.get('To', '')}\nSubject: {msg.get('Subject', '')}\nDate: {msg.get('Date', '')}\n"
    body_part = msg.get_body(preferencelist=("plain", "html"))
    body = body_part.get_content() if body_part else ""
    if body_part is not None and body_part.get_content_type() == "text/html":
        import re

        body = re.sub(r"<[^>]+>", " ", body)
    res.text = (header + "\n" + body).strip()
    for part in msg.iter_attachments():
        name = part.get_filename()
        payload = part.get_payload(decode=True)
        if name and payload:
            res.attachments.append(Attachment(name, payload))
    return res
