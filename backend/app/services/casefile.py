"""Which of the uploaded files stand for the shipment, and checks on the set of files as a whole.

Reconciliation compares one document of each type. When a type was uploaded more than once (an amended order, a second
invoice) this module decides which one is used and always says so: a file must never be left out silently.
"""
from __future__ import annotations

import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Document, Shipment
from .extractor import DOC_LABELS, to_date
from .reconcile import Finding

_REV = re.compile(r"\b(?:amendment|amended|amd|revision|revised|rev)\b\.?\s*(?:no\.?|number|#|:)?\s*[:\-]?\s*(\d{1,2})?\b", re.I)
_REV_TAIL = re.compile(r"[\s/\-_]*(?:rev|amd|amendment|r|a)\.?\s*\d{1,2}$", re.I)
INVOICE_CUM_PL = re.compile(r"invoice\s*(?:cum|and|&|/|-)\s*packing\s*list", re.I)  # the spaces are often lost on a scan


def _base_no(d: Document) -> str:
    return re.sub(r"[^A-Z0-9]", "", _REV_TAIL.sub("", str((d.fields or {}).get("doc_no") or "").upper()))


def _revision(d: Document) -> int:
    m = _REV.search((d.text or "")[:1500]) or re.search(r"[\s/\-_](?:rev|amd)\.?\s*(\d{1,2})$", str((d.fields or {}).get("doc_no") or ""), re.I)
    return int(m.group(1) or 1) if m else 0


def _facts(d: Document) -> str:
    """The commercial content, to tell a second copy from a different version."""
    f = d.fields or {}
    items = [[i.get(k) for k in ("hs_code", "qty", "unit_price", "amount", "packages")] for i in f.get("items") or []]
    return json.dumps([items, (f.get("totals") or {}).get("amount"), f.get("incoterm"), f.get("currency"), f.get("credit"), f.get("hs_codes") if f.get("credit") else None], default=str)


def covers(docs) -> set[str]:
    """Document types on file. An 'invoice cum packing list' counts as both (Foreign Trade Policy 2023, para 2.06)."""
    out = {d.doc_type for d in docs}
    if any(d.doc_type in ("commercial_invoice", "packing_list") and INVOICE_CUM_PL.search((d.text or "")[:600]) for d in docs):
        out |= {"commercial_invoice", "packing_list"}
    return out


def choose(docs: list[Document]) -> tuple[dict[str, Document], list[Finding]]:
    by_type: dict[str, list[Document]] = {}
    for d in docs:
        by_type.setdefault(d.doc_type, []).append(d)
    chosen, out = {}, []
    for kind, group in by_type.items():
        files = [d for d in group if d.source_format != "email"] or group  # an e-mail body gives way to its attachment
        label = DOC_LABELS.get(kind, kind).lower()
        best = min(files, key=lambda d: (-sum(not k.startswith("_") for k in d.fields or {}), -d.id))  # the fullest copy; the latest one when equal
        if len(files) > 1 and len({_facts(d) for d in files}) > 1:
            numbers = {_base_no(d) for d in files if _base_no(d)}
            if len(numbers) <= 1 or (kind in ("purchase_order", "proforma_invoice") and any(_revision(d) for d in files)):
                key = {d.id: (_revision(d), (to_date(d.fields.get("date")) or to_date("01-01-1990"))) for d in files}
                best = max(files, key=lambda d: (key[d.id], d.id))
                for d in files:
                    if d.id == best.id:
                        continue
                    clear = key[d.id] != key[best.id]
                    out.append(Finding("older_version" if clear else "version_unclear", "warning" if clear else "critical", "documents",
                                       f"Two versions of the {label}: '{best.filename}' is used because it is the later one, and '{d.filename}' is not compared." if clear else
                                       f"Two versions of the {label} have different contents and nothing shows which is newer. '{best.filename}' is used because it was uploaded last; '{d.filename}' is not compared.",
                                       item_index=d.id, suggestion={"reason": "Remove the version that no longer applies in the Documents step, or ignore this if the right one is used."}))
            else:
                best = min(files, key=lambda d: d.id)
                qty = [((d.fields or {}).get("totals") or {}).get("qty") for d in files]
                total = f" Together they cover a quantity of {sum(qty):,.10g}." if all(isinstance(q, (int, float)) for q in qty) else ""
                names = "; ".join(f"{d.fields.get('doc_no') or d.filename}" for d in files)
                out.append(Finding("several_documents", "critical", "documents",
                                   f"{len(files)} different {label}s are on this shipment ({names}). Only '{best.filename}' is compared with the other documents.{total}",
                                   item_index=best.id, suggestion={"reason": "Keep one per shipment: start a separate shipment for the others, or remove the file that does not belong."}))
        chosen[kind] = best
    return chosen, out


def checks(db: Session, shipment: Shipment, docs: list[Document], chosen: dict[str, Document]) -> list[Finding]:
    out: list[Finding] = []
    inv = chosen.get("commercial_invoice")
    # order of dates
    orders = [x for d in docs if d.doc_type == "purchase_order" and (x := to_date((d.fields or {}).get("date")))]
    when = to_date(inv.fields.get("date")) if inv else None
    if when and orders and when < min(orders):
        out.append(Finding("invoice_before_order", "warning", "date",
                           f"The commercial invoice is dated {when:%d-%m-%Y}, before the purchase order ({min(orders):%d-%m-%Y}).",
                           item_index=inv.id, suggestion={"reason": "Check which date is wrong, or whether the invoice belongs to an earlier order."}))
    # payment details: a changed account is a common payment-fraud pattern, so no value is ever suggested
    for key, name in (("bank_account", "Bank account number"), ("swift", "SWIFT code")):
        vals = {k: d.fields[key] for k, d in chosen.items() if k in ("proforma_invoice", "commercial_invoice") and (d.fields or {}).get(key)}
        if len(set(vals.values())) > 1:
            out.append(Finding("bank_details_mismatch", "critical", key,
                               f"{name} differs: " + "; ".join(f"{DOC_LABELS[k]} {v}" for k, v in vals.items()) + ". Confirm it with the exporter by phone before anyone pays.",
                               values=vals, suggestion={"reason": "A changed bank account can be a payment fraud. LogiSEAL never picks one for you."}))
    # the same invoice number on another shipment
    no = _base_no(inv) if inv else ""
    if no and not shipment.reference.startswith("EXP-DEMO"):
        for d in db.scalars(select(Document).where(Document.doc_type == "commercial_invoice", Document.shipment_id != shipment.id)).all():
            if _base_no(d) == no and not d.shipment.reference.startswith("EXP-DEMO"):
                out.append(Finding("invoice_number_reused", "info", "doc_no",
                                   f"Invoice number {inv.fields['doc_no']} is also on shipment {d.shipment.reference}.", item_index=inv.id,
                                   suggestion={"reason": "Fine if it is the same shipment entered twice; otherwise one invoice number is wrong."}))
                break
    return out
