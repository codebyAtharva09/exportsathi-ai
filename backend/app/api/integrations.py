"""Integration endpoints: XportPRO push, inbound webhook and sync history."""
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..integrations import xportpro
from ..models import IntegrationSync, Shipment
from ..services import pipeline

router = APIRouter(prefix="/api/integrations", tags=["integrations"])


@router.get("/xportpro/status")
def xp_status():
    return xportpro.status()


@router.post("/xportpro/push/{sid}")
def xp_push(sid: int, db: Session = Depends(get_db)):
    s = db.get(Shipment, sid)
    if not s:
        raise HTTPException(404, "Shipment not found")
    if not s.documents:
        raise HTTPException(400, "Nothing to send yet: upload and analyse documents first")
    rec = xportpro.send(db, s)
    pipeline.audit(db, sid, "xportpro_push", status=rec.status, ref=rec.external_ref)
    db.commit()
    return {"status": rec.status, "export_order_ref": rec.external_ref, "response": rec.response}


@router.get("/xportpro/history/{sid}")
def xp_history(sid: int, db: Session = Depends(get_db)):
    rows = db.scalars(select(IntegrationSync).where(IntegrationSync.shipment_id == sid, IntegrationSync.system == "xportpro")
                      .order_by(IntegrationSync.created_at.desc())).all()
    return [{"id": r.id, "direction": r.direction, "status": r.status, "ref": r.external_ref, "at": r.created_at, "response": r.response} for r in rows]


@router.post("/xportpro/webhook")
async def xp_webhook(request: Request, db: Session = Depends(get_db)):
    """XportPRO sends an export order with its documents; ExportSathi analyses them and calls back.

    Body: {"export_order_ref": "...", "title": "...", "callback_url": "optional",
           "documents": [{"filename": "invoice.pdf", "base64": "..."} | {"filename": "...", "url": "https://..."}]}
    """
    body = await request.body()
    if not xportpro.verify_signature(body, request.headers.get("x-xportpro-signature")):
        raise HTTPException(401, "Invalid webhook signature")
    data = json.loads(body or b"{}")
    ref = data.get("export_order_ref") or "XP-UNKNOWN"
    s = db.scalar(select(Shipment).where(Shipment.reference == ref)) or Shipment(reference=ref, title=data.get("title") or f"XportPRO order {ref}")
    db.add(s)
    db.flush()
    db.add(IntegrationSync(shipment_id=s.id, direction="inbound", external_ref=ref, status="received",
                           payload={k: v for k, v in data.items() if k != "documents"} | {"document_count": len(data.get("documents") or [])}))
    try:
        files = xportpro.fetch_documents(data.get("documents") or [])
    except Exception as exc:
        raise HTTPException(400, f"Could not fetch documents: {exc}") from exc
    for name, content in files:
        pipeline.process_file(db, s, name, content)
    db.flush()
    pipeline.analyze(db, s)
    rec = xportpro.send(db, s, direction="callback", url=data.get("callback_url"), external_ref=ref)
    pipeline.audit(db, s.id, "xportpro_webhook", documents=len(files), callback=rec.status)
    db.commit()
    return {"shipment_id": s.id, "status": s.status, "readiness": s.readiness_score, "callback": rec.status,
            "workspace": f"/#/shipments/{s.id}"}
