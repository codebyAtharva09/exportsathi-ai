"""Money impact of findings, correction-request drafts and page highlights."""
import os
import tempfile
from types import SimpleNamespace as NS

_TMP = tempfile.mkdtemp()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP}/impact.db")
os.environ.setdefault("STORAGE_DIR", f"{_TMP}/files")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import impact, letters  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def seed(c, which="basmati") -> dict:
    sid = c.post("/api/demo/seed", params={"set": which}).json()["shipment_id"]
    return c.get(f"/api/shipments/{sid}").json()


def disc(code, field, values, value, apply_to, item_index=None):
    return NS(code=code, field=field, values=values, suggestion={"value": value, "apply_to": apply_to}, item_index=item_index)


def ship(analysis=None, currency="USD"):
    golden = {"currency": currency, "items": [{"description": "Rice", "qty": 20000.0, "unit": "KG", "unit_price": 1.25}], "totals": {"amount": 25000.0}}
    return NS(golden_record=golden, analysis=analysis or {}, documents=[NS(id=7, doc_type="commercial_invoice", fields={})])


# ------------------------------------------------------------------ arithmetic of impact.of
def test_unit_price_impact_is_signed_difference_times_quantity_with_inr_and_basis():
    r = impact.of(ship(), disc("item_unit_price_mismatch", "unit_price", {"commercial_invoice": 1.35}, 1.25, [7], 0))
    assert r["amount"] == 2000.0 and r["currency"] == "USD" and r["inr"] == 168000 and r["rodtep_inr"] is None
    assert "(1.35 - 1.25)" in r["basis"] and "20,000" in r["basis"] and "indicative" in r["basis"]


def test_document_below_suggestion_gives_negative_amount():
    r = impact.of(ship(), disc("total_amount_mismatch", "totals.amount", {"commercial_invoice": 24000.0}, 25000.0, [7]))
    assert r["amount"] == -1000.0 and r["inr"] == -84000


def test_quantity_needs_a_known_unit_price_and_other_findings_have_no_impact():
    s = ship()
    assert impact.of(s, disc("item_qty_mismatch", "qty", {"commercial_invoice": 10500.0}, 10000.0, [7], 0))["amount"] == 625.0
    s.golden_record["items"][0]["unit_price"] = None
    assert impact.of(s, disc("item_qty_mismatch", "qty", {"commercial_invoice": 10500.0}, 10000.0, [7], 0)) is None
    assert impact.of(s, disc("incoterm_mismatch", "incoterm", {"commercial_invoice": "CIF"}, "FOB", [7])) is None
    assert impact.of(s, NS(code="total_vs_lines", field="totals.amount", values={"commercial_invoice": 1.0}, suggestion={"reason": "x", "apply_to": [7]}, item_index=None)) is None


def test_unknown_currency_gives_no_inr_figure():
    r = impact.of(ship(currency="XYZ"), disc("total_amount_mismatch", "totals.amount", {"commercial_invoice": 26000.0}, 25000.0, [7]))
    assert r["amount"] == 1000.0 and r["inr"] is None and "no indicative rate" in r["basis"]


def test_rodtep_change_only_when_the_line_estimate_is_verified():
    inc = lambda status: {"incentives": {"lines": [{"description": "Rice", "schemes": [{"scheme": "RoDTEP", "status": status, "rate_pct": 0.9}]}]}}  # noqa: E731
    d = disc("item_unit_price_mismatch", "unit_price", {"commercial_invoice": 1.35}, 1.25, [7], 0)
    assert impact.of(ship(inc("estimated")), d)["rodtep_inr"] == round(168000 * 0.9 / 100)
    assert impact.of(ship(inc("rate_unavailable")), d)["rodtep_inr"] is None


# ------------------------------------------------------------------ in the API
def test_findings_carry_impact_and_at_stake_is_only_invoice_total_minus_agreed_total(client):
    d = seed(client)
    by = {(x["code"], x["field"]): x for x in d["discrepancies"]}
    price = by[("item_unit_price_mismatch", "unit_price")]["impact"]
    assert price["amount"] == 2000.0 and price["inr"] == 168000
    assert by[("incoterm_mismatch", "incoterm")]["impact"] is None
    total = by[("total_amount_mismatch", "totals.amount")]["impact"]
    assert d["at_stake"] == {"amount": total["amount"], "currency": "USD", "inr": total["inr"]}  # not the sum of overlapping findings
    amounts = sum(x["impact"]["amount"] for x in d["discrepancies"] if x["impact"])
    assert d["at_stake"]["amount"] < amounts
    assert next(s for s in client.get("/api/shipments").json() if s["id"] == d["id"])["at_stake"] == d["at_stake"]


def test_clean_shipment_has_no_at_stake(client):
    d = seed(client)
    client.post(f"/api/shipments/{d['id']}/fix-all")
    assert client.get(f"/api/shipments/{d['id']}").json()["at_stake"] is None


# ------------------------------------------------------------------ correction request
def test_correction_request_lists_each_point_with_values_and_agreeing_documents(client):
    d = seed(client)
    r = client.get(f"/api/shipments/{d['id']}/correction-request", params={"doc_type": "commercial_invoice"})
    assert r.status_code == 200
    j = r.json()
    assert j["to_role"] and j["subject"].startswith("Correction request: Commercial Invoice") and j["items"] >= 5
    assert "Unit price for '1121 Basmati Rice Golden Sella': the document shows 1.35; the correct value is 1.25. Agreed by: Purchase Order." in j["body"]
    assert "does not send" in j["note"] and "Dear" not in j["body"]


def test_applied_corrections_are_still_listed_and_a_clean_document_gets_404(client):
    d = seed(client, "apparel")
    assert client.get(f"/api/shipments/{d['id']}/correction-request", params={"doc_type": "purchase_order"}).status_code == 404
    client.post(f"/api/shipments/{d['id']}/fix-all")
    j = client.get(f"/api/shipments/{d['id']}/correction-request", params={"doc_type": "commercial_invoice"}).json()
    assert "already corrected in our copy" in j["body"] and j["items"] >= 3


def test_letter_names_no_person():
    s = NS(reference="EXP-1", golden_record={}, discrepancies=[])
    doc = NS(id=1, doc_type="packing_list", fields={"doc_no": "PL-9", "_corrections": [{"path": "totals.packages", "from": 410, "to": 400, "reason": "Agreed by 2 of 3 documents"}]})
    out = letters.draft(s, doc)
    assert out["items"] == 1 and "Total packages: the document shows 410; the correct value is 400" in out["body"] and "PL-9" in out["subject"]


# ------------------------------------------------------------------ highlight and page image
def test_pdf_highlight_returns_boxes_in_page_pixels_and_the_page_png(client):
    d = seed(client)
    inv = next(x for x in d["documents"] if x["filename"].endswith("Commercial_Invoice.pdf"))
    h = client.get(f"/api/documents/{inv['id']}/highlight", params={"field": "buyer"}).json()
    assert h["page"] == 1 and h["boxes"] and len(h["boxes"][0]) == 4 and h["image"] == f"/api/documents/{inv['id']}/page/1.png"
    x0, y0, x1, y1 = h["boxes"][0]
    assert 0 <= x0 < x1 <= h["width"] and 0 <= y0 < y1 <= h["height"]
    png = client.get(h["image"])
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG" and png.headers["content-type"] == "image/png"
    t = client.get(f"/api/documents/{inv['id']}/highlight", params={"field": "totals.amount"}).json()
    assert t["boxes"] and t["boxes"][0][1] > h["boxes"][0][1]  # the total sits below the buyer
    assert client.get(f"/api/documents/{inv['id']}/page/9.png").status_code == 404
    assert client.get(f"/api/documents/{inv['id']}/highlight", params={"field": "nonsense"}).status_code == 404


def test_excel_and_email_have_no_page(client):
    d = seed(client)
    xl = next(x for x in d["documents"] if x["filename"].endswith(".xlsx"))
    assert client.get(f"/api/documents/{xl['id']}/highlight", params={"field": "doc_no"}).status_code == 404
    assert client.get(f"/api/documents/{xl['id']}/page/1.png").status_code == 404


def test_scan_highlight_uses_ocr_boxes(client):
    d = seed(client, "apparel")
    scan = next(x for x in d["documents"] if x["filename"].endswith(".png"))
    h = client.get(f"/api/documents/{scan['id']}/highlight", params={"field": "buyer"})
    assert h.status_code == 200 and isinstance(h.json()["boxes"], list) and h.json()["page"] == 1
