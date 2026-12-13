"""Proof pack: one PDF per shipment that explains why the data was filed the way it was.

Everything comes from what LogiSEAL already stored: the shipment, its documents (and a SHA-256 of each stored original
file), the corrections recorded on documents, the analysis (rules, sources, incentives) and the audit log. Nothing is
invented; where something was not recorded the pack says so.
"""
from __future__ import annotations

import re
import hashlib
import io
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..models import Shipment
from . import approval, evidence, knowledge
from .docgen import BLUE, GRID, NAVY

NOTICE = "Prepared from documents and official sources stored in LogiSEAL. Not a customs decision."
METHOD = {"rules": "Rules", "ocr+rules": "OCR then rules", "rules+llm": "Rules plus language model"}
DOC_TYPE = lambda t: (t or "unknown").replace("_", " ").capitalize()  # noqa: E731
STATUS = {"open": "Open", "resolved": "Corrected", "ignored": "Ignored", "review": "Manual review"}
ACTION = {"suggestion_applied": "Fix applied", "discrepancy_ignore": "Difference ignored", "discrepancy_review": "Marked for manual review",
          "discrepancy_reopen": "Difference reopened", "hs_confirmed_by_exporter": "HS code confirmed", "data_approved": "Data approved",
          "approval_superseded": "Approval superseded", "exchange_rate_entered": "Exchange rate entered", "document_processed": "Document read",
          "document_edited": "Document edited", "shipment_analyzed": "Shipment checked", "shipment_created": "Shipment created",
          "shipment_created_from_request": "Shipment created", "document_generated": "Document generated"}


def _ts(v) -> str:
    if isinstance(v, str):
        try:
            v = datetime.fromisoformat(v)
        except ValueError:
            return v
    return v.astimezone(timezone.utc).strftime("%d-%b-%Y %H:%M UTC") if isinstance(v, datetime) else "not recorded"


def sha256_of(path: str) -> str:
    """SHA-256 of the stored original file, read in chunks. Says so plainly when the file is gone."""
    p = Path(path or "")
    if not p.is_file():
        return "stored file not found"
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def changed_since_upload(path: str) -> bool:
    """The stored name carries the start of the file's SHA-256 taken at upload (see pipeline.process_file)."""
    m = re.match(r"\d+_([0-9a-f]{16})_", Path(path or "").name)
    return bool(m) and Path(path).is_file() and not sha256_of(path).startswith(m.group(1))


def _val(v) -> str:
    if v is None or v == "":
        return "not stated"
    if isinstance(v, float) and v.is_integer():
        return f"{int(v):,}"
    return str(v)


def _cite(cs) -> str:
    return "; ".join(f"{c['title']}, p.{c['page']}" for c in cs or []) or "—"


def _how(x: dict) -> str:
    v = x.get("verification") or ("verified_on_page" if x.get("verified") else "")
    return "Verified on the cited page" if v == "verified_on_page" else (v.replace("_", " ").capitalize() if v and v != "no_source" else "") or "Not verified"


def _detail(d: dict) -> str:
    return "; ".join(f"{k}: {_val(v if not isinstance(v, (list, dict)) else str(v))}" for k, v in (d or {}).items())[:220]


def _correction_time(events: list, doc_id: int, path: str, used: set) -> str:
    """Time of the audit event that matches a correction on a document (the same field, not used twice)."""
    leaf = path if "." not in path or path.startswith("totals.") else path.rsplit(".", 1)[-1]
    for i, e in enumerate(events):
        if i in used:
            continue
        d = e.detail or {}
        if e.action == "suggestion_applied" and doc_id in (d.get("documents") or []) and d.get("field") == leaf:
            used.add(i)
            return _ts(e.created_at)
        if e.action == "document_edited" and d.get("document_id") == doc_id and (path.split(".")[0] in (d.get("keys") or []) or leaf in (d.get("keys") or [])):
            return _ts(e.created_at)
    return "not recorded"


def proof_pack_pdf(s: Shipment, events: list) -> bytes:
    """Build the PDF. `events` are this shipment's AuditLog rows in any order."""
    events = sorted(events, key=lambda e: (e.created_at, e.id))
    ss = getSampleStyleSheet()
    small = ParagraphStyle("s", parent=ss["Normal"], fontSize=8.5, leading=11)
    note = ParagraphStyle("n", parent=small, textColor=colors.HexColor("#475467"))
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=19, textColor=NAVY, spaceAfter=2, alignment=0)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12, textColor=NAVY, spaceBefore=12, spaceAfter=4)
    h3 = ParagraphStyle("h3", parent=ss["Heading3"], fontSize=9.5, textColor=BLUE, spaceBefore=6, spaceAfter=3)
    mono = ParagraphStyle("m", parent=small, fontName="Courier", fontSize=6)

    def P(t, st=small):
        return Paragraph(escape(str(t if t not in (None, "") else "—")).replace("\n", "<br/>"), st)

    def table(rows, widths, head=True, mono_cols=()):
        data = [[P(c, mono if (j in mono_cols and i > 0) else small) for j, c in enumerate(r)] for i, r in enumerate(rows)]
        t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1 if head else 0)
        st = [("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "TOP")]
        st += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EAF3FB"))] if head else [("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EAF3FB"))]
        t.setStyle(TableStyle(st))
        return t

    g, a = s.golden_record or {}, s.analysis or {}
    comp, inc = a.get("compliance") or {}, a.get("incentives") or {}
    ap, st = s.approval or {}, approval.state(s)
    cur = g.get("currency") or ""
    total = (g.get("totals") or {}).get("amount")
    docs = sorted(s.documents, key=lambda d: d.id)
    docname = {d.id: d.filename for d in docs}
    story: list = []

    # ---- 1. Cover
    story += [Paragraph("PROOF PACK", h1), Paragraph(f"{escape(s.reference)} · {escape(s.title or '')}", small), Spacer(1, 6)]
    if st["status"] == "approved":
        appr = f"Approved by {st['by']}" + (f", {st['role']}" if st.get("role") else "") + f" on {_ts(st['at'])}. The data has not changed since approval."
    elif st["status"] == "superseded":
        appr = (f"Superseded. Approved by {st['by']}" + (f", {st['role']}" if st.get("role") else "") + f" on {_ts(st['at'])}, "
                + (f"but something was changed on {_ts(st['broken_at'])}" if st.get("broken_at") else "but the data, documents or details changed after that")
                + ", so the approval no longer applies. A person has to approve again.")
    else:
        appr = "Not approved. No one has approved the data for this shipment."
        if st.get("blockers"):
            appr += " Open points: " + "; ".join(st["blockers"]) + "."
    story.append(table([
        ["Shipment reference", s.reference], ["Title", s.title], ["Exporter", s.exporter or g.get("seller")], ["Buyer", s.buyer or g.get("buyer")],
        ["Destination", s.destination_country or g.get("destination_country")], ["Incoterm", g.get("incoterm")],
        ["Value", f"{cur} {total:,.2f}".strip() if total else "not stated"], ["Generated at", _ts(datetime.now(timezone.utc))],
        ["Readiness score", f"{round(s.readiness_score)} / 100  (preparation score, not customs clearance)"],
        ["Approval status", appr],
        *([["Bank account changed", f"Invoice: account {bank['now']}. Last approved order ({bank['reference']}): account {bank['before']}. Reason given at approval: {bank['reason']}"]] if (bank := ap.get("bank_change")) else []),
        ["Approval fingerprint (at approval)", ap.get("fingerprint") or "none, not approved"],
        ["Fingerprint of the data now", approval.reviewed(s)],
    ], [52, 130], head=False, mono_cols=()))
    same = ap.get("fingerprint") == approval.reviewed(s) if ap else None
    story.append(Paragraph("The two fingerprints are a short code made from everything the approver reviewed (data, documents, declared details). "
                           + ("They match, so nothing changed after approval." if same and st["status"] == "approved" else "They match again, but the data was changed in between, so the approval stays withdrawn." if same else "They differ, so something changed after approval." if same is False
                              else "There is no approval to compare against."), note))

    # ---- 2. Documents received
    story.append(Paragraph("1. Documents received", h2))
    rows = [["File", "Type", "How it was read", "Uploaded", "SHA-256 of the stored original"]]
    for d in docs:
        rows.append([d.filename, DOC_TYPE(d.doc_type), METHOD.get(d.extraction_method, d.extraction_method), _ts(d.created_at),
                     ("CHANGED SINCE UPLOAD: " if changed_since_upload(d.stored_path) else "") + sha256_of(d.stored_path)])
    story.append(table(rows if docs else rows + [["No documents uploaded", "", "", "", ""]], [34, 20, 18, 22, 88], mono_cols=(4,)))
    story.append(Paragraph("Each stored file was compared with the SHA-256 taken at upload; a file that no longer matches is marked. Recompute the SHA-256 of a file you hold; if it equals the value above, it is the same file that was read.", note))

    # ---- 3. HS code
    story.append(Paragraph("2. HS code", h2))
    hs = s.confirmed_hs
    row = knowledge.hs_lookup(hs) if hs else None
    lines = [i for i in g.get("items") or [] if i.get("hs_code")]
    pol = next((p for p in comp.get("policies") or [] if p.get("hs_code") == hs and p.get("policy") != "Omitted" and not p.get("title")), None)
    hs_rows = [["Confirmed HS code", hs or "Not confirmed"], ["Official description", (row or {}).get("description") or "not available"]]
    if hs and {i["hs_code"] for i in lines} != {hs}:  # goods lines with codes of their own
        hs_rows = [["HS code of each goods line", "\n".join(f"{i['hs_code']}: {i.get('description') or 'goods line'} ({(knowledge.hs_lookup(i['hs_code']) or {}).get('description') or 'no official description'})" for i in lines) or "none on the papers"]]
    if pol:
        hs_rows += [["Export policy", f"{pol['policy']}. Source: {_cite(pol.get('citations')) if pol.get('citations') else pol.get('source')}"]]
    ts = evidence.tariff_status(hs) if hs else None
    om = next((p for p in comp.get("policies") or [] if p.get("policy") == "Omitted"), None)
    if ts and ts.get("status") == "omitted":
        hs_rows.append(["Removed-code finding", f"{ts['statement']} Source: {_cite(ts.get('citations'))}" + (f" Replacement lines: {', '.join(ts['replaced_by'])}." if ts.get("replaced_by") else "")])
    elif om:
        hs_rows.append(["Removed-code finding", om["note"]])
    else:
        hs_rows.append(["Removed-code finding", "None. The tariff line is not recorded as omitted in the stored sources."])
    story.append(table(hs_rows, [52, 130], head=False))

    # ---- 4. Differences and decisions
    story.append(Paragraph("3. Differences found and what was decided", h2))
    story.append(Paragraph("3a. Differences currently on the shipment", h3))
    rows = [["Severity", "Difference", "Value per document", "Suggestion and reason", "Status"]]
    for d in sorted(s.discrepancies, key=lambda x: ("critical", "warning", "info").index(x.severity) if x.severity in ("critical", "warning", "info") else 3):
        vals = "\n".join(f"{DOC_TYPE(k)}: {_val(v)}" for k, v in (d.values or {}).items() if k != "replaced_by") or "—"
        sug = d.suggestion or {}
        sg = (f"Suggested: {_val(sug['value'])}. " if "value" in sug else "") + (sug.get("reason") or "")
        rows.append([d.severity, d.message, vals, sg.strip() or "none", STATUS.get(d.status, d.status)])
    story.append(table(rows if len(rows) > 1 else rows + [["—", "No differences are currently open or flagged.", "", "", ""]], [17, 58, 44, 43, 20]))

    story.append(Paragraph("3b. Corrections applied to documents (old value to new value)", h3))
    used: set = set()
    rows = [["Document", "Field", "Old value", "New value", "Reason", "When", "Who"]]
    for d in docs:
        for c in (d.fields or {}).get("_corrections") or []:
            rows.append([d.filename, c.get("path"), _val(c.get("from")), _val(c.get("to")), c.get("reason"), _correction_time(events, d.id, c.get("path") or "", used),
                         "not recorded"])
    story.append(table(rows if len(rows) > 1 else rows + [["No corrections were applied.", "", "", "", "", "", ""]], [30, 26, 17, 17, 42, 28, 22]))
    story.append(Paragraph("Status of each applied correction: corrected. The app does not record which user applied a fix, so the Who column says not recorded.", note))

    story.append(Paragraph("3c. Decisions recorded in the audit log", h3))
    keep = {"suggestion_applied": "Corrected", "discrepancy_ignore": "Ignored", "discrepancy_review": "Manual review", "discrepancy_reopen": "Reopened",
            "hs_confirmed_by_exporter": "HS confirmed", "exchange_rate_entered": "Exchange rate entered", "data_approved": "Approved", "approval_superseded": "Superseded", "document_removed": "Document removed"}
    rows = [["When", "Decision", "Detail"]] + [[_ts(e.created_at), keep[e.action], _detail(e.detail)] for e in events if e.action in keep]
    story.append(table(rows if len(rows) > 1 else rows + [["—", "No decisions recorded", ""]], [34, 32, 116]))

    # ---- 5. Rules checked
    story.append(Paragraph("4. Rules checked", h2))
    story.append(Paragraph(f"Rule base version {comp.get('rule_version', '—')}. Each line shows whether the official source was verified on the cited page.", note))
    rows = [["Check", "Item", "Result", "Official source", "Verified?"]]
    for p in comp.get("policies") or []:
        rows.append(["Export policy" if not p.get("title") and p.get("policy") != "Omitted" else "Condition", p.get("title") or p.get("name") or p["hs_code"],
                     f"{p['policy']}. {p.get('note') or ''}".strip(), _cite(p.get("citations")) if p.get("citations") else p.get("source"), _how(p)])
    for r in comp.get("registrations") or []:
        rows.append(["Registration", r["name"], ("On file. " if r.get("on_file") else "") + f"Severity: {r.get('severity')}", r.get("source"), _how(r)])
    for d in comp.get("documents") or []:
        rows.append(["Mandatory document", d["name"], d.get("note") or "", f"Applies to: {d.get('scope')}", "Not verified"])
    for r in comp.get("destination_rules") or []:
        rows.append(["Destination rule", r["name"], f"Severity: {r.get('severity')}", r.get("source"), _how(r)])
    story.append(table(rows if len(rows) > 1 else rows + [["—", "No rules recorded", "", "", ""]], [22, 36, 52, 46, 26]))

    story.append(Paragraph("Incentives", h3))
    rows = [["Scheme", "Rate", "Basis", "Source", "Estimate"]]
    for ln in inc.get("lines") or []:
        for sc in ln["schemes"]:
            rate = f"{sc['rate_pct']}%" if sc.get("rate_pct") is not None else sc.get("rate_text") or "not shown"
            why = sc.get("message") or sc.get("reason")
            amount = f"INR {sc['benefit_inr']:,}" if sc.get("benefit_inr") is not None else ("not calculated: " + why if why else "not calculated")
            rows.append([f"{sc['scheme']} ({ln['hs_code']})", rate, sc.get("basis") or sc.get("message") or "", _cite(sc.get("citations")), amount])
    story.append(table(rows if len(rows) > 1 else rows + [["—", "", "No incentive line assessed", "", ""]], [30, 20, 60, 46, 26]))
    if inc.get("total_benefit_inr") is not None:
        story.append(Paragraph(f"RoDTEP and drawback estimate computed by the app: INR {inc['total_benefit_inr']:,}. Exchange-rate note: {escape(inc.get('fx_note') or '—')}", small))
    else:
        story.append(Paragraph("No incentive amount was calculated by the app, so none is shown. " + escape(inc.get("fx_note") or ""), small))

    # ---- 6. Timeline
    story.append(Paragraph("5. Activity timeline", h2))
    rows = [["Time", "Action", "Detail"]] + [[_ts(e.created_at), ACTION.get(e.action, e.action.replace("_", " ").capitalize()),
                                              _detail({k: (docname.get(v, v) if k == "document_id" else v) for k, v in (e.detail or {}).items()})] for e in events]
    story.append(table(rows, [34, 38, 110]))
    story.append(Spacer(1, 8))
    story.append(KeepTogether([Paragraph("This pack lists what LogiSEAL stored and what it computed from official sources. It is a preparation record. "
                                         "Customs decides; the exporter or customs broker files.", note)]))

    def footer(c, doc):
        c.saveState()
        c.setStrokeColor(GRID)
        c.line(16 * mm, 17 * mm, A4[0] - 16 * mm, 17 * mm)
        c.setFont("Helvetica", 7.5)
        c.setFillColor(colors.HexColor("#475467"))
        c.drawString(16 * mm, 13 * mm, f"LogiSEAL proof pack · {s.reference} · page {doc.page}")
        c.drawString(16 * mm, 9.5 * mm, NOTICE)
        c.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=22 * mm,
                            title=f"Proof pack {s.reference}", author="LogiSEAL")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
