"""System-neutral integration API (/api/v1): send documents, read the structured result, download it as a workbook.

No URL fetching and no outbound calls: documents arrive as base64 in the request body only.
"""
from __future__ import annotations

import base64
import binascii
import re

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.db import get_db
from ..models import Shipment
from ..services import handoff, pipeline
from ..services.ingest import check_file

router = APIRouter(prefix="/api/v1", tags=["integration v1"])


class DocumentIn(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    base64: str


class ShipmentIn(BaseModel):
    reference: str = Field(min_length=1, max_length=64)
    title: str = ""
    documents: list[DocumentIn] = Field(default_factory=list, max_length=50)


def _by_reference(db: Session, reference: str) -> Shipment | None:
    return db.scalar(select(Shipment).where(Shipment.reference == reference).order_by(Shipment.id))


@router.post("/shipments")
def send_documents(body: ShipmentIn, db: Session = Depends(get_db)):
    """Create the shipment (or add documents to the one with the same reference), analyse it, return the hand-off payload."""
    limit = get_settings().max_upload_mb * 1024 * 1024
    files: list[tuple[str, bytes]] = []
    for d in body.documents:
        if len(d.base64) > limit * 4 // 3 + 8:
            raise HTTPException(413, f"{d.filename} is larger than {get_settings().max_upload_mb} MB")
        try:
            data = base64.b64decode(d.base64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, f"{d.filename}: base64 is not valid") from None
        if len(data) > limit:
            raise HTTPException(413, f"{d.filename} is larger than {get_settings().max_upload_mb} MB")
        files.append((d.filename, data))
    for name, data in files:  # check the whole batch before anything is stored
        why = check_file(name, data)
        if why:
            raise HTTPException(415, why)
    s = _by_reference(db, body.reference)
    if not s:
        s = Shipment(reference=body.reference, title=body.title or body.reference)
        db.add(s)
        db.flush()
        pipeline.audit(db, s.id, "shipment_created", via="api v1")
    for name, data in files:
        pipeline.process_file(db, s, name, data)
    db.flush()
    pipeline.analyze(db, s)
    db.commit()
    return handoff.build(s)


def _get(db: Session, reference: str) -> Shipment:
    s = _by_reference(db, reference)
    if not s:
        raise HTTPException(404, "Shipment not found")
    return s


@router.get("/shipments/{reference}")
def read_result(reference: str, db: Session = Depends(get_db)):
    return handoff.build(_get(db, reference))


@router.get("/shipments/{reference}/workbook")
def workbook(reference: str, db: Session = Depends(get_db)):
    s = _get(db, reference)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", s.reference)
    return Response(handoff.workbook(s), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{safe}.xlsx"'})
