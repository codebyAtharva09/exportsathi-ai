"""Classify a trade document and extract a canonical shipment record from its text and tables.

Rules-first (deterministic, explainable, offline). An optional LLM pass fills fields the rules miss.
Canonical record:
  doc_no, date, buyer{name,address,country}, seller{name,address,iec,gstin}, currency, incoterm,
  port_loading, port_discharge, destination_country, payment_terms, hs_codes[],
  items[{description,hs_code,qty,unit,unit_price,amount,net_wt_kg,gross_wt_kg,packages}],
  totals{qty,amount,net_wt_kg,gross_wt_kg,packages}
"""
from __future__ import annotations

import re
from typing import Any

DOC_TYPES = ["purchase_order", "commercial_invoice", "packing_list", "shipping_instructions", "proforma_invoice"]
DOC_LABELS = {
    "purchase_order": "Purchase Order",
    "commercial_invoice": "Commercial Invoice",
    "packing_list": "Packing List",
    "shipping_instructions": "Shipping Instructions",
    "proforma_invoice": "Proforma Invoice",
    "unknown": "Unclassified",
}

_KEYWORDS = {
    "purchase_order": [("purchase order", 5), ("p.o. no", 3), ("po no", 3), ("po number", 3), ("order date", 2), ("please supply", 2), ("delivery schedule", 1)],
    "commercial_invoice": [("commercial invoice", 6), ("invoice no", 3), ("invoice date", 2), ("export invoice", 4), ("amount chargeable", 2), ("declaration", 1)],
    "packing_list": [("packing list", 6), ("gross weight", 2), ("net weight", 2), ("marks & nos", 2), ("marks and numbers", 2), ("carton", 1), ("dimensions", 1)],
    "shipping_instructions": [("shipping instruction", 6), ("notify party", 3), ("booking", 2), ("vessel", 2), ("please arrange", 2), ("bill of lading", 2), ("container", 1)],
    "proforma_invoice": [("proforma invoice", 7), ("pro forma", 6), ("proforma", 5)],
}


def classify(text: str, filename: str = "") -> tuple[str, float]:
    hay = f"{filename.lower().replace('_', ' ')} \n {text.lower()[:4000]}"
    scores = {t: sum(w for k, w in kws if k in hay) for t, kws in _KEYWORDS.items()}
    best = max(scores, key=scores.get)
    total = sum(scores.values())
    if scores[best] == 0:
        return "unknown", 0.0
    return best, round(min(0.99, scores[best] / max(total, 1) * 0.6 + min(scores[best], 10) / 25), 2)


# ------------------------------------------------------------------ helpers
_NUM = r"[-+]?\d[\d,]*(?:\.\d+)?"
CURRENCIES = ["USD", "EUR", "GBP", "AED", "INR", "JPY", "AUD", "SGD", "CNY", "SAR", "CAD"]
INCOTERMS = ["EXW", "FCA", "FAS", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP", "DPU", "DDP", "C&F", "CNF"]
COUNTRIES = {
    "uae": "UAE", "united arab emirates": "UAE", "dubai": "UAE", "abu dhabi": "UAE", "jebel ali": "UAE", "sharjah": "UAE",
    "usa": "USA", "united states": "USA", "u.s.a": "USA", "america": "USA", "new york": "USA", "los angeles": "USA", "houston": "USA", "chicago": "USA",
    "united kingdom": "UK", "uk": "UK", "england": "UK", "london": "UK", "felixstowe": "UK", "southampton": "UK",
    "germany": "Germany", "hamburg": "Germany", "netherlands": "Netherlands", "holland": "Netherlands", "rotterdam": "Netherlands",
    "australia": "Australia", "sydney": "Australia", "melbourne": "Australia", "saudi arabia": "Saudi Arabia", "jeddah": "Saudi Arabia", "dammam": "Saudi Arabia",
    "riyadh": "Saudi Arabia", "italy": "Italy", "genoa": "Italy", "spain": "Spain", "valencia": "Spain", "belgium": "Belgium", "antwerp": "Belgium",
    "france": "France", "le havre": "France", "kenya": "Kenya", "mombasa": "Kenya", "nairobi": "Kenya", "tanzania": "Tanzania", "dar es salaam": "Tanzania",
    "south africa": "South Africa", "durban": "South Africa", "nigeria": "Nigeria", "lagos": "Nigeria", "egypt": "Egypt", "alexandria": "Egypt",
    "vietnam": "Vietnam", "haiphong": "Vietnam", "south korea": "South Korea", "busan": "South Korea", "hong kong": "Hong Kong", "shanghai": "China",
    "shenzhen": "China", "brazil": "Brazil", "santos": "Brazil", "new zealand": "New Zealand", "auckland": "New Zealand", "sri lanka": "Sri Lanka",
    "colombo": "Sri Lanka", "doha": "Qatar", "muscat": "Oman", "toronto": "Canada", "vancouver": "Canada", "istanbul": "Turkey", "mexico": "Mexico",
    "singapore": "Singapore", "bangladesh": "Bangladesh", "japan": "Japan", "tokyo": "Japan", "india": "India",
    **{c.lower(): c for c in ["Austria", "Bahrain", "Bhutan", "Bulgaria", "Cambodia", "Canada", "Chile", "China", "Colombia", "Croatia", "Cyprus", "Czechia",
                              "Denmark", "Estonia", "Ethiopia", "Finland", "Ghana", "Greece", "Hungary", "Iceland", "Indonesia", "Iraq", "Ireland", "Israel",
                              "Jordan", "Kuwait", "Latvia", "Lithuania", "Luxembourg", "Malaysia", "Maldives", "Malta", "Mauritius", "Morocco", "Mozambique",
                              "Myanmar", "Nepal", "Norway", "Oman", "Peru", "Philippines", "Poland", "Portugal", "Qatar", "Romania", "Russia", "Serbia",
                              "Slovakia", "Slovenia", "Sweden", "Switzerland", "Taiwan", "Thailand", "Turkey", "Uganda", "Ukraine", "Uzbekistan", "Zambia"]},
}


def to_number(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    m = re.search(_NUM, str(val).replace(" ", ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def to_kg(value: float | None, unit: str | None) -> float | None:
    if value is None:
        return None
    u = (unit or "kg").lower().strip(". ")
    if u in {"mt", "ton", "tons", "tonne", "tonnes", "m.t"}:
        return round(value * 1000, 3)
    if u in {"g", "gm", "gms", "grams"}:
        return round(value / 1000, 3)
    if u in {"lb", "lbs"}:
        return round(value * 0.453592, 3)
    return round(value, 3)


def norm_hs(s: str | None) -> str | None:
    if not s:
        return None
    digits = re.sub(r"\D", "", str(s))
    return digits[:8] if len(digits) >= 4 else None


def country_of(text: str | None) -> str | None:
    if not text:
        return None
    t = text.lower()
    for key, name in sorted(COUNTRIES.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(key)}\b", t):
            return name
    return None


def _label(text: str, labels: list[str], value: str = r"(.+)") -> tuple[str | None, float]:
    for lab in labels:
        m = re.search(rf"(?im)^\W*(?:{lab})\s*(?:no\.?|number|#)?\s*[:\-]\s*{value}$", text)
        if m:
            return m.group(m.lastindex).strip(" .,;|"), 0.85
        m = re.search(rf"(?i)\b(?:{lab})\s*(?:no\.?|number|#)?\s*[:\-]\s*{value}", text)
        if m:
            return m.group(m.lastindex).strip(" .,;|"), 0.7
    return None, 0.0


def _block(text: str, labels: list[str]) -> tuple[str | None, str | None, float]:
    """Party block: name on the label line (or the next line) and up to two address lines."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(rf"(?i)^\W*(?:{'|'.join(labels)})\s*(?:\(.*?\))?\s*[:\-]\s*(.*)$", line.strip())
        if m:
            rest = m.group(1).strip()
            following = []
            for ln in lines[i + 1:i + 4]:
                ln = ln.strip()
                if not ln or ":" in ln or len(re.split(r"\s{2,}", ln)) >= 3 or re.match(r"(?i)(s\.?no|sr\.?|description|item)\b", ln):
                    break
                following.append(ln)
            name = rest or (following.pop(0) if following else "")
            name = re.split(r"\s{2,}|\|", name)[0].strip(" ,")
            addr_parts = following[:2]
            if "," in name:
                first, rest = name.split(",", 1)
                if len(first.split()) >= 2 and re.search(r"(?i)\b(ltd|limited|llc|l\.l\.c|inc|gmbh|pvt|private|co|corp|company|fze|plc|trading|exports?|imports?)\b\.?$", first.strip()):
                    name, addr_parts = first.strip(), [rest.strip()] + addr_parts
            nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
            am = re.match(r"(?i)^address\s*[:\-]\s*(.+)$", nxt)
            if am:
                addr_parts = [am.group(1)] + addr_parts
            if name:
                return name, ", ".join(p for p in addr_parts if p) or None, 0.8
    return None, None, 0.0


# ------------------------------------------------------------------ line items from tables
_COLS = {
    "description": ["description", "goods", "product", "item", "particulars", "commodity"],
    "hs_code": ["hs", "hsn", "itc"],
    "qty": ["qty", "quantity"],
    "unit": ["unit", "uom"],
    "unit_price": ["rate", "unit price", "price", "unit cost", "cost"],
    "amount": ["amount", "value", "total"],
    "net_wt": ["net"],
    "gross_wt": ["gross"],
    "packages": ["packages", "pkgs", "cartons", "bags", "no. of", "boxes"],
}


def _map_header(row: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for idx, cell in enumerate(row):
        c = cell.lower()
        for key, words in _COLS.items():
            if key in mapping:
                continue
            if any(w in c for w in words):
                if key == "amount" and ("price" in c or "rate" in c):
                    continue
                if key == "unit" and any(w in c for w in ("price", "cost", "rate")):
                    continue
                mapping[key] = idx
                break
    return mapping


def items_from_tables(tables: list[list[list[str]]]) -> list[dict]:
    items: list[dict] = []
    for table in tables:
        header_i, mapping = None, {}
        for i, row in enumerate(table[:20]):
            m = _map_header(row)
            if "description" in m and len(m) >= 3:
                header_i, mapping = i, m
                break
        if header_i is None:
            continue
        for row in table[header_i + 1:]:
            get = lambda k: row[mapping[k]] if k in mapping and mapping[k] < len(row) else ""  # noqa: E731
            desc = get("description")
            if not desc or re.match(r"(?i)\s*(total|grand total|sub ?total)", desc):
                continue
            qty_raw = get("qty")
            unit = get("unit") or (re.sub(r"[\d.,\s]", "", qty_raw) or None)
            header_unit = re.search(r"\((\w+)\)", table[header_i][mapping["net_wt"]]) if "net_wt" in mapping else None
            wunit = header_unit.group(1) if header_unit else "kg"
            item = {
                "description": desc,
                "hs_code": norm_hs(get("hs_code")),
                "qty": to_number(qty_raw),
                "unit": (unit or "").upper() or None,
                "unit_price": to_number(get("unit_price")),
                "amount": to_number(get("amount")),
                "net_wt_kg": to_kg(to_number(get("net_wt")), wunit),
                "gross_wt_kg": to_kg(to_number(get("gross_wt")), wunit),
                "packages": to_number(get("packages")),
            }
            if any(v is not None for k, v in item.items() if k not in {"description", "unit"}):
                items.append(item)
    return items


_ROW = re.compile(rf"^\s*(?:\d{{1,3}}[.)]?\s+)?([A-Za-z0-9][\w \-/&,'()]{{3,70}}?)\s+(\d{{4}}[.\s]?\d{{2}}(?:[.\s]?\d{{2}})?)\s+({_NUM})\s*"
                  rf"(KG|KGS|MT|PCS|NOS|BAGS|CARTONS|UNITS|SETS|PAIRS|LTR|L)\s+({_NUM})\s+({_NUM})\s*$", re.I | re.M)


def items_from_text(text: str) -> list[dict]:
    """Fallback for emails / OCR text: table-like rows or '20,000 KG Basmati Rice (HS 1006.30) @ USD 1.25/KG'."""
    items = []
    for m in _ROW.finditer(text):
        qty, price, amount = to_number(m.group(3)), to_number(m.group(5)), to_number(m.group(6))
        items.append({"description": m.group(1).strip(), "hs_code": norm_hs(m.group(2)), "qty": qty, "unit": m.group(4).upper(),
                      "unit_price": price, "amount": amount, "net_wt_kg": None, "gross_wt_kg": None, "packages": None})
    if items:
        return items
    pat = re.compile(rf"(?i)({_NUM})\s*(kg|kgs|mt|pcs|nos|bags|cartons|units)\s+(?:of\s+)?([A-Za-z][\w \-/&,']{{2,60}}?)"
                     rf"(?:\s*\(?\s*(?:hs|hsn)\s*(?:code)?\s*[:\-]?\s*([\d.\s]{{4,11}})\)?)?\s*(?:@|at)\s*([A-Z]{{3}})?\s*({_NUM})")
    for m in pat.finditer(text):
        qty, unit = to_number(m.group(1)), m.group(2).upper()
        price = to_number(m.group(6))
        items.append({"description": m.group(3).strip(), "hs_code": norm_hs(m.group(4)), "qty": qty, "unit": unit,
                      "unit_price": price, "amount": round(qty * price, 2) if qty and price else None,
                      "net_wt_kg": None, "gross_wt_kg": None, "packages": None})
    return items


# ------------------------------------------------------------------ layout normalisation
_LABEL_WORDS = re.compile(r"(?i)\b(no\.?|number|date|buyer|consignee|ship to|bill to|sold to|customer|importer|exporter|shipper|seller|supplier|vendor|"
                          r"currency|terms|incoterms?|port|destination|address|iec|gstin|order|invoice|reference|ref|payment|country|booking)\b")


def kv_lines_from_tables(tables: list[list[list[str]]]) -> list[str]:
    """Header grids put labels and values in neighbouring cells; turn them into 'Label: value' lines."""
    out: list[str] = []
    for table in tables:
        for row in table:
            if len(_map_header(row)) >= 3:  # an items header row, not label/value pairs
                continue
            cells = [c.strip() for c in row]
            i = 0
            while i < len(cells) - 1:
                lab, val = cells[i], cells[i + 1]
                if lab and val and len(lab) <= 40 and len(lab.split()) <= 5 and _LABEL_WORDS.search(lab) and not re.search(r"\d{3,}", lab):
                    out.append(f"{lab.rstrip(':.')}: {val}")
                    i += 2
                else:
                    i += 1
    return out


def tables_from_text(text: str) -> list[list[list[str]]]:
    """OCR/email text: rebuild a table from a header line and the rows under it (cells split on 2+ spaces)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    tables: list[list[list[str]]] = []
    i = 0
    while i < len(lines):
        header = [c.strip() for c in re.split(r"\s{2,}", lines[i].strip())]
        m = _map_header(header)
        if "description" in m and len(m) >= 3 and len(header) >= 4:
            rows = [header]
            j = i + 1
            while j < len(lines):
                cells = [c.strip() for c in re.split(r"\s{2,}", lines[j].strip())]
                if re.match(r"(?i)\s*(total|grand total)", cells[0]) or len(cells) < max(3, len(header) - 2):
                    break
                if len(cells) == len(header) - 1 and m.get("description", 0) > 0:
                    cells = [""] + cells  # a leading column (S.No / marks) left empty
                rows.append(cells)
                j += 1
            if len(rows) > 1:
                tables.append(rows)
            i = j
        else:
            i += 1
    return tables


# ------------------------------------------------------------------ main extraction
def extract_fields(text: str, tables: list[list[list[str]]], doc_type: str) -> tuple[dict, dict]:
    f: dict[str, Any] = {}
    conf: dict[str, float] = {}
    kv = kv_lines_from_tables(tables)
    if kv:
        text = "\n".join(kv) + "\n" + text
    # OCR/email lines without colons ("Shipper  Tirupur Knits  Invoice No.  TKP/219") behave like grid rows
    text_rows = [re.split(r"\s{2,}", ln.strip()) for ln in text.splitlines() if ":" not in ln and "  " in ln.strip()]
    kv2 = kv_lines_from_tables([text_rows]) if text_rows else []
    if kv2:
        text = "\n".join(kv2) + "\n" + text
    if not any(len(_map_header(r)) >= 3 for t in tables for r in t[:20]):
        tables = tables + tables_from_text(text)

    def put(key, val, c):
        if val not in (None, "", []):
            f[key], conf[key] = val, c

    no_labels = {
        "purchase_order": ["purchase order", "p\\.?o\\.?", "order"],
        "commercial_invoice": ["commercial invoice", "invoice", "inv\\.?"],
        "packing_list": ["packing list", "p\\.?l\\.?", "invoice"],
        "shipping_instructions": ["shipping instructions?", "s\\.?i\\.?", "booking", "ref(?:erence)?"],
        "proforma_invoice": ["proforma invoice", "pi", "invoice"],
    }.get(doc_type, ["invoice", "order", "ref(?:erence)?", "document"])
    v, c = _label(text, [rf"{lab}\s*(?:no\.?|number|#)" for lab in no_labels] + no_labels, r"([A-Z0-9][A-Z0-9\-/\.]{2,30})")
    put("doc_no", v, c)
    v, c = _label(text, ["invoice date", "order date", "po date", "date", "dated"],
                  r"(\d{1,2}[\-/\. ](?:\d{1,2}|[A-Za-z]{3,9})[\-/\. ]\d{2,4}|\d{4}-\d{2}-\d{2})")
    put("date", v, c)

    name, addr, c = _block(text, ["buyer", "consignee", "bill to", "sold to", "customer", "importer", "ship to"])
    if name:
        put("buyer", {"name": name, "address": addr, "country": country_of(f"{name} {addr or ''}")}, c)
    name, addr, c = _block(text, ["seller", "exporter", "shipper", "supplier", "vendor", "beneficiary"])
    if name:
        put("seller", {"name": name, "address": addr}, c)
    iec, c = _label(text, ["iec(?: code| no\\.?)?", "importer exporter code"], r"([0-9A-Z]{10})\b")
    gst, c2 = _label(text, ["gstin", "gst no\\.?"], r"([0-9]{2}[A-Z0-9]{13})\b")
    if "seller" in f:
        f["seller"].update({"iec": iec, "gstin": gst})

    cur, c = _label(text, ["currency"], r"([A-Z]{3})\b")
    if not cur:
        found = [cc for cc in CURRENCIES if re.search(rf"\b{cc}\b", text)]
        cur, c = (max(found, key=lambda cc: len(re.findall(rf"\b{cc}\b", text))), 0.6) if found else (None, 0)
    put("currency", cur, c)
    inc = re.search(rf"\b({'|'.join(re.escape(i) for i in INCOTERMS)})\b", text)
    put("incoterm", inc.group(1).replace("CNF", "CFR").replace("C&F", "CFR") if inc else None, 0.75)
    v, c = _label(text, ["port of loading", "loading port", "pol", "port of export"])
    put("port_loading", re.split(r"\s{2,}|\|", v)[0] if v else None, c)
    v, c = _label(text, ["port of discharge", "discharge port", "pod", "destination port", "port of destination"])
    put("port_discharge", re.split(r"\s{2,}|\|", v)[0] if v else None, c)
    v, c = _label(text, ["country of final destination", "final destination", "destination country", "country of destination"])
    dest = country_of(v) or v
    if not dest:
        dest = country_of(f.get("port_discharge")) or (f.get("buyer") or {}).get("country")
        c = 0.55
    put("destination_country", dest, c)
    v, c = _label(text, ["payment terms?", "terms of payment"])
    put("payment_terms", v, c)

    items = items_from_tables(tables) or items_from_text(text)
    put("items", items, 0.85 if items else 0)
    hs_found = {i["hs_code"] for i in items if i.get("hs_code")}
    for m in re.finditer(r"(?i)\b(?:hs|hsn|itc[\- ]?hs)\s*(?:code)?\s*[:\-]?\s*(\d{4}[\.\s]?\d{2}[\.\s]?\d{0,2})", text):
        hs_found.add(norm_hs(m.group(1)))
    put("hs_codes", sorted(h for h in hs_found if h), 0.8)

    totals: dict[str, float | None] = {}
    v, _ = _label(text, ["total invoice value", "total amount", "invoice total", "grand total", "total value", "total fob value", "total"],
                  rf"(?:[A-Z]{{3}}\s*)?({_NUM})")
    totals["amount"] = to_number(v)
    m = re.search(rf"(?i)total\s+net\s*(?:weight|wt)\.?\s*[:\-]?\s*({_NUM})\s*(kgs?|mt|tons?)?", text) or \
        re.search(rf"(?i)\bnet\s*(?:weight|wt)\.?\s*[:\-]\s*({_NUM})\s*(kgs?|mt|tons?)?", text)
    totals["net_wt_kg"] = to_kg(to_number(m.group(1)), m.group(2)) if m else None
    m = re.search(rf"(?i)total\s+gross\s*(?:weight|wt)\.?\s*[:\-]?\s*({_NUM})\s*(kgs?|mt|tons?)?", text) or \
        re.search(rf"(?i)\bgross\s*(?:weight|wt)\.?\s*[:\-]\s*({_NUM})\s*(kgs?|mt|tons?)?", text)
    totals["gross_wt_kg"] = to_kg(to_number(m.group(1)), m.group(2)) if m else None
    m = re.search(rf"(?i)(?:total|no\.? of)\s+(?:packages|pkgs|cartons|bags|boxes)\s*[:\-]?\s*({_NUM})", text)
    totals["packages"] = to_number(m.group(1)) if m else None
    if items:
        for key, ik in [("qty", "qty"), ("net_wt_kg", "net_wt_kg"), ("gross_wt_kg", "gross_wt_kg"), ("packages", "packages")]:
            vals = [i[ik] for i in items if i.get(ik) is not None]
            if vals and totals.get(key) is None:
                totals[key] = round(sum(vals), 3)
        amts = [i["amount"] for i in items if i.get("amount") is not None]
        if amts and totals.get("amount") is None:
            totals["amount"] = round(sum(amts), 2)
    totals = {k: v for k, v in totals.items() if v is not None}
    put("totals", totals, 0.75 if totals else 0)
    return f, conf


REQUIRED = {
    "purchase_order": ["doc_no", "date", "buyer", "seller", "currency", "items"],
    "commercial_invoice": ["doc_no", "date", "buyer", "seller", "currency", "incoterm", "port_loading", "port_discharge", "destination_country", "items", "hs_codes"],
    "packing_list": ["doc_no", "buyer", "items", "totals"],
    "shipping_instructions": ["buyer", "port_loading", "port_discharge", "destination_country"],
    "proforma_invoice": ["doc_no", "buyer", "currency", "items"],
}
