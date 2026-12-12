"""Demo endpoints: load the sample shipment in one click (for judges and first-time users)."""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..models import Shipment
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


@router.post("/seed")
def seed(set: str = "basmati", db: Session = Depends(get_db)):
    if set not in DEMO_SETS:
        raise HTTPException(400, f"set must be one of {list(DEMO_SETS)}")
    ref, title, names = DEMO_SETS[set]
    missing = [n for n in names if not (SAMPLES / n).exists()]
    if missing:
        raise HTTPException(500, f"Sample files missing: {missing}. Run scripts/make_samples.py, make_samples_2.py and make_samples_3.py")
    s = Shipment(reference=ref, title=title)
    db.add(s)
    db.flush()
    for name in names:
        pipeline.process_file(db, s, name, (SAMPLES / name).read_bytes())
    db.flush()
    pipeline.analyze(db, s)
    db.commit()
    return {"shipment_id": s.id, "readiness": s.readiness_score, "analysis": s.analysis.get("counts")}
