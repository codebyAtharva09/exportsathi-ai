"""Orchestrates the document pipeline: store -> read -> classify -> extract -> (LLM fill) -> index,
and shipment analysis: reconcile -> discrepancies -> compliance -> incentives -> readiness."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.db import is_sqlite
from ..models import AuditLog, Discrepancy, Document, Shipment
from . import casefile, credit, extractor, knowledge, llm, rootcause
from .ingest import IngestResult, check_file, ingest, split_documents
from rapidfuzz import fuzz

from .reconcile import DOC_LABELS, Doc, Finding, fmt, reconcile
from .extractor import DOC_LABELS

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
    if db.scalar(select(Document.id).where(Document.shipment_id == shipment.id, Document.stored_path == str(path))):
        audit(db, shipment.id, "duplicate_skipped", filename=filename)  # the same bytes are already on this shipment
        return []
    path.write_bytes(data)

    res = ingest(filename, data, s.ocr_enabled)
    out: list[Document] = []
    parts = split_documents(filename, res)
    for name, part in parts:
        out.append(_store(db, shipment, name, path, mime, part, parent_id, filename if len(parts) == 1 else ""))
    if len(parts) > 1:
        audit(db, shipment.id, "file_split", filename=filename, parts=[f"{d.filename}: {d.doc_type}" for d in out])
    for att in res.attachments:  # email attachments become their own documents
        why = check_file(att.filename, att.data)
        if why:
            audit(db, shipment.id, "attachment_skipped", filename=att.filename, reason=why, email_document_id=out[0].id)
            continue
        out += process_file(db, shipment, att.filename, att.data, parent_id=out[0].id)
    return out


def _store(db: Session, shipment: Shipment, filename: str, path: Path, mime: str, res: IngestResult, parent_id: int | None, hint: str) -> Document:
    """Classify one document, read its fields and save it. hint: the file name, when it describes this document alone."""
    if credit.looks_like_credit(res.text):
        doc_type, conf = credit.LC, 0.95
        fields, fconf = credit.read(res.text)
    else:
        doc_type, conf = extractor.classify(res.text, hint)
        fields, fconf = extractor.extract_fields(res.text, res.tables, doc_type, res.decimal_comma)
    method = "ocr+rules" if res.used_ocr else "rules"
    if llm.enabled() and doc_type != credit.LC and res.text and (len(fields) < 8 or not fields.get("items")):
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
    audit(db, shipment.id, "document_processed", document_id=d.id, filename=filename, doc_type=doc_type, method=method,
          sha256=hashlib.sha256(path.read_bytes()).hexdigest())  # what was uploaded, so a later change to the stored file shows
    return d


def _diff(old, new, path: str = "") -> list[tuple[str, object, object]]:
    """Changed leaf values between two field dicts, as (path, from, to). Paths: 'incoterm', 'totals.qty', 'items.1.qty', 'buyer'."""
    out = []
    if isinstance(new, dict) and old in (None, ""):
        old = {}
    if isinstance(new, list) and old is None:
        old = []
    if isinstance(old, dict) and isinstance(new, dict):
        for k in new:
            if k.startswith("_"):
                continue
            sub = k if not path else f"{path}.{k}"
            if path in ("buyer", "seller") and k == "name":
                sub = path
            out += _diff(old.get(k), new[k], sub)
    elif isinstance(old, list) and isinstance(new, list) and all(isinstance(x, dict) for x in old + new):
        for i, it in enumerate(new):
            out += _diff(old[i] if i < len(old) else {}, it, f"{path}.{i}")
    elif old != new:
        out.append((path, old, new))
    return out


def record_corrections(doc: Document, old: dict, new: dict, reason: str) -> None:
    """Append every changed value to fields['_corrections']. The stored original file is never modified."""
    changes = [{"path": p, "from": a, "to": b, "reason": reason} for p, a, b in _diff(old or {}, new or {})]
    if changes:
        new["_corrections"] = [*(old.get("_corrections") or []), *changes]


def _intake_item(s: Shipment) -> dict | None:
    f = (s.intake or {}).get("fields") or {}
    if not f.get("product"):
        return None
    q, v = f.get("quantity") or {}, f.get("fob_value") or {}
    return {"description": f["product"], "hs_code": s.confirmed_hs or None, "qty": q.get("kg") or q.get("value"),
            "unit": "KG" if q.get("kg") else q.get("unit"), "amount": v.get("amount"), "unit_price": None}


def _declared(s: Shipment, docs: dict[str, Document]) -> dict:
    """The exporter's declared values, in document units, used as one vote in reconciliation."""
    f = (s.intake or {}).get("fields") or {}
    if not f:
        return {}
    out = {k: f.get(k) for k in ("incoterm", "destination_country") if f.get(k)}
    q, v = f.get("quantity") or {}, f.get("fob_value") or {}
    doc_cur = next((d.fields.get("currency") for d in docs.values() if d.fields.get("currency") and d.doc_type != "supplier_invoice"), None)  # a supplier invoice is in rupees
    totals = {}
    if q.get("kg"):
        totals["qty"] = q["kg"]
    elif q.get("value") and q.get("unit") == "PCS":
        totals["qty"] = q["value"]
    if v.get("amount") and v.get("currency") and v.get("currency") == doc_cur:
        totals["amount"] = v["amount"]
    if totals:
        out["totals"] = totals
    return out


def _compare_intake(s: Shipment, golden: dict, docs: dict[str, Document]) -> list[Finding]:
    """Check uploaded documents against the shipment details the exporter declared."""
    f = (s.intake or {}).get("fields") or {}
    out: list[Finding] = []
    if not f or not golden.get("items"):
        return out
    declared = "Shipment details (declared)"
    if s.confirmed_hs:
        for d in docs.values():
            for idx, it in enumerate(d.fields.get("items") or []):
                if it.get("hs_code") and it["hs_code"][:4] != s.confirmed_hs[:4]:
                    out.append(Finding("hs_vs_confirmed", "warning", "hs_code",
                                       f"{DOC_LABELS.get(d.doc_type)} lists HS {it['hs_code']} ('{it.get('description')}'), outside the confirmed heading {s.confirmed_hs[:4]}. Is this a second product?",
                                       item_index=idx, values={d.doc_type: it["hs_code"], "declared": s.confirmed_hs}))
    v = f.get("fob_value") or {}
    ta = (golden.get("totals") or {}).get("amount")
    if v.get("amount") and ta:
        if v.get("currency") != golden.get("currency"):
            out.append(Finding("currency_vs_declared", "info", "currency",
                               f"Declared value is in {v.get('currency')} but documents are in {golden.get('currency')}; values were not compared directly.",
                               values={"documents": golden.get("currency"), "declared": v.get("currency")}))
    prod = f.get("product")
    if prod and not any(fuzz.token_set_ratio(prod.lower(), (i.get("description") or "").lower()) >= 60 for i in golden["items"]):
        out.append(Finding("product_vs_declared", "warning", "description",
                           f"No document line matches the declared product '{prod}'.", values={"declared": prod}))
    return out


def _no_removed_codes(findings: list[Finding]) -> None:
    """Never suggest an HS code that was removed from the tariff, even when most documents agree on it."""
    from . import evidence

    for f in findings:
        v = f.suggestion.get("value")
        if f.field != "hs_code" or not v:
            continue
        if len(str(v)) < 8:  # the short code is itself the mistake
            f.suggestion = {"reason": "None of the agreeing documents gives a full 8-digit code. Confirm the code in the HS code step.", "apply_to": f.suggestion.get("apply_to", [])}
            continue
        ts = evidence.tariff_status(str(v))
        if ts and ts["status"] == "omitted":
            f.suggestion = {k: x for k, x in f.suggestion.items() if k not in ("value", "item_positions")}
            f.suggestion["reason"] = (f"The documents mostly say {v}, but that code was removed from the tariff w.e.f. {ts['effective']}. "
                                      f"Confirm the current code ({' or '.join(ts['replaced_by'])}) in the HS code step; it is then offered here.")


def _omitted_lines(chosen: dict, confirmed_hs: str | None) -> list[Finding]:
    """Flag document HS codes that no longer exist in the tariff (one finding per code, listing every document
    that uses it), citing the official page that records the omission."""
    from . import evidence

    used: dict[str, dict] = {}
    for dt, d in chosen.items():
        for idx, it in enumerate((d.fields or {}).get("items") or []):
            hs = it.get("hs_code")
            if hs and hs not in used:
                ts = evidence.tariff_status(hs)
                if not ts or ts["status"] != "omitted":
                    continue
                used[hs] = {"ts": ts, "docs": {}, "idx": idx}
            if hs in used:
                used[hs]["docs"].setdefault(dt, d.id)
    out = []
    for hs, u in used.items():
        ts, c = u["ts"], u["ts"]["citations"][0]
        repl = " or ".join(ts["replaced_by"])
        fix = (f"Apply the exporter-confirmed code {confirmed_hs}." if confirmed_hs and confirmed_hs in ts["replaced_by"]
               else f"Confirm the current line ({repl}) with the exporter or CHA, then apply it to the documents.")
        names = ", ".join(DOC_LABELS.get(dt, dt) for dt in u["docs"])
        out.append(Finding("hs_line_omitted", "critical", "hs_code",
                           f"HS {hs} ({names}) was omitted from the tariff w.e.f. {ts['effective']}; current lines: {repl}. "
                           f"Source: {c['title']}, p.{c['page']} ({c['verification'].replace('_', ' ')}).",
                           item_index=u["idx"], values={**{dt: hs for dt in u["docs"]}, "replaced_by": ts["replaced_by"]},
                           suggestion={"reason": fix, "apply_to": list(u["docs"].values()), "citation": c}))
    return out


def readiness(s: Shipment, findings: list[Finding], plan: dict, docs: dict, on_file: set[str] | None = None) -> dict:
    """Transparent 0-100 score: every deduction is listed with its reason and the points it would restore (what-if)."""
    on_file = on_file or set()
    done_actions = set((s.intake or {}).get("completed_actions") or [])
    f = (s.intake or {}).get("fields") or {}
    open_f = [x for x in findings]
    crit = [x for x in open_f if x.severity == "critical"]
    warn = [x for x in open_f if x.severity == "warning"]
    actions = [r for r in plan.get("registrations", []) + plan.get("destination_rules", []) + [p for p in plan.get("policies", []) if p.get("name")]
               if r.get("severity") == "action" and r.get("name") not in done_actions | on_file]
    missing_fields = [k for k in ("product", "quantity", "fob_value", "destination_country", "transport_mode", "incoterm") if f and not f.get(k)]
    factors = [
        {"key": "hs", "label": "HS code not confirmed by the exporter", "points": 15 if not s.confirmed_hs else 0,
         "fix": "Confirm the 8-digit HS code"},
        {"key": "critical", "label": f"{len(crit)} critical document discrepancies", "points": min(40, 10 * len(crit)), "fix": "Apply the suggested fixes"},
        {"key": "warning", "label": f"{len(warn)} warnings", "points": min(15, 3 * len(warn)), "fix": "Review the warnings"},
        {"key": "actions", "label": f"{len(actions)} compliance actions pending", "points": min(15, 5 * len(actions)),
         "fix": "Complete: " + ", ".join(a.get("name") or a.get("hs_code") for a in actions) if actions else ""},
        {"key": "documents", "label": "Core documents missing: " + ", ".join(n for n, k in [("Commercial Invoice", "commercial_invoice"), ("Packing List", "packing_list")] if k not in docs),
         "points": 5 * sum(1 for k in ("commercial_invoice", "packing_list") if k not in docs), "fix": "Upload the missing documents"},
        {"key": "details", "label": "Shipment details incomplete: " + ", ".join(missing_fields), "points": min(15, 3 * len(missing_fields)),
         "fix": "Answer the open questions"},
    ]
    if s.documents and not docs:
        factors.append({"key": "unreadable", "label": "No uploaded file was recognised as an export document", "points": 60,
                        "fix": "Upload a readable export document"})
    factors = [x for x in factors if x["points"] > 0]
    score = max(0, 100 - sum(x["points"] for x in factors))
    completed = [c for c, ok in [
        ("Shipment details complete", bool(f) and not missing_fields), ("HS code confirmed by exporter", bool(s.confirmed_hs)),
        ("Commercial Invoice uploaded", "commercial_invoice" in docs), ("Packing List uploaded", "packing_list" in docs),
        ("Documents agree with each other", bool(docs) and not crit), ("Export policy checked", bool(plan.get("policies"))),
        ("Registrations identified", bool(plan.get("registrations"))), ("Destination rules checked", bool(plan.get("destination_rules")))] if ok]
    return {"score": float(score), "method": "100 minus listed deductions (each capped); see factors", "factors": factors,
            "what_if": ([{"action": f"Complete '{a['name']}'", "key": "action", "item": a["name"], "gain": min(5, 15 - 5 * (len(actions) - 1)) if len(actions) > 3 else 5,
                          "score_after": min(100, score + 5)} for a in actions]
                        + [{"action": x["fix"], "key": x["key"], "gain": x["points"], "score_after": min(100, score + x["points"])}
                           for x in factors if x["fix"] and x["key"] != "actions"]),
            "blocking": [x.message for x in crit] + ([] if s.confirmed_hs else ["HS code not confirmed"]) + [f"Pending: {a.get('name')}" for a in actions],
            "completed_checks": completed, "pending_actions": [a.get("name") for a in actions], "completed_actions": sorted(done_actions),
            "registrations_on_file": sorted(on_file)}


def _unreadable(shipment: Shipment) -> list[Finding]:
    """A file that was not recognised takes part in no check; say so instead of silently passing it."""
    return [Finding("unreadable_document", "warning", "documents",
                    f"'{d.filename}' was not recognised as an export document, so nothing in it has been checked.",
                    item_index=d.id, suggestion={"reason": "Upload a clearer copy, or set the document type in the Documents step."})
            for d in shipment.documents if d.doc_type == "unknown"]


def _key(x) -> tuple:
    return x.code, x.field, x.item_index, json.dumps(x.values or {}, sort_keys=True, default=str)


def incentive_estimate(shipment: Shipment, golden: dict) -> dict:
    """Incentives for the reconciled data, at the rate the user typed or the ICEGATE rate held now."""
    own, items = shipment.intake or {}, golden.get("items") or []
    if len(items) == 1:
        items = [dict(items[0], hs_code=shipment.confirmed_hs or items[0].get("hs_code"))]
    fxu = own.get("fx") or {}
    typed = bool(fxu.get("currency")) and fxu["currency"] == (golden.get("currency") or "").upper()
    return knowledge.incentives(items, golden.get("currency"), on=golden.get("commercial_invoice_date") or golden.get("purchase_order_date"), golden=golden,
                                exporter_category=own.get("exporter_category"),
                                fx_to_inr=fxu.get("rate") if typed else None, fx_reference=fxu.get("reference") if typed else None)


def analyze(db: Session, shipment: Shipment) -> dict:
    docs = [d for d in shipment.documents if d.doc_type != "unknown" and (d.fields or {})]
    # When an email and its attachment carry the same doc type, trust the attachment.
    used, set_findings = casefile.choose(docs)
    # The letter of credit is a set of conditions, not one more copy of the data: it never votes on a value.
    chosen = {k: d for k, d in used.items() if k != credit.LC}
    lc, lc_report, causes = used.get(credit.LC), None, None
    if chosen:
        golden, findings = reconcile([Doc(d.id, d.doc_type, d.fields, "ocr" in (d.extraction_method or "")) for d in chosen.values()], hs_lookup=knowledge.hs_lookup,
                                     declared=_declared(shipment, chosen), confirmed_hs=shipment.confirmed_hs or None,
                                     confirmed_lines=(shipment.intake or {}).get("hs_lines") or None)
        _no_removed_codes(findings)
        findings += _compare_intake(shipment, golden, chosen)
        findings += _omitted_lines(chosen, shipment.confirmed_hs)
        several = {f.item_index for f in set_findings if f.code == "several_documents"}
        for f in findings:  # one of two invoices is not wrong for being smaller than the order: never offer to overwrite it
            if several & set(f.suggestion.get("apply_to") or []) and "value" in f.suggestion and f.field.split(".")[-1] in ("qty", "amount", "packages", "net_wt_kg", "gross_wt_kg"):
                f.suggestion = {"reason": "There is more than one document of this type on the shipment. Settle that first.", "apply_to": f.suggestion["apply_to"]}
        causes = rootcause.explain([Doc(d.id, d.doc_type, d.fields) for d in chosen.values()], findings, golden)
        findings += set_findings + casefile.checks(db, shipment, docs, chosen)
    else:
        golden, findings = {"sources": {}}, []
        intake_f = (shipment.intake or {}).get("fields") or {}
        item = _intake_item(shipment)
        if item:
            golden.update({"items": [item], "destination_country": intake_f.get("destination_country"), "incoterm": intake_f.get("incoterm"),
                           "currency": (intake_f.get("fob_value") or {}).get("currency"), "port_loading": intake_f.get("port_loading"),
                           "port_discharge": intake_f.get("port_discharge"), "totals": {"amount": item.get("amount"), "qty": item.get("qty")},
                           "sources": {"all": "declared shipment details"}})
    if lc is not None:
        lc_report, lc_findings = credit.check(lc, chosen, golden, set((shipment.intake or {}).get("completed_actions") or []))
        findings += lc_findings if chosen else []
        golden["credit"] = {"number": lc.fields.get("doc_no"), "issued": lc.fields.get("date"), "goods": (lc.fields.get("credit") or {}).get("goods"),
                            "quote_goods": not any(r["key"] == "hs_code" and r["status"] == "problem" for r in lc_report["checks"])}
    findings += _unreadable(shipment)

    first = next((i.get("description") for i in golden.get("items", []) if i.get("description")), None)
    if chosen and first and not shipment.hs_recommendation:  # a shipment that starts from documents gets suggestions too
        from .intake import hs_recommend
        from .radar import product_memory

        shipment.hs_recommendation = hs_recommend(first, memory=product_memory(db))
    hs_codes = sorted({shipment.confirmed_hs} if shipment.confirmed_hs else {i.get("hs_code") for i in golden.get("items", []) if i.get("hs_code")})
    plan = knowledge.compliance_plan(hs_codes, golden.get("destination_country") or (shipment.intake or {}).get("fields", {}).get("destination_country"))
    inc = incentive_estimate(shipment, golden)
    from . import approval, radar

    on_file = radar.valid_kinds(db)
    for r in plan.get("registrations", []):
        r["on_file"] = r["name"] in on_file
    # keep status of previously resolved/ignored findings with the same code+field+item; ignored ones cost no readiness points
    # (an ignored finding comes back when the values behind it change)
    old = {_key(x): x.status for x in shipment.discrepancies}
    ready = readiness(shipment, [f for f in findings if old.get(_key(f)) != "ignored"], plan, casefile.covers(docs), on_file)
    shipment.discrepancies.clear()
    db.flush()
    for f in findings:
        shipment.discrepancies.append(Discrepancy(code=f.code, severity=f.severity, field=f.field, item_index=f.item_index,
                                                  message=f.message, values=f.values, suggestion=f.suggestion,
                                                  status=old[_key(f)] if old.get(_key(f)) in ("ignored", "review") else "open"))
    ignored = {_key(x) for x in shipment.discrepancies if x.status == "ignored"}
    counts = {s: sum(1 for f in findings if f.severity == s and _key(f) not in ignored) for s in ("critical", "warning", "info")}
    shipment.golden_record = golden
    if chosen and first and shipment.title in ("", "New export shipment"):  # created by dropping files: name it after what they say
        short = lambda p: re.sub(r"\s*\(.*?\)|,.*$", "", p or "").strip()  # noqa: E731
        route = " → ".join(x for x in (short(golden.get("port_loading")), short(golden.get("port_discharge"))) if x)
        shipment.title = " · ".join(x for x in (first, route) if x)[:200]
    shipment.readiness_score = ready["score"]
    shipment.buyer = golden.get("buyer") or shipment.buyer
    shipment.exporter = golden.get("seller") or shipment.exporter
    shipment.destination_country = golden.get("destination_country") or shipment.destination_country
    shipment.status = ("verified" if chosen and counts["critical"] == 0 and counts["warning"] == 0
                       else "review" if chosen or shipment.confirmed_hs else "draft")
    shipment.analysis = {"counts": counts, "documents_used": {k: v.id for k, v in used.items()}, "compliance": plan,
                         "credit": lc_report, "root_causes": causes,
                         "incentives": inc, "readiness": ready["score"], "readiness_detail": ready}
    audit(db, shipment.id, "shipment_analyzed", readiness=ready["score"], **counts)
    a = shipment.approval or {}
    if a and a.get("fingerprint") != approval.reviewed(shipment) and not a.get("superseded_logged"):
        shipment.approval = {**a, "superseded_logged": True}
        audit(db, shipment.id, "approval_superseded", approved_by=a.get("by"), approved_at=a.get("at"))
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
        before = doc.fields or {}
        f = dict(before)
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
        record_corrections(doc, before, f, sug.get("reason") or disc.message)
        doc.fields = f
        changed.append(doc.id)
    disc.status = "resolved"
    audit(db, shipment.id, "suggestion_applied", discrepancy=disc.code, field=disc.field, value=sug.get("value"), documents=changed)
    return changed
