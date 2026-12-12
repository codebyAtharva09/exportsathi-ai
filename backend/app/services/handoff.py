"""System-neutral hand-off of a shipment: one versioned JSON document, also available as an Excel workbook.

Any export, ERP or filing system can consume it. Nothing here is specific to one vendor; an adapter maps this
structure to the target system's own format.
"""
from __future__ import annotations

import io
from typing import Any

from ..models import Shipment
from . import approval

SCHEMA = "exportsathi.shipment/v1"


def build(s: Shipment) -> dict[str, Any]:
    g, a = s.golden_record or {}, s.analysis or {}
    seller, buyer = g.get("seller_details") or {}, g.get("buyer_details") or {}
    inc, comp = a.get("incentives") or {}, a.get("compliance") or {}
    open_issues = [d for d in s.discrepancies if d.status in ("open", "review") and d.severity != "info"]
    return {
        "schema": SCHEMA,
        "shipment_id": s.id,
        "reference": s.reference,
        "status": s.status,
        "readiness_score": s.readiness_score,
        "approval": approval.state(s),
        "exporter": {"name": seller.get("name") or g.get("seller"), "iec": seller.get("iec"), "gstin": seller.get("gstin"), "address": seller.get("address")},
        "buyer": {"name": buyer.get("name") or g.get("buyer"), "address": buyer.get("address"), "country": g.get("destination_country")},
        "terms": {"currency": g.get("currency"), "incoterm": g.get("incoterm"), "payment_terms": g.get("payment_terms"),
                  "port_of_loading": g.get("port_loading"), "port_of_discharge": g.get("port_discharge"), "country_of_final_destination": g.get("destination_country")},
        "references": {"invoice_no": g.get("commercial_invoice_doc_no"), "invoice_date": g.get("commercial_invoice_date"),
                       "buyer_order_no": g.get("purchase_order_doc_no"), "buyer_order_date": g.get("purchase_order_date")},
        "items": [{"line": i + 1, "description": it.get("description"), "hs_code": it.get("hs_code"), "quantity": it.get("qty"), "unit": it.get("unit"),
                   "unit_price": it.get("unit_price"), "amount": it.get("amount"), "net_weight_kg": it.get("net_wt_kg"),
                   "gross_weight_kg": it.get("gross_wt_kg"), "packages": it.get("packages")} for i, it in enumerate(g.get("items") or [])],
        "totals": g.get("totals") or {},
        "source_documents": [{"id": d.id, "filename": d.filename, "type": d.doc_type, "read_by": d.extraction_method} for d in s.documents],
        "open_issues": [{"severity": d.severity, "field": d.field, "message": d.message, "suggested_value": (d.suggestion or {}).get("value")} for d in open_issues],
        "compliance": {"registrations": [r["name"] for r in comp.get("registrations", []) if r.get("severity") == "action"],
                       "required_documents": [d["name"] for d in comp.get("documents", [])]},
        "incentives": {"status": inc.get("status"), "exporter_category": inc.get("exporter_category"), "estimated_total_inr": inc.get("total_benefit_inr"), "note": inc.get("note")},
    }


def _cell(v: Any) -> Any:
    """Plain values only. Text taken from uploaded documents must never be read as a spreadsheet formula."""
    if isinstance(v, (int, float)) or v is None:
        return v
    s = str(v)
    return "'" + s if s[:1] in "=+-@\t\r" else s


def workbook(s: Shipment) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    p = build(s)
    ap = p["approval"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Shipment"
    rows = [("Reference", p["reference"]), ("Status", p["status"]), ("Readiness", p["readiness_score"]),
            ("Approval", f"Approved by {ap['by']} on {ap['at'][:10]}" if ap["status"] == "approved" else "NOT APPROVED - draft data"),
            *[(f"Exporter {k}", v) for k, v in p["exporter"].items()], *[(f"Buyer {k}", v) for k, v in p["buyer"].items()],
            *[(k.replace("_", " ").capitalize(), v) for k, v in {**p["references"], **p["terms"]}.items()],
            *[(f"Total {k.replace('_', ' ')}", v) for k, v in p["totals"].items()]]
    ws.append(["Field", "Value"])
    for k, v in rows:
        ws.append([k, _cell(v)])
    for title, recs in (("Items", p["items"]), ("Open issues", p["open_issues"]), ("Source documents", p["source_documents"])):
        w = wb.create_sheet(title)
        if recs:
            w.append([k.replace("_", " ").capitalize() for k in recs[0]])
            for r in recs:
                w.append([_cell(v) for v in r.values()])
        else:
            w.append(["None"])
    for w in wb.worksheets:
        for c in w[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="18324B")
        for i, col in enumerate(w.columns, 1):
            w.column_dimensions[get_column_letter(i)].width = min(60, max(12, max(len(str(c.value or "")) for c in col) + 2))
        w.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
