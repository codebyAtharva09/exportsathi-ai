"""Classify a trade document and extract a canonical shipment record from its text and tables.

Rules-first (deterministic, explainable, offline). An optional LLM pass fills fields the rules miss.
Canonical record:
  doc_no, date, buyer{name,address,country}, seller{name,address,iec,gstin}, currency, incoterm,
  port_loading, port_discharge, destination_country, payment_terms, hs_codes[],
  items[{description,hs_code,qty,unit,unit_price,amount,net_wt_kg,gross_wt_kg,packages}],
  totals{qty,amount,net_wt_kg,gross_wt_kg,packages}
"""
from __future__ import annotations

import contextvars
import re
from datetime import date as _date, datetime as _dt
from typing import Any

DOC_TYPES = ["purchase_order", "commercial_invoice", "packing_list", "shipping_instructions", "proforma_invoice",
             "supplier_invoice", "shipping_bill", "transport_document", "letter_of_credit"]
DOC_LABELS = {
    "purchase_order": "Purchase Order",
    "commercial_invoice": "Commercial Invoice",
    "packing_list": "Packing List",
    "shipping_instructions": "Shipping Instructions",
    "proforma_invoice": "Proforma Invoice",
    "supplier_invoice": "Supplier Invoice",
    "shipping_bill": "Shipping Bill",
    "transport_document": "Bill of Lading / Air Waybill",
    "letter_of_credit": "Letter of Credit",
    "unknown": "Unclassified",
}

_KEYWORDS = {
    "purchase_order": [("purchase order", 5), ("p.o. no", 3), ("po no", 3), ("po number", 3), ("order date", 2), ("please supply", 2), ("delivery schedule", 1)],
    "commercial_invoice": [("commercial invoice", 6), ("invoice no", 3), ("invoice date", 2), ("export invoice", 4), ("amount chargeable", 2), ("declaration", 1)],
    "packing_list": [("packing list", 6), ("gross weight", 2), ("net weight", 2), ("marks & nos", 2), ("marks and numbers", 2), ("carton", 1), ("dimensions", 1)],
    "shipping_instructions": [("shipping instruction", 6), ("notify party", 3), ("booking", 2), ("vessel", 2), ("please arrange", 2), ("bill of lading", 2), ("container", 1)],
    "proforma_invoice": [("proforma invoice", 7), ("pro forma", 6), ("proforma", 5)],
    # Keywords starting with "r:" are regular expressions (short words such as LEO or IEC must match as whole words).
    "supplier_invoice": [("supplier invoice", 7), ("tax invoice", 5), ("place of supply", 3), ("r:\\b[cs]gst\\b", 2), ("igst", 2), ("taxable value", 2),
                         ("supply meant for export", 3), ("export under lut", 3), ("goods supplied for export", 3), ("r:\\bgstin\\b", 1)],
    "shipping_bill": [("shipping bill for export", 8), ("shipping bill", 5), ("r:\\bsb no", 4), ("let export order", 5), ("r:\\bleo\\b", 3), ("icegate", 4),
                      ("r:\\biec\\b", 1), ("port code", 3), ("fob value", 3), ("ad code", 4), ("rodtep", 1), ("drawback", 1)],
    "transport_document": [("bill of lading", 5), ("air waybill", 7), ("airway bill", 6), ("r:\\bb/l\\b", 3), ("awb no", 5), ("r:\\bawb\\b", 3),
                           ("airport of departure", 4), ("airport of destination", 3), ("voyage", 2), ("port of loading", 1), ("freight prepaid", 3),
                           ("freight collect", 3), ("shipped on board", 3), ("on board", 1), ("notify party", 1), ("shipper", 1), ("consignee", 1),
                           ("vessel", 1), ("carrier", 1), ("place of receipt", 2), ("seal no", 1)],
}
# A tax invoice from a supplier to the exporter is not a commercial invoice: the commercial one names a foreign buyer and an export term.
_EXPORT_MARKER = re.compile(r"(?i)commercial invoice|export invoice|\b(?:" + "|".join(["EXW", "FCA", "FAS", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP", "DPU", "DDP"]) +
                            r")\b|port of discharge|final destination|country of destination|incoterm")


def _score(hay: str, kws: list) -> int:
    return sum(w for k, w in kws if (re.search(k[2:], hay) if k.startswith("r:") else k in hay))


_CUM = r"\s*(?:cum|and|&|/|-)\s*"
_TITLES = {
    "purchase_order": r"purchase order", "proforma_invoice": r"pro\s?-?forma invoice", "packing_list": r"(?:detailed )?packing list(?: and weight note)?|weight list",
    "commercial_invoice": rf"(?:commercial |export )?invoice(?:{_CUM}packing list)?", "shipping_instructions": r"shipping instructions?", "shipping_bill": r"shipping bill(?: for export)?",
    "transport_document": r"(?:ocean )?bill of lading|air\s?way\s?bill", "supplier_invoice": r"tax invoice|supplier invoice",
    "letter_of_credit": r"(?:irrevocable )?(?:documentary credit|letter of credit)|mt ?700.*|issue of a documentary credit",
}
_TITLE_RX = {k: re.compile(rf"(?:original |copy |draft )?(?:{rx})(?: \((?:original|copy|draft)\))?".replace(" ", r"\s*")) for k, rx in _TITLES.items()}  # a scan can join the words


def title_of(text: str, lines: int = 8) -> tuple[str, str] | None:
    """(document type, heading) a page or sheet announces at its top. Lines such as 'Purchase Order No: 12' are references, not headings."""
    for ln in [x.strip(" .:-*_=#").lower() for x in text.splitlines() if x.strip()][:lines]:
        for kind, rx in _TITLE_RX.items():
            if rx.fullmatch(ln):
                return kind, ln
    return None


def classify(text: str, filename: str = "") -> tuple[str, float]:
    hay = f"{filename.lower().replace('_', ' ')} \n {text.lower()[:4000]}"
    scores = {t: _score(hay, kws) for t, kws in _KEYWORDS.items()}
    if scores["supplier_invoice"] and not _EXPORT_MARKER.search(hay):
        scores["commercial_invoice"] = max(0, scores["commercial_invoice"] - 4)  # no export wording: lean to the supplier's tax invoice
    elif scores["supplier_invoice"]:
        scores["supplier_invoice"] = 0
    title = None if text.lstrip().lower().startswith("from:") else title_of(text, 5)  # an e-mail may list its attachments by name
    if title:
        kind, words = title
        if kind in ("commercial_invoice", "supplier_invoice") and re.fullmatch(r"(?:tax\s*)?invoice", words):
            # "Invoice" and "Tax invoice" head both an export invoice and a supplier's: the wording decides between those, and nothing else is possible
            scores = {k: v if k in ("commercial_invoice", "supplier_invoice") else 0 for k, v in scores.items()}
            if not any(scores.values()):
                return kind, 0.6
        else:
            return kind, 0.95
    best = max(scores, key=scores.get)
    total = sum(scores.values())
    if scores[best] == 0:
        return "unknown", 0.0
    return best, round(min(0.99, scores[best] / max(total, 1) * 0.6 + min(scores[best], 10) / 25), 2)


# ------------------------------------------------------------------ helpers
_NUM = r"[-+]?\d(?:[\d.,]*\d)?"
_EU = contextvars.ContextVar("eu_numbers", default=False)  # this document writes 1.234,56 (set per document by extract_fields)
CURRENCIES = ["USD", "EUR", "GBP", "AED", "INR", "JPY", "AUD", "SGD", "CNY", "SAR", "CAD"]
INCOTERMS = ["EXW", "FCA", "FAS", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP", "DPU", "DDP", "C&F", "CNF"]
COUNTRIES = {
    "uae": "UAE", "united arab emirates": "UAE", "dubai": "UAE", "abu dhabi": "UAE", "jebel ali": "UAE", "sharjah": "UAE",
    "usa": "USA", "united states": "USA", "u.s.a": "USA", "america": "USA", "new york": "USA", "los angeles": "USA", "houston": "USA", "chicago": "USA",
    "united kingdom": "UK", "uk": "UK", "england": "UK", "london": "UK", "felixstowe": "UK", "southampton": "UK",
    "germany": "Germany", "hamburg": "Germany", "frankfurt": "Germany", "netherlands": "Netherlands", "holland": "Netherlands", "rotterdam": "Netherlands",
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
    t, eu = m.group(0), _EU.get()
    if "," in t and "." in t:  # the last separator is the decimal one
        dec = "," if t.rfind(",") > t.rfind(".") else "."
    elif "," in t:
        dec = "," if (eu and t.count(",") == 1) else ""
    elif eu and re.fullmatch(r"[-+]?\d{1,3}(\.\d{3})+", t):
        dec = ""  # 4.800 in a document that writes 1.234,56 is four thousand eight hundred
    else:
        dec = "." if t.count(".") == 1 else ""
    t = t.replace(".", "").replace(",", ".") if dec == "," else t.replace(",", "") if dec == "." else re.sub(r"[.,]", "", t)
    try:
        return float(t)
    except ValueError:
        return None


def eu_style(text: str, tables: list, hint: bool = False) -> bool:
    """True when the numbers in this document are written 1.234,56 rather than 1,234.56."""
    blob = text + "\n" + "\n".join(c for t in tables for r in t for c in r)
    eu = len(re.findall(r"(?<![\d.,])\d{1,3}(?:\.\d{3})*,\d{2}(?![\d,])", blob))
    us = len(re.findall(r"(?<![\d.,])\d{1,3}(?:,\d{3})*\.\d{2}(?![\d.])", blob))
    return eu > us if eu != us else hint


_DATE_FORMATS = ["%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%B-%Y", "%d-%b-%y", "%d-%m-%y",
                 "%d/%m/%y", "%d.%m.%y", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y", "%d %b, %Y", "%d %B, %Y", "%d/%b/%Y"]


def to_date(v: Any) -> _date | None:
    """A date as written on a document (day first, as on Indian export documents) to a date; None when it cannot be read."""
    if not v:
        return None
    s = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", str(v).strip(), flags=re.I).replace("Sept", "Sep")
    for f in _DATE_FORMATS:
        try:
            return _dt.strptime(s, f).date()
        except ValueError:
            continue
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
    if len(digits) in (3, 5, 7):  # a spreadsheet dropped the leading zero of 0902.40.20
        digits = "0" + digits
    return digits[:8] if len(digits) >= 4 else None


def country_of(text: str | None) -> str | None:
    if not text:
        return None
    t = text.lower()
    for key, name in sorted(COUNTRIES.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(key)}\b", t):
            return name
    return None


# The printed labels of export forms, as whole phrases. Compared without spaces and punctuation, because scans join words.
_FORM_LABELS = """
invoice no|invoice number|invoice no & date|invoice number & date|invoice no date|invoice date|invoice no and dt|tax invoice no|commercial invoice no|export invoice no|proforma invoice no
packing list no|packing list no & date|packing list date|date|dated|date of issue|date of invoice|no & date|number & date
exporter|exporters|exporter name|exporter name & address|name & address of exporter|exporter shipper|shipper|shipper exporter|shipper name & address|seller|supplier|vendor|beneficiary|manufacturer|manufacturer exporter|manufacturer & exporter|merchant exporter|exporter & manufacturer
exporters ref|exporter ref|exporters reference|exporters ref no|exporter reference|iec|iec no|iec code|iec code no|gstin|gstin no|pan|pan no|lut no|ad code|ad code no|cin
buyers order no & date|buyers order no|buyers order number|buyers order number & date|buyers order|buyers order date|buyer order no|buyer order no & date|order no|order no & date|order number|order date|purchase order no|purchase order no & date|po no|po no & date|po date|po number|contract no|contract no & date
other reference|other references|other reference s|reference|reference no|references|our ref|your ref|ref no
consignee|consignee name & address|name & address of consignee|consigned to|buyer|buyer if other than consignee|buyer other than consignee|if other than consignee|buyers name & address|buyer name & address|importer|customer|bill to|billed to|sold to|ship to|shipped to|deliver to|delivery address|notify|notify party|notify party name & address|also notify
country of origin|country of origin of goods|country of final destination|country of destination|destination country|final destination|destination|place of delivery|final place of delivery
pre carriage by|precarriage by|place of receipt|place of receipt by pre carrier|place of receipt by precarrier|place of receipt by carrier|carriage by|mode of transport|mode of shipment|dispatched through|despatched through|transport mode
vessel|vessel flight no|vessel flight|vessel voyage no|vessel voyage|vessel name|vessel name & voyage no|vessel flight no & date|flight no|flight no & date|voyage no|vehicle no
port of loading|loading port|port of shipment|airport of departure|port of export|port of lading|port of discharge|discharge port|port of unloading|port of destination|airport of destination|destination port|port of delivery
terms of delivery|terms of delivery & payment|delivery terms|terms of delivery payment|terms of payment|payment terms|nature of payment|mode of payment|terms of payment & delivery|payment|delivery|incoterm|incoterms|terms|currency|terms of sale|delivery & payment terms
marks & nos|marks & numbers|marks nos|marks & nos container no|shipping marks|container no|container nos|no & kind of pkgs|no & kind of packages|no of pkgs|no of packages|number & kind of packages|kind of pkgs|of pkgs|description of goods|description|goods description|hs code|hsn|hsn code|hs codes|itc hs|itc hs code|ritc
quantity|qty|rate|unit price|price|amount|total|unit|net weight|gross weight|net wt|gross wt|seal no|bl no|bill of lading no|awb no|booking no|bank details|bankers|our bankers|bank account no|swift code|signature & date|authorised signatory|remarks|page no
"""


LAYOUT_MARK = "\u2063layout"  # first row of a table read from word positions (services/layout.py), not drawn in the PDF


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\band\b", "&", str(s).lower()).replace("'", "").replace("’", "").replace("&", "and"))


FORM_LABELS = {_squash(p) for ln in _FORM_LABELS.strip().splitlines() for p in ln.split("|")}
_LONG_LABELS = sorted((re.sub(r"\s+", " ", p.strip()) for ln in _FORM_LABELS.strip().splitlines() for p in ln.split("|") if len(p.split()) >= 3), key=len, reverse=True)
_LABEL_START = re.compile("(?i)^(?:" + "|".join(r"\W+".join({"&": "(?:&|and)", "buyers": "buyer['’]?s", "exporters": "exporter['’]?s"}.get(w, w) for w in p.split()) for p in _LONG_LABELS) + r")\b")
SAME_PARTY = re.compile(r"(?i)^\W*(?:the\s*)?same\s*(?:as\s*(?:the\s*)?)?(?:above\s*)?(?:consignee|buyer|above)?\W*$")


def is_label(value: Any) -> bool:
    """True when a value is itself printed form text: one label or several in a row ('Port of Loading', 'Invoice No. & Date Exporter's Ref.').
    Whole phrases only, so a company such as 'Global Port Services Ltd' is not a label."""
    s = _squash(value or "")
    if not s or len(s) > 160:
        return False
    ends = {0}
    for i in range(1, len(s) + 1):
        if any(s[j:i] in FORM_LABELS for j in ends if i - j <= 45):
            ends.add(i)
    return len(s) in ends


def _usable(value: str | None) -> bool:
    """A value that can be data: not a label, and not a line that starts with a long label because two boxes were read as one."""
    v = (value or "").strip(" .,;|:-")
    return bool(v) and not is_label(v) and not is_label(re.split(r"\s{2,}|\|", v)[0]) and not _LABEL_START.match(v)


def _label(text: str, labels: list[str], value: str = r"(.+)") -> tuple[str | None, float]:
    for lab in labels:
        # a hyphen is a separator only next to a space, or right after "No.": in "Purchase Order PO-HK-7781" it belongs to the number
        sep = r"(?:\s*(?:no\.?|number|#)\s*[:\-]|\s*:|\s+-|-(?=\s))\s*"
        for rx, c in ((rf"(?im)^\W*(?:{lab}){sep}{value}$", 0.85), (rf"(?i)\b(?:{lab}){sep}{value}", 0.7)):
            for m in re.finditer(rx, text):
                v = m.group(m.lastindex).strip(" .,;|")
                if _usable(v):
                    return v, c
    return None, 0.0


_CORP = r"ltd|limited|llc|l\.l\.c|llp|inc|gmbh|bv|nv|ag|sa|srl|spa|pte|pty|pvt|private|co|corp|corporation|company|fze|fzco|plc|trading|exports?|imports?|industries|enterprises"


def _block(text: str, labels: list[str]) -> tuple[str | None, str | None, float]:
    """Party block: name on the label line (or the next line) and up to two address lines."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(rf"(?i)^\W*(?:name\s*(?:and|&)?\s*(?:address\s*)?of\s+(?:the\s+)?)?(?:{'|'.join(labels)})\s*(?:\(.*?\))?\s*[:\-]\s*(.*)$", line.strip())
        if m:
            rest = m.group(1).strip()
            following = []
            for ln in lines[i + 1:i + 4]:
                ln = ln.strip()
                if not ln or ":" in ln or is_label(ln) or len(re.split(r"\s{2,}", ln)) >= 3 or re.match(r"(?i)(s\.?no|sr\.?|description|item)\b", ln):
                    break
                following.append(ln)
            name = rest or (following.pop(0) if following else "")
            name = re.split(r"\s{2,}|\|", name)[0].strip(" ,")
            if not _usable(name) or SAME_PARTY.match(name):  # "same as consignee": the consignee line names the company
                continue
            addr_parts = following[:2]
            if "," in name:
                first, rest = name.split(",", 1)
                if len(first.split()) >= 2 and (re.search(rf"(?i)\b({_CORP})\b\.?$", first.strip()) or re.search(r"\d", rest) or country_of(rest)):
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
    "amount": ["amount", "value", "total", "extended", "extension"],
    "net_wt": ["net"],
    "gross_wt": ["gross"],
    "packages": ["packages", "pkgs", "cartons", "bags", "no. of", "boxes"],
}


_SERIAL = re.compile(r"(?i)\b(no|nos|number|sr|sl|s\.?\s?no|code|sku|marks?|#)\b\.?")


def _map_header(row: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    low = [c.lower() for c in row]
    desc = next((i for i, c in enumerate(low) if "descr" in c or "discr" in c), None)  # "Discription" is a common misprint
    if desc is None:  # "Goods", "Product", "Item": not a serial-number or code column
        desc = next((i for i, c in enumerate(low) if any(w in c for w in _COLS["description"]) and not _SERIAL.search(c)), None)
    if desc is not None:
        mapping["description"] = desc
    for idx, c in enumerate(low):
        if idx == desc:
            continue
        for key, words in _COLS.items():
            if key in mapping:
                continue
            if any(w in c for w in words):
                if key == "description":
                    continue
                if key == "amount" and ("price" in c or "rate" in c):
                    continue
                if key == "unit" and any(w in c for w in ("price", "cost", "rate")):
                    continue
                mapping[key] = idx
                break
    return mapping


CHARGE = re.compile(r"(?i)\b(freight|insurance|handling|forwarding|documentation|commission|discount|surcharge|courier|thc|bank charges?|packing charges?)\b")
UNIT_WORDS = r"KG|KGS|MT|PCS|NOS|BAGS|CARTONS|CTN|CTNS|UNITS|SETS|PAIRS|LTR|LTRS|L|SQM|M2|MTR|MTRS|BOXES|DRUMS|ROLLS|TONS|TONNES"
_TOTAL_WORD = r"(?:(?:grand|sub|net|order|invoice)[\s\-]*)?(?:totals?|gesamt(?:betrag|summe|wert|menge|preis)?)"
_TOTAL_ROW = re.compile(rf"(?i)^\s*{_TOTAL_WORD}\b")
# Nothing but words that belong to a total: "Total EUR", "Gesamt / Total EUR", "Total FOB value (USD)", "Total 20 cartons".
_TOTAL_ONLY = re.compile(rf"(?i)^\s*{_TOTAL_WORD}(?:[\s:/.,()&\-]+(?:{_TOTAL_WORD}|{'|'.join(CURRENCIES + INCOTERMS + ['US'])}|{UNIT_WORDS}|qty|quantity|amount|value|price|weight|wt|net|gross|"
                         r"packages|pkgs|packs|lines?|items?|in|of|for|and|all|words|incl\w*|excl\w*|freight|insurance|carried|forward|menge|betrag|summe|wert|\d[\d.,]*))*\W*$")


def _is_total(label: str, like_a_product: bool) -> bool:
    """A total row. 'Total Station Tripod' with a price, a code or a line number of its own is a product."""
    return bool(_TOTAL_ONLY.match(label)) or bool(_TOTAL_ROW.match(label)) and not like_a_product


_HS_INSIDE = re.compile(r"(?i)[\s,;(\[\-]*\b(?:ITC[\s\-]*\(?HSN?\)?|RITC|HSN|HS)(?:\s*/\s*(?:SAC|HSN?))?\s*(?:CODE)?\s*(?:NO\.?)?\s*[:\-.]?\s*(\d{4}(?:[. ]?\d{2}){1,2})(?!\d)[)\]]?")


def _hs_in_description(desc: str) -> tuple[str, str | None]:
    """'FROZEN SHRIMP / HS CODE: 03061720' -> the goods, and the code printed under them."""
    m = _HS_INSIDE.search(desc)
    if m:
        desc = f"{desc[:m.start()]} {desc[m.end():]}"
    return re.sub(r"\s+", " ", desc).strip(" ,;"), norm_hs(m.group(1)) if m else None


def _row_item(row: list[str], mapping: dict[str, int], header: list[str]) -> dict:
    get = lambda k: row[mapping[k]] if k in mapping and mapping[k] < len(row) else ""  # noqa: E731
    qty_raw = get("qty")
    hq = re.search(rf"\(([A-Za-z]{{2,6}})\)|/\s*([A-Za-z]{{2,6}})\b|(?i:\b({UNIT_WORDS})\.?$)", header[mapping["qty"]].strip()) if "qty" in mapping else None
    unit = get("unit") or (re.sub(r"[\d.,\s]", "", qty_raw) or None) or (next(g for g in hq.groups() if g) if hq else None)
    header_unit = re.search(r"\((\w+)\)|\b(KGS?|MT|TONN?E?S?|LBS?|GMS?)\.?$", header[mapping["net_wt"]].strip(), re.I) if "net_wt" in mapping else None
    wunit = next(g for g in header_unit.groups() if g) if header_unit else "kg"
    desc, hs_inside = _hs_in_description(get("description"))
    return {
        "description": desc,
        "hs_code": norm_hs(get("hs_code")) or hs_inside,
        "qty": to_number(qty_raw),
        "unit": (unit or "").upper() or None,
        "unit_price": to_number(get("unit_price")),
        "amount": to_number(get("amount")),
        "net_wt_kg": to_kg(to_number(get("net_wt")), wunit),
        "gross_wt_kg": to_kg(to_number(get("gross_wt")), wunit),
        "packages": to_number(get("packages")),
    }


def parse_tables(tables: list[list[list[str]]]) -> tuple[list[dict], list[dict], dict]:
    """(line items, charge lines such as freight and insurance, totals row). A table that continues on the next page
    without repeating its header is read with the previous header when it has the same number of columns."""
    items: list[dict] = []
    charges: list[dict] = []
    totals: dict[str, float] = {}
    last: tuple[dict, list[str]] | None = None
    for table in tables:
        header_i, mapping = None, {}
        for i, row in enumerate(table[:20]):
            m = _map_header(row)
            if "description" in m and len(m) >= 3:
                header_i, mapping = i, m
                break
        if header_i is not None:
            last, header, body = (mapping, table[header_i]), table[header_i], table[header_i + 1:]
        elif last and all(len(r) == len(last[1]) for r in table) and _looks_like_rows(table, last[0]):
            mapping, header, body = last[0], last[1], table
        else:
            continue
        for row in body:
            desc = row[mapping["description"]] if mapping["description"] < len(row) else ""
            first = next((c for c in row if c.strip()), "")
            it = _row_item(row, mapping, header)
            if _is_total(desc or first, bool(it["unit_price"] or it["hs_code"] or desc and re.fullmatch(r"\d{1,4}[.)]?", first.strip()))):
                for k, tk in [("qty", "qty"), ("amount", "amount"), ("net_wt_kg", "net_wt_kg"), ("gross_wt_kg", "gross_wt_kg"), ("packages", "packages")]:
                    if it.get(k) is not None:
                        totals[tk] = it[k]
                continue
            if not desc:
                continue
            item = _row_item(row, mapping, header)
            if not item["description"]:  # only the HS code of the line above
                if items and not items[-1]["hs_code"] and item["hs_code"] and item["qty"] is None and item["amount"] is None:
                    items[-1]["hs_code"] = item["hs_code"]
                continue
            if CHARGE.search(desc) and item["qty"] is None and not item["hs_code"] and item["amount"] is not None:
                charges.append({"description": desc, "amount": item["amount"]})
            elif any(v is not None for k, v in item.items() if k not in {"description", "unit"}):
                items.append(item)
    return items, charges, totals


def _looks_like_rows(table: list[list[str]], mapping: dict[str, int]) -> bool:
    row = table[0]
    num = [to_number(row[mapping[k]]) for k in ("qty", "amount") if k in mapping and mapping[k] < len(row)]
    return bool(row[mapping["description"]].strip()) and any(n is not None for n in num) and not _map_header(row).get("qty")


def items_from_tables(tables: list[list[list[str]]]) -> list[dict]:
    return parse_tables(tables)[0]


_ROW = re.compile(rf"^\s*(?:\d{{1,3}}[.)]?\s+)?([A-Za-z0-9][\w \-/&,'()]{{3,70}}?)\s+(\d{{4}}[.\s]?\d{{2}}(?:[.\s]?\d{{2}})?)\s+({_NUM})\s*"
                  rf"({UNIT_WORDS})\s+({_NUM})\s+({_NUM})\s*$", re.I | re.M)
_LINE = re.compile(rf"(?im)^\s*(?:\d{{1,2}}[.)]\s*|[-*\u2022]\s*)?([A-Za-z][^\n]{{3,90}}?)\s*[-\u2013:,]\s*({_NUM})\s*({UNIT_WORDS})\b[^\n]*?(?:@|\bat\b)\s*(?:[A-Z]{{3}}\s*)?({_NUM})"
                   rf"(?:\s*(?:/|per)\s*\w+)?(?:\s*\(?\s*(?:[A-Z]{{3}}\s*)?({_NUM})\s*\)?)?")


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
    if items:
        return items
    for m in _LINE.finditer(text):  # "1. Dried chilli, S4 - 18,000 KGS at USD 1.85 per KGS (USD 33,300.00)"
        qty, price = to_number(m.group(2)), to_number(m.group(4))
        amount = to_number(m.group(5)) if m.group(5) else (round(qty * price, 2) if qty and price else None)
        items.append({"description": m.group(1).strip(" ,-"), "hs_code": None, "qty": qty, "unit": m.group(3).upper(), "unit_price": price,
                      "amount": amount, "net_wt_kg": None, "gross_wt_kg": None, "packages": None})
    return items


def charges_from_text(text: str) -> list[dict]:
    """'Freight: USD 1,450.00' lines of e-mails and scans that carry no table."""
    out = []
    for m in re.finditer(rf"(?im)^\s*([A-Za-z][A-Za-z ,()/\-]{{2,60}}?)\s*[:\-]\s*(?:[A-Z]{{3}}\s*)?({_NUM})\s*$", text):
        if CHARGE.search(m.group(1)) and to_number(m.group(2)) is not None:
            out.append({"description": m.group(1).strip(), "amount": to_number(m.group(2))})
    return out


# ------------------------------------------------------------------ layout normalisation
_LABEL_WORDS = re.compile(r"(?i)\b(no\.?|number|date|buyer|consignee|ship to|bill to|sold to|customer|importer|exporter|shipper|seller|supplier|vendor|"
                          r"deliver to|currency|terms|incoterms?|port|pol|pod|loading|discharge|delivery|destination|address|iec|gstin|order|invoice|reference|ref|payment|country|booking)\b")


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
                if lab and val and not is_label(val) and len(lab) <= 40 and len(lab.split()) <= 5 and _LABEL_WORDS.search(lab) and not re.search(r"\d{3,}", lab):
                    out.append(f"{lab.rstrip(':.')}: {val}")
                    i += 2
                else:
                    i += 1
    return out


def _split_row(line: str) -> list[str]:
    return [c.strip() for c in re.split(r"\s{2,}", line.strip())]


def _summary_row(cells: list[str], mapping: dict[str, int], width: int) -> list[str]:
    """A total or charge line that has fewer cells than the table: numbers fill the numeric columns from the right."""
    row = [""] * width
    row[mapping["description"]] = cells[0]
    nums = [c for c in cells[1:] if to_number(c) is not None]
    if "amount" not in mapping and re.search(rf"(?i)\b(?:{'|'.join(CURRENCIES)}|amount|value|price)\b", cells[0]):
        nums = []  # "Order total (USD) 122,400.00" under a table without an amount column is money, not a quantity
    roles = [k for _, k in sorted((i, k) for k, i in mapping.items() if k in {"qty", "amount", "net_wt", "gross_wt", "packages"})]
    for k, c in zip(roles[-len(nums):] if nums else [], nums):
        row[mapping[k]] = c
    return row


_GLUED = re.compile(r"(?<=\))\s*(?=[A-Z])|(?<=[A-Za-z0-9])(?=(?:No\. of|Net Weight|Gross Weight|Unit Price|Amount|Quantity|Description)\b)")


def tables_from_text(text: str) -> list[list[list[str]]]:
    """OCR/email/PDF layout text: rebuild a table from a header line and the rows under it (cells split on 2+ spaces)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    tables: list[list[list[str]]] = []
    i = 0
    while i < len(lines):
        header = [x for c in _split_row(lines[i]) for x in _GLUED.split(c) if x]  # OCR joins close headers
        m = _map_header(header)
        if "description" in m and len(m) >= 3 and len(header) >= 4:
            rows = [header]
            j = i + 1
            while j < len(lines):
                cells = _split_row(lines[j])
                if len(rows) > 1 and len(cells) <= 2 and re.fullmatch(_HS_INSIDE.pattern, cells[-1]):  # the HS code printed under the goods
                    rows[-1][m["description"]] += " " + cells[-1]
                    j += 1
                    continue
                at = next((k for k, c in enumerate(cells[:3]) if _TOTAL_ONLY.match(c)), 0)
                if at and all(re.match(r"\d", c) for c in cells[:at]):  # "1800 CTNS  TOTAL  18000.00  126000.00"
                    cells = cells[at:]
                total = _is_total(cells[0], sum(to_number(c) is not None for c in cells[1:]) >= 3)
                if total or (CHARGE.search(cells[0]) and len(cells) <= 3):
                    rows.append(_summary_row(cells, m, len(header)))
                    j += 1
                    if total:
                        break
                    continue
                if len(cells) < max(3, len(header) - 2):
                    if len(rows) > 1 and len(cells) == 1 and ":" not in cells[0] and len(cells[0].split()) <= 6 and not re.search(r"\d{3,}", cells[0]):
                        rows[-1][m["description"]] += " " + cells[0]  # wrapped description
                        j += 1
                        continue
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
DATE_VALUE = (r"(\d{1,2}(?:st|nd|rd|th)?[\-/\. ]+(?:\d{1,2}|[A-Za-z]{3,9})[\-/\., ]+\d{2,4}|[A-Za-z]{3,9}\.? \d{1,2}(?:st|nd|rd|th)?,? \d{4}|\d{4}[\-/\.]\d{2}[\-/\.]\d{2})")


def extract_fields(text: str, tables: list[list[list[str]]], doc_type: str, eu_hint: bool = False) -> tuple[dict, dict]:
    """eu_hint: the file itself suggests decimal commas (a semicolon-separated CSV); used only when the numbers do not settle it."""
    token = _EU.set(eu_style(text, tables, eu_hint))
    try:
        return _extract_fields(text, tables, doc_type)
    finally:
        _EU.reset(token)


def _letterhead(text: str) -> tuple[str | None, str | None]:
    """The company printed at the top of a document without any 'Exporter:' label."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()][:6]
    for i, ln in enumerate(lines):
        if ":" not in ln and _usable(ln) and 2 <= len(ln.split()) <= 8 and re.search(rf"(?i)\b({_CORP})\.?$", ln) and not re.search(r"(?i)invoice|packing|purchase|order", ln):
            nxt = lines[i + 1] if i + 1 < len(lines) and ":" not in lines[i + 1] else None
            return ln, nxt
    return None, None


def _extract_fields(text: str, tables: list[list[list[str]]], doc_type: str) -> tuple[dict, dict]:
    f: dict[str, Any] = {}
    conf: dict[str, float] = {}
    from . import boxform

    lay = [t[1:] for t in tables if t and t[0] == [LAYOUT_MARK]]
    tables = [t for t in tables if not (t and t[0] == [LAYOUT_MARK])]
    lay_goods = [t for t in lay if t and len(t[0]) > 1]
    box = boxform.header(tables, doc_type)
    for k, v in boxform.header([t for t in lay if t and len(t[0]) == 1], doc_type).items():
        box.setdefault(k, v)  # boxes read from word positions fill what the drawn table cells did not give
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
        "purchase_order": ["purchase order", "p\\.?o\\.?\\s*ref(?:erence)?", "p\\.?o\\.?", "order\\s*ref(?:erence)?", "order"],
        "commercial_invoice": ["commercial invoice", "invoice", "inv\\.?"],
        "packing_list": ["packing list", "p\\.?l\\.?", "p/l", "invoice"],
        "shipping_instructions": ["shipping instructions?", "s\\.?i\\.?", "booking", "ref(?:erence)?"],
        "proforma_invoice": ["proforma invoice", "pi", "invoice"],
        "supplier_invoice": ["tax invoice", "supplier invoice", "invoice", "inv\\.?"],
        "shipping_bill": ["shipping bill", "sb", "s/b"],
        "transport_document": ["bill of lading", "b/l", "air waybill", "airway bill", "awb", "mawb", "hawb"],
    }.get(doc_type, ["invoice", "order", "ref(?:erence)?", "document"])
    v, c = _label(text, [rf"{lab}\s*(?:no\.?|number|#)" for lab in no_labels] + no_labels, r"([A-Z0-9][A-Z0-9\-/\.]{2,30})")
    if not v:  # the number printed after the title: "PURCHASE ORDER PO-HK-7781"
        m = re.search(rf"(?im)^(?:[^\W\d][\w ]{{2,30}} / )?(?:{no_labels[0]})[ \t]+(?:no\.?[ \t]*)?((?=[A-Z0-9\-/.]*\d)[A-Z0-9][A-Z0-9\-/.]{{2,30}})[ \t]*$", text)
        v, c = (m.group(1), 0.75) if m else (None, 0.0)
    put("doc_no", v, c)
    date_labels = ["invoice date", "date of (?:order|invoice|issue)", "order date", "po date", "date", "dated"]
    if doc_type == "shipping_bill":
        date_labels = ["sb date", "shipping bill date"] + date_labels
    elif doc_type == "transport_document":
        date_labels = ["date of issue", "shipped on board date", "on board date", "date of shipment"] + date_labels
    v, c = _label(text, date_labels, DATE_VALUE)
    put("date", v, c)
    d = to_date(v)
    if d:
        put("date_iso", d.isoformat(), c)

    name, addr, c = _block(text, ["buyer", "consignee", "bill to", "sold to", "customer", "importer", "ship to", "deliver to"])
    if name:
        put("buyer", {"name": name, "address": addr, "country": country_of(f"{name} {addr or ''}")}, c)
    name, addr, c = _block(text, ["seller", "exporter", "shipper", "supplier", "vendor", "beneficiary"])
    if not name:
        head_name, head_addr = _letterhead(text)
        buyers = {((f.get("buyer") or {}).get("name") or "").lower(), ((box.get("buyer") or {}).get("name") or "").lower()}
        if head_name and head_name.lower() in buyers:
            head_name = head_addr = None  # the consignee's name near the top of a form is not a letterhead
        if head_name and doc_type != "purchase_order":
            name, addr, c = head_name, head_addr, 0.6
        elif head_name and "buyer" not in f:
            put("buyer", {"name": head_name, "address": head_addr, "country": country_of(f"{head_name} {head_addr or ''}")}, 0.6)
    if not name and doc_type != "purchase_order":  # "For M & M Enterprises / Authorised Signatory": the signature names the exporter
        m = re.search(rf"(?im)^\W*(?:for|fop|f0r)\.?\s+(?:m/s\.?\s+)?((?:[A-Z][\w&.'\-]*\s+){{0,5}}?(?:{_CORP})\.?)\s*$", text)
        if m and _usable(m.group(1)):
            name, addr, c = m.group(1).strip(), None, 0.6
    if name:
        put("seller", {"name": name, "address": addr}, c)
    if "buyer" not in f and doc_type == "purchase_order":  # an order on the buyer's own letterhead
        head_name, head_addr = _letterhead(text)
        if head_name and head_name.lower() != ((f.get("seller") or {}).get("name") or "").lower():
            put("buyer", {"name": head_name, "address": head_addr, "country": country_of(f"{head_name} {head_addr or ''}")}, 0.6)
    if box:
        for k in ("doc_no", "date"):  # on a form, a number found loosely in the joined text may belong to another box
            if k not in box and conf.get(k, 1) < 0.8:
                f.pop(k, None), conf.pop(k, None)
        if "date" not in f:
            f.pop("date_iso", None), conf.pop("date_iso", None)
        for k in ("doc_no", "date", "seller", "buyer"):
            put(k, box.get(k), 0.9)
        if d := to_date(box.get("date")):
            put("date_iso", d.isoformat(), 0.9)
    iec, c = _label(text, ["iec(?: code| no\\.?)?", "importer exporter code"], r"(\d{1,10}|[0-9A-Z]{10})\b")
    if iec and iec.isdigit():
        iec = iec.zfill(10)  # a spreadsheet dropped the leading zeros
    gst, c2 = _label(text, ["gstin", "gst no\\.?"], r"([0-9]{2}[A-Z0-9]{13})\b")
    if "seller" not in f and (iec or gst) and doc_type != "purchase_order":
        f["seller"], conf["seller"] = {}, 0.3  # identifiers without a name
    if "seller" in f:
        f["seller"].update({"iec": iec, "gstin": gst})

    cur, c = _label(text, ["currency"], r"([A-Z]{3})\b")
    if not cur:
        found = [cc for cc in CURRENCIES if re.search(rf"\b{cc}\b", text)]
        cur, c = (max(found, key=lambda cc: len(re.findall(rf"\b{cc}\b", text))), 0.6) if found else (None, 0)
    if not cur:
        # No ISO code anywhere: fall back to symbols and words. Lower confidence, because "$" alone could be another dollar.
        signs = [("INR", r"₹|\bRs\.?\s*\d|\bINR\b|\brupees?\b"), ("USD", r"US\s?\$|\$\s*\d|\bdollars?\b"),
                 ("EUR", r"€|\beuros?\b"), ("GBP", r"£|\bpounds? sterling\b")]
        hits = [(code, len(re.findall(rx, text, re.I))) for code, rx in signs]
        hits = [h for h in hits if h[1]]
        if hits:
            cur, c = max(hits, key=lambda h: h[1])[0], 0.5
    put("currency", cur, c)
    if doc_type in ("proforma_invoice", "commercial_invoice"):  # where the buyer is told to pay; compared between the two
        acc = re.search(r"(?im)(?:\ba\s*/\s*c|\baccount|\bIBAN)\s*(?:no|number|#|IBAN)?\.?\s*[:\-]?\s*((?:[A-Z]{2}\d{2}[ ]?)?\d[\d \-]{6,32}\d)", text)
        put("bank_account", re.sub(r"[^A-Z0-9]", "", acc.group(1).upper()) if acc else None, 0.7)
        sw = re.search(r"(?i)\b(?:swift|bic)\b[^\n:]{0,12}[:\-\s]\s*([A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\b", text)
        put("swift", sw.group(1).upper() if sw else None, 0.7)
    inc = re.search(rf"\b({'|'.join(re.escape(i) for i in INCOTERMS)})\b", text)
    put("incoterm", inc.group(1).replace("CNF", "CFR").replace("C&F", "CFR") if inc else None, 0.75)
    v, c = _label(text, ["port of loading", "loading port", "port of shipment", "pol", "port of export", "airport of departure"])
    put("port_loading", re.split(r"\s{2,}|\|", v)[0] if v else None, c)
    v, c = _label(text, ["port of discharge", "discharge port", "pod", "destination port", "port of destination", "airport of destination"])
    put("port_discharge", re.split(r"\s{2,}|\|", v)[0] if v else None, c)
    v, c = _label(text, ["country of final destination", "final destination", "destination country", "country of destination"])
    dest = country_of(v) or v
    if not dest:
        dest = country_of(f.get("port_discharge")) or (f.get("buyer") or {}).get("country")
        c = 0.55
    put("destination_country", dest, c)
    v, c = _label(text, ["payment terms?", "terms of payment", "payment"])
    put("payment_terms", v, c)
    for k in ("incoterm", "port_loading", "port_discharge", "destination_country", "payment_terms"):
        put(k, box.get(k), 0.9)

    if doc_type == "transport_document":
        name, _, c = _block(text, ["notify party", "notify"])
        put("notify_party", name, c)
        v, c = _label(text, ["vessel\\s*/\\s*voyage", "vessel(?: name)?", "flight(?: no\\.?)?(?:\\s*/\\s*date)?"])
        put("vessel", re.split(r"\s{2,}|\|", v)[0] if v else None, c)
        put("vessel", box.get("vessel"), 0.9)
        m = re.search(r"(?i)\bfreight\s*[:\-]?\s*(prepaid|collect)\b", text)
        put("freight_terms", m.group(1).lower() if m else None, 0.8)
        v, c = _label(text, ["description of goods", "goods description", "description of packages and goods", "description"])
        put("goods_description", v, c)
    if doc_type == "shipping_bill":
        v, c = _label(text, ["ad code", "authori[sz]ed dealer code"], r"([A-Z0-9]{5,20})\b")
        put("ad_code", v, c)
        v, c = _label(text, ["port code"], r"([A-Z]{2}[A-Z0-9]{3,4})\b")
        put("port_code", v, c)
        v, c = _label(text, ["incentives?(?: claimed)?", "scheme"])
        put("incentive_claimed", v, c)

    items, charges, row_totals = parse_tables(tables)
    if lay_goods:  # the goods table read by column: used when it gives more complete lines than the drawn or text table
        li, lc, lt = parse_tables(lay_goods)
        complete = lambda its: sum(1 for i in its for k in ("hs_code", "qty", "unit_price", "amount", "net_wt_kg", "gross_wt_kg", "packages") if i.get(k) is not None)  # noqa: E731
        weak = not items or all(i.get("qty") is None or i.get("amount") is None and i.get("unit_price") is None for i in items)
        if weak and complete(li) > complete(items):
            items, charges, row_totals = li, lc or charges, lt or row_totals
    items = items or items_from_text(text)
    charges = charges or charges_from_text(text)
    put("items", items, 0.85 if items else 0)
    put("charges", charges, 0.8 if charges else 0)
    hs_found = {i["hs_code"] for i in items if i.get("hs_code")}
    for m in re.finditer(r"(?i)\b(?:hs|hsn|itc[\- ]?hs)\s*(?:code)?\s*[:\-]?\s*(\d{4}[\.\s]?\d{2}[\.\s]?\d{0,2})", text):
        hs_found.add(norm_hs(m.group(1)))
    put("hs_codes", sorted(h for h in hs_found if h), 0.8)

    totals: dict[str, float | None] = {}
    amt_labels = ["total invoice value", "total order value", "total amount", "invoice total", "grand total", "total value", "total fob value", "total cif value", "order total"] + (["fob value"] if doc_type == "shipping_bill" else [])
    v, _ = _label(text, amt_labels, rf"(?:[A-Z]{{3}}\s*)?({_NUM})")
    totals["amount"] = to_number(v) if v else row_totals.get("amount")
    if totals["amount"] is None:
        v, _ = _label(text, ["total"], rf"(?:[A-Z]{{3}}\s*)?({_NUM})")
        totals["amount"] = to_number(v)
    m = re.search(rf"(?i)total\s+net[ \t]*(?:weight|wt)\.?[ \t]*[:\-]?[ \t]*({_NUM})\s*(kgs?|mt|tons?)?", text) or \
        re.search(rf"(?i)\bnet[ \t]*(?:weight|wt)\.?[ \t]*[:\-][ \t]*({_NUM})\s*(kgs?|mt|tons?)?", text)
    totals["net_wt_kg"] = to_kg(to_number(m.group(1)), m.group(2)) if m else row_totals.get("net_wt_kg")
    m = re.search(rf"(?i)total\s+gross[ \t]*(?:weight|wt)\.?[ \t]*[:\-]?[ \t]*({_NUM})\s*(kgs?|mt|tons?)?", text) or \
        re.search(rf"(?i)\bgross[ \t]*(?:weight|wt)\.?[ \t]*[:\-][ \t]*({_NUM})\s*(kgs?|mt|tons?)?", text)
    totals["gross_wt_kg"] = to_kg(to_number(m.group(1)), m.group(2)) if m else row_totals.get("gross_wt_kg")
    m = re.search(rf"(?i)(?:total|no\.? of)\s+(?:packages|pkgs|cartons|bags|boxes)[ \t]*[:\-]?[ \t]*({_NUM})", text)
    totals["packages"] = to_number(m.group(1)) if m else row_totals.get("packages")
    m = re.search(rf"(?i)total\s+(?:quantity|qty)[ \t]*[:\-]?[ \t]*({_NUM})", text)
    totals["qty"] = to_number(m.group(1)) if m else row_totals.get("qty")
    if doc_type == "transport_document" and totals.get("packages") is None:
        m = re.search(rf"(?i)\b(?:number of packages|packages|pkgs)[ \t]*[:\-][ \t]*({_NUM})", text) or \
            re.search(rf"(?i)\b({_NUM})[ \t]+(?:packages|pkgs|cartons|bags|boxes)\b", text)
        totals["packages"] = to_number(m.group(1)) if m else None
    if items:
        for key, ik in [("qty", "qty"), ("net_wt_kg", "net_wt_kg"), ("gross_wt_kg", "gross_wt_kg"), ("packages", "packages")]:
            vals = [i[ik] for i in items if i.get(ik) is not None]
            if vals and totals.get(key) is None:
                totals[key] = round(sum(vals), 3)
        amts = [i["amount"] for i in items if i.get("amount") is not None]
        if amts and totals.get("amount") is None:
            totals["amount"] = round(sum(amts) + sum(c["amount"] for c in charges), 2)
    totals = {k: v for k, v in totals.items() if v is not None}
    put("totals", totals, 0.75 if totals else 0)
    if doc_type == "shipping_bill" and (sb := sb_checklist(text)):  # the customs broker's checklist printed from ICEGATE
        for k, v in sb.items():
            if k == "totals":
                put("totals", {**(f.get("totals") or {}), **v}, 0.85)
            else:
                put(k, v, 0.85)
        if "date" in sb and (d := to_date(sb["date"])):
            put("date_iso", d.isoformat(), 0.85)
    if doc_type == "transport_document":
        for k in ("items", "charges"):  # a transport document carries one gross weight and package count, not priced lines
            f.pop(k, None)
            conf.pop(k, None)
    return f, conf


def _weight(v: str) -> float | None:
    """'2495,500' on a scanned checklist is 2,495.500 kg: three digits after the separator are grams, whatever the separator."""
    m = re.fullmatch(r"(\d+)[.,](\d{3})", v)
    return float(f"{m.group(1)}.{m.group(2)}") if m else to_number(v)


def sb_checklist(text: str) -> dict:
    """Fields of a Shipping Bill checklist as ICEGATE and customs brokers print it: 'SB No./Date 6484893 dt 03-Jan-2024',
    'Port Of Discharge Jebel Ali(AEJEA)', 'Nature of contract C&F'. Empty for any other document."""
    if not re.search(r"(?i)checklist\s+for\s+shipping\s+bill|\bSB\s*No\.?\s*/\s*Date\b", text):
        return {}
    out: dict = {}
    one = lambda rx: (m.group(1).strip() if (m := re.search(rx, text)) else None)  # noqa: E731
    if m := re.search(rf"(?i)\bSB\s*No\.?\s*/\s*Date\s*[:\-]?\s*(\d{{6,8}})\s*(?:dt\.?|dated|/)?\s*{DATE_VALUE}", text):
        out["doc_no"], out["date"] = m.group(1), m.group(2)
    port = lambda v: re.sub(r"(?i)\s+(?:sea|air|icd|port)$", "", re.sub(r"\s*\([A-Z0-9]{5,6}\)\s*$", "", v)).strip() if v else None  # noqa: E731
    out["port_loading"] = port(one(r"(?im)^\W*Port\s+of\s+Loading\s+(.+?(?:\([A-Z0-9]{5,6}\))?)(?=\s{1,}Nature of Cargo|\s*$)"))
    out["port_discharge"] = port(one(r"(?im)^\W*Port\s+of\s+Discharge\s+(.+?(?:\([A-Z0-9]{5,6}\))?)(?=\s{1,}Total Packages|\s*$)"))
    out["destination_country"] = country_of(one(r"(?im)^\W*Country\s+of\s+Dest\w*\s+(.+)$")) or None
    inco = one(r"(?im)\bNature\s+of\s+contract\s+([A-Z&]{3,4})\b")
    out["incoterm"] = inco.replace("C&F", "CFR").replace("CNF", "CFR") if inco else None
    pay, period = one(r"(?im)\bNature\s+of\s+Payment\s+([A-Z/]{1,4})\b"), one(r"(?im)\bPeriod\s+of\s+Payment\s+(\d+\s*days?)")
    out["payment_terms"] = " ".join(p for p in (pay, period) if p) or None
    if m := re.search(rf"(?is)\bInv\.?\s*Value\s+([A-Z]{{3}})\s*({_NUM})", text):
        out["currency"] = m.group(1)
        amount = to_number(m.group(2))
    else:
        amount = None
    if m := re.search(r"(?i)\bExporter\s+Type\b", text):  # the exporter's name is printed just above its type
        names = re.findall(rf"(?im)^\W*([A-Z][A-Z0-9&.,'\- ]{{2,60}}\b(?:{_CORP})\.?)\s*$", text[:m.start()])  # lines that are only a company name
        if names:
            out["seller"] = {"name": names[-1].strip(), "address": None}
            others = [n.strip() for n in names[:-1] if not re.search(r"(?i)cargo|agent|logistic|forward|clearing|shipping", n)]
            if others:
                out["buyer"] = {"name": others[-1], "address": None, "country": out["destination_country"]}
    totals = {}
    for key, rx in (("gross_wt_kg", r"Gross\s+Weight"), ("net_wt_kg", r"Net\s+Weight")):
        if v := one(rf"(?i)\b{rx}\s+(\d[\d.,]*)\s*KGS?\b"):
            totals[key] = _weight(v)
    if v := one(r"(?i)\bTotal\s+Packages\s+(\d+)"):
        totals["packages"] = float(v)
    if amount is not None:
        totals["amount"] = amount
    if totals:
        out["totals"] = totals
    return {k: v for k, v in out.items() if v not in (None, "", {})}


REQUIRED = {
    "purchase_order": ["doc_no", "date", "buyer", "seller", "currency", "items"],
    "commercial_invoice": ["doc_no", "date", "buyer", "seller", "currency", "incoterm", "port_loading", "port_discharge", "destination_country", "items", "hs_codes"],
    "packing_list": ["doc_no", "buyer", "items", "totals"],
    "shipping_instructions": ["buyer", "port_loading", "port_discharge", "destination_country"],
    "proforma_invoice": ["doc_no", "buyer", "currency", "items"],
    "supplier_invoice": ["doc_no", "seller", "items"],
    "shipping_bill": ["doc_no", "seller", "items"],
    "transport_document": ["doc_no", "seller", "buyer", "port_loading", "port_discharge"],
}
