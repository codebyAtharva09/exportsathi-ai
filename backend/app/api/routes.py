"""REST API for ExportSathi AI (documented at /docs)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.db import get_db, is_sqlite
from ..models import AuditLog, Discrepancy, Document, Shipment
from ..schemas import (ActionToggle, DiscrepancyAction, ExporterCategory, DocumentOut, FieldsUpdate, HsConfirm, IntakeText, IntakeUpdate, ShipmentCreate,
                       ShipmentDetail, ShipmentOut)
from ..services import docgen, evidence, extractor, intake, knowledge, llm, pipeline, rag

router = APIRouter(prefix="/api")


def _shipment(db: Session, sid: int) -> Shipment:
    s = db.get(Shipment, sid)
    if not s:
        raise HTTPException(404, "Shipment not found")
    return s


def _summary(s: Shipment) -> dict:
    return {**{c: getattr(s, c) for c in ShipmentOut.model_fields if hasattr(s, c)},
            "document_count": len(s.documents), "open_issues": sum(1 for d in s.discrepancies if d.status == "open" and d.severity != "info")}


# ------------------------------------------------------------------ system
@router.get("/health", tags=["system"])
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    s = get_settings()
    return {"status": "ok", "app": s.app_name, "llm": s.llm_provider if llm.enabled() else "off (rules + OCR only)",
            "ocr": s.ocr_enabled, "rule_version": knowledge.rules()["version"], "time": datetime.utcnow().isoformat() + "Z"}


@router.get("/stats", tags=["system"])
def stats(db: Session = Depends(get_db)):
    ships = db.scalars(select(Shipment)).all()
    discs = db.scalars(select(Discrepancy).where(Discrepancy.status == "open")).all()
    resolved = db.scalar(select(func.count(AuditLog.id)).where(AuditLog.action == "suggestion_applied")) or 0
    return {"shipments": len(ships), "documents": db.scalar(select(func.count(Document.id))) or 0,
            "verified": sum(1 for s in ships if s.status == "verified"),
            "avg_readiness": round(sum(s.readiness_score for s in ships) / len(ships), 1) if ships else 0,
            "issues_caught": len([d for d in discs if d.severity != "info"]) + resolved,
            "issues_resolved": resolved,
            "incentives_surfaced_inr": sum(((s.analysis or {}).get("incentives") or {}).get("total_benefit_inr") or 0 for s in ships)}


# ------------------------------------------------------------------ shipments
@router.post("/shipments", response_model=ShipmentOut, tags=["shipments"])
def create_shipment(body: ShipmentCreate, db: Session = Depends(get_db)):
    count = (db.scalar(select(func.count(Shipment.id))) or 0) + 1
    s = Shipment(reference=body.reference or f"EXP-{datetime.now():%y%m}-{count:04d}", title=body.title)
    db.add(s)
    db.flush()
    pipeline.audit(db, s.id, "shipment_created")
    db.commit()
    return _summary(s)


@router.get("/shipments", response_model=list[ShipmentOut], tags=["shipments"])
def list_shipments(db: Session = Depends(get_db)):
    return [_summary(s) for s in db.scalars(select(Shipment).order_by(Shipment.updated_at.desc())).all()]


@router.get("/shipments/{sid}", response_model=ShipmentDetail, tags=["shipments"])
def get_shipment(sid: int, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    return {**_summary(s), "intake": s.intake, "hs_recommendation": s.hs_recommendation, "confirmed_hs": s.confirmed_hs,
            "golden_record": s.golden_record, "analysis": s.analysis,
            "documents": s.documents, "discrepancies": sorted(s.discrepancies, key=lambda d: ["critical", "warning", "info"].index(d.severity))}


@router.delete("/shipments/{sid}", tags=["shipments"])
def delete_shipment(sid: int, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    for d in s.documents:
        Path(d.stored_path).unlink(missing_ok=True)
        if is_sqlite:
            db.execute(text("DELETE FROM doc_fts WHERE doc_id=:i"), {"i": d.id})
    db.delete(s)
    db.commit()
    return {"deleted": sid}


@router.post("/shipments/{sid}/documents", response_model=list[DocumentOut], tags=["documents"])
async def upload_documents(sid: int, files: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    limit = get_settings().max_upload_mb * 1024 * 1024
    out: list[Document] = []
    for f in files:
        data = await f.read()
        if len(data) > limit:
            raise HTTPException(413, f"{f.filename} is larger than {get_settings().max_upload_mb} MB")
        out += pipeline.process_file(db, s, f.filename or "upload", data, f.content_type or "")
    db.commit()
    pipeline.analyze(db, s)
    db.commit()
    return out


@router.post("/shipments/{sid}/analyze", tags=["analysis"])
def analyze(sid: int, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    result = pipeline.analyze(db, s)
    db.commit()
    return result


@router.post("/shipments/{sid}/discrepancies/{did}", tags=["analysis"])
def act_on_discrepancy(sid: int, did: int, body: DiscrepancyAction, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    d = db.get(Discrepancy, did)
    if not d or d.shipment_id != sid:
        raise HTTPException(404, "Discrepancy not found")
    changed = []
    if body.action == "apply":
        changed = pipeline.apply_suggestion(db, s, d)
        db.flush()
        pipeline.analyze(db, s)
    else:
        d.status = "ignored" if body.action == "ignore" else "open"
        pipeline.audit(db, sid, f"discrepancy_{body.action}", code=d.code)
    db.commit()
    return {"changed_documents": changed, "readiness": s.readiness_score}


@router.post("/shipments/{sid}/fix-all", tags=["analysis"])
def fix_all(sid: int, db: Session = Depends(get_db)):
    """Apply every open suggestion that has a concrete value (one-click clean-up)."""
    s = _shipment(db, sid)
    applied = 0
    for _ in range(3):  # re-analysis can surface follow-on fixes (e.g. totals after a qty fix)
        todo = [d for d in s.discrepancies if d.status == "open" and "value" in (d.suggestion or {})]
        if not todo:
            break
        for d in todo:
            pipeline.apply_suggestion(db, s, d)
            applied += 1
        db.flush()
        pipeline.analyze(db, s)
    db.commit()
    return {"applied": applied, "readiness": s.readiness_score, "status": s.status}


@router.get("/shipments/{sid}/audit", tags=["shipments"])
def audit_trail(sid: int, db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).where(AuditLog.shipment_id == sid).order_by(AuditLog.created_at.desc())).all()
    return [{"action": r.action, "detail": r.detail, "at": r.created_at} for r in rows]


@router.get("/shipments/{sid}/generate/{kind}", tags=["generation"])
def generate(sid: int, kind: str, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    if not s.golden_record:
        raise HTTPException(400, "Upload and analyse documents first")
    if kind == "shipping_bill_json":
        return docgen.shipping_bill_json(s.golden_record, (s.analysis or {}).get("incentives"))
    if kind not in docgen.TITLES:
        raise HTTPException(400, f"kind must be one of {list(docgen.TITLES)} or shipping_bill_json")
    pdf = docgen.generate_pdf(kind, s.golden_record, s.reference)
    pipeline.audit(db, sid, "document_generated", kind=kind)
    db.commit()
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{s.reference}_{kind}.pdf"'})


# ------------------------------------------------------------------ documents
@router.get("/documents/{did}", response_model=DocumentOut, tags=["documents"])
def get_document(did: int, db: Session = Depends(get_db)):
    d = db.get(Document, did)
    if not d:
        raise HTTPException(404, "Document not found")
    return d


@router.get("/documents/{did}/file", tags=["documents"])
def document_file(did: int, db: Session = Depends(get_db)):
    d = db.get(Document, did)
    if not d or not Path(d.stored_path).exists():
        raise HTTPException(404, "File not found")
    return FileResponse(d.stored_path, filename=d.filename)


@router.get("/documents/{did}/text", tags=["documents"])
def document_text(did: int, db: Session = Depends(get_db)):
    d = db.get(Document, did)
    if not d:
        raise HTTPException(404, "Document not found")
    return {"text": d.text}


@router.patch("/documents/{did}", response_model=DocumentOut, tags=["documents"])
def update_document(did: int, body: FieldsUpdate, db: Session = Depends(get_db)):
    d = db.get(Document, did)
    if not d:
        raise HTTPException(404, "Document not found")
    d.fields = {**(d.fields or {}), **body.fields}
    if body.doc_type:
        d.doc_type = body.doc_type
    pipeline.audit(db, d.shipment_id, "document_edited", document_id=did, keys=list(body.fields))
    db.flush()
    pipeline.analyze(db, d.shipment)
    db.commit()
    return d


# ------------------------------------------------------------------ knowledge
@router.get("/hs/search", tags=["knowledge"])
def hs_search(q: str = Query(..., min_length=2), limit: int = 5):
    return knowledge.hs_search(q, limit)


@router.get("/compliance", tags=["knowledge"])
def compliance(hs: str = Query(...), destination: str | None = None):
    return knowledge.compliance_plan([c.strip() for c in hs.split(",")], destination)


@router.get("/doc-types", tags=["knowledge"])
def doc_types():
    return extractor.DOC_LABELS


# ------------------------------------------------------------------ repository search
@router.get("/search", tags=["repository"])
def search(q: str = Query("", description="Full-text query"), doc_type: str | None = None, db: Session = Depends(get_db)):
    if is_sqlite and q.strip():
        terms = " ".join(f'"{t}"*' for t in q.replace('"', " ").split() if t)
        rows = db.execute(text("SELECT doc_id, shipment_id, filename, doc_type, buyer, hs_codes, "
                               "snippet(doc_fts, 7, '[', ']', ' … ', 12) AS snip FROM doc_fts WHERE doc_fts MATCH :q "
                               + ("AND doc_type = :t " if doc_type else "") + "ORDER BY rank LIMIT 50"),
                          {"q": terms, "t": doc_type}).mappings().all()
        return [dict(r) for r in rows]
    stmt = select(Document).order_by(Document.created_at.desc()).limit(50)
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    if q.strip():
        stmt = stmt.where(Document.text.ilike(f"%{q}%"))
    return [{"doc_id": d.id, "shipment_id": d.shipment_id, "filename": d.filename, "doc_type": d.doc_type,
             "buyer": (d.fields.get("buyer") or {}).get("name"), "hs_codes": " ".join(d.fields.get("hs_codes") or []), "snip": d.text[:160]}
            for d in db.scalars(stmt).all()]


@router.get("/shipments/{sid}/similar", tags=["repository"])
def similar(sid: int, db: Session = Depends(get_db)):
    """Past shipments with the same buyer or HS codes (historical reference)."""
    s = _shipment(db, sid)
    hs = {i.get("hs_code") for i in (s.golden_record or {}).get("items", []) if i.get("hs_code")}
    out = []
    for o in db.scalars(select(Shipment).where(Shipment.id != sid)).all():
        ohs = {i.get("hs_code") for i in (o.golden_record or {}).get("items", []) if i.get("hs_code")}
        reasons = (["same buyer"] if s.buyer and o.buyer and s.buyer.lower() == o.buyer.lower() else []) + \
                  ([f"same HS {', '.join(sorted(hs & ohs))}"] if hs & ohs else [])
        if reasons:
            out.append({**_summary(o), "reasons": reasons})
    return out


# ------------------------------------------------------------------ intake (natural-language shipment) and HS confirmation
@router.post("/intake/parse", tags=["intake"])
def intake_parse(body: IntakeText):
    """Preview: structured fields, missing information, clarifying questions and HS candidates. Nothing is saved."""
    return intake.parse(body.text)


@router.post("/shipments/from-intake", response_model=ShipmentDetail, tags=["intake"])
def shipment_from_intake(body: IntakeText, db: Session = Depends(get_db)):
    parsed = intake.parse(body.text)
    f = parsed["fields"]
    count = (db.scalar(select(func.count(Shipment.id))) or 0) + 1
    title = body.title or (f"{f.get('product', 'Shipment')} → {f['destination_country']}" if f.get("destination_country") else f.get("product")) or "New shipment"
    s = Shipment(reference=f"EXP-{datetime.now():%y%m}-{count:04d}", title=title[:250], destination_country=f.get("destination_country") or "",
                 intake={"raw_text": body.text, "fields": f, "source": parsed["source"], "completed_actions": []}, hs_recommendation=parsed["hs"])
    db.add(s)
    db.flush()
    pipeline.audit(db, s.id, "shipment_created_from_request", missing=parsed["missing"])
    pipeline.analyze(db, s)
    db.commit()
    return get_shipment(s.id, db)


@router.patch("/shipments/{sid}/intake", response_model=ShipmentDetail, tags=["intake"])
def update_intake(sid: int, body: IntakeUpdate, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    data = dict(s.intake or {})
    fields = {**(data.get("fields") or {}), **body.fields}
    data["fields"] = fields
    data["source"] = {**(data.get("source") or {}), **{k: "edited by exporter" for k in body.fields}}
    s.intake = data
    if "product" in body.fields or "specifications" in body.fields:
        s.hs_recommendation = intake.hs_recommend(fields.get("product") or "", fields.get("specifications") or [])
    pipeline.audit(db, sid, "shipment_details_edited", keys=list(body.fields))
    pipeline.analyze(db, s)
    db.commit()
    return get_shipment(sid, db)


@router.get("/shipments/{sid}/validation", tags=["intake"])
def intake_validation(sid: int, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    return intake.validate_fields((s.intake or {}).get("fields") or {})


@router.post("/shipments/{sid}/hs/confirm", response_model=ShipmentDetail, tags=["intake"])
def confirm_hs(sid: int, body: HsConfirm, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    if not knowledge.hs_lookup(body.hs_code):
        raise HTTPException(400, f"{body.hs_code} is not in the tariff master; check it against ITC(HS) Schedule 2")
    ts = evidence.tariff_status(body.hs_code)
    if ts and ts["status"] == "omitted":
        c = ts["citations"][0]
        raise HTTPException(422, f"{body.hs_code} was omitted from the tariff w.e.f. {ts['effective']} ({c['title']}, p.{c['page']}). "
                                 f"Choose a current line: {', '.join(ts['replaced_by'])}.")
    s.confirmed_hs = body.hs_code
    pipeline.audit(db, sid, "hs_confirmed_by_exporter", hs_code=body.hs_code)
    pipeline.analyze(db, s)
    db.commit()
    return get_shipment(sid, db)


@router.post("/shipments/{sid}/exporter-category", response_model=ShipmentDetail, tags=["intake"])
def set_exporter_category(sid: int, body: ExporterCategory, db: Session = Depends(get_db)):
    """Declared by the exporter (DTA, AA, EOU or SEZ). Selects Appendix 4R vs 4RE; never inferred from the HS code."""
    s = _shipment(db, sid)
    data = dict(s.intake or {})
    data["exporter_category"] = body.category
    s.intake = data
    pipeline.audit(db, sid, "exporter_category_declared", category=body.category)
    pipeline.analyze(db, s)
    db.commit()
    return get_shipment(sid, db)


@router.post("/shipments/{sid}/actions", response_model=ShipmentDetail, tags=["intake"])
def toggle_action(sid: int, body: ActionToggle, db: Session = Depends(get_db)):
    """Mark a compliance action (e.g. 'APEDA RCMC') as done by the exporter; readiness updates (what-if becomes real)."""
    s = _shipment(db, sid)
    data = dict(s.intake or {})
    done = set(data.get("completed_actions") or [])
    done.add(body.name) if body.done else done.discard(body.name)
    data["completed_actions"] = sorted(done)
    s.intake = data
    pipeline.audit(db, sid, "compliance_action_" + ("done" if body.done else "reopened"), item=body.name)
    pipeline.analyze(db, s)
    db.commit()
    return get_shipment(sid, db)


@router.get("/shipments/{sid}/export-plan.pdf", tags=["generation"])
def export_plan(sid: int, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    pdf = docgen.export_plan_pdf(s)
    pipeline.audit(db, sid, "export_plan_generated")
    db.commit()
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{s.reference}_export_plan.pdf"'})


# ---------------------------------------------------------------- official sources (RAG)

@router.get("/sources", tags=["sources"])
def sources_list():
    """Source manifest (official documents, URLs, dates) plus index status. 'unavailable' lists what could not be retrieved."""
    m = rag.manifest()
    return {"manifest_version": m["manifest_version"], "policy": m["policy"], "index": rag.status(),
            "documents": m["documents"], "unavailable": m.get("unavailable", [])}


@router.get("/sources/search", tags=["sources"])
def sources_search(q: str = Query(..., min_length=2), k: int = Query(8, ge=1, le=25), doc: str | None = None):
    """Hybrid retrieval over the official documents. Every hit carries document, page and source URL."""
    return {"query": q, "hits": rag.search(q, k, doc)}


@router.get("/sources/{doc_id}/pages/{page}", tags=["sources"])
def sources_page(doc_id: str, page: int):
    text = rag.page_text(doc_id, page)
    if text is None:
        raise HTTPException(404, "Page not in the index")
    return {"doc_id": doc_id, "page": page, "text": text, **{k: v for k, v in rag._citation(doc_id, page).items() if k != "page"}}


@router.get("/sources/{doc_id}/file", tags=["sources"])
def sources_file(doc_id: str):
    d = next((x for x in rag.manifest()["documents"] if x["id"] == doc_id), None)
    if not d:
        raise HTTPException(404, "Unknown source")
    return FileResponse(rag.SRC / d["file"], media_type="application/pdf", filename=d["file"])


@router.get("/evidence/{hs}", tags=["sources"])
def hs_evidence(hs: str, on: str | None = None):
    """Everything the product states about a tariff line, each with document, page and live verification status."""
    if not knowledge.hs_master().get(hs):
        raise HTTPException(404, f"{hs} is not in the tariff master")
    return evidence.line_evidence(hs, evidence.parse_date(on))
