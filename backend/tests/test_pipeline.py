"""End-to-end tests on the sample shipment: every planted discrepancy must be caught and fixed."""
import os
import shutil
import tempfile

import pytest

TMP = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{TMP}/test.db"
os.environ["STORAGE_DIR"] = f"{TMP}/files"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services.extractor import classify, to_kg  # noqa: E402
from app.services.knowledge import compliance_plan, hs_search  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c
    shutil.rmtree(TMP, ignore_errors=True)


@pytest.fixture(scope="module")
def shipment(client):
    return client.post("/api/demo/seed").json()["shipment_id"]


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_classification_of_all_formats(client, shipment):
    docs = client.get(f"/api/shipments/{shipment}").json()["documents"]
    assert {d["doc_type"] for d in docs} == {"purchase_order", "commercial_invoice", "packing_list", "shipping_instructions"}
    assert {d["source_format"] for d in docs} == {"pdf", "excel", "email"}


def test_planted_discrepancies_are_caught(client, shipment):
    codes = {d["code"] for d in client.get(f"/api/shipments/{shipment}").json()["discrepancies"]}
    for expected in ["incoterm_mismatch", "item_unit_price_mismatch", "item_qty_mismatch", "item_hs_code_mismatch",
                     "total_amount_mismatch", "total_net_wt_kg_mismatch", "total_packages_mismatch", "hs_incomplete"]:
        assert expected in codes, expected


def test_suggestions_follow_source_of_truth(client, shipment):
    discs = client.get(f"/api/shipments/{shipment}").json()["discrepancies"]
    price = next(d for d in discs if d["code"] == "item_unit_price_mismatch")
    assert price["suggestion"]["value"] == 1.25 and "Purchase Order" in price["suggestion"]["reason"]
    inc = next(d for d in discs if d["code"] == "incoterm_mismatch")
    assert inc["suggestion"]["value"] == "FOB"


def test_fix_all_verifies_shipment(client, shipment):
    before = client.get(f"/api/shipments/{shipment}").json()["readiness_score"]
    r = client.post(f"/api/shipments/{shipment}/fix-all").json()
    assert r["applied"] >= 8 and r["readiness"] > before
    # The sample documents use HS 10063020, omitted from the tariff w.e.f. 01.05.2025. The app cannot choose
    # between the two current basmati lines itself, so the shipment stays in review until the exporter confirms one.
    s = client.get(f"/api/shipments/{shipment}").json()
    open_crit = [d for d in s["discrepancies"] if d["severity"] == "critical" and d["status"] == "open"]
    # A difference whose majority value is the removed code gets no value to apply, so fix-all leaves it open too.
    assert r["status"] == "review" and {d["code"] for d in open_crit} == {"hs_line_omitted", "item_hs_code_mismatch"}
    hs_diff = next(d for d in open_crit if d["code"] == "item_hs_code_mismatch")
    assert "value" not in hs_diff["suggestion"] and "removed from the tariff" in hs_diff["suggestion"]["reason"]
    client.post(f"/api/shipments/{shipment}/hs/confirm", json={"hs_code": "10063012"})
    r = client.post(f"/api/shipments/{shipment}/fix-all").json()
    assert r["status"] == "verified"
    g = client.get(f"/api/shipments/{shipment}").json()["golden_record"]
    assert g["incoterm"] == "FOB" and g["totals"]["amount"] == 36000


def test_generation(client, shipment):
    for kind in ["commercial_invoice", "packing_list", "shipping_bill_draft"]:
        r = client.get(f"/api/shipments/{shipment}/generate/{kind}")
        assert r.status_code == 200 and r.content[:4] == b"%PDF"
    sb = client.get(f"/api/shipments/{shipment}/generate/shipping_bill_json").json()
    assert sb["invoice"]["value"] == 36000 and sb["exporter"]["iec"] == "0512345678"


def test_search_and_knowledge(client, shipment):
    assert client.get("/api/search", params={"q": "basmati"}).json()
    assert hs_search("golden sella basmati rice")[0]["hs_code"] in {"10063012", "10063092"}  # current lines since 01.05.2025
    plan = compliance_plan(["10063020"], "UAE")
    assert any("RCAC" in r["name"] for r in plan["registrations"]) and plan["fta"] == "India–UAE CEPA"


def test_helpers():
    assert classify("COMMERCIAL INVOICE\nInvoice No: 1")[0] == "commercial_invoice"
    assert to_kg(2, "MT") == 2000


def test_second_layout_set(client):
    """Different layouts (Excel PO, grid invoice, scanned packing list, email) must be read and reconciled too."""
    sid = client.post("/api/demo/seed", params={"set": "apparel"}).json()["shipment_id"]
    s = client.get(f"/api/shipments/{sid}").json()
    by = {d["doc_type"]: d for d in s["documents"]}
    assert by["packing_list"]["extraction_method"].startswith("ocr")
    assert len(by["packing_list"]["fields"]["items"]) == 2
    assert by["purchase_order"]["fields"]["doc_no"] == "NWA-77821"
    codes = {d["code"] for d in s["discrepancies"]}
    for expected in ["currency_mismatch", "item_qty_mismatch", "total_packages_mismatch", "hs_incomplete"]:
        assert expected in codes, expected
    r = client.post(f"/api/shipments/{sid}/fix-all").json()
    assert r["status"] == "verified"
