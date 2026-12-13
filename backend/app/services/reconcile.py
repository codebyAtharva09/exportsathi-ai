"""Cross-document reconciliation: compare PO, invoice, packing list and shipping instructions,
detect discrepancies, suggest corrections and build a verified 'golden record' for the shipment.

Every suggestion is explainable: it names the documents that agree and the authority rule used
(e.g. 'the Purchase Order is the source of truth for price').
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz

from .extractor import DOC_LABELS, REQUIRED

# Which document is the source of truth for which field (first = strongest).
AUTHORITY = {
    "commercial": ["purchase_order", "proforma_invoice", "commercial_invoice", "packing_list", "shipping_instructions", "transport_document", "shipping_bill"],
    "weights": ["packing_list", "commercial_invoice", "shipping_instructions", "transport_document", "purchase_order", "proforma_invoice"],
    "logistics": ["shipping_instructions", "transport_document", "commercial_invoice", "shipping_bill", "purchase_order", "proforma_invoice", "packing_list"],
    "exporter": ["commercial_invoice", "packing_list", "shipping_instructions", "shipping_bill", "transport_document", "proforma_invoice", "purchase_order"],
    "classification": ["commercial_invoice", "packing_list", "shipping_bill", "shipping_instructions", "purchase_order", "proforma_invoice"],
}
# The supplier invoice is between the exporter and the factory (other parties, other price), so it takes part in no field below.
# Only the Shipping Bill and the Bill of Lading / Air Waybill are limited to the fields they really state; every other type takes part in all.
SUPPLIER = "supplier_invoice"
ONLY_FIELDS = {
    "transport_document": {"buyer", "seller", "port_loading", "port_discharge", "destination_country", "totals.gross_wt_kg", "totals.packages"},
    "shipping_bill": {"seller", "port_loading", "port_discharge", "destination_country", "currency", "hs_code", "qty", "totals.amount"},
}
FOB_TERMS = {"EXW", "FCA", "FAS", "FOB"}  # the Shipping Bill value is FOB, so it is compared with a total only when the invoice is on these terms


def _takes_part(doc_type: str, key: str) -> bool:
    if doc_type == SUPPLIER:
        return False
    return key in ONLY_FIELDS[doc_type] if doc_type in ONLY_FIELDS else True
HEADER_FIELDS = [
    # field, path, kind, authority, severity when different
    ("buyer", ("buyer", "name"), "name", "commercial", "warning"),
    ("seller", ("seller", "name"), "name", "exporter", "warning"),
    ("currency", ("currency",), "code", "commercial", "critical"),
    ("incoterm", ("incoterm",), "code", "commercial", "critical"),
    ("payment_terms", ("payment_terms",), "text", "commercial", "info"),
    ("port_loading", ("port_loading",), "place", "logistics", "warning"),
    ("port_discharge", ("port_discharge",), "place", "logistics", "warning"),
    ("destination_country", ("destination_country",), "code", "logistics", "critical"),
]
ITEM_FIELDS = [
    ("hs_code", "code", "classification", "critical"),
    ("qty", "qty", "commercial", "critical"),
    ("unit_price", "price", "commercial", "critical"),
    ("amount", "money", "commercial", "critical"),
    ("net_wt_kg", "weight", "weights", "warning"),
    ("gross_wt_kg", "weight", "weights", "warning"),
    ("packages", "count", "weights", "warning"),
]
TOTAL_FIELDS = [
    ("amount", "commercial", "critical"),
    ("qty", "commercial", "critical"),
    ("net_wt_kg", "weights", "warning"),
    ("gross_wt_kg", "weights", "warning"),
    ("packages", "weights", "warning"),
]
TOTAL_KIND = {"amount": "money", "qty": "qty", "net_wt_kg": "weight", "gross_wt_kg": "weight", "packages": "count"}
FIELD_LABELS = {
    "buyer": "Buyer / consignee", "seller": "Seller / exporter", "currency": "Currency", "incoterm": "Incoterm",
    "payment_terms": "Payment terms", "port_loading": "Port of loading", "port_discharge": "Port of discharge",
    "destination_country": "Destination country", "hs_code": "HS code", "qty": "Quantity", "unit_price": "Unit price",
    "amount": "Amount", "net_wt_kg": "Net weight (kg)", "gross_wt_kg": "Gross weight (kg)", "packages": "Packages",
    "doc_no": "Document number", "date": "Date", "items": "Line items", "totals": "Totals", "hs_codes": "HS codes",
}


@dataclass
class Finding:
    code: str
    severity: str
    field: str
    message: str
    values: dict = field(default_factory=dict)
    suggestion: dict = field(default_factory=dict)
    item_index: int | None = None


@dataclass
class Doc:
    id: int
    doc_type: str
    fields: dict
    scanned: bool = False  # read by text recognition: its numbers can be misread


def fmt(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:,.0f}" if v.is_integer() else f"{v:,.2f}".rstrip("0").rstrip(".")
    if isinstance(v, int):
        return f"{v:,}"
    return str(v)


def _get(d: dict, path: tuple) -> Any:
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def _canon(val: Any, kind: str) -> Any:
    if val is None or val == "":
        return None
    if kind in NUMERIC:
        try:
            return float(val)
        except (TypeError, ValueError):
            return None
    if kind == "name":
        return _company(val)
    s = re.sub(r"[^a-z0-9 ]", " ", str(val).lower())
    s = re.sub(r"\b(pvt|private|ltd|limited|llc|l l c|fze|fzco|co|inc|the|port|of)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


NUMERIC = {"qty", "price", "money", "weight", "count"}


def _tolerance(kind: str, m: float) -> float:
    """Largest difference that is only rounding. Anything bigger is reported, however small its share of the total."""
    return {"money": max(0.01, min(1.0, 0.005 * m), 0.0001 * m), "price": 0.001 * m, "qty": max(0.001, 0.0001 * m),
            "weight": max(0.01, 0.001 * m), "count": 0.01}[kind]


_LEGAL = re.compile(r"\b(?:pvt|private|ltd|limited|llc|l\.?\s*l\.?\s*c\.?|fze|fzco|fzc|gmbh|b\.?v\.?|inc|plc|llp|corp|co)\b\.?", re.I)


def _company(v: str) -> tuple[str, bool]:
    """(trading name, whether a legal ending such as Ltd or LLC closed it). An address after the name is dropped."""
    s = re.sub(r"\(.*?\)", " ", str(v))
    m = list(_LEGAL.finditer(s.split(",")[0]))
    core = s[:m[0].start()] if m and m[0].start() > 2 else s.split(",")[0]
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", core.lower())).strip(), bool(m)


def _same_company(a: tuple[str, bool], b: tuple[str, bool]) -> bool:
    """'Al Noor Trading LLC' is not 'Al Noor Foodstuff Trading LLC': a missing word is a difference when both names are complete."""
    x, y = a[0].replace(" ", ""), b[0].replace(" ", "")
    if x == y or fuzz.ratio(x, y) >= 90 or fuzz.token_sort_ratio(a[0], b[0]) >= 92:
        return True
    return not (a[1] and b[1]) and min(len(x), len(y)) >= 8 and (x.startswith(y) or y.startswith(x))


def _same(a: Any, b: Any, kind: str) -> bool:
    if a is None or b is None:
        return True
    if kind in NUMERIC:
        return abs(a - b) <= _tolerance(kind, max(abs(a), abs(b))) + 1e-9
    if kind == "name":
        return _same_company(a, b)
    if kind in {"place", "text"}:
        return a == b or fuzz.token_set_ratio(a, b) >= 88
    return a == b


SCAN_ONLY = "Only a scan says otherwise"


def _pick(values: dict[str, Any], canon: dict[str, Any], authority: str, kind: str, scanned: set[str] = frozenset()) -> tuple[str, Any, str]:
    """Majority vote among documents; ties broken by the authority order. A value that only a scan supports never wins over a
    typed one: a misread scan looks exactly like a real difference, so the reason starts with SCAN_ONLY and no value is offered."""
    groups: list[list[str]] = []
    for dt in values:
        for g in groups:
            if _same(canon[g[0]], canon[dt], kind):
                g.append(dt)
                break
        else:
            groups.append([dt])
    order = AUTHORITY[authority]
    rank = lambda dt: order.index(dt) if dt in order else 99  # noqa: E731
    groups.sort(key=lambda g: (-len(g), min(rank(d) for d in g)))
    typed = [g for g in groups if not set(g) <= scanned]
    contract = authority == "commercial" and CONTRACT in values
    decides = next(g for g in groups if CONTRACT in g) if contract else groups[0]
    if typed and decides not in typed:
        source = min((d for d in typed[0] if d not in scanned), key=rank)
        names = ", ".join(DOC_LABELS.get(d, d) for d in decides)
        return source, values[source], (f"{SCAN_ONLY}: the {names} was read from a scan, which can be misread. "
                                        "Compare it with the paper, correct the reading if it is wrong, or type the right value")
    if contract:
        # The buyer's order is the contract: price, quantity, terms and currency follow it, however many documents say otherwise.
        # Agreement is reported as support; disagreement is reported so a person can check for an amended order.
        mine = next(g for g in groups if CONTRACT in g)
        others = [g for g in groups if g is not mine]
        if len(mine) > 1:
            reason = f"The Purchase Order is the buyer's contract; agreed by {len(mine)} of {len(values)} documents ({', '.join(DOC_LABELS.get(d, d) for d in mine)})"
        else:
            reason = "The Purchase Order is the buyer's contract, so its value is used"
        if others and max(len(g) for g in others) == 1:
            reason += ". If the order was amended, upload the amended order"
        if others and max(len(g) for g in others) > 1:
            big = max(others, key=len)
            reason += (f". {len(big)} other documents agree on {fmt(values[big[0]])} instead: if the order was amended, upload the amended order; "
                       "if the order itself is wrong, ask the buyer to correct it")
        return CONTRACT, values[CONTRACT], reason
    winner = groups[0]
    source = min(winner, key=rank)
    labels = [DOC_LABELS.get(d, d) for d in winner]
    if len(winner) > 1:
        reason = f"Agreed by {len(winner)} of {len(values)} documents ({', '.join(labels)})"
    else:
        reason = f"{DOC_LABELS.get(source, source)} is the source of truth for {authority} details"
    return source, values[source], reason


CONTRACT = "purchase_order"


def _half_step(price: float) -> float:
    """Half of the last printed decimal of a price: 1.25 could stand for anything from 1.245 to 1.255."""
    return 0.5 * 10 ** -len(f"{price:.6f}".rstrip("0").partition(".")[2])


MASS_KG = {"KG": 1, "KGS": 1, "KILOGRAM": 1, "KILOGRAMS": 1, "MT": 1000, "MTS": 1000, "TON": 1000, "TONS": 1000, "TONNE": 1000, "TONNES": 1000,
           "G": 0.001, "GM": 0.001, "GMS": 0.001, "LB": 0.45359237, "LBS": 0.45359237}


def _unify_units(docs: list[Doc]) -> tuple[list[Doc], dict[int, float]]:
    """A document in tonnes (price per tonne) is compared with one in kilograms in kilograms (price per kg).
    Returns the documents to compare and {document id: factor to kg} for the ones that were converted."""
    out, conv = [], {}
    for d in docs:
        items = d.fields.get("items") or []
        fs = {MASS_KG.get(re.sub(r"[^A-Z]", "", str(i.get("unit") or "").upper())) for i in items if i.get("unit")}
        f = fs.pop() if len(fs) == 1 else None
        if f and f != 1:
            new = dict(d.fields)
            new["items"] = [{**i, "qty": i["qty"] * f if i.get("qty") is not None else None, "unit": "KGS",
                             "unit_price": round(i["unit_price"] / f, 6) if i.get("unit_price") is not None else None} for i in items]
            tot = dict(d.fields.get("totals") or {})
            if tot.get("qty") is not None:
                tot["qty"] = tot["qty"] * f
            new["totals"] = tot
            out.append(Doc(d.id, d.doc_type, new, d.scanned))
            conv[d.id] = f
        else:
            out.append(d)
    return out, conv


def _back_to_own_unit(findings: list[Finding], conv: dict[int, float]) -> None:
    """Suggested values were computed in kg; write them in the document's own unit, or withhold them when the documents differ."""
    for fd in findings:
        sug = fd.suggestion
        if not conv or "value" not in sug or fd.field not in ("qty", "unit_price", "totals.qty"):
            continue
        fs = {conv.get(i, 1) for i in sug.get("apply_to", [])}
        if fs == {1}:
            continue
        if len(fs) == 1:
            f = fs.pop()
            sug["value"] = round(sug["value"] * f if fd.field == "unit_price" else sug["value"] / f, 6)
        else:
            sug.pop("value")
            sug["reason"] = f"{sug.get('reason', '')}. The documents use different units (tonnes and kilograms); correct it by hand in each document's own unit.".strip(". ") + "."
    for fd in findings:
        if conv and fd.field in ("qty", "unit_price", "totals.qty") and fd.code.endswith("_mismatch"):
            fd.message += " (compared in kilograms)"


def _match_items(docs: list[Doc]) -> list[dict[str, tuple[int, dict]]]:
    """Align line items across documents by HS code, then by description similarity."""
    groups: list[dict[str, tuple[int, dict]]] = []
    for d in docs:
        for idx, it in enumerate(d.fields.get("items") or []):
            best, best_score = None, 0.0
            for g in groups:
                if d.doc_type in g:
                    continue
                ref = next(iter(g.values()))[1]
                a, b = _canon(ref.get("description"), "text") or "", _canon(it.get("description"), "text") or ""
                score = fuzz.token_set_ratio(a, b)
                if min(len(a), len(b)) >= 10 and (len(a.split()) <= 2) != (len(b.split()) <= 2):  # a scan that lost the spaces between the words
                    score = max(score, fuzz.ratio(a.replace(" ", ""), b.replace(" ", "")))
                if ref.get("hs_code") and it.get("hs_code") and ref["hs_code"][:6] == it["hs_code"][:6]:
                    score += 25
                if score > best_score:
                    best, best_score = g, score
            if best is not None and best_score >= 70:
                best[d.doc_type] = (idx, it)
            else:
                groups.append({d.doc_type: (idx, it)})
    return groups


DECLARED = "shipment_details"
DOC_LABELS = {**DOC_LABELS, DECLARED: "Declared shipment details"}
for _order in AUTHORITY.values():
    _order.insert(1, DECLARED)  # the exporter's own declaration ranks right after the buyer's PO


def _line_code(lines: dict[str, str], desc: str | None) -> str | None:
    """The code the exporter confirmed for this goods line, matched by its description."""
    d = _canon(desc, "text") or ""
    best = max(lines, key=lambda k: fuzz.token_sort_ratio(_canon(k, "text") or "", d), default=None)
    return lines[best] if best is not None and fuzz.token_sort_ratio(_canon(best, "text") or "", d) >= 90 else None


def reconcile(docs: list[Doc], hs_lookup=None, declared: dict | None = None, confirmed_hs: str | None = None,
              confirmed_lines: dict[str, str] | None = None) -> tuple[dict, list[Finding]]:
    """declared: header/total values the exporter stated (a vote, not an override).
    confirmed_hs: the 8-digit code the exporter confirmed for the shipment. A line whose papers name another heading is a conflict.
    confirmed_lines: {goods line description: code} confirmed line by line. When given, a line
    with no code of its own is not given another line's code: it is reported for the exporter to confirm."""
    declared = declared or {}
    confirmed_lines = confirmed_lines or {}
    docs, conv = _unify_units(docs)
    findings: list[Finding] = []
    golden: dict[str, Any] = {"sources": {}}
    present = {d.doc_type for d in docs}

    # -- documents missing from the set
    for needed in ["purchase_order", "commercial_invoice", "packing_list"]:
        if needed not in present:
            findings.append(Finding("missing_document", "info", "documents",
                                    f"No {DOC_LABELS[needed]} uploaded; cross-checks involving it were skipped.",
                                    suggestion={"reason": f"Upload the {DOC_LABELS[needed]} to complete verification."}))

    by_type = {d.doc_type: d for d in docs}
    scanned = {d.doc_type for d in docs if d.scanned}
    # -- header fields
    for name, path, kind, authority, sev in HEADER_FIELDS:
        vals = {dt: _get(d.fields, path) for dt, d in by_type.items() if _get(d.fields, path) not in (None, "") and _takes_part(dt, name)}
        if declared.get(name) not in (None, "") and vals:
            vals[DECLARED] = declared[name]
        if not vals:
            continue
        canon = {dt: _canon(v, kind) for dt, v in vals.items()}
        source, value, reason = _pick(vals, canon, authority, kind, scanned)
        golden[name] = value
        golden["sources"][name] = source
        wrong = [dt for dt in vals if not _same(canon[dt], canon[source], kind)]
        if wrong:
            findings.append(Finding(f"{name}_mismatch", sev, name,
                                    f"{FIELD_LABELS[name]} differs: " + "; ".join(f"{DOC_LABELS.get(dt)} says '{vals[dt]}'" for dt in vals),
                                    values=vals,
                                    suggestion={"value": value, "reason": reason, "apply_to": [by_type[dt].id for dt in wrong if dt in by_type]}))
    for extra in ["doc_no", "date"]:
        for dt in ["commercial_invoice", "purchase_order"]:
            if by_type.get(dt) and by_type[dt].fields.get(extra):
                golden[f"{dt}_{extra}"] = by_type[dt].fields[extra]
    for side, auth in [("buyer", "commercial"), ("seller", "exporter")]:
        for dt in AUTHORITY[auth]:
            party = (by_type.get(dt).fields.get(side) if by_type.get(dt) else None) or {}
            if party:
                golden[f"{side}_details"] = {**party, **(golden.get(f"{side}_details") or {})}

    # -- totals across documents
    golden_totals = {}
    for tname, authority, sev in TOTAL_FIELDS:
        vals = {dt: (d.fields.get("totals") or {}).get(tname) for dt, d in by_type.items()
                if (d.fields.get("totals") or {}).get(tname) is not None and _takes_part(dt, f"totals.{tname}")}
        if tname == "amount" and golden.get("incoterm") and str(golden["incoterm"]).upper() not in FOB_TERMS:
            vals.pop("shipping_bill", None)  # an FOB value against a CIF or CFR total is not like for like
        if (declared.get("totals") or {}).get(tname) is not None and vals:
            vals[DECLARED] = declared["totals"][tname]
        if not vals:
            continue
        canon = {dt: float(v) for dt, v in vals.items()}
        source, value, reason = _pick(vals, canon, authority, TOTAL_KIND[tname], scanned)
        golden_totals[tname] = value
        wrong = [dt for dt in vals if not _same(canon[dt], canon[source], TOTAL_KIND[tname])]
        if wrong:
            findings.append(Finding(f"total_{tname}_mismatch", sev, f"totals.{tname}",
                                    f"Total {FIELD_LABELS[tname].lower()} differs: " + "; ".join(f"{DOC_LABELS.get(dt)} {fmt(vals[dt])}" for dt in vals),
                                    values=vals, suggestion={"value": value, "reason": reason, "apply_to": [by_type[dt].id for dt in wrong if dt in by_type]}))
    golden["totals"] = golden_totals

    # -- missing required fields per document (filled from the verified record when other documents have them)
    for d in docs:
        for req in REQUIRED.get(d.doc_type, []):
            if d.fields.get(req) in (None, "", [], {}):
                sug: dict[str, Any] = {"reason": "Not found in any document; add it manually.", "apply_to": [d.id]}
                if req in {"buyer", "seller", "currency", "incoterm", "port_loading", "port_discharge", "destination_country", "payment_terms"} and golden.get(req):
                    sug = {"value": golden[req], "reason": f"Taken from {DOC_LABELS.get(golden['sources'].get(req), 'the other documents')}", "apply_to": [d.id]}
                findings.append(Finding("missing_field", "warning", req, f"{DOC_LABELS.get(d.doc_type)} is missing {FIELD_LABELS.get(req, req)}.",
                                        values={d.doc_type: None}, suggestion=sug))

    # -- line items
    golden_items = []
    line_headings = {c[:4] for c in confirmed_lines.values()}
    all_groups = _match_items(sorted((d for d in docs if d.doc_type != SUPPLIER), key=lambda d: d.doc_type == "shipping_bill"))
    for gi, group in enumerate(all_groups):
        item_out = {"description": next(iter(group.values()))[1].get("description")}
        own = _line_code(confirmed_lines, item_out["description"]) if confirmed_lines else None
        line_hs = own or (None if confirmed_lines else confirmed_hs)
        paper_hs = {dt: str(it["hs_code"]) for dt, (_, it) in group.items() if it.get("hs_code") and _takes_part(dt, "hs_code")}
        name = item_out["description"] or f"item {gi + 1}"
        if line_hs and not own and not paper_hs and len(all_groups) > 1:
            line_hs = None  # the code was confirmed for other goods; nothing says this line is the same product
        if (confirmed_lines or confirmed_hs) and not line_hs:
            shared = any(v[:4] in line_headings for v in paper_hs.values())
            findings.append(Finding("hs_line_unconfirmed", "critical", "hs_code",
                                    f"HS code for '{name}' is not confirmed. A code was confirmed for another line"
                                    + (" in the same heading; this line may be a different product." if shared else "."),
                                    values=paper_hs, item_index=gi,
                                    suggestion={"reason": "Confirm the code for this line in the HS code step. Another line's code is never copied to it."}))
        clash = bool(line_hs) and any(v[:4] != line_hs[:4] for v in paper_hs.values())
        if clash:  # another heading is another product: either side may be wrong, so no value is offered
            said = list(dict.fromkeys(paper_hs.values()))
            findings.append(Finding("item_hs_confirmed_conflict", "critical", "hs_code",
                                    f"HS code for '{name}': " + "; ".join(f"{DOC_LABELS.get(dt)} {v}" for dt, v in paper_hs.items()) + f"; Confirmed by exporter {line_hs}. "
                                    f"You confirmed {line_hs}, but the papers say {' and '.join(said)} for this product. Check which is right.",
                                    values={**paper_hs, "confirmed by exporter": line_hs}, item_index=gi,
                                    suggestion={"reason": "The two codes are for different kinds of goods. If the papers are right, confirm their code for this line in the HS code step. "
                                                          "If the papers are wrong, correct them here.",
                                                "apply_to": [by_type[dt].id for dt in paper_hs if dt in by_type],
                                                "item_positions": {str(by_type[dt].id): group[dt][0] for dt in paper_hs if dt in by_type}}))
        if line_hs and not paper_hs:
            item_out["hs_code"] = line_hs
        for fname, kind, authority, sev in ITEM_FIELDS:
            vals = {dt: it.get(fname) for dt, (_, it) in group.items() if it.get(fname) not in (None, "") and _takes_part(dt, fname)}
            if not vals:
                continue
            canon = {dt: _canon(v, kind) for dt, v in vals.items()}
            source, value, reason = _pick(vals, canon, authority, kind, scanned)
            if fname == "qty" and golden_totals.get("qty"):
                agreeing = [dt for dt in vals if _same(canon[dt], canon[source], kind)]
                consistent = [dt for dt in vals if dt in by_type and abs(sum((i.get("qty") or 0) for i in by_type[dt].fields.get("items") or []) - golden_totals["qty"]) <= 0.005 * golden_totals["qty"]]
                if len(agreeing) == 1 and source not in consistent and consistent and not reason.startswith(SCAN_ONLY) and consistent[0] not in scanned:
                    source = consistent[0]
                    value = vals[source]
                    reason = f"{DOC_LABELS.get(source)} lines add up to the agreed total quantity {fmt(golden_totals['qty'])}"
            if fname == "hs_code" and clash:
                item_out[fname] = line_hs  # approval is blocked until a person settles the conflict
                continue
            if fname == "hs_code" and line_hs:
                value, reason = line_hs, f"HS code {line_hs} confirmed by the exporter" + (" for this line" if own else "")
                canon = {**canon, "_confirmed": line_hs}
                source = "_confirmed"
            item_out[fname] = value
            wrong = [dt for dt in vals if not _same(canon[dt], canon[source], kind)]
            if wrong:
                desc = item_out["description"] or f"item {gi + 1}"
                if source == "_confirmed":
                    vals = {**vals, "confirmed by exporter": line_hs}
                findings.append(Finding(f"item_{fname}_mismatch", sev, fname,
                                        f"{FIELD_LABELS[fname]} for '{desc}' differs: " + "; ".join(f"{DOC_LABELS.get(dt) or dt.capitalize()} {fmt(vals[dt])}" for dt in vals),
                                        values=vals, item_index=gi,
                                        suggestion={"value": value, "reason": reason, "apply_to": [by_type[dt].id for dt in wrong],
                                                    "item_positions": {str(by_type[dt].id): group[dt][0] for dt in wrong}}))
        for k in ["unit"]:
            u = next((it.get(k) for _, it in group.values() if it.get(k)), None)
            if u:
                item_out[k] = u
        item_out["present_in"] = sorted(group)
        # only documents whose goods lines were read: a document with none read gets "missing line items" instead of one alarm per line
        missing_in = [dt for dt in present if dt in {"purchase_order", "commercial_invoice", "packing_list"} and dt not in group and (by_type[dt].fields or {}).get("items")]
        if missing_in and len(present) > 1:
            findings.append(Finding("item_missing", "critical", "items",
                                    f"'{item_out['description']}' appears in {', '.join(DOC_LABELS[d] for d in group)} but not in {', '.join(DOC_LABELS[d] for d in missing_in)}.",
                                    item_index=gi, values={d: True for d in group},
                                    suggestion={"reason": "Add the line to the documents that miss it, or remove it if it was cancelled.",
                                                "apply_to": [by_type[d].id for d in missing_in]}))
        golden_items.append(item_out)
        findings += _supplier_quantity(by_type.get(SUPPLIER), item_out, group, gi)
    golden["items"] = golden_items

    # no goods line shared by any two documents, and different buyers: most likely two shipments mixed up
    lined = [d for d in docs if d.doc_type != SUPPLIER and d.fields.get("items")]
    if len(lined) > 1 and any(f.code == "buyer_mismatch" for f in findings) and all(len(i["present_in"]) == 1 for i in golden_items):
        findings.append(Finding("different_shipments", "critical", "documents",
                                "These documents look like they belong to different shipments: the buyers differ and no goods line appears in more than one of them.",
                                suggestion={"reason": "Remove the files that belong to another shipment before correcting anything."}))



    # -- arithmetic and sanity checks inside each document
    for d in docs:
        items = d.fields.get("items") or []
        for idx, it in enumerate(items):
            q, p, a = it.get("qty"), it.get("unit_price"), it.get("amount")
            if q and p and a and abs(q * p - a) > max(min(0.01 * abs(a), q * _half_step(p)), 0.5):
                findings.append(Finding("arithmetic", "critical", "amount",
                                        f"{DOC_LABELS.get(d.doc_type)}: {q:,} × {p:,} = {q * p:,.2f}, but the line amount says {a:,.2f}.",
                                        item_index=idx, values={d.doc_type: a},
                                        suggestion={"value": round(q * p, 2), "reason": "Quantity × unit price", "apply_to": [d.id],
                                                    "item_positions": {str(d.id): idx}}))
            n, g = it.get("net_wt_kg"), it.get("gross_wt_kg")
            if n and g and g < n:
                findings.append(Finding("weight_logic", "critical", "gross_wt_kg",
                                        f"{DOC_LABELS.get(d.doc_type)}: gross weight {g:,} kg is less than net weight {n:,} kg.",
                                        item_index=idx, values={d.doc_type: g}, suggestion={"reason": "Gross weight must include packing, so it cannot be below net weight.", "apply_to": [d.id]}))
            hs = it.get("hs_code")
            if hs and len(hs) < 8:
                findings.append(Finding("hs_incomplete", "warning", "hs_code",
                                        f"{DOC_LABELS.get(d.doc_type)}: HS code {hs} has {len(hs)} digits; Indian export documents need the 8-digit ITC-HS code.",
                                        item_index=idx, values={d.doc_type: hs}, suggestion={"reason": "Use the full 8-digit ITC(HS) code.", "apply_to": [d.id]}))
            elif hs and hs_lookup and not hs_lookup(hs):
                findings.append(Finding("hs_unknown", "warning", "hs_code",
                                        f"HS code {hs} is not in the LogiSEAL tariff master; check it against ITC(HS) Schedule 2.",
                                        item_index=idx, values={d.doc_type: hs}))
        tot = (d.fields.get("totals") or {}).get("amount")
        line_sum = sum(i["amount"] for i in items if i.get("amount") is not None) + sum(c.get("amount") or 0 for c in d.fields.get("charges") or [])
        if tot and line_sum and abs(line_sum - tot) > max(0.005 * tot, 1):
            agreed = golden_totals.get("amount")
            if agreed and abs(agreed - line_sum) > max(0.005 * agreed, 1):
                sug = {"reason": f"Line amounts ({line_sum:,.2f}) disagree with the agreed total ({agreed:,.2f}), so a unit price or quantity on this "
                                 f"document is likely wrong. Check each line against the buyer's Purchase Order.", "apply_to": [d.id]}
            else:
                sug = {"value": round(line_sum, 2), "reason": "Sum of line amounts", "apply_to": [d.id]}
            findings.append(Finding("total_vs_lines", "critical", "totals.amount",
                                    f"{DOC_LABELS.get(d.doc_type)}: line amounts add up to {line_sum:,.2f} but the total says {tot:,.2f}.",
                                    values={d.doc_type: tot}, suggestion=sug))

    findings = _for_review(findings, by_type, golden, all_groups)
    _back_to_own_unit(findings, conv)
    return golden, findings


MONEY_FIELDS = {"unit_price", "amount", "totals.amount"}
QTY_FIELDS = {"qty", "totals.qty", "amount", "totals.amount"}


def _for_review(findings: list[Finding], by_type: dict[str, Doc], golden: dict, groups: list[dict]) -> list[Finding]:
    """Cases where the order is not a safe answer, so no value is offered and a person decides:
    values only a scan supports, documents in different currencies, and a part shipment (the shipping documents agree
    on less than was ordered)."""
    scans = {d.id: d for d in by_type.values() if d.scanned}
    for f in findings:
        if str(f.suggestion.get("reason", "")).startswith(SCAN_ONLY):
            f.suggestion = {k: v for k, v in f.suggestion.items() if k != "value"}
        elif f.code in ("arithmetic", "total_vs_lines") and set(f.suggestion.get("apply_to") or []) & set(scans):
            f.suggestion = {"reason": "This document was read from a scan and its numbers do not add up, so a number was probably misread. Check every number against the paper, "
                                      "or upload a clearer scan.", "apply_to": f.suggestion["apply_to"]}
    # -- different currencies: changing a currency code or an amount without converting would corrupt the data
    cur = {dt: str(d.fields.get("currency")).upper() for dt, d in by_type.items() if d.fields.get("currency")}
    prices = [[float(it["unit_price"]) for dt, (_, it) in g.items() if dt in cur and it.get("unit_price")] for g in groups]
    prices = [p for p in prices if len(p) > 1]
    label_only = len(set(cur.values())) > 1 and bool(prices) and all(_same(min(p), max(p), "price") for p in prices)
    if label_only:  # same unit prices under another currency code: the code is the mistake, so the suggestion stands
        for f in findings:
            if f.code == "currency_mismatch" and "value" in f.suggestion:
                f.suggestion["reason"] += ". The unit prices are the same on both sides, so the currency code looks mistyped"
    elif len(set(cur.values())) > 1:
        names = " and ".join(sorted(set(cur.values())))
        for f in findings:
            if f.field == "currency" and f.code == "currency_mismatch":
                f.suggestion = {"reason": "Changing the currency would also mean converting every amount. Confirm the invoicing currency against the buyer's order; nothing is changed automatically.",
                                "apply_to": f.suggestion.get("apply_to", [])}
            elif f.field in MONEY_FIELDS and "value" in f.suggestion and len({cur.get(dt) for dt in f.values if dt in cur}) > 1:
                f.suggestion = {"reason": f"The documents are in different currencies ({names}), so amounts are not corrected automatically. Settle the currency first.",
                                "apply_to": f.suggestion.get("apply_to", [])}
    # -- part shipment
    po = by_type.get(CONTRACT)
    ordered = ((po.fields.get("totals") or {}).get("qty") if po else None) or (sum(i.get("qty") or 0 for i in (po.fields.get("items") or [])) if po else 0)
    shipped = {}
    for dt in ("commercial_invoice", "packing_list", "shipping_instructions"):
        d = by_type.get(dt)
        if d:
            q = (d.fields.get("totals") or {}).get("qty") or sum(i.get("qty") or 0 for i in (d.fields.get("items") or []))
            if q:
                shipped[dt] = float(q)
    if not ordered or po.scanned or len(shipped) < 2:  # one document alone below the order may simply be a typing mistake
        return findings
    vals = list(shipped.values())
    agree = max(vals) - min(vals) <= _tolerance("qty", max(vals))
    if not (agree and max(vals) < 0.995 * float(ordered)):
        return findings
    q = vals[0]
    unit = next((i.get("unit") for i in (po.fields.get("items") or []) if i.get("unit")), "") or ""
    keep, extra = [], []
    for f in findings:
        if f.field in QTY_FIELDS and f.code.endswith("_mismatch") and CONTRACT in f.values and f.field != "unit_price":
            continue  # replaced by the part-shipment note and the amount check below
        keep.append(f)
    extra.append(Finding("partial_shipment", "warning", "totals.qty",
                         f"Part shipment: the shipping documents show {fmt(q)} {unit} of the {fmt(float(ordered))} {unit} ordered ({q / float(ordered):.0%}).".replace("  ", " "),
                         values={**{dt: v for dt, v in shipped.items()}, CONTRACT: ordered},
                         suggestion={"reason": "Quantities and amounts are not raised to the ordered figures. Confirm that the order (or letter of credit) allows part shipment, "
                                               "and keep track of what is still to ship."}))
    inv = by_type.get("commercial_invoice")
    for gi, g in enumerate(groups):
        if CONTRACT not in g or "commercial_invoice" not in g:
            continue
        price = g[CONTRACT][1].get("unit_price")
        pos, line = g["commercial_invoice"]
        if price and line.get("qty") and line.get("amount") is not None:
            want = round(line["qty"] * price, 2)
            if not _same(float(line["amount"]), want, "money"):
                extra.append(Finding("item_amount_mismatch", "critical", "amount",
                                     f"Amount for '{line.get('description') or f'item {gi + 1}'}' on the shipped quantity: Commercial Invoice {fmt(line['amount'])}; "
                                     f"{fmt(line['qty'])} × order price {fmt(price)} = {fmt(want)}",
                                     values={"commercial_invoice": line["amount"], "shipped quantity × order price": want}, item_index=gi,
                                     suggestion={"value": want, "reason": "Shipped quantity × the unit price in the buyer's order", "apply_to": [inv.id],
                                                 "item_positions": {str(inv.id): pos}}))
    return keep + extra


def _unit_key(u: Any) -> str:
    return re.sub(r"[^A-Z]", "", str(u or "").upper()).rstrip("S")


def _supplier_quantity(supplier: Doc | None, item_out: dict, group: dict, gi: int) -> list[Finding]:
    """Warn when more of an item is exported than the supplier invoice says was bought. A missing supplier invoice, a line
    that cannot be matched, or a different kind of unit gives no finding."""
    qty = item_out.get("qty")
    if supplier is None or not qty:
        return []
    ref = next(iter(group.values()))[1]
    best, best_score = None, 0.0
    for idx, it in enumerate(supplier.fields.get("items") or []):
        sc = fuzz.token_set_ratio(_canon(ref.get("description"), "text") or "", _canon(it.get("description"), "text") or "")
        if ref.get("hs_code") and it.get("hs_code") and ref["hs_code"][:6] == it["hs_code"][:6]:
            sc += 25
        if sc > best_score:
            best, best_score = (idx, it), sc
    if best is None or best_score < 70 or best[1].get("qty") is None:
        return []
    bought, unit = best[1]["qty"], item_out.get("unit")
    if unit and best[1].get("unit") and _unit_key(unit) != _unit_key(best[1]["unit"]):
        return []
    if qty <= bought + max(0.005 * bought, 0.01):
        return []
    desc = item_out.get("description") or f"item {gi + 1}"
    return [Finding("item_qty_exceeds_supplier", "warning", "qty",
                    f"Exporting more than was bought: '{desc}' is exported as {fmt(qty)} but the Supplier Invoice shows only {fmt(bought)}.",
                    values={**{dt: it.get("qty") for dt, (_, it) in group.items() if it.get("qty") is not None}, SUPPLIER: bought}, item_index=gi,
                    suggestion={"reason": "Check the supplier invoice is complete (other purchase invoices may cover the rest), or correct the exported quantity.",
                                "apply_to": []})]


def score(findings: list[Finding], compliance_actions: int = 0) -> float:
    penalty = Counter(f.severity for f in findings)
    raw = 100 - min(60, 15 * penalty["critical"]) - min(25, 5 * penalty["warning"]) - min(5, penalty["info"]) - min(15, 5 * compliance_actions)
    return float(max(0, min(100, raw)))
