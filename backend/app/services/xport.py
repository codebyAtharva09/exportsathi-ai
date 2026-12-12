"""Replica of the XportPRO exporter workflow, built by the team for demonstration.

It follows the stage names on XportPRO's public site (Inquiry, Inward PO, Pre-Shipment, Post-Shipment, Realization).
It is not the Softlink product and is not connected to it. A shipment enters Pre-Shipment only when a person has
approved its data; after that the stage is worked out from what has been entered, so it cannot be set by hand.
"""
from __future__ import annotations

from datetime import date

from ..models import ExportJob, Shipment, now
from . import approval, handoff

STAGES = [("inquiry", "Inquiry"), ("inward_po", "Inward PO"), ("pre_shipment", "Pre-Shipment"), ("post_shipment", "Post-Shipment"),
          ("realization", "Realization"), ("closed", "Closed")]
SHIPPING = {"sb_no": "Shipping Bill no.", "sb_date": "Shipping Bill date", "bl_no": "BL / AWB no.", "bl_date": "BL / AWB date"}


def job_no(j: ExportJob) -> str:
    return f"JOB-{j.id:04d}"


def money(j: ExportJob) -> dict:
    d = j.data or {}
    total = (d.get("totals") or {}).get("amount")
    if total is None:
        total = sum(i.get("amount") or 0 for i in d.get("items") or [])
    got = round(sum(r["amount"] for r in j.receipts or []), 2)
    return {"currency": (d.get("terms") or {}).get("currency"), "invoice_value": round(total, 2), "received": got, "balance": round(total - got, 2)}


def stage(s: Shipment) -> str:
    j = s.export_job
    if not j:
        return "inward_po" if s.documents else "inquiry"
    if not all((j.shipping or {}).get(k) for k in SHIPPING):
        return "pre_shipment"
    if not (j.bank or {}).get("sent_date") or not (j.bank or {}).get("due_date"):
        return "post_shipment"
    return "closed" if money(j)["balance"] <= 0 else "realization"


def is_stale(s: Shipment) -> bool:
    """The shipment data changed after the replica received it."""
    return bool(s.export_job) and s.export_job.fingerprint != approval.fingerprint(s)


def next_action(s: Shipment) -> str:
    if is_stale(s):
        return "Data changed since it was sent: approve and send again"
    k = stage(s)
    if k == "inward_po":
        return "Send the approved data to Pre-Shipment" if approval.is_approved(s) else "Check the documents and approve the data"
    return {"inquiry": "Add the buyer's purchase order", "pre_shipment": "Prepare documents, then enter Shipping Bill and BL / AWB",
            "post_shipment": "Send documents to the bank and set the payment due date", "realization": "Record the payment received", "closed": "Nothing left to do"}[k]


def row(s: Shipment) -> dict:
    g, j = s.golden_record or {}, s.export_job
    m = money(j) if j else {"currency": g.get("currency"), "invoice_value": (g.get("totals") or {}).get("amount"), "received": None, "balance": None}
    due = (j.bank or {}).get("due_date") if j else None
    k = stage(s)
    return {"shipment_id": s.id, "job_no": job_no(j) if j else None, "reference": s.reference, "title": s.title, "buyer": s.buyer,
            "destination": s.destination_country, "po_no": g.get("purchase_order_doc_no"), "invoice_no": g.get("commercial_invoice_doc_no"),
            "stage": k, "next_action": next_action(s), "stale": is_stale(s), "due_date": due,
            "overdue": k == "realization" and bool(due) and due < date.today().isoformat(), **m}


def register(shipments: list[Shipment]) -> dict:
    rows = [row(s) for s in shipments]
    owed: dict[str, float] = {}
    for r in rows:
        if r["stage"] in ("post_shipment", "realization"):
            cur = r["currency"] or "?"
            owed[cur] = round(owed.get(cur, 0) + r["balance"], 2)
    return {"stages": [{"key": k, "label": v, "count": sum(r["stage"] == k for r in rows)} for k, v in STAGES], "rows": rows,
            "outstanding": [{"currency": c, "amount": a} for c, a in sorted(owed.items())]}


def receive(s: Shipment) -> ExportJob:
    """Take over the approved data. Sending again replaces the data and keeps what was entered later."""
    j = s.export_job or ExportJob(shipping={}, bank={}, receipts=[])
    j.data, j.fingerprint, j.received_at = handoff.build(s), approval.fingerprint(s), now()
    s.export_job = j
    return j


def found_in_documents(s: Shipment) -> dict:
    """Shipping Bill and transport details read from uploaded files, offered as a starting point; the user saves them."""
    out: dict = {}
    for d in s.documents:
        f = d.fields or {}
        keys = {"shipping_bill": (("sb_no", "doc_no"), ("sb_date", "date_iso")),
                "transport_document": (("bl_no", "doc_no"), ("bl_date", "date_iso"), ("vessel", "vessel"))}.get(d.doc_type, ())
        for mine, theirs in keys:
            if f.get(theirs):
                out[mine] = {"value": f[theirs], "from": d.filename}
    return out


def filled(data: dict) -> int:
    """How many values the job received without anyone typing them here."""
    n = sum(v not in (None, "") for part in ("exporter", "buyer", "terms", "references", "totals") for v in (data.get(part) or {}).values())
    return n + sum(v not in (None, "") for i in data.get("items") or [] for k, v in i.items() if k != "line")


def detail(s: Shipment) -> dict:
    j = s.export_job
    out = {**row(s), "stages": [{"key": k, "label": v} for k, v in STAGES], "approval": approval.state(s), "job": None}
    if j:
        out["job"] = {"data": j.data, "received_at": j.received_at, "values_filled": filled(j.data), "shipping": j.shipping or {}, "bank": j.bank or {},
                      "receipts": j.receipts or [], "found": found_in_documents(s)}
    return out


def date_problem(shipping: dict, bank: dict) -> str | None:
    """Only order-of-events checks. No legal time limits are applied here."""
    today = date.today().isoformat()
    for label, v in (("Shipping Bill date", shipping.get("sb_date")), ("BL / AWB date", shipping.get("bl_date")), ("Date documents were sent", bank.get("sent_date"))):
        if v and v > today:
            return f"{label} is in the future"
    if shipping.get("sb_date") and shipping.get("bl_date") and shipping["bl_date"] < shipping["sb_date"]:
        return "BL / AWB date is before the Shipping Bill date"
    if bank.get("sent_date") and shipping.get("bl_date") and bank["sent_date"] < shipping["bl_date"]:
        return "Documents cannot be sent before the BL / AWB date"
    if bank.get("due_date") and shipping.get("sb_date") and bank["due_date"] < shipping["sb_date"]:
        return "Payment due date is before the Shipping Bill date"
    return None
