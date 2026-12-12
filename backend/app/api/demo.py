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
DEMO_SET = ["01_Purchase_Order.pdf", "02_Commercial_Invoice.pdf", "03_Packing_List.xlsx", "04_Shipping_Instructions.eml"]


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
def seed(db: Session = Depends(get_db)):
    missing = [n for n in DEMO_SET if not (SAMPLES / n).exists()]
    if missing:
        raise HTTPException(500, f"Sample files missing: {missing}. Run scripts/make_samples.py")
    s = Shipment(reference="EXP-DEMO-BASMATI", title="Basmati rice · Nhava Sheva → Jebel Ali")
    db.add(s)
    db.flush()
    for name in DEMO_SET:
        pipeline.process_file(db, s, name, (SAMPLES / name).read_bytes())
    db.flush()
    pipeline.analyze(db, s)
    db.commit()
    return {"shipment_id": s.id, "readiness": s.readiness_score, "analysis": s.analysis.get("counts")}
