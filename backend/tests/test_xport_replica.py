"""XportPRO replica: only approved data enters, stages follow what was entered, later changes stop the job."""
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app

SHIP = {"sb_no": "7314526", "sb_date": "2026-03-18", "bl_no": "MUN1", "bl_date": "2026-03-20", "vessel": "MSC LUCIANA"}


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as x:
        yield x


@pytest.fixture
def sid(c):
    from pathlib import Path

    docs = Path(__file__).resolve().parents[1] / "sample_docs"
    sid = c.post("/api/shipments", json={"title": f"replica {uuid.uuid4().hex[:6]}"}).json()["id"]
    names = ["21_Purchase_Order.pdf", "24_Commercial_Invoice.pdf", "25_Packing_List.xlsx", "27_Shipping_Bill.pdf", "28_Bill_of_Lading.pdf"]
    c.post(f"/api/shipments/{sid}/documents", files=[("files", (n, (docs / n).read_bytes())) for n in names])
    yield sid
    c.delete(f"/api/shipments/{sid}")


def approve(c, sid):
    c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "09093129"})
    c.post(f"/api/shipments/{sid}/fix-all")
    r = c.post(f"/api/shipments/{sid}/approve", json={"name": "Test User", "role": "Manager"})
    assert r.status_code == 200, r.text


def test_unapproved_data_is_refused(c, sid):
    assert c.get(f"/api/xport/jobs/{sid}").json()["stage"] == "inward_po"
    assert c.post(f"/api/xport/jobs/{sid}").status_code == 409
    assert c.put(f"/api/xport/jobs/{sid}/shipping", json=SHIP).status_code == 409


def test_inquiry_to_closed(c, sid):
    approve(c, sid)
    j = c.post(f"/api/xport/jobs/{sid}").json()
    assert j["stage"] == "pre_shipment" and j["invoice_value"] == 32000 and j["job"]["values_filled"] > 20
    assert j["job"]["found"]["sb_no"]["value"] == "7314526" and j["job"]["found"]["bl_date"]["value"] == "2026-03-20"
    bank = {"sent_date": "2026-03-25", "due_date": "2026-06-30"}
    assert c.put(f"/api/xport/jobs/{sid}/bank", json=bank).status_code == 409  # cannot skip a stage
    assert c.get(f"/api/xport/jobs/{sid}/shipment-advice.pdf").status_code == 409
    assert c.put(f"/api/xport/jobs/{sid}/shipping", json={**SHIP, "bl_date": "2026-03-01"}).status_code == 422
    assert c.put(f"/api/xport/jobs/{sid}/shipping", json={**SHIP, "sb_no": "  "}).status_code == 422
    assert c.put(f"/api/xport/jobs/{sid}/shipping", json=SHIP).json()["stage"] == "post_shipment"
    assert c.get(f"/api/xport/jobs/{sid}/shipment-advice.pdf").content[:4] == b"%PDF"
    assert c.post(f"/api/xport/jobs/{sid}/receipts", json={"date": "2026-04-01", "amount": 5}).status_code == 409
    assert c.put(f"/api/xport/jobs/{sid}/bank", json=bank).json()["stage"] == "realization"
    pay = lambda a, d="2026-04-01": c.post(f"/api/xport/jobs/{sid}/receipts", json={"date": d, "amount": a})  # noqa: E731
    assert pay(40000).status_code == 422 and pay(-1).status_code == 422 and pay(0.001).status_code == 422
    assert pay(5, (date.today() + timedelta(days=2)).isoformat()).status_code == 422
    r = pay(12000).json()
    assert r["balance"] == 20000 and r["stage"] == "realization" and r["overdue"]
    r = pay(20000).json()
    assert r["stage"] == "closed" and r["balance"] == 0
    rid = r["job"]["receipts"][-1]["id"]
    assert c.delete(f"/api/xport/jobs/{sid}/receipts/{rid}").json()["stage"] == "realization"


def test_changed_data_must_be_sent_again(c, sid):
    approve(c, sid)
    c.post(f"/api/xport/jobs/{sid}")
    docs = c.get(f"/api/shipments/{sid}").json()["documents"]
    for d in docs:
        if d["fields"].get("port_discharge"):
            assert c.patch(f"/api/documents/{d['id']}", json={"fields": {"port_discharge": "Rotterdam, Netherlands"}}).status_code == 200
    assert c.get(f"/api/xport/jobs/{sid}").json()["stale"]
    assert c.put(f"/api/xport/jobs/{sid}/shipping", json=SHIP).status_code == 409
    assert c.post(f"/api/xport/jobs/{sid}").status_code == 409  # still not approved again


def test_register_counts_and_delete(c, sid):
    approve(c, sid)
    c.post(f"/api/xport/jobs/{sid}")
    r = c.get("/api/xport/register").json()
    assert next(x for x in r["rows"] if x["shipment_id"] == sid)["stage"] == "pre_shipment"
    assert sum(x["count"] for x in r["stages"]) == len(r["rows"])
    assert c.get(f"/api/shipments/{sid}/generate/shipping_instructions").content[:4] == b"%PDF"
    assert c.delete(f"/api/shipments/{sid}").status_code == 200
    assert c.get(f"/api/xport/jobs/{sid}").status_code == 404
