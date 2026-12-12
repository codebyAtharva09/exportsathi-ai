"""XportPRO replica endpoints. Demonstration only: our own copy of the public workflow, no connection to the real product."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..models import ExportJob, Shipment, now
from ..services import approval, docgen, pipeline, xport

router = APIRouter(prefix="/api/xport", tags=["xportpro replica"])


class ShippingIn(BaseModel):
    sb_no: str = Field(min_length=1, max_length=64)
    sb_date: date
    bl_no: str = Field(min_length=1, max_length=64)
    bl_date: date
    vessel: str = Field(default="", max_length=128)

    @field_validator("sb_no", "bl_no", "vessel")
    @classmethod
    def _strip(cls, v: str, info):
        v = v.strip()
        if not v and info.field_name != "vessel":
            raise ValueError("is empty")
        return v


class BankIn(BaseModel):
    sent_date: date
    due_date: date


class ReceiptIn(BaseModel):
    date: date
    amount: float = Field(gt=0, allow_inf_nan=False)
    reference: str = Field(default="", max_length=128)


def _shipment(db: Session, sid: int) -> Shipment:
    s = db.get(Shipment, sid)
    if not s:
        raise HTTPException(404, "Shipment not found")
    return s


def _job(s: Shipment, editing: bool = True) -> ExportJob:
    if not s.export_job:
        raise HTTPException(409, "Send the approved data to Pre-Shipment first")
    if editing and xport.is_stale(s):
        raise HTTPException(409, "The shipment data changed after it was sent. Approve it and send it again first.")
    return s.export_job


def _done(db: Session, s: Shipment, action: str, **detail) -> dict:
    pipeline.audit(db, s.id, action, **detail)
    db.commit()
    return xport.detail(s)


@router.get("/register")
def register(db: Session = Depends(get_db)):
    return xport.register(list(db.scalars(select(Shipment).order_by(Shipment.updated_at.desc()))))


@router.get("/jobs/{sid}")
def read_job(sid: int, db: Session = Depends(get_db)):
    return xport.detail(_shipment(db, sid))


@router.post("/jobs/{sid}")
def send(sid: int, db: Session = Depends(get_db)):
    """Move approved shipment data into Pre-Shipment. Refused while the data is not approved."""
    s = _shipment(db, sid)
    if not approval.is_approved(s):
        raise HTTPException(409, "Only approved data can be sent. Approve the shipment data first.")
    j = xport.receive(s)
    db.flush()
    return _done(db, s, "sent_to_xport_replica", job=xport.job_no(j))


@router.put("/jobs/{sid}/shipping")
def shipping(sid: int, body: ShippingIn, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    j = _job(s)
    new = body.model_dump(mode="json")
    why = xport.date_problem(new, j.bank or {})
    if why:
        raise HTTPException(422, why)
    j.shipping = new
    return _done(db, s, "shipping_details_saved", shipping_bill=body.sb_no, transport_document=body.bl_no)


@router.put("/jobs/{sid}/bank")
def bank(sid: int, body: BankIn, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    j = _job(s)
    if xport.stage(s) == "pre_shipment":
        raise HTTPException(409, "Enter the Shipping Bill and BL / AWB details first")
    new = body.model_dump(mode="json")
    why = xport.date_problem(j.shipping or {}, new)
    if why:
        raise HTTPException(422, why)
    j.bank = new
    return _done(db, s, "bank_documents_sent", sent=new["sent_date"], payment_due=new["due_date"])


@router.post("/jobs/{sid}/receipts")
def add_receipt(sid: int, body: ReceiptIn, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    j = _job(s)
    if xport.stage(s) not in ("realization", "closed"):
        raise HTTPException(409, "Complete Post-Shipment first")
    if body.date > date.today():
        raise HTTPException(422, "Receipt date is in the future")
    amount, left = round(body.amount, 2), xport.money(j)["balance"]
    if amount < 0.01:
        raise HTTPException(422, "Amount is too small")
    if amount > left:
        raise HTTPException(422, f"Amount is more than the balance of {left:,.2f}")
    j.receipts = [*(j.receipts or []), {"id": int(now().timestamp() * 1000), "date": body.date.isoformat(), "amount": amount, "reference": body.reference.strip()}]
    return _done(db, s, "payment_recorded", amount=amount, date=body.date.isoformat())


@router.delete("/jobs/{sid}/receipts/{rid}")
def remove_receipt(sid: int, rid: int, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    j = _job(s, editing=False)
    gone = next((r for r in j.receipts or [] if r["id"] == rid), None)
    if not gone:
        raise HTTPException(404, "Receipt not found")
    j.receipts = [r for r in j.receipts if r["id"] != rid]
    return _done(db, s, "payment_removed", amount=gone["amount"])


@router.get("/jobs/{sid}/shipment-advice.pdf")
def shipment_advice(sid: int, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    j = _job(s)
    if xport.stage(s) == "pre_shipment":
        raise HTTPException(409, "Enter the Shipping Bill and BL / AWB details first")
    appr = s.approval if approval.is_approved(s) else None
    pdf = docgen.generate_pdf("shipment_advice", {**s.golden_record, "transport": j.shipping}, s.reference, appr)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="shipment_advice_{xport.job_no(j)}.pdf"'})
