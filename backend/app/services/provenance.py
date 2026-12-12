"""Where each extracted value sits in the original file: PDF page, worksheet cell, or line of an email / text.

Computed from the stored original on request, so it always reflects the evidence and never the corrected value.
"""
from __future__ import annotations

import re
from pathlib import Path

from ..models import Document
from .ingest import detect_format

SIMPLE = ["doc_no", "date", "currency", "incoterm", "port_loading", "port_discharge", "destination_country", "payment_terms"]


def _n(s) -> str:
    return re.sub(r"[\s,]+", "", str(s)).lower()


def _places(d: Document) -> list[tuple[str, str]]:
    """[(location label, text)], finest unit first-come."""
    path, fmt = Path(d.stored_path), detect_format(d.filename)
    if fmt == "pdf" and "ocr" not in d.extraction_method:
        import pymupdf

        with pymupdf.open(path) as doc:
            return [(f"page {i + 1}", p.get_text()) for i, p in enumerate(doc)]
    if fmt == "excel" and not d.filename.lower().endswith((".csv", ".xls")):
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=True)
        out = [(f"{ws.title}!{c.coordinate}", str(c.value)) for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None]
        wb.close()
        return out
    label = "scan, text line" if "ocr" in d.extraction_method else "line"
    return [(f"{label} {i + 1}", ln) for i, ln in enumerate((d.text or "").splitlines()) if ln.strip()]


def source_values(d: Document) -> dict:
    """The value of every provenance key as it was read from the original file (a later correction does not change it)."""
    f = d.fields or {}
    original = {c["path"]: c["from"] for c in f.get("_corrections") or [] if c.get("from") not in (None, "")}
    values = {k: f.get(k) for k in SIMPLE}
    for side in ("buyer", "seller"):
        values[side] = (f.get(side) or {}).get("name")
        values[f"{side}.iec"] = (f.get(side) or {}).get("iec")
        values[f"{side}.gstin"] = (f.get(side) or {}).get("gstin")
    for k, v in (f.get("totals") or {}).items():
        values[f"totals.{k}"] = v
    for i, it in enumerate(f.get("items") or []):
        values[f"items.{i}"] = it.get("description")
    values.update({k: v for k, v in original.items() if k in values})
    return values


def locate(d: Document) -> dict[str, str]:
    try:
        places = _places(d)
    except Exception:  # an unreadable original simply has no locations
        return {}
    places = [(where, _n(t)) for where, t in places]

    def find(value) -> str | None:
        if value in (None, ""):
            return None
        wants = [_n(value)]
        if isinstance(value, float) and value.is_integer():
            wants = [str(int(value))]
        for w in wants:
            exact = next((where for where, t in places if t == w), None)
            hit = exact or (next((where for where, t in places if w in t), None) if len(w) > 2 else None)
            if hit:
                return hit
        return None

    return {k: w for k, v in source_values(d).items() if (w := find(v))}
