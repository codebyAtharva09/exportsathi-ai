"""REST API for LogiSEAL (documented at /docs)."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.db import get_db, is_sqlite
from ..models import AuditLog, Discrepancy, Document, GeneratedDocument, Registration, Shipment
from ..schemas import (ActionToggle, ApprovalIn, DiscrepancyAction, ExchangeRate, ExporterCategory, DocumentOut, FieldsUpdate, HsConfirm, IntakeText, IntakeUpdate, RegistrationIn, ShipmentCreate,
                       ShipmentDetail, ShipmentOut)
from ..services import proofpack, approval, dgft_watch, docgen, evidence, extractor, fx_rates, highlight, history, impact, intake, knowledge, letters, llm, pipeline, progress, provenance, radar, rag, priority, tariff
from ..services.ingest import check_file

router = APIRouter(prefix="/api")


def _shipment(db: Session, sid: int) -> Shipment:
    s = db.get(Shipment, sid)
    if not s:
        raise HTTPException(404, "Shipment not found")
    return s


def _summary(s: Shipment) -> dict:
    step, nxt = progress.next_step(s)
    return {**{c: getattr(s, c) for c in ShipmentOut.model_fields if hasattr(s, c)},
            "document_count": len(s.documents), "open_issues": sum(1 for d in s.discrepancies if d.status in ("open", "review") and d.severity != "info"),
            "product": progress.product(s), "approval_status": approval.state(s)["status"], "step": step, "next_action": nxt, "at_stake": impact.at_stake(s), "priority": priority.priority(s)}


# ------------------------------------------------------------------ system
@router.get("/health", tags=["system"])
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    s = get_settings()
    return {"status": "ok", "app": s.app_name, "llm": s.llm_provider if llm.enabled() else "off (rules + OCR only)",
            "ocr": s.ocr_enabled, "rule_version": knowledge.rules()["version"], "time": datetime.utcnow().isoformat() + "Z"}


ACTIVITY = {"shipment_created": "Shipment created", "shipment_created_from_request": "Shipment created", "document_processed": "Document read",
            "suggestion_applied": "Fix applied", "hs_confirmed_by_exporter": "HS code confirmed", "data_approved": "Data approved",
            "approval_superseded": "Approval superseded by a data change", "document_generated": "Document generated", "registration_saved": "Registration saved"}


@router.get("/activity", tags=["system"])
def activity(limit: int = Query(12, ge=1, le=100), db: Session = Depends(get_db)):
    """Recent events a user cares about, newest first."""
    rows = db.scalars(select(AuditLog).where(AuditLog.action.in_(list(ACTIVITY))).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit)).all()
    refs = {s.id: s.reference for s in db.scalars(select(Shipment).where(Shipment.id.in_({r.shipment_id for r in rows if r.shipment_id}))).all()}
    return [{"at": r.created_at, "action": r.action, "label": ACTIVITY[r.action], "shipment_id": r.shipment_id, "reference": refs.get(r.shipment_id),
             "detail": r.detail} for r in rows]


@router.get("/stats", tags=["system"])
def stats(db: Session = Depends(get_db)):
    ships = db.scalars(select(Shipment)).all()
    discs = db.scalars(select(Discrepancy).where(Discrepancy.status.in_(["open", "review"]))).all()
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
    impact.annotate(s)
    return {**_summary(s), "intake": s.intake, "hs_recommendation": s.hs_recommendation, "confirmed_hs": s.confirmed_hs,
            "golden_record": s.golden_record, "analysis": s.analysis, "approval": approval.state(s),
            "documents": s.documents, "discrepancies": sorted(s.discrepancies, key=lambda d: ["critical", "warning", "info"].index(d.severity))}


@router.delete("/shipments/{sid}", tags=["shipments"])
def delete_shipment(sid: int, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    for g in s.generated:
        Path(g.stored_path).unlink(missing_ok=True)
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
    batch: list[tuple[str, bytes, str]] = []
    for f in files:
        data = await f.read()
        if len(data) > limit:
            raise HTTPException(413, f"{f.filename} is larger than {get_settings().max_upload_mb} MB")
        batch.append((f.filename or "upload", data, f.content_type or ""))
    for name, data, _ in batch:  # refuse the whole batch before anything is stored
        why = check_file(name, data)
        if why:
            raise HTTPException(415, why)
    out: list[Document] = []
    for name, data, mime in batch:
        out += pipeline.process_file(db, s, name, data, mime)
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
    if body.action == "edit":
        # The user types the right value. It is written to the verified data like a suggestion; the uploaded files stay as they are.
        if body.value is None or str(body.value).strip() == "":
            raise HTTPException(422, "Enter a value")
        val = body.value
        sample = next((v for k, v in (d.values or {}).items() if k != "replaced_by" and v not in (None, "")), None)
        if isinstance(sample, (int, float)) and isinstance(val, str):
            try:
                val = float(val.replace(",", ""))
            except ValueError:
                raise HTTPException(422, "This field needs a number")
        sug = dict(d.suggestion or {})
        if not sug.get("apply_to"):
            types = {k for k in (d.values or {}) if k != "replaced_by"}
            sug["apply_to"] = [x.id for x in s.documents if x.doc_type in types]
        d.suggestion = {**sug, "value": val, "reason": "Value entered by the reviewer", "entered_by_user": True}
        changed = pipeline.apply_suggestion(db, s, d)
        db.flush()
        pipeline.analyze(db, s)
    elif body.action == "apply":
        changed = pipeline.apply_suggestion(db, s, d)
        db.flush()
        pipeline.analyze(db, s)
    else:
        if body.action not in ("ignore", "reopen", "review"):
            raise HTTPException(422, "Unknown action")
        reason = (body.reason or "").strip()
        if body.action == "ignore" and d.severity == "critical" and not approval.real_reason(reason):
            raise HTTPException(422, f"Say why this critical difference is acceptable. {approval.REASON_RULE} The reason is kept in the history and the proof pack.")
        d.status = {"ignore": "ignored", "review": "review"}.get(body.action, "open")
        pipeline.audit(db, sid, f"discrepancy_{body.action}", code=d.code, field=d.field, message=d.message, **({"reason": reason} if reason else {}))
        if body.action in ("ignore", "reopen"):
            db.flush()
            pipeline.analyze(db, s)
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


@router.post("/shipments/{sid}/approve", response_model=ShipmentDetail, tags=["approval"])
def approve(sid: int, body: ApprovalIn, db: Session = Depends(get_db)):
    """A named person approves the reconciled data. Refused while the data has blockers, or when the bank account changed and no
    reason is given; any later change supersedes it."""
    s = _shipment(db, sid)
    pipeline.analyze(db, s)
    blockers = approval.blockers(s)
    if blockers:
        raise HTTPException(409, "Cannot approve yet: " + "; ".join(blockers) + ".")
    bank = history.bank_change(db, s)
    if bank:
        reason = approval.real_reason(body.bank_reason)
        if not reason:
            raise HTTPException(409, f"The bank account on the invoice ({bank['now']}) is not the one on the last approved order ({bank['before']}, {bank['reference']}). "
                                     f"Check it with your accounts team, then write what was checked to approve. {approval.REASON_RULE}")
        bank["reason"] = reason
    approval.approve(s, body.name.strip(), body.role.strip(), bank)
    pipeline.audit(db, sid, "data_approved", by=body.name.strip(), role=body.role.strip(), **({"bank_change": bank} if bank else {}))
    db.commit()
    return get_shipment(sid, db)


def _gen_status(s: Shipment, g: GeneratedDocument, latest: int) -> str:
    if g.version != latest:
        return "superseded"
    if g.approved_by:
        return "approved" if approval.is_approved(s) and g.fingerprint == approval.fingerprint(s) else "superseded"
    return "draft"


@router.get("/shipments/{sid}/generate/{kind}", tags=["generation"])
def generate(sid: int, kind: str, db: Session = Depends(get_db)):
    """PDF built from the shipment data. Marked DRAFT until a person approves the data; each change of data makes a new version."""
    s = _shipment(db, sid)
    if not s.golden_record:
        raise HTTPException(400, "Upload and analyse documents first")
    if kind == "shipping_bill_json":
        return docgen.shipping_bill_json(s.golden_record, (s.analysis or {}).get("incentives"))
    if kind not in docgen.TITLES:
        raise HTTPException(400, f"kind must be one of {list(docgen.TITLES)} or shipping_bill_json")
    fp, appr = approval.fingerprint(s), approval.is_approved(s)
    by = s.approval["by"] if appr else ""
    prev = db.scalars(select(GeneratedDocument).where(GeneratedDocument.shipment_id == sid, GeneratedDocument.kind == kind)
                      .order_by(GeneratedDocument.version.desc())).first()
    if prev and prev.fingerprint == fp and prev.approved_by == by and Path(prev.stored_path).exists():
        gen = prev
    else:
        version = (prev.version if prev else 0) + 1
        path = Path(get_settings().storage_dir) / f"gen_{sid}_{kind}_v{version}.pdf"
        path.write_bytes(docgen.generate_pdf(kind, s.golden_record, s.reference, s.approval if appr else None, version))
        gen = GeneratedDocument(shipment_id=sid, kind=kind, version=version, fingerprint=fp, approved_by=by, stored_path=str(path))
        db.add(gen)
        pipeline.audit(db, sid, "document_generated", kind=kind, version=version, approved=appr)
        db.commit()
    return FileResponse(gen.stored_path, media_type="application/pdf", filename=f"{s.reference}_{kind}_v{gen.version}.pdf")


@router.get("/shipments/{sid}/generated", tags=["generation"])
def generated_list(sid: int, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    fp = approval.fingerprint(s)
    latest: dict[str, int] = {}
    for g in s.generated:
        latest[g.kind] = max(latest.get(g.kind, 0), g.version)
    rows = sorted(s.generated, key=lambda g: (g.created_at, g.id), reverse=True)
    return [{"id": g.id, "kind": g.kind, "title": docgen.TITLES.get(g.kind, g.kind), "version": g.version, "approved_by": g.approved_by or None,
             "created_at": g.created_at, "status": _gen_status(s, g, latest[g.kind]),
             "needs_regeneration": g.version == latest[g.kind] and g.fingerprint != fp} for g in rows]


@router.get("/generated/{gid}/file", tags=["generation"])
def generated_file(gid: int, db: Session = Depends(get_db)):
    g = db.get(GeneratedDocument, gid)
    if not g or not Path(g.stored_path).exists():
        raise HTTPException(404, "File not found")
    return FileResponse(g.stored_path, media_type="application/pdf", filename=f"{g.shipment.reference}_{g.kind}_v{g.version}.pdf")


@router.get("/shipments/{sid}/correction-request", tags=["analysis"])
def correction_request(sid: int, doc_type: str = "commercial_invoice", db: Session = Depends(get_db)):
    """A polite e-mail draft listing what to correct on one document (open and already applied). Nothing is sent."""
    s = _shipment(db, sid)
    used = ((s.analysis or {}).get("documents_used") or {}).get(doc_type)
    doc = next((d for d in s.documents if d.id == used), None) or next((d for d in s.documents if d.doc_type == doc_type), None)
    out = letters.draft(s, doc) if doc else None
    if not out:
        raise HTTPException(404, "Nothing to correct on this document")
    return out


@router.get("/shipments/{sid}/what-if", tags=["analysis"])
def what_if(sid: int, db: Session = Depends(get_db)):
    """The same goods to every destination in the rule base, and RoDTEP per exporter category."""
    return radar.what_if(_shipment(db, sid))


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
    # Shown beside the extracted values, so PDFs and images open in place; everything else downloads.
    kind = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}.get(Path(d.filename).suffix.lower())
    return FileResponse(d.stored_path, filename=d.filename, media_type=kind or "application/octet-stream",
                        content_disposition_type="inline" if kind else "attachment")


@router.get("/documents/{did}/provenance", tags=["documents"])
def document_provenance(did: int, db: Session = Depends(get_db)):
    """Where each extracted value sits in the original file (page, cell or line). Corrections never change this: it reads the original."""
    d = db.get(Document, did)
    if not d:
        raise HTTPException(404, "Document not found")
    return provenance.locate(d)


@router.get("/documents/{did}/highlight", tags=["documents"])
def document_highlight(did: int, field: str = Query(..., description="a key of /provenance, e.g. buyer, totals.amount, items.0"), db: Session = Depends(get_db)):
    """Where the value sits on the original PDF page or scan, as boxes in the pixels of the page image. 404 for Excel, Word and text files."""
    d = db.get(Document, did)
    if not d or not Path(d.stored_path).exists():
        raise HTTPException(404, "Document not found")
    if field not in provenance.source_values(d):
        raise HTTPException(404, f"Unknown field '{field}'")
    out = highlight.locate_box(d, field)
    if out is None:
        raise HTTPException(404, "This file has no page to show; use the cell or line reference from /provenance")
    return out


@router.get("/documents/{did}/page/{n}.png", tags=["documents"])
def document_page(did: int, n: int, db: Session = Depends(get_db)):
    d = db.get(Document, did)
    if not d or not Path(d.stored_path).exists():
        raise HTTPException(404, "Document not found")
    png = highlight.page_png(d, n)
    if png is None:
        raise HTTPException(404, "No such page for this file")
    return Response(png, media_type="image/png")


@router.get("/documents/{did}/text", tags=["documents"])
def document_text(did: int, db: Session = Depends(get_db)):
    d = db.get(Document, did)
    if not d:
        raise HTTPException(404, "Document not found")
    return {"text": d.text}


_NUMBERS = ("qty", "unit_price", "amount", "net_wt_kg", "gross_wt_kg", "packages")


def _bad_fields(fields: dict) -> str | None:
    """Reason edited fields cannot be used (None = fine). The checks rely on these shapes."""
    number = lambda v: v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e15)  # noqa: E731
    for k, v in fields.items():
        if k == "items":
            if not isinstance(v, list) or not all(isinstance(i, dict) for i in v):
                return "items must be a list of lines"
            bad = next((f"line {n}: {c} must be a number" for n, i in enumerate(v, 1) for c in _NUMBERS if not number(i.get(c))), None)
            if bad:
                return bad
        elif k == "totals":
            if not isinstance(v, dict) or not all(number(x) for x in v.values()):
                return "totals must hold numbers"
        elif k in ("buyer", "seller"):
            if v is not None and not isinstance(v, dict):
                return f"{k} must have a name and an address"
        elif k in ("hs_codes", "charges"):
            if v is not None and not isinstance(v, list):
                return f"{k} must be a list"
        elif not k.startswith("_") and isinstance(v, (list, dict)):
            return f"{k} must be a single value"
    return None


@router.delete("/documents/{did}", tags=["documents"])
def remove_document(did: int, db: Session = Depends(get_db)):
    """Take a wrong or outdated file off a shipment. The history keeps its name and SHA-256."""
    import hashlib

    d = db.get(Document, did)
    if not d:
        raise HTTPException(404, "Document not found")
    s, path = d.shipment, Path(d.stored_path)
    sha = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
    pipeline.audit(db, s.id, "document_removed", filename=d.filename, doc_type=d.doc_type, sha256=sha)
    for child in [x for x in s.documents if x.parent_id == did]:
        child.parent_id = None
    if is_sqlite:
        db.execute(text("DELETE FROM doc_fts WHERE doc_id = :i"), {"i": did})
    shared = any(x.stored_path == d.stored_path for x in s.documents if x.id != did)  # several documents can come from one file
    s.documents.remove(d)
    db.flush()
    pipeline.analyze(db, s)
    db.commit()
    if not shared:
        path.unlink(missing_ok=True)
    return {"removed": did, "readiness": s.readiness_score}


@router.patch("/documents/{did}", response_model=DocumentOut, tags=["documents"])
def update_document(did: int, body: FieldsUpdate, db: Session = Depends(get_db)):
    d = db.get(Document, did)
    if not d:
        raise HTTPException(404, "Document not found")
    why = _bad_fields(body.fields)
    if why:
        raise HTTPException(422, why)
    if body.doc_type and body.doc_type not in extractor.DOC_LABELS:
        raise HTTPException(422, f"Unknown document type '{body.doc_type}'")
    before = d.fields or {}
    d.fields = {**before, **{k: v for k, v in body.fields.items() if not k.startswith('_')}}
    pipeline.record_corrections(d, before, d.fields, "Edited by the exporter")
    if body.doc_type:
        d.doc_type = body.doc_type
    pipeline.audit(db, d.shipment_id, "document_edited", document_id=did, keys=list(body.fields))
    db.flush()
    pipeline.analyze(db, d.shipment)
    db.commit()
    return d


# ------------------------------------------------------------------ knowledge
@router.get("/hs/search", tags=["knowledge"])
def hs_search(q: str = Query(..., min_length=2), limit: int = 5, guided: bool = False, db: Session = Depends(get_db)):
    """Ranked HS candidates (a list). With guided=true the answer is {results, narrow, memory_removed} instead: the same list plus an
    optional narrowing question and a note when a code confirmed on an earlier approved shipment has since been omitted."""
    memory = radar.product_memory(db)
    return knowledge.hs_search_guided(q, limit, memory) if guided else knowledge.hs_search(q, limit, memory)


@router.get("/compliance", tags=["knowledge"])
def compliance(hs: str = Query(...), destination: str | None = None):
    return knowledge.compliance_plan([c.strip() for c in hs.split(",")], destination)


@router.get("/doc-types", tags=["knowledge"])
def doc_types():
    return extractor.DOC_LABELS


# ------------------------------------------------------------------ repository search
_FILLER = set("a an and the of to from for in on at by with show find me my our all any which what when where how did we is are was were last latest old past please documents document".split())


def _with_shipment(db: Session, rows: list[dict], buyer: str | None, approved: bool) -> list[dict]:
    """Say which shipment each file belongs to, and keep only the buyer or the approved shipments asked for."""
    ships = {s.id: s for s in db.scalars(select(Shipment).where(Shipment.id.in_({r["shipment_id"] for r in rows}))).all()}
    docs = {i: (t, f) for i, t, f in db.execute(select(Document.id, Document.created_at, Document.fields).where(Document.id.in_([r["doc_id"] for r in rows]))).all()}
    out = []
    for r in rows:
        s = ships.get(r["shipment_id"])
        if not s or r["doc_id"] not in docs or (buyer and s.buyer != buyer):
            continue
        ok = approval.is_approved(s)
        if approved and not ok:
            continue
        added, f = docs[r["doc_id"]]
        out.append({**r, "reference": s.reference, "title": s.title, "shipment_buyer": s.buyer, "approved": ok, "added": added,
                    "doc_no": (f or {}).get("doc_no"), "doc_date": (f or {}).get("date")})
    return out[:50]


@router.get("/search", tags=["repository"])
def search(q: str = Query("", description="Full-text query; empty lists the newest documents"), doc_type: str | None = None, buyer: str | None = None,
           approved: bool = False, db: Session = Depends(get_db)):
    if is_sqlite and q.strip():
        words = [t for t in tariff.to_english(q.replace('"', " ")).split() if re.search(r"\w", t)]
        words = [t for t in words if t.lower() not in _FILLER] or words
        if not words:
            return []
        sql = text("SELECT doc_id, shipment_id, filename, doc_type, buyer, hs_codes, snippet(doc_fts, 7, '[', ']', ' … ', 12) AS snip "
                   "FROM doc_fts WHERE doc_fts MATCH :q " + ("AND doc_type = :t " if doc_type else "") + "ORDER BY rank LIMIT 500")

        def run(terms: str):
            rows = db.execute(sql, {"q": terms, "t": doc_type} if doc_type else {"q": terms}).mappings().all()
            return _with_shipment(db, [dict(r) for r in rows], buyer, approved)

        rows = run(" ".join(f'"{t}"*' for t in words))
        part = not rows and len(words) > 1
        if part:  # nothing holds every word: show the closest files, and say so
            rows = run(" OR ".join(f'"{t}"*' for t in words))
        return [{**r, "partial": part} for r in rows]
    stmt = select(Document).order_by(Document.created_at.desc(), Document.id.desc()).limit(500)
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    if q.strip():
        stmt = stmt.where(Document.text.ilike(f"%{q}%"))
    return _with_shipment(db, [{"doc_id": d.id, "shipment_id": d.shipment_id, "filename": d.filename, "doc_type": d.doc_type,
                                "buyer": ((d.fields or {}).get("buyer") or {}).get("name"), "hs_codes": " ".join((d.fields or {}).get("hs_codes") or []),
                                "snip": " ".join((d.text or "")[:160].split()) if q.strip() else ""} for d in db.scalars(stmt).all()], buyer, approved)


@router.get("/shipments/{sid}/history", tags=["repository"])
def buyer_history(sid: int, db: Session = Depends(get_db)):
    """What approved earlier shipments to the same buyer used, next to this shipment. Information only: it changes nothing."""
    return history.reference(db, _shipment(db, sid))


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
def intake_parse(body: IntakeText, db: Session = Depends(get_db)):
    """Preview: structured fields, missing information, clarifying questions and HS candidates. Nothing is saved."""
    return intake.parse(body.text, radar.product_memory(db))


@router.post("/shipments/from-intake", response_model=ShipmentDetail, tags=["intake"])
def shipment_from_intake(body: IntakeText, db: Session = Depends(get_db)):
    parsed = intake.parse(body.text, radar.product_memory(db))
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
    if isinstance(body.fields.get("quantity"), dict):
        fields["quantity"] = intake.with_kg(body.fields["quantity"])
    data["fields"] = fields
    data["source"] = {**(data.get("source") or {}), **{k: "edited by exporter" for k in body.fields}}
    s.intake = data
    if "product" in body.fields or "specifications" in body.fields:
        s.hs_recommendation = intake.hs_recommend(fields.get("product") or "", fields.get("specifications") or [], radar.product_memory(db, exclude=sid))
    pipeline.audit(db, sid, "shipment_details_edited", keys=list(body.fields))
    pipeline.analyze(db, s)
    db.commit()
    return get_shipment(sid, db)


@router.get("/shipments/{sid}/validation", tags=["intake"])
def intake_validation(sid: int, db: Session = Depends(get_db)):
    s = _shipment(db, sid)
    return intake.validate_fields((s.intake or {}).get("fields") or {})


def _hs_conflicts(s: Shipment) -> set[str]:
    """Goods lines whose papers name another heading than the confirmed code."""
    items = (s.golden_record or {}).get("items") or []
    return {items[d.item_index].get("description") for d in s.discrepancies if d.code == "item_hs_confirmed_conflict" and d.item_index is not None and d.item_index < len(items)}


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
    data = dict(s.intake or {})
    lines = dict(data.get("hs_lines") or {})
    if body.line:
        if s.confirmed_hs and not lines:  # the earlier code was confirmed for every line in its heading: those lines keep it
            lines = {i["description"]: s.confirmed_hs for i in (s.golden_record or {}).get("items") or []
                     if i.get("description") and (i.get("hs_code") or "")[:4] == s.confirmed_hs[:4] and i["description"] not in _hs_conflicts(s)}
        lines[body.line] = body.hs_code
    else:
        lines = {}  # one code for every line in the heading, chosen as such
    data["hs_lines"] = lines
    s.intake = data
    s.confirmed_hs = body.hs_code
    pipeline.audit(db, sid, "hs_confirmed_by_exporter", hs_code=body.hs_code, **({"line": body.line} if body.line else {}))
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


@router.post("/shipments/{sid}/exchange-rate", response_model=ShipmentDetail, tags=["intake"])
def set_exchange_rate(sid: int, body: ExchangeRate, db: Session = Depends(get_db)):
    """An export exchange rate typed by the user with its notification reference. Used on this shipment instead of the ICEGATE rate held by the app."""
    s = _shipment(db, sid)
    data = dict(s.intake or {})
    data["fx"] = {"currency": body.currency.upper(), "rate": body.rate, "reference": body.reference.strip()}
    s.intake = data
    pipeline.audit(db, sid, "exchange_rate_entered", currency=body.currency.upper(), rate=body.rate, reference=body.reference.strip())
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


@router.get("/shipments/{sid}/proof-pack.pdf", tags=["generation"])
def proof_pack(sid: int, db: Session = Depends(get_db)):
    """One PDF per shipment for a customs query or an audit: documents with file hashes, HS code, differences and decisions, rules and sources, timeline."""
    s = _shipment(db, sid)
    events = db.scalars(select(AuditLog).where(AuditLog.shipment_id == sid)).all()
    pdf = proofpack.proof_pack_pdf(s, list(events))
    pipeline.audit(db, sid, "proof_pack_generated")
    db.commit()
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{s.reference}_proof_pack.pdf"'})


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
    return FileResponse(rag.SRC / d["file"], media_type="application/pdf", filename=d["file"], content_disposition_type="inline")


@router.get("/evidence/{hs}", tags=["sources"])
def hs_evidence(hs: str, on: str | None = None):
    """Everything the product states about a tariff line, each with document, page and live verification status."""
    if not knowledge.hs_master().get(hs):
        raise HTTPException(404, f"{hs} is not in the tariff master")
    return evidence.line_evidence(hs, evidence.parse_date(on))


@router.get("/quality", tags=["system"])
def quality():
    """Latest accuracy check on the synthetic document sets (eval/run.py): field accuracy, planted errors caught, false alarms."""
    p = Path(__file__).resolve().parents[2] / "eval" / "results.json"
    if not p.exists():
        raise HTTPException(404, "No accuracy check has been run yet (python eval/run.py)")
    import json

    r = json.loads(p.read_text(encoding="utf-8"))
    first = p.with_name("holdout_first.json")  # the honest number: layouts the code had not seen, before any further fix
    unseen = json.loads(first.read_text(encoding="utf-8"))["fields"] if first.exists() else None
    return ({"first_run_on_unseen_layouts": f"{unseen['correct']} of {unseen['total']} fields ({unseen['accuracy_pct']}%)"} if unseen else {}) | \
           {k: r[k] for k in ("date", "fields", "by_format", "by_field", "planted_errors", "false_alarms")} | \
           {"documents_checked": sum(len(st["docs"]) for st in r["sets"]), "sets": len(r["sets"]), "synthetic": True,
            "failures": r["failures"][:50], "note": "Synthetic documents written for this check; not a promise for real documents."}


# ---------------------------------------------------------------- regulatory radar, compliance passport, requirement map, masters
@router.get("/radar", tags=["radar"])
def radar_events(db: Session = Depends(get_db)):
    """Official changes that touch shipments in this workspace, newest first, each with its source page and the shipments it affects."""
    return {"events": radar.events(db)}


def _recheck(db: Session, kind: str) -> int:
    ships = radar.needing(db, kind)
    for s in ships:
        pipeline.analyze(db, s)
    return len(ships)


@router.get("/radar/dgft", tags=["radar"])
def dgft_last(db: Session = Depends(get_db)):
    """The last live check of DGFT's notification list (nothing is fetched here)."""
    return dgft_watch.last(db)


@router.post("/radar/dgft", tags=["radar"])
def dgft_check(db: Session = Depends(get_db)):
    """Read DGFT's public notification list now. It only warns; no rule or rate is changed."""
    return dgft_watch.check(db)


@router.get("/radar/fx", tags=["radar"])
def fx_last():
    """The ICEGATE exchange rates in use (nothing is fetched here)."""
    return fx_rates.last()


@router.post("/radar/fx", tags=["radar"])
def fx_check(db: Session = Depends(get_db)):
    """Read ICEGATE's public list of exchange rate notifications now and use the newest one in force."""
    return fx_rates.check(db)


@router.get("/passport", tags=["radar"])
def get_passport(db: Session = Depends(get_db)):
    return radar.passport(db)


@router.post("/passport", tags=["radar"])
def set_passport(body: RegistrationIn, db: Session = Depends(get_db)):
    try:
        radar.set_registration(db, body.kind, body.number.strip(), body.valid_to or None)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    pipeline.audit(db, None, "registration_saved", kind=body.kind)
    n = _recheck(db, body.kind)
    db.commit()
    return {**radar.passport(db), "shipments_rechecked": n}


@router.delete("/passport/{rid}", tags=["radar"])
def delete_passport(rid: int, db: Session = Depends(get_db)):
    r = db.get(Registration, rid)
    if not r:
        raise HTTPException(404, "Registration not found")
    kind = r.kind
    db.delete(r)
    db.flush()
    pipeline.audit(db, None, "registration_removed", kind=kind)
    n = _recheck(db, kind)
    db.commit()
    return {**radar.passport(db), "shipments_rechecked": n}


@router.get("/requirement-map", tags=["knowledge"])
def requirement_map(hs: str = Query(...), destination: str | None = None, category: str | None = None):
    """Why each requirement applies: HS line -> chapter and market -> policies, registrations, scheme -> documents and rules."""
    m = radar.requirement_map(hs.strip(), destination, category.upper() if category else None)
    if not m:
        raise HTTPException(404, f"{hs} is not in the tariff master")
    return m


@router.get("/masters", tags=["repository"])
def masters(db: Session = Depends(get_db)):
    """Customers, exporters and products, taken only from shipments whose data a person has approved."""
    return radar.masters(db)
