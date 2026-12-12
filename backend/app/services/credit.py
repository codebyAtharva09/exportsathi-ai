"""Letter of credit check: would the bank accept these documents?

Documents can agree with each other and still be refused, because a bank compares them with the credit. This module reads
the credit (SWIFT MT700 field tags, or the same facts written out with labels) and tests the invoice, packing list, transport
document and dates against it. Every check is a fixed rule that names the UCP 600 article it rests on.

It also says who has to act. When the credit agrees with the order, our document is wrong. When our documents agree with the
order, the credit is wrong, and only an amendment through the buyer's bank can repair it, which must happen before shipment.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from rapidfuzz import fuzz

from .extractor import DOC_LABELS, INCOTERMS, norm_hs, to_date, to_number
from .reconcile import MASS_KG, Finding, _canon, _company, _same, _same_company, fmt

LC = "letter_of_credit"
TAG_NAMES = {"20": "credit number", "31C": "issue date", "31D": "expiry", "50": "applicant", "59": "beneficiary", "32B": "amount", "39A": "tolerance",
             "43P": "partial shipments", "43T": "transhipment", "44E": "port of loading", "44F": "port of discharge", "44C": "latest shipment",
             "45A": "goods", "46A": "documents", "47A": "conditions", "48": "presentation period"}
_TAG = re.compile(r"(?m)^[ \t]*(?:F|:)?(27|40[AE]|20|23|31[CD]|50|59|32B|39[AC]|41[AD]|42[ACDMP]|43[PT]|44[ABCDEF]|45A|46A|47A|49|48|51[AD]|52[AD]|53[AD]|57[ABD]|71[BD]|72Z?|78)[ \t]*:")
# Printed copies repeat the field's name after the tag: ":31D: Date and Place of Expiry: 270115 INDIA"
_CAPTION = re.compile(r"(?i)^\s*(?:documentary credit number|date of issue|date and place of expiry|applicant|beneficiary(?: - name & address)?|currency code,? amount|"
                      r"percentage credit amount tolerance|partial shipments?|trans?shipment|port of loading(?:/airport of departure)?|port of discharge(?:/airport of destination)?|"
                      r"latest date of shipment|description of goods(?: and/or services)?|documents required|additional conditions|period for presentation(?: in days)?)\s*:?[ \t]*\n?")
_LABELS = {"20": r"(?:documentary |letter of )?credit (?:no|number)|l/?c (?:no|number)", "31C": r"date of issue|issue date", "31D": r"(?:date (?:and place )?of )?expiry(?: date)?",
           "50": r"applicant", "59": r"beneficiary", "32B": r"(?:credit |l/?c )?amount", "39A": r"tolerance", "43P": r"partial shipments?", "43T": r"trans?shipments?",
           "44E": r"port of loading", "44F": r"port of discharge", "44C": r"latest (?:date of )?shipment(?: date)?", "45A": r"(?:description of )?goods",
           "46A": r"documents required", "47A": r"(?:additional|special) conditions", "48": r"(?:period for )?presentation(?: period)?"}
# Documents a credit usually asks for: (type, words, can be read or made here)
_REQUIRED = [("commercial_invoice", r"commercial invoice|signed invoice|\binvoice\b"), ("packing_list", r"packing list|weight (?:list|note)"),
             ("transport_document", r"bills? of lading|air ?way ?bill|\bb/?l\b"), ("certificate_of_origin", r"certificate of origin"),
             ("insurance", r"insurance (?:policy|certificate)"), ("phytosanitary", r"phyto-?sanitary"), ("fumigation", r"fumigation"),
             ("inspection", r"inspection certificate|certificate of inspection|quality certificate|certificate of quality"),
             ("health", r"health certificate"), ("beneficiary_certificate", r"beneficiary'?s? (?:certificate|declaration)")]
_NAMES = {"certificate_of_origin": "Certificate of origin", "insurance": "Insurance document", "phytosanitary": "Phytosanitary certificate", "fumigation": "Fumigation certificate",
          "inspection": "Inspection certificate", "health": "Health certificate", "beneficiary_certificate": "Beneficiary's certificate"}
_UNITS = r"KGS?|KILOGRAMS?|MTS?|M/T|METRIC TONS?|TONNES?|TONS?|PCS|PIECES|NOS|SETS|PAIRS|CARTONS|CTNS|BAGS|BOXES|DRUMS|ROLLS|UNITS"
_PACKING = {"PCS", "PIECES", "NOS", "SETS", "PAIRS", "CARTONS", "CTNS", "BAGS", "BOXES", "DRUMS", "ROLLS", "UNITS"}  # UCP 600 art. 30(b): no 5% tolerance for these
_NUMBER = r"\d[\d,]*(?:\.\d+)?"


# ------------------------------------------------------------------ reading the credit
def _fix_tags(text: str) -> str:
    """Text recognition reads the tag :31D: as :3lD: and :40A: as :4oA:."""
    return re.sub(r"(?m)^([ \t]*[F:]?[ \t]*)([2-7][\dlIoO])([A-Z]?[ \t]*:)", lambda m: m.group(1) + m.group(2).translate(str.maketrans("lIoO", "1100")) + m.group(3), text)


def looks_like_credit(text: str) -> bool:
    """Three different MT700 tags that only a credit carries, or the document says it is one near its top."""
    text = _fix_tags(text)
    tags = {m.group(1) for m in _TAG.finditer(text)}
    return len(tags & {"31D", "32B", "44C", "45A", "46A", "40A", "48"}) >= 3 or \
        bool(re.search(r"(?im)^\W*(?:irrevocable\s+)?(?:documentary credit|letter of credit)\b(?!.*(?:\bat sight\b|\d))", text[:400]) and re.search(r"(?i)\bapplicant\b", text) and re.search(r"(?i)\bbeneficiary\b", text))


def _sections(text: str) -> dict[str, str]:
    hits = list(_TAG.finditer(text))
    if len(hits) >= 3:
        out = {}
        for m, nxt in zip(hits, [*hits[1:], None]):
            out.setdefault(m.group(1), _CAPTION.sub("", text[m.end():nxt.start() if nxt else len(text)].strip("\n"), count=1).strip())
        return out
    marks = []
    for tag, rx in _LABELS.items():
        m = re.search(rf"(?im)^[ \t]*(?:{rx})\s*[:\-][ \t]*", text)
        if m:
            marks.append((m.start(), m.end(), tag))
    marks.sort()
    return {tag: text[end:marks[i + 1][0] if i + 1 < len(marks) else len(text)].strip() for i, (_, end, tag) in enumerate(marks)}


def _day(s: str | None) -> date | None:
    if not s:
        return None
    m = re.match(r"\s*(\d{2})(\d{2})(\d{2})(?!\d)", s)  # SWIFT dates are YYMMDD
    if m:
        try:
            return date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.search(r"\d{4}-\d{2}-\d{2}|\d{1,2}[-/. ](?:\d{1,2}|[A-Za-z]{3,9})[-/. ,]+\d{2,4}|[A-Za-z]{3,9} \d{1,2},? \d{4}", s)
    return to_date(m.group(0)) if m else None


def _party(s: str | None) -> dict | None:
    lines = [x.strip(" ,") for x in (s or "").splitlines() if x.strip() and not re.fullmatch(r"\s*/.*", x)]
    if not lines:
        return None
    name, _, rest = lines[0].partition(",")
    return {"name": name.strip(), "address": ", ".join(x for x in [rest.strip(), *lines[1:]] if x) or None}


def _swift_amount(s: str) -> float | None:
    """MT700 writes the comma as the decimal sign and no thousands separators (USD36000,00). Printed copies use 36,000.00."""
    m = re.search(r"\d[\d.,]*", s)
    if not m:
        return None
    t = m.group(0).rstrip(".")
    if re.fullmatch(r"\d+,\d{0,2}", t):
        return float(t.replace(",", ".") if not t.endswith(",") else t[:-1])
    return to_number(t)


def _goods(text: str) -> dict[str, Any]:
    """Quantity, unit prices, HS codes and Incoterm named in the goods description (field 45A)."""
    flat = re.sub(r"\s+", " ", text.upper())
    qty, unit, about, packing = None, None, False, False
    for m in re.finditer(rf"(ABOUT|APPROX\w*)?\s*({_NUMBER})\s*({_UNITS})\b(?!\s*(?:EACH|PP|BAG|CARTON|NET EACH))", flat):
        before = flat[max(0, m.start() - 14):m.start()]
        if re.search(r"\bPER\s*$|/\s*$|[A-Z]{3}\s*$|\bOF\s*$", before + " ") and re.search(r"(?:PER|/|\bOF)\s*$", before):
            continue
        u = m.group(3)
        if u in _PACKING and qty is not None and not packing:  # "30,000 KGS IN 1,200 BAGS": the weight is the quantity
            continue
        n = to_number(m.group(2))
        factor = MASS_KG.get(re.sub(r"[^A-Z]", "", {"M/T": "MT", "METRIC TON": "MT", "METRIC TONS": "MT"}.get(u, u)))
        n, u, pk = (n * factor, "KGS", False) if factor and n is not None else (n, u, u in _PACKING)
        if unit not in (None, u):
            continue
        qty, unit, packing, about = (qty or 0) + (n or 0), u, pk, about or bool(m.group(1))
    tol = re.search(r"(?:\+\s*/?\s*-|PLUS\s*/?\s*(?:OR\s*)?MINUS)\s*(\d{1,2})\s*(?:PCT|PER ?CENT|%)", flat)
    prices = []
    for m in re.finditer(rf"(?:AT|@)\s*(?:THE RATE OF\s*)?(?:[A-Z]{{3}}\s*)?({_NUMBER})\s*(?:PER|/)\s*({_UNITS})", flat):
        f = MASS_KG.get(re.sub(r"[^A-Z]", "", m.group(2).replace("METRIC TONS", "MT").replace("METRIC TON", "MT")), 1)
        prices.append(round((to_number(m.group(1)) or 0) / f, 6))
    inc = re.search(rf"\b({'|'.join(re.escape(i) for i in INCOTERMS)})\b", flat)
    return {"qty": qty, "unit": unit, "qty_about": about, "qty_packing": packing, "qty_tolerance_pct": float(tol.group(1)) if tol else None, "prices": prices,
            "hs_codes": sorted({h for m in re.finditer(r"\b(?:HSN?|ITC)\b[^\d\n]{0,12}(\d{4}[.\s]?\d{2}[.\s]?\d{0,2}\.?\d{0,2})", flat) if (h := norm_hs(m.group(1)))}),
            "incoterm": inc.group(1).replace("CNF", "CFR").replace("C&F", "CFR") if inc else None}


def read(text: str) -> tuple[dict, dict]:
    """Canonical fields for a credit, plus a `credit` block with the terms only a credit has."""
    sec = _sections(_fix_tags(text))
    one = lambda t: re.sub(r"\s+", " ", sec.get(t, "")).strip() or None  # noqa: E731
    f: dict[str, Any] = {}
    no = re.match(r"[A-Z0-9][A-Z0-9/\-]{2,30}", one("20") or "", re.I)
    issued, expiry, latest = _day(sec.get("31C")), _day(sec.get("31D")), _day(sec.get("44C"))
    cur = re.search(r"\b([A-Z]{3})\s*(?=\d)", sec.get("32B", ""))
    amount = _swift_amount(sec.get("32B", "")[cur.end():]) if cur else _swift_amount(sec.get("32B", ""))
    tol = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})", sec.get("39A", ""))
    days = re.search(r"\d{1,3}", sec.get("48", ""))
    partial = (one("43P") or "").upper()
    goods = sec.get("45A", "")
    g = _goods(goods) if goods else {}
    if no:
        f["doc_no"] = no.group(0).rstrip("/-")
    if issued:
        f["date"], f["date_iso"] = f"{issued:%d-%m-%Y}", issued.isoformat()
    for key, tag in (("buyer", "50"), ("seller", "59")):
        if p := _party(sec.get(tag)):
            f[key] = p
    for key, val in (("currency", cur.group(1) if cur else None), ("incoterm", g.get("incoterm")), ("port_loading", one("44E")), ("port_discharge", one("44F")),
                     ("hs_codes", g.get("hs_codes"))):
        if val:
            f[key] = val
    if amount is not None:
        f["totals"] = {"amount": amount}
    f["credit"] = {"amount": amount, "plus_pct": float(tol.group(1)) if tol else 0.0, "minus_pct": float(tol.group(2)) if tol else None,
                   "expiry": expiry.isoformat() if expiry else None, "expiry_place": re.sub(r"^\s*\S+\s*", "", one("31D") or "")[:60] or None,
                   "latest_shipment": latest.isoformat() if latest else None, "presentation_days": int(days.group(0)) if days else 21, "presentation_stated": bool(days),
                   "partial": None if not partial else not re.search(r"NOT|PROHIBIT|FORBID", partial), "goods": goods, "documents": sec.get("46A", ""),
                   "conditions": sec.get("47A", ""), **{k: v for k, v in g.items() if k not in ("incoterm", "hs_codes")}}
    return f, {k: 0.9 for k in f}


# ------------------------------------------------------------------ checking the documents
_NOISE = {"the", "and", "for", "per", "rate", "total", "goods", "description", "quantity", "usd", "eur", "gbp", "aed", "unit", "price", "code", "itc", "kgs", "net", "pct", "each", "about",
          "approx", "approximately", "bags", "cartons", "packed", "packing", "indian", "india", "origin", "incoterms", "nhava", "sheva", "port", "only", "amount", "pcs", "pieces", "tons"}


def _words(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]{3,}|\b(?:19|20)\d\d\b", s.lower()) if w not in _NOISE and w.upper() not in INCOTERMS]


def _missing_words(goods: str, invoice_text: str, places: str) -> list[str]:
    """Words of the credit's goods description that the invoice does not carry anywhere (small spelling differences are accepted).
    A year only counts when it is not part of a date or a reference number."""
    dates = re.sub(r"\S*[-/.]\S*\d{4}\S*|\d{1,2} [A-Za-z]{3,9},? \d{4}|[A-Za-z]{3,9} \d{1,2},? \d{4}", " ", invoice_text)
    have = set(_words(dates)) | set(_words(places))
    out: list[str] = []
    for w in _words(goods):
        if w not in have and w not in out and not any(fuzz.ratio(w, h) >= 85 for h in have):
            out.append(w)
    return out


def _planned_sailing(d) -> date | None:
    m = re.search(r"(?im)\b(?:etd|sailing date|sails on|estimated (?:time|date) of departure|planned (?:shipment|sailing)(?: date)?|on board by)\b[^\d\n]{0,20}([^\n]{6,30})", d.text or "")
    return _day(m.group(1)) if m else None


def _d(x: date | None) -> str:
    return f"{x:%d-%m-%Y}" if x else "not stated"


def check(lc, chosen: dict[str, Any], golden: dict, on_file: set[str], today: date | None = None) -> tuple[dict, list[Finding]]:
    """lc: the credit document; chosen: the documents compared for this shipment by type. Returns (report, findings)."""
    today = today or date.today()
    c, lf = lc.fields.get("credit") or {}, lc.fields
    inv, po, bl = chosen.get("commercial_invoice"), chosen.get("purchase_order") or chosen.get("proforma_invoice"), chosen.get("transport_document")
    si = chosen.get("shipping_instructions")
    rows: list[dict] = []
    out: list[Finding] = []

    def row(key, label, basis, credit, document, ok: bool | None, problem: str = "", fix: str = "", who=None, severity="critical", values=None, ask: str = ""):
        """ok None = could not be checked. who: the document that has to change (None = nobody in particular)."""
        action = "" if ok is not False else fix
        rows.append({"key": key, "label": label, "basis": basis, "credit": credit, "document": document, "status": "ok" if ok else "unknown" if ok is None else "problem",
                     "action": action, "amend": ok is False and who is lc})
        if ok is False:
            out.append(Finding(f"lc_{key}", severity, "credit", f"Letter of credit: {problem} ({basis}).",
                               values=values if values is not None else {LC: credit, **({"commercial_invoice": document} if inv else {})},
                               suggestion={"reason": fix, "apply_to": [who.id] if who is not None else [], **({"request": ask} if ask else {})}))

    def blame(credit_matches_order: bool | None, doc, change: str) -> tuple[str, Any]:
        """Who is wrong? The order is the agreement both sides made."""
        if credit_matches_order is False:
            return f"Your documents follow the order and the credit does not. Ask the buyer to have the credit amended before you ship{change}.", lc
        label = DOC_LABELS.get(doc.doc_type, "document").lower() if doc else "document"
        if credit_matches_order is None:
            return f"Correct the {label}. If it is right as it stands, ask the buyer to have the credit amended before you ship.", doc
        return f"The credit follows the order. Correct the {label}.", doc

    # -- money
    cur, amount = lf.get("currency"), c.get("amount")
    if inv:
        icur, total = inv.fields.get("currency"), (inv.fields.get("totals") or {}).get("amount")
        pcur, ptotal = (po.fields.get("currency"), (po.fields.get("totals") or {}).get("amount")) if po else (None, None)
        if cur and icur:
            fix, who = blame(None if not pcur else pcur == cur, inv, "")
            row("currency", "Currency", "UCP 600 art. 18(a)(iii)", cur, icur, cur == icur, f"the credit is in {cur} but the invoice is in {icur}", fix, who)
        if amount and total and cur == icur:
            top = amount * (1 + (c.get("plus_pct") or 0) / 100)
            fix, who = blame(None if ptotal is None else ptotal <= top + 0.01, inv, " and the amount raised")
            row("amount", "Amount drawn", "UCP 600 art. 18(b)", f"up to {cur} {fmt(round(top, 2))}", f"{icur} {fmt(total)}", total <= top + 0.01,
                f"the invoice is {cur} {fmt(round(total - top, 2))} above the most the credit allows", fix, who)
            if c.get("partial") is False and total <= top + 0.01:
                short = amount - total
                low = amount * ((c["minus_pct"] if c.get("minus_pct") is not None else 5.0) / 100)
                row("underdrawn", "Full amount drawn", "UCP 600 art. 30(c)", f"{cur} {fmt(amount)}, partial shipments not allowed", f"{icur} {fmt(total)}", short <= low + 0.01,
                    f"the invoice is {cur} {fmt(round(short, 2))} below the credit, and partial shipments are not allowed",
                    "Ship and invoice the full order, or ask the buyer to have partial shipments allowed.", inv, "warning")
        # -- parties
        for key, label, basis, side in (("applicant", "Invoice made out to the applicant", "UCP 600 art. 18(a)(ii)", "buyer"), ("beneficiary", "Invoice issued by the beneficiary", "UCP 600 art. 18(a)(i)", "seller")):
            a, b = (lf.get(side) or {}).get("name"), (inv.fields.get(side) or {}).get("name")
            if a and b:
                p = (po.fields.get(side) or {}).get("name") if po else None
                fix, who = blame(_same_company(_company(a), _company(p)) if p else None, inv, "")
                row(key, label, basis, a, b, _same_company(_company(a), _company(b)), f"it names '{a}' and the invoice names '{b}'", fix, who)
        # -- goods
        if c.get("goods"):
            places = " ".join(str(lf.get(k) or "") for k in ("port_loading", "port_discharge"))
            miss = _missing_words(c["goods"], inv.text or "", places)
            row("goods", "Goods description", "UCP 600 art. 18(c)", re.sub(r"\s+", " ", c["goods"])[:160], "wording found" if not miss else f"missing: {', '.join(miss)}", not miss,
                f"the goods description has words the invoice does not carry: {', '.join(miss).upper()}", "Copy the goods description from the credit onto the invoice, word for word, if it is true for this cargo.", inv,
                values={LC: ", ".join(miss).upper(), "commercial_invoice": "not on the invoice"} if miss else None)
            items = inv.fields.get("items") or []
            f1 = {MASS_KG.get(re.sub(r"[^A-Z]", "", str(i.get("unit") or "").upper())) for i in items}
            fac = f1.pop() if len(f1) == 1 else None
            q = (inv.fields.get("totals") or {}).get("qty")
            if c.get("qty") and q and (fac or c.get("qty_packing")) and bool(fac) == (c.get("unit") == "KGS"):
                q = q * (fac or 1)
                pct = c["qty_tolerance_pct"] if c.get("qty_tolerance_pct") is not None else 10.0 if c.get("qty_about") else 0.0 if c.get("qty_packing") else 5.0
                basis = "credit's own tolerance" if c.get("qty_tolerance_pct") is not None else "UCP 600 art. 30(a)" if c.get("qty_about") else "UCP 600 art. 30(b)"
                over, under = q > c["qty"] * (1 + pct / 100) + 1e-6, q < c["qty"] * (1 - pct / 100) - 1e-6 and c.get("partial") is False
                row("quantity", "Quantity", basis, f"{fmt(c['qty'])} {c['unit']} (tolerance {pct:g}%)", f"{fmt(q)} {c['unit']}", not (over or under),
                    f"the invoice quantity {fmt(q)} {c['unit']} is outside {fmt(c['qty'])} {c['unit']} with {pct:g}% tolerance", "Correct the quantity, or ask the buyer to have the credit amended.", inv)
            if c.get("prices") and items:
                mine = [round(i["unit_price"] / (fac or 1), 6) for i in items if i.get("unit_price")]
                bad = [p for p in mine if not any(abs(p - x) <= 0.0005 * max(p, x) for x in c["prices"])]
                if mine:
                    fix, who = blame(None, inv, "")
                    row("price", "Unit price", "UCP 600 art. 14(d)", ", ".join(fmt(x) for x in c["prices"]), ", ".join(fmt(x) for x in mine), not bad,
                        f"unit price {', '.join(fmt(b) for b in bad)} is not a price in the credit", "Correct the unit price to the one agreed in the order and the credit.", inv)
            a, b = lf.get("incoterm"), inv.fields.get("incoterm")
            if a and b:
                p = po.fields.get("incoterm") if po else None
                fix, who = blame(p == a if p else None, inv, "")
                row("incoterm", "Incoterm", "UCP 600 art. 18(c)", a, b, a == b, f"it says {a} and the invoice says {b}", fix, who)
        hs_inv = sorted({i["hs_code"] for i in inv.fields.get("items") or [] if i.get("hs_code")})
        hs_lc = lf.get("hs_codes") or []
        if hs_lc and hs_inv:
            from . import evidence

            clash = [h for h in hs_lc if not any(x.startswith(h) or h.startswith(x) for x in hs_inv)]
            gone = next((ts for h in clash if (ts := evidence.tariff_status(h)) and ts.get("status") == "omitted"), None)
            why = f". India removed {clash[0]} from the tariff on {to_date(gone['effective']) and _d(to_date(gone['effective'])) or gone['effective']}, so customs needs the new code while the credit still shows the old one" if gone else ""
            row("hs_code", "HS code", "UCP 600 art. 14(d)", ", ".join(hs_lc), ", ".join(hs_inv), not clash, f"it quotes HS {', '.join(clash)} and the invoice has {', '.join(hs_inv)}{why}",
                "Do not put the removed code back on the invoice. Ask the buyer to have the HS code in the credit amended or deleted before you ship." if gone else
                "Find out which code is right. If it is yours, ask the buyer to have the credit amended.", lc if gone else None,
                ask=f"replace HS {', '.join(clash)} with {', '.join(hs_inv)}, or delete the HS code from the goods description")
        # -- the credit number on the documents
        cond = re.sub(r"\s+", " ", f"{c.get('conditions') or ''} {c.get('documents') or ''}")
        if lf.get("doc_no") and re.search(r"(?i)(?:credit|l/?c)\s*(?:no|number)\b[^.]{0,60}\b(?:must|shall|to)?\s*(?:appear|be (?:quoted|shown|stated|mentioned|indicated))|(?:quot|show|stat|mention|indicat|bear)\w*\s[^.]{0,40}(?:credit|l/?c)\s*(?:no|number)", cond):
            flat = lambda s: re.sub(r"[^A-Z0-9]", "", (s or "").upper())  # noqa: E731
            lacking = [k for k in ("commercial_invoice", "packing_list", "transport_document") if k in chosen and flat(lf["doc_no"]) not in flat(chosen[k].text)]
            row("number", "Credit number on documents", "credit field 47A", lf["doc_no"], "missing on: " + ", ".join(DOC_LABELS[k].lower() for k in lacking) if lacking else "present", not lacking,
                f"it asks for its number on the documents, and {lf['doc_no']} is missing on the {' and '.join(DOC_LABELS[k].lower() for k in lacking)}", f"Add 'Credit No. {lf['doc_no']}' to the documents named here.", chosen.get(lacking[0]) if lacking else None,
                values={LC: lf["doc_no"], **{k: "missing" for k in lacking}})

    # -- ports
    for key, label, name in (("port_loading", "Port of loading", "loading"), ("port_discharge", "Port of discharge", "discharge")):
        a = lf.get(key)
        src = next((d for d in (bl, inv, si) if d is not None and d.fields.get(key)), None)
        if a and src is not None:
            b = src.fields[key]
            place = lambda v: re.sub(r"\b(?:india|uae|united arab emirates|seaport|sea)\b", " ", _canon(v, "place")).strip()  # noqa: E731
            ok = bool(re.search(r"(?i)\bany\b", a)) or _same(place(a), place(b), "place")
            p = po.fields.get(key) if po else None
            fix, who = blame(_same(place(a), place(p), "place") if p else None, src, "")
            row(key, label, "UCP 600 art. 20(a)(iii)", a, b, ok, f"the port of {name} is '{a}' but the {DOC_LABELS[src.doc_type].lower()} says '{b}'", fix, who, values={LC: a, src.doc_type: b})

    # -- dates
    latest, expiry = _day(c.get("latest_shipment")) or to_date(c.get("latest_shipment")), to_date(c.get("expiry"))
    shipped = to_date((bl.fields or {}).get("date_iso") or (bl.fields or {}).get("date")) if bl else None
    planned = None if shipped else (_planned_sailing(si) if si else None)
    last_ship = latest or expiry
    when = shipped or planned
    if last_ship:
        said = f"on board {_d(shipped)}" if shipped else f"sailing planned {_d(planned)}" if planned else f"not shipped yet, {max(0, (last_ship - today).days)} days left"
        late = (when or today) > last_ship
        row("latest_shipment", "Latest shipment date", "UCP 600 art. 20(a)(ii)", _d(last_ship), said, not late,
            f"goods must be on board by {_d(last_ship)}, " + (f"but the {'bill of lading is dated' if shipped else 'planned sailing is'} {_d(when)}, {(when - last_ship).days} days late" if when else f"and that date has passed"),
            "The date cannot be changed after shipment. Ask the buyer to accept the late shipment (a waiver) before presenting." if shipped else
            f"Book an earlier sailing, or have the latest shipment date extended to at least {_d(when or today)} before you ship.", None if shipped else lc, ask=f"extend the latest shipment date to {_d(when or today)} or later",
            values={LC: _d(last_ship), (bl or si or lc).doc_type if when else "today": _d(when or today)})
    n = c.get("presentation_days") or 21
    deadline = min(x for x in (expiry, (when or last_ship) + timedelta(days=n) if (when or last_ship) else None) if x) if (expiry or when or last_ship) else None
    if expiry:
        passed = today > deadline
        row("presentation", "Last day to present", "UCP 600 art. 6(e) and 14(c)", f"expiry {_d(expiry)}; within {n} days of shipment", f"present by {_d(deadline)}", not passed,
            f"the last day to present documents was {_d(deadline)}", "Ask the buyer to have the expiry extended, or to accept late presentation.", None, values={LC: _d(deadline), "today": _d(today)})

    # -- documents the credit asks for
    asked, text = [], c.get("documents") or ""
    parts = [p for p in re.split(r"(?m)^\s*(?:\+|\d{1,2}[.)]|[-*])\s*", text) if p.strip()] or ([text] if text.strip() else [])
    for p in parts:
        flat = re.sub(r"\s+", " ", p).strip()
        low = flat.lower()
        kind = min(((m.start(), k) for k, rx in _REQUIRED if (m := re.search(rx, low))), default=(0, "other"))[1]
        have = kind in chosen or _NAMES.get(kind, "").lower() in {x.lower() for x in on_file}
        asked.append({"kind": kind, "name": DOC_LABELS.get(kind) or _NAMES.get(kind) or "Other document", "wording": flat[:260],
                      "status": "on file" if have else "after shipment" if kind == "transport_document" else "to obtain"})
    lacking = [a["name"] for a in asked if a["status"] == "to obtain"]
    if asked:
        row("documents", "Documents asked for", "UCP 600 art. 7(a)", f"{len(asked)} documents", f"{len(asked) - len(lacking)} on file or due after shipment", not lacking,
            f"it also asks for: {', '.join(lacking)}", "Obtain these before presenting. A missing document is a reason to refuse payment.", None, "warning", values={LC: ", ".join(lacking)})

    unread = [TAG_NAMES[t] for t, v in (("32B", amount), ("31D", expiry), ("44C", latest), ("45A", c.get("goods")), ("46A", asked), ("50", lf.get("buyer")), ("59", lf.get("seller"))) if not v]
    if unread:
        out.append(Finding("lc_unread", "warning", "credit", f"Letter of credit: could not read {', '.join(unread)}, so those points were not checked.", values={LC: ", ".join(unread)},
                           suggestion={"reason": "Check these points by hand against the credit.", "apply_to": []}))
    if str(getattr(lc, "extraction_method", "")).startswith("ocr"):
        out.append(Finding("lc_scan", "warning", "credit", f"Letter of credit: read from a scan, where text recognition can drop a line. It found {len(asked)} documents asked for. Compare the list with the original.",
                           values={LC: "; ".join(a["name"] for a in asked) or "none read"}, suggestion={"reason": "Ask the bank for the text PDF of the SWIFT message, or check the list by eye and then ignore this.", "apply_to": []}))
    bad = [r for r in rows if r["status"] == "problem"]
    report = {"document_id": lc.id, "number": lf.get("doc_no"), "currency": cur, "amount": amount, "checks": rows, "documents": asked, "unread": unread,
              "passed": sum(r["status"] == "ok" for r in rows), "problems": len(bad), "amend": sum(r["amend"] for r in bad),
              "latest_shipment": _d(last_ship) if last_ship else None, "expiry": _d(expiry) if expiry else None, "present_by": _d(deadline) if deadline else None,
              "days_to_present": (deadline - today).days if deadline else None, "checked_on": _d(today),
              "note": "Checked against UCP 600 (ICC). The bank decides; this is a preparation check."}
    return report, out
