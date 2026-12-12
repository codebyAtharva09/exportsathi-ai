"""Show where a value sits on the original page: boxes over a PDF page or a scan, in the pixels of the rendered page image.

PDFs with a text layer are searched with PyMuPDF; scans and images use the OCR engine that already reads them. Excel, Word and
text files have no page, so they are not handled here (the cell or line reference from provenance is enough).
"""
from __future__ import annotations

import io
from pathlib import Path

from ..models import Document
from . import ingest, provenance
from .ingest import IMAGE_EXT, PDF_EXT

DPI = 110
SCALE = DPI / 72


def kind(d: Document) -> str | None:
    ext = Path(d.filename).suffix.lower()
    if ext in PDF_EXT:
        return "scanned_pdf" if "ocr" in (d.extraction_method or "") else "pdf"
    return "image" if ext in IMAGE_EXT else None


def page_png(d: Document, n: int) -> bytes | None:
    """The page as a PNG at 110 dpi, or None when this file has no such page."""
    k = kind(d)
    if k is None or n < 1:
        return None
    if k == "image":
        from PIL import Image

        if n != 1:
            return None
        buf = io.BytesIO()
        Image.open(d.stored_path).convert("RGB").save(buf, "PNG")
        return buf.getvalue()
    import pymupdf

    with pymupdf.open(d.stored_path) as doc:
        if n > len(doc):
            return None
        return doc[n - 1].get_pixmap(dpi=DPI).tobytes("png")


def variants(value) -> list[str]:
    """Ways the same value is usually printed: 20000.0 -> '20,000', '20000'; 1.45 -> '1.45'."""
    if isinstance(value, bool) or value in (None, ""):
        return []
    if isinstance(value, (int, float)):
        v = float(value)
        out = [f"{v:,.2f}", f"{v:,.3f}"]
        if v.is_integer():
            out = [f"{int(v):,}", str(int(v))] + out
        out += [f"{v:g}"]
        out += [o.translate(str.maketrans(",.", ".,")) for o in out]  # 1.234,50
        return list(dict.fromkeys(out))
    text = " ".join(str(value).split())
    words = text.split()
    return [text] + [" ".join(words[:n]) for n in range(len(words) - 1, 1, -1)]


def _pdf_boxes(d: Document, value, last: bool) -> tuple[int, list, tuple[int, int]] | None:
    import pymupdf

    with pymupdf.open(d.stored_path) as doc:
        order = list(range(len(doc)))[::-1] if last else list(range(len(doc)))
        for v in variants(value):
            for i in order:
                hits = doc[i].search_for(v)
                if hits:
                    hits = hits[-1:] if last else hits[:4]
                    pix = doc[i].get_pixmap(dpi=DPI)
                    return i + 1, [[round(r.x0 * SCALE, 1), round(r.y0 * SCALE, 1), round(r.x1 * SCALE, 1), round(r.y1 * SCALE, 1)] for r in hits], (pix.width, pix.height)
    return None


def _ocr_boxes(png: bytes, value, last: bool) -> list:
    """Boxes of OCR text lines that contain the value; empty when the engine is unavailable or finds nothing."""
    try:
        result, _ = ingest._engine()(png)
    except Exception:  # noqa: BLE001
        return []
    wants = [provenance._n(v) for v in variants(value)]
    hits = []
    for pts, txt, *_ in result or []:
        t = provenance._n(txt)
        if any(w and w in t for w in wants):
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            hits.append([round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)])
    return (hits[-1:] if last else hits[:4])


def locate_box(d: Document, field: str) -> dict | None:
    """{page, width, height, image, boxes} for a provenance key, or None when the file has no page to show."""
    k = kind(d)
    if k is None:
        return None
    value = provenance.source_values(d).get(field)
    last = field.startswith("totals.")
    page, boxes = 1, []
    if k == "pdf":
        got = _pdf_boxes(d, value, last)
        if got:
            page, boxes, _ = got
    png = page_png(d, page)
    if png is None:
        return None
    from PIL import Image

    width, height = Image.open(io.BytesIO(png)).size
    if k != "pdf" and value not in (None, ""):
        boxes = _ocr_boxes(png, value, last)
    return {"page": page, "width": width, "height": height, "image": f"/api/documents/{d.id}/page/{page}.png", "boxes": boxes}
