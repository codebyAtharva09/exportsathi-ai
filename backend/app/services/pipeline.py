"""Orchestrates the document pipeline: store -> read -> classify -> extract -> (LLM fill) -> index,
and shipment analysis: reconcile -> discrepancies -> compliance -> incentives -> readiness."""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.db import is_sqlite
from ..models import AuditLog, Discrepancy, Document, Shipment
from . import extractor, knowledge, llm
from .ingest import ingest
from .reconcile import Doc, reconcile, score

log = logging.getLogger(__name__)


def audit(db: Session, shipment_id: int | None, action: str, **detail) -> None:
    db.add(AuditLog(shipment_id=shipment_id, action=action, detail=detail))


def _index(db: Session, d: Document) -> None:
    if not is_sqlite:
        return
    db.execute(text("DELETE FROM doc_fts WHERE doc_id = :i"), {"i": d.id})
    f = d.fields or {}
    db.execute(text("INSERT INTO doc_fts(doc_id, shipment_id, filename, doc_type, buyer, seller, hs_codes, content) "
                    "VALUES (:i,:s,:fn,:t,:b,:se,:h,:c)"),
               {"i": d.id, "s": d.shipment_id, "fn": d.filename, "t": d.doc_type, "b": (f.get("buyer") or {}).get("name") or "",
                "se": (f.get("seller") or {}).get("name") or "", "h": " ".join(f.get("hs_codes") or []), "c": d.text[:50000]})


def process_file(db: Session, shipment: Shipment, filename: str, data: bytes, mime: str = "", parent_id: int | None = None) -> list[Document]:
    s = get_settings()
    digest = hashlib.sha256(data).hexdigest()[:16]
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in filename)[-120:]
    path = Path(s.storage_dir) / f"{shipment.id}_{digest}_{safe}"
    path.write_bytes(data)

    res = ingest(filename, data, s.ocr_enabled)
    doc_type, conf = extractor.classify(res.text, filename)
    fields, fconf = extractor.extract_fields(res.text, res.tables, doc_type)
    method = "ocr+rules" if res.used_ocr else "rules"
    if llm.enabled() and res.text and (len(fields) < 8 or not fields.get("items")):
        fields, fconf, used = llm.merge(fields, fconf, llm.extract(res.text, doc_type))
        method += "+llm" if used else ""
    d = Document(shipment_id=shipment.id, filename=filename, stored_path=str(path), mime=mime, source_format=res.source_format,
                 doc_type=doc_type, doc_type_confidence=conf, text=res.text, fields=fields, field_confidence=fconf,
                 extraction_method=method, status="needs_review" if res.warnings or conf < 0.3 else "processed", parent_id=parent_id)
    if res.warnings:
        d.fields = {**fields, "_warnings": res.warnings}
    db.add(d)
    db.flush()
    _index(db, d)
    audit(db, shipment.id, "document_processed", document_id=d.id, filename=filename, doc_type=doc_type, method=method)
    out = [d]
    for att in res.attachments:  # email attachments become their own documents
        out += process_file(db, shipment, att.filename, att.data, parent_id=d.id)
    return out


def analyze(db: Session, shipment: Shipment) -> dict:
    docs = [d for d in shipment.documents if d.doc_type != "unknown" and (d.fields or {})]
    # When an email and its attachment carry the same doc type, trust the attachment.
    chosen: dict[str, Document] = {}
    for d in sorted(docs, key=lambda x: (x.source_format == "email", -len(x.fields or {}))):
        chosen.setdefault(d.doc_type, d)
    golden, findings = reconcile([Doc(d.id, d.doc_type, d.fields) for d in chosen.values()], hs_lookup=knowledge.hs_lookup)

    hs_codes = sorted({i.get("hs_code") for i in golden.get("items", []) if i.get("hs_code")})
    plan = knowledge.compliance_plan(hs_codes, golden.get("destination_country"))
    inc = knowledge.incentives(golden.get("items", []), golden.get("currency"))
    readiness = score(findings, plan["action_count"])

    # keep status of previously resolved/ignored findings with the same code+field+item
    old = {(x.code, x.field, x.item_index): x.status for x in shipment.discrepancies}
    shipment.discrepancies.clear()
    db.flush()
    for f in findings:
        shipment.discrepancies.append(Discrepancy(code=f.code, severity=f.severity, field=f.field, item_index=f.item_index,
                                                  message=f.message, values=f.values, suggestion=f.suggestion,
                                                  status=old.get((f.code, f.field, f.item_index), "open")))
    counts = {s: sum(1 for f in findings if f.severity == s) for s in ("critical", "warning", "info")}
    shipment.golden_record = golden
    shipment.readiness_score = readiness
    shipment.buyer = golden.get("buyer") or shipment.buyer
    shipment.exporter = golden.get("seller") or shipment.exporter
    shipment.destination_country = golden.get("destination_country") or shipment.destination_country
    shipment.status = "verified" if counts["critical"] == 0 and counts["warning"] == 0 else "review"
    shipment.analysis = {"counts": counts, "documents_used": {k: v.id for k, v in chosen.items()}, "compliance": plan,
                         "incentives": inc, "readiness": readiness}
    audit(db, shipment.id, "shipment_analyzed", readiness=readiness, **counts)
    return shipment.analysis


def apply_suggestion(db: Session, shipment: Shipment, disc: Discrepancy) -> list[int]:
    """Write the suggested value into every document the suggestion targets."""
    sug = disc.suggestion or {}
    if "value" not in sug:
        disc.status = "resolved"
        return []
    changed = []
    paths = {"buyer": ("buyer", "name"), "seller": ("seller", "name")}
    for doc in shipment.documents:
        if doc.id not in sug.get("apply_to", []):
            continue
        f = dict(doc.fields or {})
        if disc.item_index is not None and sug.get("item_positions"):
            pos = sug["item_positions"].get(str(doc.id))
            if pos is not None and pos < len(f.get("items") or []):
                items = [dict(i) for i in f["items"]]
                items[pos][disc.field] = sug["value"]
                f["items"] = items
        elif disc.field.startswith("totals."):
            f["totals"] = {**(f.get("totals") or {}), disc.field.split(".", 1)[1]: sug["value"]}
        elif disc.field in paths:
            a, b = paths[disc.field]
            f[a] = {**(f.get(a) or {}), b: sug["value"]}
        else:
            f[disc.field] = sug["value"]
        doc.fields = f
        changed.append(doc.id)
    disc.status = "resolved"
    audit(db, shipment.id, "suggestion_applied", discrepancy=disc.code, field=disc.field, value=sug.get("value"), documents=changed)
    return changed
