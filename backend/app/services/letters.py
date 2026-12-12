"""A plain, polite e-mail draft asking the author of a document to correct it, built from the findings by code.

It names no person and invents nothing: every line comes from a finding (open) or from a correction already applied to the
document. The app never sends it; the user copies it.
"""
from __future__ import annotations

import re

from ..models import Document, Shipment
from .extractor import DOC_LABELS
from .reconcile import DECLARED, FIELD_LABELS, fmt

TO_ROLE = {"purchase_order": "Buyer (purchasing contact)", "commercial_invoice": "Invoicing / accounts team", "packing_list": "Packing and dispatch team",
           "shipping_instructions": "Freight forwarder or CHA", "proforma_invoice": "Sales / invoicing team",
           "supplier_invoice": "Supplier (accounts team)", "shipping_bill": "Customs broker (CHA)", "transport_document": "Shipping line, airline or freight forwarder",
           "letter_of_credit": "Buyer (who asks the issuing bank)"}
PATH_LABELS = {"totals.amount": "Total amount", "totals.qty": "Total quantity", "totals.net_wt_kg": "Total net weight (kg)",
               "totals.gross_wt_kg": "Total gross weight (kg)", "totals.packages": "Total packages"}


def _label(path: str) -> str:
    if path in PATH_LABELS:
        return PATH_LABELS[path]
    parts = path.split(".")
    if parts[0] == "items" and len(parts) == 3:
        return f"Line {int(parts[1]) + 1}: {FIELD_LABELS.get(parts[2], parts[2])}"
    return FIELD_LABELS.get(path, path.replace("_", " ").capitalize())


def _show(v) -> str:
    return "(blank)" if v in (None, "") else fmt(v) if isinstance(v, (int, float)) else str(v)


def items(s: Shipment, doc: Document) -> list[dict]:
    """[{field, on_document, correct, agree, status}] for one document: open findings that target it, then corrections already applied."""
    g = s.golden_record or {}
    out = []
    for d in s.discrepancies:
        sug = d.suggestion or {}
        if d.status != "open" or doc.id not in sug.get("apply_to", []) or d.code in {"missing_document"}:
            continue
        if d.code.startswith("lc_"):
            out.append({"field": "Letter of credit", "on_document": _show((d.values or {}).get(doc.doc_type)), "correct": None, "agree": [], "status": "open",
                        "basis": f"{d.message.removeprefix('Letter of credit: ').rstrip('.')}. {sug.get('reason') or ''}".rstrip(". ")})
            continue
        name = PATH_LABELS.get(d.field) or FIELD_LABELS.get(d.field, d.field)
        gi = g.get("items") or []
        if d.item_index is not None and d.item_index < len(gi) and gi[d.item_index].get("description"):
            name = f"{name} for '{gi[d.item_index]['description']}'"
        mine = (d.values or {}).get(doc.doc_type)
        correct = _show(sug["value"]) if "value" in sug else None
        agree = [DOC_LABELS.get(dt, dt) for dt, v in (d.values or {}).items() if dt not in {doc.doc_type, DECLARED, "replaced_by", "declared"} and "value" in sug and str(v) == str(sug["value"])]
        if d.code == "item_missing":
            name, mine, correct = "Line item", "missing", None
        out.append({"field": name, "on_document": _show(mine) if d.code != "item_missing" else mine, "correct": correct, "agree": agree, "status": "open",
                    "basis": "" if correct else (d.message if d.code == "item_missing" else sug.get("reason") or "please check it against the other documents").rstrip(". ")})
    for c in (doc.fields or {}).get("_corrections") or []:
        out.append({"field": _label(c["path"]), "on_document": _show(c.get("from")), "correct": _show(c.get("to")), "agree": [], "status": "applied",
                    "basis": c.get("reason") or ""})
    return out


def _amendment(s: Shipment, doc: Document) -> dict | None:
    """Only the applicant (the buyer) can have a credit changed, so the request goes to the buyer, not to the bank."""
    rows = [d for d in s.discrepancies if d.status in ("open", "review") and doc.id in ((d.suggestion or {}).get("apply_to") or [])]
    if not rows:
        return None
    no, f = (doc.fields or {}).get("doc_no") or "(number not read)", doc.fields or {}
    strip = lambda d: re.sub(r" \((?:UCP|credit field)[^()]*(?:\([^()]*\)[^()]*)*\)\.$", "", d.message.removeprefix("Letter of credit: ")).rstrip(".")  # noqa: E731
    lines = [f"{i}. {strip(d)[:1].upper()}{strip(d)[1:]}.\n   Please {(d.suggestion or {}).get('request') or 'bring the credit in line with your order on this point'}." for i, d in enumerate(rows, 1)]
    body = (f"Hello,\n\nThank you for documentary credit no. {no}" + (f" dated {f['date']}" if f.get("date") else "") + ". We checked it against your order before shipping and found "
            f"{len(rows)} point{'s' if len(rows) != 1 else ''} that would lead the bank to refuse the documents:\n\n" + "\n".join(lines) +
            "\n\nCould you please ask your bank to issue an amendment? We will ship after we receive it, because the credit cannot be put right once the goods are on board.\n\nThank you.\n")
    return {"to_role": TO_ROLE["letter_of_credit"], "subject": f"Amendment request: documentary credit {no} (shipment {s.reference})", "body": body,
            "items": len(rows), "note": "Draft to copy. LogiSEAL does not send e-mail."}


def draft(s: Shipment, doc: Document) -> dict | None:
    if doc.doc_type == "letter_of_credit":
        return _amendment(s, doc)
    rows = items(s, doc)
    if not rows:
        return None
    label, no = DOC_LABELS.get(doc.doc_type, doc.doc_type), (doc.fields or {}).get("doc_no")
    ref = f"{label} {no}" if no else label
    lines = [(f"{i}. {r['field']}: the document shows {r['on_document']}; the correct value is {r['correct']}." if r["correct"] is not None
              else f"{i}. {r['field']}: the document shows {r['on_document']}. {r['basis']}.")
             + (f" Agreed by: {', '.join(r['agree'])}." if r["agree"] else (f" Basis: {r['basis']}." if r["correct"] is not None and r.get("basis") else ""))
             + (" (already corrected in our copy; please correct the original)" if r["status"] == "applied" else "")
             for i, r in enumerate(rows, 1)]
    body = (f"Hello,\n\nWhile checking shipment {s.reference} we compared the {ref} with the other documents and found "
            f"{len(rows)} point{'s' if len(rows) != 1 else ''} to correct:\n\n" + "\n".join(lines) +
            "\n\nCould you please review these and send a corrected copy at your earliest convenience? "
            "Please tell us if any of the values above is right and the other documents need to change instead.\n\nThank you.\n")
    return {"to_role": TO_ROLE.get(doc.doc_type, "Document owner"), "subject": f"Correction request: {ref} (shipment {s.reference})", "body": body,
            "items": len(rows), "note": "Draft to copy. LogiSEAL does not send e-mail."}
