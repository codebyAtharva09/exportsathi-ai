"""A minimal stand-in for XportPRO, used when XPORTPRO_MODE=sandbox.

It shows exactly what XportPRO would receive: an export order record updated with ExportSathi's verified
data. Clearly labelled as a sandbox; it is not Softlink's product.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..models import IntegrationSync

router = APIRouter(prefix="/xportpro-sandbox", tags=["xportpro sandbox"])


def receive(db: Session, payload: dict) -> dict:
    ref = payload.get("export_order_ref")
    db.add(IntegrationSync(shipment_id=payload.get("exportsathi_shipment_id"), system="xportpro-sandbox", direction="inbound",
                           external_ref=ref or "", status="received", payload=payload))
    return {"accepted": True, "export_order_ref": ref, "xportpro_status": "AI review attached",
            "received_at": datetime.now(timezone.utc).isoformat(), "system": "XportPRO sandbox"}


@router.post("/api/ai/exportsathi/results")
def results(payload: dict, db: Session = Depends(get_db)):
    out = receive(db, payload)
    db.commit()
    return out


@router.get("/export-orders")
def export_orders(db: Session = Depends(get_db)):
    """What the XportPRO side holds: the latest AI review per export order."""
    rows = db.scalars(select(IntegrationSync).where(IntegrationSync.system == "xportpro-sandbox").order_by(IntegrationSync.created_at.desc())).all()
    seen, out = set(), []
    for r in rows:
        if r.external_ref in seen:
            continue
        seen.add(r.external_ref)
        p = r.payload
        out.append({"export_order_ref": r.external_ref, "received_at": r.created_at, "status": p.get("status"),
                    "readiness": p.get("readiness_score"), "buyer": (p.get("buyer") or {}).get("name"),
                    "invoice_value": (p.get("totals") or {}).get("amount"), "currency": (p.get("terms") or {}).get("currency"),
                    "open_issues": (p.get("discrepancies") or {}).get("open"), "incentives_inr": (p.get("incentives") or {}).get("estimated_total_inr")})
    return out
