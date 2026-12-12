"""Demo endpoints: load the sample shipment in one click (for judges and first-time users)."""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..models import AuditLog, Shipment
from ..services import pipeline

router = APIRouter(prefix="/api/demo", tags=["demo"])
SAMPLES = Path(__file__).resolve().parents[2] / "sample_docs"
DEMO_SETS = {
    "basmati": ("EXP-DEMO-BASMATI", "Basmati rice · Nhava Sheva → Jebel Ali",
                ["01_Purchase_Order.pdf", "02_Commercial_Invoice.pdf", "03_Packing_List.xlsx", "04_Shipping_Instructions.eml"]),
    "apparel": ("EXP-DEMO-APPAREL", "Cotton T-shirts · Chennai → London Gateway",
                ["11_Buyer_PO.xlsx", "12_Invoice_grid.pdf", "13_Packing_List_scan.png", "14_Booking_Confirmation.eml"]),
    "spices": ("EXP-DEMO-SPICES", "Cumin seeds · Mundra → Hamburg (all eight documents)",
               ["21_Purchase_Order.pdf", "22_Proforma_Invoice.pdf", "23_Supplier_Invoice.pdf", "24_Commercial_Invoice.pdf", "25_Packing_List.xlsx",
                "26_Shipping_Instructions.eml", "27_Shipping_Bill.pdf", "28_Bill_of_Lading.pdf"]),
    "credit": ("EXP-DEMO-CREDIT", "Basmati rice · Nhava Sheva → Jebel Ali (paid by letter of credit)",
               ["31_Purchase_Order.pdf", "32_Letter_of_Credit_MT700.pdf", "33_Commercial_Invoice.pdf", "34_Packing_List.xlsx", "35_Shipping_Instructions.eml"]),
}


@router.get("/samples")
def samples():
    return [{"name": p.name, "size": p.stat().st_size} for p in sorted(SAMPLES.glob("*")) if p.is_file()]


@router.get("/samples/{name}")
def sample_file(name: str):
    p = SAMPLES / name
    if p.parent != SAMPLES or not p.is_file():
        raise HTTPException(404, "Sample not found")
    return FileResponse(p, filename=name)


def _untouched(db: Session, sid: int) -> bool:
    """True when nothing has happened to the shipment since it was loaded."""
    loaded = ("document_processed", "shipment_analyzed")
    return not db.scalar(select(AuditLog.id).where(AuditLog.shipment_id == sid, AuditLog.action.not_in(loaded)).limit(1))


@router.post("/seed")
def seed(set: str = "basmati", db: Session = Depends(get_db)):
    if set not in DEMO_SETS:
        raise HTTPException(400, f"set must be one of {list(DEMO_SETS)}")
    ref, title, names = DEMO_SETS[set]
    missing = [n for n in names if not (SAMPLES / n).exists()]
    if missing:
        raise HTTPException(500, f"Sample files missing: {missing}. Run scripts/make_samples.py, make_samples_2.py, make_samples_3.py and make_samples_4.py")
    previous = db.scalars(select(Shipment).where(Shipment.reference.like(f"{ref}%")).order_by(Shipment.id.desc())).all()
    if previous and _untouched(db, previous[0].id):  # loading a sample twice should not fill the list with copies
        s = previous[0]
        pipeline.analyze(db, s)  # it may have been stored by an older version of the rules
        db.commit()
        return {"shipment_id": s.id, "readiness": s.readiness_score, "analysis": s.analysis.get("counts")}
    if previous:
        ref = f"{ref}-{len(previous) + 1}"
    s = Shipment(reference=ref, title=title)
    db.add(s)
    db.flush()
    for name in names:
        pipeline.process_file(db, s, name, (SAMPLES / name).read_bytes())
    db.flush()
    pipeline.analyze(db, s)
    db.commit()
    return {"shipment_id": s.id, "readiness": s.readiness_score, "analysis": s.analysis.get("counts")}
