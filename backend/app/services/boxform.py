"""Read the header of a boxed export form (the usual 'Exporter / Invoice No. & Date / Consignee' layout) from its cells.

A box holds its label on the first line and the value under it. In a PDF both sit in one cell; in Excel and Word the value is often
in the cell below. Only boxes whose label is known are used, and a cell that is itself a label is never a value.
"""
from __future__ import annotations

import re

from . import extractor as x

# label phrase -> what the box holds
_BOXES = {
    "invoice": "invoice no|invoice number|invoice no & date|invoice number & date|invoice no date|invoice no and dt|tax invoice no|commercial invoice no|export invoice no|proforma invoice no",
    "invoice_date": "invoice date|date of invoice",
    "packing": "packing list no|packing list no & date",
    "order": "buyers order no & date|buyers order no|buyers order number|buyers order number & date|buyers order|buyer order no|buyer order no & date|order no|order no & date|order number|"
             "purchase order no|purchase order no & date|po no|po no & date|po number",
    "seller": "exporter|exporters|exporter name|exporter name & address|name & address of exporter|exporter shipper|shipper|shipper exporter|shipper name & address|seller|supplier|"
              "manufacturer exporter|manufacturer & exporter|merchant exporter|exporter & manufacturer",
    "consignee": "consignee|consignee name & address|name & address of consignee|consigned to",
    "buyer": "buyer|buyer if other than consignee|buyer other than consignee|if other than consignee|buyers name & address|buyer name & address|importer|bill to|billed to|sold to",
    "port_loading": "port of loading|loading port|port of shipment|airport of departure|port of export|port of lading",
    "port_discharge": "port of discharge|discharge port|port of unloading|port of destination|airport of destination|destination port",
    "country": "country of final destination|country of destination|destination country",
    "destination": "final destination|destination|place of delivery|final place of delivery",
    "terms": "terms of delivery & payment|terms of delivery payment|delivery & payment terms|terms of delivery|delivery terms|terms of payment & delivery",
    "payment": "terms of payment|payment terms|payment|nature of payment|mode of payment",
    "vessel": "vessel|vessel flight no|vessel flight|vessel voyage no|vessel voyage|vessel name|vessel name & voyage no|vessel flight no & date",
}
_KIND = {x._squash(p): k for k, ps in _BOXES.items() for p in ps.split("|")}
_DATE = re.compile(x.DATE_VALUE)
_HEADING = re.compile(r"(?i)^[^\d]*\b(?:nos?|number|date|ref|code)\.?\s*:?$")  # reads like a label this module does not know
_TO_ORDER = re.compile(r"(?i)^\W*to\s+(?:the\s+)?order\b")


def _lines(cell: str) -> list[str]:
    return [re.sub(r"\s+", " ", ln).strip() for ln in str(cell or "").split("\n") if ln.strip()]


def _split_cell(cell: str) -> tuple[str | None, list[str]]:
    """(label, value lines) of one cell. A label may run over two or three lines."""
    ls = _lines(cell)
    for n in range(min(3, len(ls)), 0, -1):
        if x.is_label(" ".join(ls[:n])):
            return " ".join(ls[:n]), ls[n:]
    if ls and ":" in ls[0]:
        lab, rest = ls[0].split(":", 1)
        if x.is_label(lab):
            return lab, [ln for ln in [rest.strip(), *ls[1:]] if ln]
    if ls:  # "Invoice No. & Date 04-02-2021": the label, then a value printed beside it on the same line
        words = ls[0].split()
        for n in range(min(7, len(words) - 1), 1, -1):
            lab = " ".join(words[:n])
            if _KIND.get(x._squash(lab)) and not x.is_label(" ".join(words[n:])):
                return lab, [" ".join(words[n:]), *ls[1:]]
    return None, ls


def find(tables: list[list[list[str]]]) -> dict[str, list[list[str]]]:
    """{what the box holds: [value lines of each such box]}, in reading order."""
    out: dict[str, list[list[str]]] = {}
    for table in tables:
        width = max((len(r) for r in table), default=0)
        rows = [[*r, *[""] * (width - len(r))] for r in table]
        end = next((i for i, r in enumerate(rows) if "description" in (m := x._map_header(r)) and len(m) >= 3 and ("qty" in m or "amount" in m)), len(rows))
        for r in range(end):
            for c in range(width):
                if not rows[r][c].strip() or (c and rows[r][c] == rows[r][c - 1]) or (r and rows[r][c] == rows[r - 1][c]):
                    continue  # empty, or a merged cell repeated by the reader
                label, value = _split_cell(rows[r][c])
                kind = _KIND.get(x._squash(label)) if label else None
                if not kind:
                    continue
                if not value:
                    value = _below(rows, r, c, end)
                if value and not _HEADING.search(value[0]):
                    out.setdefault(kind, []).append(value)
    return out


def _below(rows: list[list[str]], r: int, c: int, end: int) -> list[str]:
    """The value under a label cell. Nothing when a value stands to the right of the label: that is a plain 'label, value' row."""
    right = next((i for i in range(c + 1, len(rows[r])) if rows[r][i].strip() and rows[r][i] != rows[r][c]), None)
    if right is not None and _split_cell(rows[r][right])[0] is None:
        return []
    stop, got, gap = right if right is not None else len(rows[r]), [], 0
    for i in range(r + 1, min(end, r + 8)):
        cell = next((rows[i][j] for j in range(c, stop) if rows[i][j].strip() and rows[i][j] != rows[r][c]), "")
        if not cell:
            gap += 1
            if got or gap > 1:
                break
            continue
        if _split_cell(cell)[0] is not None:
            break
        got += _lines(cell)
    return got


def number_and_date(lines: list[str]) -> tuple[str | None, str | None]:
    """'MSF/EXP/0231/26-27 DT. 02.12.2026' -> number, date."""
    t = " ".join(lines)
    hits, pos = [], 0
    while m := _DATE.search(t, pos):  # "26-27 DATED 02.12.2026": a false start must not swallow the real date
        good = x.to_date(m.group(1)) and not re.search(r"[A-Za-z0-9/\-]$", t[:m.start()])
        hits += [m] if good else []
        pos = m.end() if good else m.start() + 1
    when = hits[-1].group(1) if hits else None
    if hits:  # the number is before the date; on some forms the date is printed first and the number under it
        t = t[:hits[-1].start()] if t[:hits[-1].start()].strip(" ,;:.-&|") else t[hits[-1].end():]
    t = re.sub(r"(?i)[\s,;:.\-&|]*\b(?:dt|dtd|dated?)\b[\s.:,\-]*$", "", t).strip(" ,;:.-&|")
    t = re.sub(r"(?i)(?<=\d)(?:dt|dtd|dated)\.?$", "", t)  # a scan joins the number and "DT."
    t = re.sub(r"\s*/\s*", "/", t)
    m = re.fullmatch(r"(?i)(?:no\.?\s*)?([A-Z0-9][A-Z0-9\-/.]*(?: [A-Z0-9\-/.]+)?)", t)
    return (m.group(1) if m and re.search(r"\d", m.group(1)) and len(m.group(1)) >= 2 else None), when


def party(lines: list[str]) -> tuple[str | None, str | None]:
    """(company, address). The first line is the company, also when its legal ending wrapped to the next line."""
    lines = [ln for ln in lines if not re.match(r"(?i)^\W*(?:iec|gstin|pan|tel|phone|e-?mail|lut)\b", ln)]
    if not lines or x.SAME_PARTY.match(lines[0]) or _TO_ORDER.match(lines[0]) or not x._usable(lines[0]) or not re.search(r"[A-Za-z]{2}", lines[0]):
        return None, None
    name, rest = re.sub(r"(?i)^m\s*/\s*s\.?\s+", "", lines[0]).strip(" ,"), lines[1:]
    if rest and re.fullmatch(rf"(?i)(?:(?:{x._CORP})\b[. ]*)+", rest[0]):
        name, rest = f"{name} {rest[0]}", rest[1:]
    if "," in name:
        first, tail = name.split(",", 1)
        if len(first.split()) >= 2 and (re.search(rf"(?i)\b({x._CORP})\b\.?$", first.strip()) or re.search(r"\d", tail) or x.country_of(tail)):
            name, rest = first.strip(), [tail.strip(), *rest]
    return name, ", ".join(p for ln in rest[:4] if (p := ln.strip(" ,"))) or None


def terms(lines: list[str]) -> tuple[str | None, str | None]:
    """(Incoterm, payment terms) of the box that holds both."""
    t = " | ".join(lines)
    m = re.search(rf"\b({'|'.join(re.escape(i) for i in x.INCOTERMS)})(?=\W|$)", t)
    inco = m.group(1).replace("CNF", "CFR").replace("C&F", "CFR") if m else None
    pay = re.search(r"(?i)\b(?:terms of payment|payment terms?|payment)\s*[:\-]\s*([^|]+)", t)
    if pay:
        return inco, pay.group(1).strip(" .,;")
    for part in re.split(r"\||[,;]", t):
        if re.search(r"(?i)\b(?:days?|advance|l/?c|letter of credit|d/?[ap]|t/?t|cad|against|payment|sight)\b", part):
            return inco, t[t.index(part):].replace(" | ", " ").strip(" .,;")
    return inco, None


def header(tables: list[list[list[str]]], doc_type: str) -> dict:
    """The header fields a boxed form states, ready for the canonical record. Empty when the document is not a boxed form."""
    b = find(tables)
    out: dict = {}
    if not b:
        return out
    first = lambda k: next((v for v in b.get(k, []) if x._usable(v[0])), None)  # noqa: E731
    own = {"purchase_order": ("order",), "packing_list": ("packing", "invoice"), "commercial_invoice": ("invoice",), "proforma_invoice": ("invoice",), "supplier_invoice": ("invoice",)}
    for k in own.get(doc_type, ()):
        for v in b.get(k, []):
            no, when = number_and_date(v)
            if no:
                out.setdefault("doc_no", no)
            if when:
                out.setdefault("date", when)
    if "date" not in out and doc_type != "purchase_order" and (v := first("invoice_date")) and (m := _DATE.search(" ".join(v))):
        out["date"] = m.group(1)
    for side, kinds in (("seller", ("seller",)), ("buyer", ("buyer", "consignee"))):
        for v in (v for k in kinds for v in b.get(k, [])):
            name, addr = party(v)
            if name:
                out[side] = {"name": name, "address": addr}
                break
    if "buyer" in out:
        out["buyer"]["country"] = x.country_of(f"{out['buyer']['name']} {out['buyer']['address'] or ''}")
    for k in ("port_loading", "port_discharge", "vessel"):
        if v := first(k):
            out[k] = v[0].strip(" .,;")
    country, place = first("country"), first("destination")
    dest = (x.country_of(" ".join(country)) or country[0]) if country else (x.country_of(" ".join(place)) or place[0]) if place else None
    if dest:
        out["destination_country"] = dest
    if v := first("terms"):
        inco, pay = terms(v)
        out.update({k: s for k, s in (("incoterm", inco), ("payment_terms", pay)) if s})
    if v := first("payment"):
        out["payment_terms"] = " ".join(v).strip(" .,;")
    return out
