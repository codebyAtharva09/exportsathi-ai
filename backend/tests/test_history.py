"""Document repository and historical reference: what earlier approved shipments to the same buyer say about a new one."""
import os
import tempfile

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/history.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from tests.test_hard_cases import book, packing, sheet  # noqa: E402

BUYER = "Repeat Order Foods LLC"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def load(c, n, price=1.25, account="50100011112222", buyer=BUYER, invoice_price=None):
    sid = c.post("/api/shipments", json={"title": f"Order {n}"}).json()["id"]
    po = book((sheet, ("PURCHASE ORDER", f"RO-PO-{n}"), {"price": price, "buyer": buyer}))
    ci = book((sheet, ("COMMERCIAL INVOICE", f"RO-INV-{n}"), {"price": invoice_price or price, "buyer": buyer, "extra": [["Bank A/c No", account]]}))
    pl = book((packing, (), {}))
    for name, data in ((f"po{n}.xlsx", po), (f"ci{n}.xlsx", ci), (f"pl{n}.xlsx", pl)):
        assert c.post(f"/api/shipments/{sid}/documents", files=[("files", (name, data))]).status_code == 200
    return sid


def approve(c, sid):
    c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063012"})
    c.post(f"/api/shipments/{sid}/fix-all")
    for d in c.get(f"/api/shipments/{sid}").json()["discrepancies"]:
        if d["status"] == "open" and d["severity"] == "critical":
            c.post(f"/api/shipments/{sid}/discrepancies/{d['id']}", json={"action": "ignore", "reason": "test shipment"})
    r = c.post(f"/api/shipments/{sid}/approve", json={"name": "Asha Rao", "role": "Export manager"})
    assert r.status_code == 200, r.text


def hist(c, sid):
    r = c.get(f"/api/shipments/{sid}/history")
    assert r.status_code == 200
    return r.json(), {x["label"]: x for x in r.json()["rows"]}


@pytest.fixture(scope="module")
def orders(client):
    first = load(client, 1, invoice_price=1.30)
    unapproved, _ = hist(client, load(client, 2))
    approve(client, first)
    return first, unapproved, load(client, 3, price=1.35, account="99900033334444")


def test_first_order_has_no_history(client, orders):
    h, rows = hist(client, orders[0])
    assert h["earlier"] == 0 and not rows


def test_unapproved_shipments_are_not_a_reference(orders):
    assert orders[1]["earlier"] == 1 and orders[1]["approved"] == 0 and orders[1]["rows"] == []


def test_price_and_bank_changes_are_shown_against_the_approved_order(client, orders):
    h, rows = hist(client, orders[2])
    assert h["approved"] == 1
    bank = h["rows"][0]
    assert bank["alert"] and bank["before"] == "ending 2222" and bank["now"] == "ending 4444"
    price = next(v for k, v in rows.items() if k.startswith("Unit price"))
    assert not price["same"] and price["note"] == "8.0% higher" and "1.25" in price["before"]
    assert rows["Incoterm"]["same"] and not rows["Incoterm"]["alert"]
    assert "Unit price" in {m["label"] for m in h["mistakes"]}
    assert "99900033334444" not in str(h) and "50100011112222" not in str(h)


def test_history_changes_nothing(client, orders):
    before = client.get(f"/api/shipments/{orders[2]}").json()
    hist(client, orders[2])
    after = client.get(f"/api/shipments/{orders[2]}").json()
    assert (before["readiness_score"], before["discrepancies"]) == (after["readiness_score"], after["discrepancies"])


def test_same_papers_or_another_buyer_are_not_history(client, orders):
    again = load(client, 1)
    h, _ = hist(client, again)
    assert orders[0] not in {s["id"] for s in h["shipments"]}
    h, _ = hist(client, load(client, 9, buyer="Repeat Order Garments LLC"))
    assert h["earlier"] == 0


def test_search_lists_recent_and_filters(client, orders):
    newest = client.get("/api/search").json()
    assert newest and newest == sorted(newest, key=lambda x: x["added"], reverse=True)
    r = client.get("/api/search", params={"q": "basmati", "buyer": BUYER, "approved": True}).json()
    assert r and {x["shipment_id"] for x in r} == {orders[0]} and r[0]["reference"] and r[0]["approved"]
    assert client.get("/api/search", params={"q": "RO-INV-3"}).json()[0]["doc_no"] == "RO-INV-3"


def test_changed_bank_account_needs_a_written_reason(client, orders):
    sid = load(client, 4, account="99900033334444")
    client.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063012"})
    client.post(f"/api/shipments/{sid}/fix-all")
    person = {"name": "Asha Rao", "role": "Export manager"}
    r = client.post(f"/api/shipments/{sid}/approve", json=person)
    assert r.status_code == 409 and "4444" in r.json()["detail"] and "2222" in r.json()["detail"]
    assert client.post(f"/api/shipments/{sid}/approve", json={**person, "bank_reason": "  ok "}).status_code == 409
    assert client.post(f"/api/shipments/{sid}/approve", json={**person, "bank_reason": "....."}).status_code == 409
    r = client.post(f"/api/shipments/{sid}/approve", json={**person, "bank_reason": "New account confirmed by the accounts head"})
    assert r.status_code == 200 and r.json()["approval"]["bank_change"]["reason"].startswith("New account")
    import fitz

    text = " ".join("".join(p.get_text() for p in fitz.open(stream=client.get(f"/api/shipments/{sid}/proof-pack.pdf").content)).split())
    assert "Bank account changed" in text and "ending 4444" in text and "accounts head" in text and "99900033334444" not in text


def test_approval_needs_a_confirmed_hs_code(client):
    sid = load(client, 5, buyer="Single Order Grains LLC")
    client.post(f"/api/shipments/{sid}/fix-all")
    r = client.post(f"/api/shipments/{sid}/approve", json={"name": "Asha Rao", "role": "Export manager"})
    assert r.status_code == 409 and "HS code has not been confirmed" in r.json()["detail"]


def test_confirmed_code_is_named_in_the_difference(client):
    s = client.post("/api/demo/seed").json()
    sid = s.get("shipment_id") or s["id"]
    line = client.get(f"/api/shipments/{sid}").json()["golden_record"]["items"][0]["description"]
    r = client.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063012", "line": line}).json()
    m = [d["message"] for d in r["discrepancies"] if d["code"] == "item_hs_code_mismatch"]
    assert m and "Confirmed by exporter 10063012" in m[0] and "None" not in m[0]
