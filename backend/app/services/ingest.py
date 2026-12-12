"""Turn any uploaded file (PDF, Excel/CSV, image/scan, email, text) into text + tables.

Every reader returns an IngestResult so the extractor works the same way for every format.
"""
from __future__ import annotations

import email
import io
import logging
from dataclasses import dataclass, field
from email import policy
from pathlib import Path

log = logging.getLogger(__name__)

PDF_EXT = {".pdf"}
EXCEL_EXT = {".xlsx", ".xlsm", ".xls", ".csv"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
EMAIL_EXT = {".eml"}
TEXT_EXT = {".txt", ".md"}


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
        return IngestResult("text", text=data.decode("utf-8", errors="ignore"))
    except Exception as exc:  # never crash an upload; surface the reason instead
        log.exception("ingest failed for %s", filename)
        return IngestResult(fmt, warnings=[f"Could not read file: {exc}"])


# ---------------------------------------------------------------- PDF
def _pdf(data: bytes, ocr_enabled: bool) -> IngestResult:
    import pdfplumber

    res = IngestResult("pdf")
    texts: list[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            texts.append(page.extract_text() or "")
            for tbl in page.extract_tables() or []:
                rows = [[(c or "").strip() for c in row] for row in tbl if row and any(c for c in row)]
                if rows:
                    res.tables.append(rows)
    res.text = "\n".join(texts).strip()
    if len(res.text) < 40 and ocr_enabled:  # scanned PDF: rasterise and OCR
        import fitz

        doc = fitz.open(stream=data, filetype="pdf")
        ocr_texts = []
        for page in doc:
            pix = page.get_pixmap(dpi=220)
            ocr_texts.append(_ocr_bytes(pix.tobytes("png")))
        res.text = "\n".join(ocr_texts).strip()
        res.used_ocr = True
    return res


# ---------------------------------------------------------------- Excel / CSV
def _excel(filename: str, data: bytes) -> IngestResult:
    import pandas as pd

    res = IngestResult("excel")
    if filename.lower().endswith(".csv"):
        sheets = {"Sheet1": pd.read_csv(io.BytesIO(data), header=None, dtype=str)}
    else:
        sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, header=None, dtype=str)
    lines: list[str] = []
    for _, df in sheets.items():
        df = df.fillna("")
        rows = [[str(c).strip() for c in r] for r in df.values.tolist()]
        rows = [r for r in rows if any(r)]
        if rows:
            res.tables.append(rows)
        for r in rows:
            cells = [c for c in r if c]
            lines.append("  ".join(cells))
    res.text = "\n".join(lines)
    return res


# ---------------------------------------------------------------- Images (OCR)
_ocr_engine = None


def _ocr_bytes(img: bytes) -> str:
    global _ocr_engine
    if _ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR

        _ocr_engine = RapidOCR()
    result, _ = _ocr_engine(img)
    if not result:
        return ""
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
    return IngestResult("image", text=_ocr_bytes(data), used_ocr=True)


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
