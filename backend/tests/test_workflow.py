"""Approval, versioned documents, provenance, radar, passport, uploads and the neutral v1 API."""
import base64
import io
import os
import tempfile
from pathlib import Path

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/workflow.db")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Shipment  # noqa: E402
from app.services import handoff, knowledge  # noqa: E402
from app.services.intake import hs_recommend, parse  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[1] / "sample_docs"
BASMATI = ["01_Purchase_Order.pdf", "02_Commercial_Invoice.pdf", "03_Packing_List.xlsx"]
PERSON = {"name": "Asha Rao", "role": "Export manager"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def seed(c) -> int:
    return c.post("/api/demo/seed", params={"set": "basmati"}).json()["shipment_id"]


def get(c, sid):
    return c.get(f"/api/shipments/{sid}").json()


def make_ready(c, sid, hs="10063012"):
    c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": hs})
    c.post(f"/api/shipments/{sid}/fix-all")


def pdf_text(data: bytes) -> str:
    with pymupdf.open(stream=data, filetype="pdf") as d:
        return " ".join(p.get_text() for p in d)


def audit_actions(c, sid):
    return [a["action"] for a in c.get(f"/api/shipments/{sid}/audit").json()]


# ------------------------------------------------------------------ approval and versioned documents
def test_approval_needs_resolved_criticals_and_is_superseded_by_changes(client):
    c = client
    sid = seed(c)
    assert get(c, sid)["approval"]["status"] == "not_approved"
    r = c.post(f"/api/shipments/{sid}/approve", json=PERSON)
    assert r.status_code == 409 and "critical" in r.json()["detail"]
    assert get(c, sid)["approval"]["status"] == "not_approved"
    make_ready(c, sid)
    r = c.post(f"/api/shipments/{sid}/approve", json=PERSON)
    assert r.status_code == 200
    a = r.json()["approval"]
    assert a["status"] == "approved" and a["by"] == "Asha Rao" and a["role"] == "Export manager" and a["blockers"] == []
    c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063092"})  # a data change
    assert get(c, sid)["approval"]["status"] == "superseded"
    c.post(f"/api/shipments/{sid}/analyze")
    assert audit_actions(c, sid).count("approval_superseded") == 1


def test_draft_and_approved_pdfs_are_versioned(client):
    c = client
    sid = seed(c)
    make_ready(c, sid)
    draft = c.get(f"/api/shipments/{sid}/generate/commercial_invoice")
    assert draft.status_code == 200 and draft.content[:4] == b"%PDF"
    t = pdf_text(draft.content)
    assert "DRAFT" in t and "NOT APPROVED" in t and "data not approved" in t
    assert c.get(f"/api/shipments/{sid}/generate/commercial_invoice").content == draft.content  # unchanged: reused, not regenerated
    rows = c.get(f"/api/shipments/{sid}/generated").json()
    assert [(r["kind"], r["version"], r["status"]) for r in rows] == [("commercial_invoice", 1, "draft")]
    assert c.post(f"/api/shipments/{sid}/approve", json=PERSON).status_code == 200
    final = c.get(f"/api/shipments/{sid}/generate/commercial_invoice")
    t = pdf_text(final.content)
    assert "Data approved by Asha Rao" in t and "NOT APPROVED" not in t
    rows = {r["version"]: r for r in c.get(f"/api/shipments/{sid}/generated").json()}
    assert rows[1]["status"] == "superseded" and rows[2]["status"] == "approved" and rows[2]["approved_by"] == "Asha Rao"
    assert not rows[2]["needs_regeneration"]
    assert c.get(f"/api/shipments/{sid}/generate/commercial_invoice").content == final.content
    assert len(c.get(f"/api/shipments/{sid}/generated").json()) == 2
    assert c.get(f"/api/generated/{rows[1]['id']}/file").content == draft.content
    # new data: the approved version is superseded and flagged for regeneration
    c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063092"})
    rows = {r["version"]: r for r in c.get(f"/api/shipments/{sid}/generated").json()}
    assert rows[2]["status"] == "superseded" and rows[2]["needs_regeneration"]
    assert c.get(f"/api/shipments/{sid}/generate/packing_list").status_code == 200
    assert c.get(f"/api/shipments/{sid}/generate/nonsense").status_code == 400


# ------------------------------------------------------------------ provenance and corrections
def test_provenance_pdf_and_excel_and_corrections(client):
    c = client
    sid = seed(c)
    docs = {d["filename"]: d for d in get(c, sid)["documents"]}
    inv = c.get(f"/api/documents/{docs['02_Commercial_Invoice.pdf']['id']}/provenance").json()
    assert inv["doc_no"].startswith("page ") and inv["incoterm"].startswith("page ")
    pl = c.get(f"/api/documents/{docs['03_Packing_List.xlsx']['id']}/provenance").json()
    assert pl and all("!" in w for w in pl.values())
    make_ready(c, sid)
    d = c.get(f"/api/documents/{docs['02_Commercial_Invoice.pdf']['id']}").json()
    corr = {x["path"]: x for x in d["fields"]["_corrections"]}
    assert corr["incoterm"]["from"] == "CIF" and corr["incoterm"]["to"] == "FOB" and corr["incoterm"]["reason"]
    assert any(p.startswith("items.") for p in corr) and any(p.startswith("totals.") for p in corr)
    # the original is untouched and still locates the original value
    assert c.get(f"/api/documents/{d['id']}/file").content == (SAMPLES / "02_Commercial_Invoice.pdf").read_bytes()
    assert c.get(f"/api/documents/{d['id']}/provenance").json()["incoterm"].startswith("page ")
    r = c.patch(f"/api/documents/{d['id']}", json={"fields": {"payment_terms": "30 days"}}).json()
    assert any(x["path"] == "payment_terms" and x["to"] == "30 days" for x in r["fields"]["_corrections"])
    assert c.get("/api/documents/999999/provenance").status_code == 404


# ------------------------------------------------------------------ radar, passport, what-if, requirement map, masters
def test_radar_flags_omitted_basmati_line(client):
    c = client
    sid = seed(c)
    ev = c.get("/api/radar").json()["events"]
    assert [e["effective"] for e in ev] == sorted((e["effective"] for e in ev), reverse=True)
    assert {e["kind"] for e in ev} == {"Tariff lines", "Export policy", "Scheme validity"}
    tariff = next(e for e in ev if e["id"] == "tariff:rodtep_tariff_changes_2025")
    mine = next(a for a in tariff["affected"] if a["id"] == sid)
    assert "10063020" in mine["reason"] and "10" in tariff["chapters"] and tariff["citation"]["page"]
    assert all(e["citation"] for e in ev)
    # not shipped to Europe: the rice inspection condition does not list this shipment
    pol = next(e for e in ev if e["kind"] == "Export policy")
    assert sid not in {a["id"] for a in pol["affected"]}


def test_passport_raises_readiness_and_expiry_does_not_count(client):
    c = client
    s = c.post("/api/shipments/from-intake", json={"text": "Export 30 tonnes of basmati rice to Jebel Ali, UAE by sea, FOB USD 36,000"}).json()
    sid = s["id"]
    s = c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063012"}).json()
    base = s["readiness_score"]
    assert "APEDA RCMC" in s["analysis"]["readiness_detail"]["pending_actions"]
    p = c.get("/api/passport").json()
    assert "APEDA RCMC" in p["kinds"] and not any("contract registration" in k for k in p["kinds"])
    assert c.post("/api/passport", json={"kind": "Made-up licence", "number": "1", "valid_to": None}).status_code == 422
    r = c.post("/api/passport", json={"kind": "APEDA RCMC", "number": "RCMC/1", "valid_to": "2020-01-01"}).json()
    assert r["registrations"][0]["status"] == "expired" and r["shipments_rechecked"] >= 1
    assert get(c, sid)["readiness_score"] == base
    r = c.post("/api/passport", json={"kind": "APEDA RCMC", "number": "RCMC/1", "valid_to": "2099-01-01"}).json()
    assert len([x for x in r["registrations"] if x["kind"] == "APEDA RCMC"]) == 1  # upsert
    reg = r["registrations"][0]
    assert reg["status"] == "valid" and reg["days_left"] > 30
    now = get(c, sid)
    assert now["readiness_score"] == base + 5
    assert any(x["name"] == "APEDA RCMC" and x["on_file"] for x in now["analysis"]["compliance"]["registrations"])
    d = c.delete(f"/api/passport/{reg['id']}").json()
    assert d["registrations"] == [] and d["shipments_rechecked"] >= 1
    assert get(c, sid)["readiness_score"] == base


def test_what_if_and_requirement_map(client):
    c = client
    sid = seed(c)
    make_ready(c, sid)
    w = c.get(f"/api/shipments/{sid}/what-if").json()
    assert "10063012" in w["hs_codes"] and w["note"]
    assert {m["destination"] for m in w["markets"]} == set(knowledge.rules()["destinations"])
    assert [m["destination"] for m in w["markets"] if m["current"]] == ["UAE"]
    uae = next(m for m in w["markets"] if m["destination"] == "UAE")
    assert uae["fta"] == "India–UAE CEPA" and uae["origin_certificate"]
    assert {x["category"] for x in w["categories"]} == {"DTA", "AA", "EOU", "SEZ"}
    assert all(x["label"] and isinstance(x["rates"], list) for x in w["categories"])
    m = c.get("/api/requirement-map", params={"hs": "10063012", "destination": "UAE", "category": "DTA"}).json()
    ids = {n["id"] for n in m["nodes"]}
    assert {"hs", "chapter", "market", "scheme:rodtep"} <= ids and any(i.startswith("reg:") for i in ids)
    assert all(0 <= n["col"] <= 3 and isinstance(n["verified"], bool) for n in m["nodes"])
    assert all(e["from"] in ids and e["to"] in ids and e["why"] for e in m["edges"])
    rod = next(n for n in m["nodes"] if n["id"] == "scheme:rodtep")
    assert rod["citations"]
    assert c.get("/api/requirement-map", params={"hs": "99999999"}).status_code == 404


def test_masters_only_from_approved_shipments(client):
    c = client
    sid = seed(c)
    ref = get(c, sid)["reference"]
    make_ready(c, sid)

    def refs():
        m = c.get("/api/masters").json()
        return {x["last_reference"] for k in ("customers", "exporters", "products") for x in m[k]}

    assert ref not in refs()
    c.post(f"/api/shipments/{sid}/approve", json=PERSON)
    m = c.get("/api/masters").json()
    assert ref in refs()
    ex = next(x for x in m["exporters"] if x["last_reference"] == ref)
    assert ex["iec"] == "0512345678" and ex["shipments"] >= 1
    assert any(p["hs_code"] == "10063012" and p["last_price"] for p in m["products"] if p["last_reference"] == ref)
    c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063092"})  # supersedes the approval
    assert ref not in refs()


# ------------------------------------------------------------------ uploads
def stored(sid: int) -> list[str]:
    return [p.name for p in Path(get_settings().storage_dir).glob(f"{sid}_*")]


def test_bad_uploads_are_refused_and_nothing_is_stored(client):
    c = client
    sid = c.post("/api/shipments", json={"title": "uploads"}).json()["id"]
    before = stored(sid)  # the folder can hold files of earlier test databases
    good = ("files", ("03_Packing_List.xlsx", (SAMPLES / "03_Packing_List.xlsx").read_bytes()))
    bad = {"program.exe": b"MZ\x90\x00\x03", "fake.pdf": b"this is plain text", "empty.pdf": b"", "broken.docx": b"PK\x03\x04 not a zip",
           "fake.png": b"GIF89a....", "binary.txt": b"abc\x00\x01\x02"}
    for name, data in bad.items():
        r = c.post(f"/api/shipments/{sid}/documents", files=[good, ("files", (name, data))])  # one bad file refuses the whole batch
        assert r.status_code == 415, name
        assert name in r.json()["detail"]
    assert get(c, sid)["documents"] == [] and stored(sid) == before


def test_real_docx_invoice_is_read(client):
    import docx

    d = docx.Document()
    d.add_paragraph("COMMERCIAL INVOICE")
    d.add_paragraph("Invoice No: WD-001")
    d.add_paragraph("Date: 05-12-2026")
    d.add_paragraph("Incoterm: FOB")
    d.add_paragraph("Currency: USD")
    t = d.add_table(rows=1, cols=6)
    for i, h in enumerate(["Description", "HS Code", "Qty", "Unit", "Rate (USD)", "Amount (USD)"]):
        t.rows[0].cells[i].text = h
    for row in (["Steam basmati rice", "10063092", "5000", "KG", "1.20", "6000"], ["Golden sella basmati rice", "10063012", "2000", "KG", "1.50", "3000"]):
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = v
    buf = io.BytesIO()
    d.save(buf)
    c = client
    sid = c.post("/api/shipments", json={"title": "word"}).json()["id"]
    r = c.post(f"/api/shipments/{sid}/documents", files=[("files", ("invoice.docx", buf.getvalue()))])
    assert r.status_code == 200
    doc = r.json()[0]
    assert doc["source_format"] == "word" and doc["doc_type"] == "commercial_invoice"
    items = doc["fields"]["items"]
    assert [(i["hs_code"], i["qty"], i["amount"]) for i in items] == [("10063092", 5000, 6000), ("10063012", 2000, 3000)]
    assert doc["fields"]["incoterm"] == "FOB"
    text = c.get(f"/api/documents/{doc['id']}/text").json()["text"]
    assert text.index("WD-001") < text.index("Steam basmati rice")  # document order


def test_email_attachment_that_is_not_supported_is_skipped(client):
    from email.message import EmailMessage

    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "a@example.com", "b@example.com", "Shipping instructions"
    m.set_content("Please ship FOB Nhava Sheva.")
    m.add_attachment(b"MZ\x90\x00", maintype="application", subtype="octet-stream", filename="tool.exe")
    m.add_attachment((SAMPLES / "03_Packing_List.xlsx").read_bytes(), maintype="application", subtype="octet-stream", filename="pl.xlsx")
    c = client
    sid = c.post("/api/shipments", json={"title": "mail"}).json()["id"]
    r = c.post(f"/api/shipments/{sid}/documents", files=[("files", ("instr.eml", m.as_bytes()))])
    assert r.status_code == 200 and sorted(d["filename"] for d in r.json()) == ["instr.eml", "pl.xlsx"]
    assert "attachment_skipped" in audit_actions(c, sid)


# ------------------------------------------------------------------ v1 integration API
def b64(name: str) -> dict:
    return {"filename": name, "base64": base64.b64encode((SAMPLES / name).read_bytes()).decode()}


def test_v1_round_trip_and_workbook(client):
    c = client
    r = c.post("/api/v1/shipments", json={"reference": "API-RT-1", "title": "API test", "documents": [b64(BASMATI[0]), b64(BASMATI[1])]})
    assert r.status_code == 200
    p = r.json()
    assert p["schema"] == "logiseal.shipment/v1" and p["reference"] == "API-RT-1" and len(p["source_documents"]) == 2
    r = c.post("/api/v1/shipments", json={"reference": "API-RT-1", "documents": [b64(BASMATI[2])]})
    assert r.json()["shipment_id"] == p["shipment_id"] and len(r.json()["source_documents"]) == 3
    got = c.get("/api/v1/shipments/API-RT-1").json()
    assert got["items"] and got["approval"]["status"] == "not_approved" and got["open_issues"]
    wb = c.get("/api/v1/shipments/API-RT-1/workbook")
    assert wb.status_code == 200 and wb.content[:2] == b"PK"
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(wb.content))
    assert {"Shipment", "Items", "Open issues", "Source documents"} <= set(book.sheetnames)
    assert "NOT APPROVED" in str([r for r in book["Shipment"].iter_rows(values_only=True)])
    assert c.get("/api/v1/shipments/NOPE").status_code == 404 and c.get("/api/v1/shipments/NOPE/workbook").status_code == 404


def test_v1_rejections_store_nothing(client):
    c = client
    ok = b64(BASMATI[0])
    assert c.post("/api/v1/shipments", json={"reference": "API-BAD", "documents": [ok, {"filename": "x.pdf", "base64": "@@not base64@@"}]}).status_code == 422
    bad = {"filename": "evil.pdf", "base64": base64.b64encode(b"MZ....").decode()}
    r = c.post("/api/v1/shipments", json={"reference": "API-BAD", "documents": [ok, bad]})
    assert r.status_code == 415
    assert c.get("/api/v1/shipments/API-BAD").status_code == 404


def test_workbook_never_writes_formulas(client):
    from openpyxl import load_workbook

    c = client
    c.post("/api/v1/shipments", json={"reference": "API-FORMULA", "documents": [b64(BASMATI[1])]})
    with SessionLocal() as db:
        s = db.query(Shipment).filter_by(reference="API-FORMULA").one()
        g = dict(s.golden_record)
        g["buyer_details"] = {**(g.get("buyer_details") or {}), "name": "=HYPERLINK(\"http://x\",\"y\")"}
        s.golden_record = g
        db.commit()
        assert handoff._cell("=1+1") == "'=1+1" and handoff._cell("@x") == "'@x" and handoff._cell(5) == 5
    book = load_workbook(io.BytesIO(c.get("/api/v1/shipments/API-FORMULA/workbook").content))
    cells = [x for ws in book.worksheets for row in ws.iter_rows() for x in row if x.value is not None]
    assert not any(x.data_type == "f" for x in cells)
    assert not any(isinstance(x.value, str) and x.value.startswith("=") for x in cells)
    assert any("HYPERLINK" in str(x.value) for x in cells)


# ------------------------------------------------------------------ intake
def test_intake_pallets_of_tiles_to_kenya():
    r = parse("12 pallets of ceramic tiles to kenya, about 18k dollars, CIF mombasa")
    f = r["fields"]
    assert f["destination_country"] == "Kenya" and f["product"] == "ceramic tiles" and f["incoterm"] == "CIF"
    assert f["fob_value"]["amount"] == 18000 and f["fob_value"]["currency"] == "USD" and f["fob_value"]["basis"] == "CIF"
    assert f["quantity"] == {"value": 12.0, "unit": "PALLET"}
    assert any("CIF" in q["question"] for q in r["questions"])
    cands = r["hs"]["candidates"]
    assert cands and all(c["hs_code"].startswith("69") for c in cands)
    assert not any(c["hs_code"][:2] in ("61", "62", "73") for c in cands)  # no T-shirts, no screws and bolts


def test_unknown_product_has_no_match():
    h = hs_recommend("blorptastic widget")
    assert h["no_match"] and h["candidates"] == [] and h["needs_clarification"] and h["question"]
    assert parse("export blorptastic widget to Kenya")["hs"]["no_match"]
    assert knowledge.hs_search("blorptastic widget") == []


def test_plain_rice_never_offers_legacy_lines_and_basmati_needs_a_choice():
    for q in ("rice", "basmati rice (1121 golden sella and Pusa steam)"):
        cands = hs_recommend(q)["candidates"]
        assert cands and "10063020" not in {c["hs_code"] for c in cands}
    r = knowledge.hs_search("basmati rice (1121 golden sella and Pusa steam)")
    assert [x["hs_code"] for x in r[:2]] == ["10063012", "10063092"] or {x["hs_code"] for x in r[:2]} == {"10063012", "10063092"}
    assert r[0]["score"] >= 70
    assert hs_recommend("basmati rice (1121 golden sella and Pusa steam)")["needs_clarification"]


def test_cif_invoice_gets_no_rodtep_figure():
    g = {"incoterm": "CIF"}
    inc = knowledge.incentives([{"hs_code": "10063012", "amount": 36000}], "USD", on="01-02-2026", golden=g, exporter_category="DTA")
    rod = inc["lines"][0]["schemes"][0]
    assert rod["status"] == "rate_found_not_applied" and rod["benefit_inr"] is None and "FOB" in rod["message"] and inc["total_benefit_inr"] is None
    fob = knowledge.incentives([{"hs_code": "10063012", "amount": 36000}], "USD", on="01-02-2026", golden={"incoterm": "FOB"}, exporter_category="DTA")
    assert fob["lines"][0]["schemes"][0]["status"] == "estimated"


# ------------------------------------------------------------------ guided flow
def test_steps_follow_the_flow(client):
    c = client
    empty = c.post("/api/shipments", json={"title": "x"}).json()
    assert empty["step"] == "details" and empty["next_action"] == "Complete the shipment details" and empty["approval_status"] == "not_approved"
    sid = seed(c)
    s = c.get("/api/shipments").json()
    me = next(x for x in s if x["id"] == sid)
    assert me["step"] == "hs" and me["next_action"] == "Confirm the HS code" and "basmati" in me["product"].lower()  # documents never start at "details"
    c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063012"})
    d = get(c, sid)
    assert d["step"] == "check" and d["next_action"].startswith("Resolve ")
    c.post(f"/api/shipments/{sid}/fix-all")
    d = get(c, sid)
    assert d["step"] in ("check", "approve")
    if d["step"] == "check":
        assert d["next_action"].startswith("Review ")
        for x in d["discrepancies"]:
            if x["status"] == "open" and x["severity"] == "warning":
                c.post(f"/api/shipments/{sid}/discrepancies/{x['id']}", json={"action": "ignore"})
    assert get(c, sid)["step"] == "approve" and get(c, sid)["next_action"] == "Approve the shipment data"
    c.post(f"/api/shipments/{sid}/approve", json=PERSON)
    d = get(c, sid)
    assert d["step"] == "done" and d["approval_status"] == "approved" and d["next_action"] == "Hand off for filing"
    c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063092"})
    assert get(c, sid)["approval_status"] == "superseded" and get(c, sid)["step"] in ("check", "approve")


def test_missing_documents_step(client):
    c = client
    sid = c.post("/api/shipments/from-intake", json={"text": "Export 30 tonnes of basmati rice to Jebel Ali, UAE by sea, FOB USD 36,000"}).json()["id"]
    d = c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063012"}).json()
    assert d["step"] == "documents" and "commercial invoice" in d["next_action"] and "packing list" in d["next_action"]


def test_activity_feed(client):
    c = client
    sid = seed(c)
    make_ready(c, sid)
    c.post(f"/api/shipments/{sid}/approve", json=PERSON)
    feed = c.get("/api/activity", params={"limit": 50}).json()
    assert 0 < len(feed) <= 50 and "shipment_analyzed" not in {e["action"] for e in feed}
    assert {"data_approved", "hs_confirmed_by_exporter", "suggestion_applied", "document_processed"} <= {e["action"] for e in feed if e["shipment_id"] == sid}
    assert feed[0]["action"] == "data_approved" and feed[0]["reference"] == get(c, sid)["reference"]
    assert [e["at"] for e in feed] == sorted((e["at"] for e in feed), reverse=True)
    assert len(c.get("/api/activity", params={"limit": 3}).json()) == 3


def test_new_document_or_edited_details_supersede_approval():
    with TestClient(app) as c:
        def approved():
            sid = c.post("/api/demo/seed?set=basmati").json()["shipment_id"]
            c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063012"})
            c.post(f"/api/shipments/{sid}/fix-all")
            assert c.post(f"/api/shipments/{sid}/approve", json={"name": "R. Mehta"}).json()["approval"]["status"] == "approved"
            return sid
        sid = approved()
        c.post(f"/api/shipments/{sid}/documents", files=[("files", ("note.txt", b"Revised terms to follow", "text/plain"))])
        assert c.get(f"/api/shipments/{sid}").json()["approval"]["status"] == "superseded"
        sid = approved()
        c.patch(f"/api/shipments/{sid}/intake", json={"fields": {"incoterm": "CIF"}})
        assert c.get(f"/api/shipments/{sid}").json()["approval"]["status"] == "superseded"


def test_document_shipment_gets_hs_suggestions_and_utc_times():
    with TestClient(app) as c:
        s = c.get(f"/api/shipments/{c.post('/api/demo/seed?set=basmati').json()['shipment_id']}").json()
        assert [x["hs_code"] for x in s["hs_recommendation"]["candidates"]][:2] == ["10063012", "10063092"]
        assert s["created_at"].endswith(("Z", "+00:00"))


def test_manual_edit_and_review_keep_the_uploaded_values(client):
    c = client
    sid = seed(c)
    c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063012"})
    s = get(c, sid)
    d = next(x for x in s["discrepancies"] if x["status"] == "open" and x["field"] == "incoterm")
    # mark for review: stays blocking and survives a re-analysis
    assert c.post(f"/api/shipments/{sid}/discrepancies/{d['id']}", json={"action": "review"}).status_code == 200
    c.post(f"/api/shipments/{sid}/analyze")
    d2 = next(x for x in get(c, sid)["discrepancies"] if x["field"] == "incoterm")
    assert d2["status"] == "review"
    assert c.post(f"/api/shipments/{sid}/approve", json=PERSON).status_code == 409
    # an empty value is refused; a typed value is applied and recorded as a correction
    assert c.post(f"/api/shipments/{sid}/discrepancies/{d2['id']}", json={"action": "edit", "value": " "}).status_code == 422
    assert c.post(f"/api/shipments/{sid}/discrepancies/{d2['id']}", json={"action": "edit", "value": "FOB"}).status_code == 200
    s = get(c, sid)
    assert not any(x["field"] == "incoterm" and x["status"] in ("open", "review") for x in s["discrepancies"])
    assert s["golden_record"]["incoterm"] == "FOB"
    assert "suggestion_applied" in audit_actions(c, sid)
    assert c.post(f"/api/shipments/{sid}/discrepancies/{d2['id']}", json={"action": "nonsense"}).status_code in (404, 422)


def test_priority_explains_itself_and_drops_after_fixes(client):
    c = client
    sid = seed(c)
    row = next(x for x in c.get("/api/shipments").json() if x["id"] == sid)
    p = row["priority"]
    assert p["level"] == "high" and p["score"] >= 50 and any("removed from the tariff" in r for r in p["reasons"])
    make_ready(c, sid)
    c.post(f"/api/shipments/{sid}/approve", json=PERSON)
    p2 = next(x for x in c.get("/api/shipments").json() if x["id"] == sid)["priority"]
    assert p2["score"] < p["score"] and p2["level"] in ("done", "low")


def test_entered_exchange_rate_replaces_the_icegate_one(client):
    c = client
    sid = seed(c)
    make_ready(c, sid)
    c.post(f"/api/shipments/{sid}/exporter-category", json={"category": "DTA"})
    before = get(c, sid)["analysis"]["incentives"]
    assert not before["fx_entered"]
    r = c.post(f"/api/shipments/{sid}/exchange-rate", json={"currency": "USD", "rate": 90.0, "reference": "CBIC Notification test reference"})
    assert r.status_code == 200
    after = r.json()["analysis"]["incentives"]
    assert after["fx_entered"] and after["fx_rate"] == 90.0 and "CBIC Notification test reference" in after["fx_note"]
    assert before["total_benefit_inr"] and after["total_benefit_inr"]
    assert abs(after["total_benefit_inr"] / before["total_benefit_inr"] - 90 / before["fx_rate"]) < 0.01
    assert c.post(f"/api/shipments/{sid}/exchange-rate", json={"currency": "USD", "rate": -1, "reference": "x"}).status_code == 422
    # a rate for another currency is ignored
    c.post(f"/api/shipments/{sid}/exchange-rate", json={"currency": "EUR", "rate": 95.0, "reference": "CBIC test"})
    assert get(c, sid)["analysis"]["incentives"]["fx_entered"] is False


def _approved_basmati(c):
    sid = seed(c)
    make_ready(c, sid)
    assert c.post(f"/api/shipments/{sid}/approve", json=PERSON).json()["approval"]["status"] == "approved"
    return sid


def test_product_memory_puts_the_confirmed_code_first(client):
    c = client
    sid = _approved_basmati(c)
    ref = get(c, sid)["reference"]
    desc = get(c, sid)["golden_record"]["items"][0]["description"]
    # a new shipment with the same product: the earlier confirmed code leads, labelled, and is still only a suggestion
    new = c.post("/api/shipments/from-intake", json={"text": f"Export 5 MT of {desc} to Dubai, FOB USD 6000"}).json()
    top = new["hs_recommendation"]["candidates"][0]
    assert top["hs_code"] == "10063012" and top["memory"]["reference"] == ref and top["memory"]["label"].startswith(f"Confirmed on approved shipment {ref}")
    assert new["confirmed_hs"] == ""
    hits = c.get("/api/hs/search", params={"q": desc}).json()
    assert hits[0]["hs_code"] == "10063012" and hits[0]["memory"]["reference"] == ref
    # an unrelated product is unaffected
    other = c.get("/api/hs/search", params={"q": "cotton t-shirts"}).json()
    assert other and not any(h.get("memory") for h in other) and [h["hs_code"] for h in other] == [h["hs_code"] for h in knowledge.hs_search("cotton t-shirts")]
    assert not any(x.get("memory") for x in hs_recommend("frozen shrimp")["candidates"])


def test_product_memory_ignores_codes_the_tariff_has_omitted():
    mem = [{"description": "old parboiled rice", "hs_code": "10063010", "reference": "EXP-OLD", "approved_at": "2025-01-05T10:00:00+00:00"}]
    g = knowledge.hs_search_guided("old parboiled rice", 5, mem)
    assert "10063010" not in [r["hs_code"] for r in g["results"]] and not any(r.get("memory") for r in g["results"])
    assert g["memory_removed"]["hs_code"] == "10063010" and g["memory_removed"]["replaced_by"]
    assert hs_recommend("old parboiled rice", memory=mem)["memory_removed"]["reference"] == "EXP-OLD"


def test_close_candidates_get_a_narrowing_question(client):
    g = knowledge.hs_search_guided("cumin seeds", 6)
    n = g["narrow"]
    labels = {o["hs_code"]: o["label"] for o in n["options"]}
    assert n["question"] and {"09093111", "09093200"} <= set(labels)
    assert labels["09093111"].startswith("Of seed quality") and "Neither crushed nor ground" in labels["09093111"]
    assert labels["09093200"].startswith("Crushed or ground")
    assert knowledge.hs_search("cumin seeds") and isinstance(client.get("/api/hs/search", params={"q": "cumin seeds"}).json(), list)
    assert client.get("/api/hs/search", params={"q": "cumin seeds", "guided": "true"}).json()["narrow"]["options"]
    assert hs_recommend("cumin seeds")["narrow"]["options"]


def test_currency_read_from_symbols_when_no_code():
    from app.services.extractor import extract_fields
    assert extract_fields("COMMERCIAL INVOICE\nTotal: ₹ 30,24,000", [], "commercial_invoice")[0].get("currency") == "INR"
    assert extract_fields("COMMERCIAL INVOICE\nTotal amount Rs. 3024000", [], "commercial_invoice")[0].get("currency") == "INR"
    assert extract_fields("INVOICE\nTotal $ 36,000", [], "commercial_invoice")[0].get("currency") == "USD"
    assert extract_fields("INVOICE\nCurrency: EUR\nTotal $ 36,000", [], "commercial_invoice")[0].get("currency") == "EUR"
