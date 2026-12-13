"""A confirmed HS code for other goods than the papers describe must stop the approval. All names are invented."""
import io
import os
import tempfile

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/jury_hs.db")

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.main import app

PUMP, RICE, TILE = "84139120", "10063012", "69072100"
PERSON = {"name": "Asha Rao", "role": "Export manager"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def paper(kind, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    number = {"PURCHASE ORDER": "PO No", "COMMERCIAL INVOICE": "Invoice No", "PACKING LIST": "Packing List No"}[kind]
    for r in [[kind], [number, f"{kind[:2]}-77"], ["Date", "05-11-2026"], ["Buyer", "Harbour Grain Foods LLC"], ["Exporter", "Sunfield Agro Exports Pvt Ltd"], ["Currency", "USD"],
              ["Incoterm", "FOB"], ["Port of Loading", "Nhava Sheva"], ["Port of Discharge", "Jebel Ali"], ["Destination Country", "UAE"],
              ["Description", "HS Code", "Qty", "Unit", "Unit Price", "Amount"]]:
        ws.append(r)
    for desc, hs, q, p in rows:
        ws.append([desc, hs, q, "KG", p, q * p])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def ship(c, rows):
    sid = c.post("/api/shipments", json={"title": "HS check"}).json()["id"]
    files = [("files", (f"{k}.xlsx", paper(k, rows))) for k in ("PURCHASE ORDER", "COMMERCIAL INVOICE", "PACKING LIST")]
    assert c.post(f"/api/shipments/{sid}/documents", files=files).status_code == 200
    return sid


def confirm(c, sid, code, line=None):
    r = c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": code, **({"line": line} if line else {})})
    assert r.status_code == 200, r.text
    return r.json()


def hs_findings(s):
    return [d for d in s["discrepancies"] if d["field"] == "hs_code" and d["status"] == "open" and d["severity"] in ("critical", "warning")]


def approve(c, sid):
    return c.post(f"/api/shipments/{sid}/approve", json=PERSON)


ONE = [("1121 Basmati Rice", RICE, 1000, 1.5)]


@pytest.mark.parametrize("line", [None, "1121 Basmati Rice"])
def test_code_for_other_goods_blocks_approval(client, line):
    sid = ship(client, ONE)
    s = confirm(client, sid, PUMP, line)
    found = hs_findings(s)
    assert len(found) == 1 and found[0]["severity"] == "critical" and "value" not in found[0]["suggestion"]
    assert f"You confirmed {PUMP}, but the papers say {RICE} for this product" in found[0]["message"] and "1121 Basmati Rice" in found[0]["message"]
    assert s["readiness_score"] < 100 and approve(client, sid).status_code == 409
    client.post(f"/api/shipments/{sid}/fix-all")
    s = client.get(f"/api/shipments/{sid}").json()
    assert {i["hs_code"] for d in s["documents"] for i in d["fields"]["items"]} == {RICE}
    assert approve(client, sid).status_code == 409
    confirm(client, sid, RICE, line)
    assert approve(client, sid).status_code == 200


def test_the_conflict_can_be_ignored_with_a_reason_or_corrected(client):
    sid = ship(client, ONE)
    d = hs_findings(confirm(client, sid, PUMP))[0]
    url = f"/api/shipments/{sid}/discrepancies/{d['id']}"
    assert client.post(url, json={"action": "ignore"}).status_code == 422
    assert client.post(url, json={"action": "ignore", "reason": "The papers carry an old product code"}).status_code == 200
    assert approve(client, sid).status_code == 200
    bill = client.get(f"/api/shipments/{sid}/generate/shipping_bill_json").json()
    assert [i["ritc"] for i in bill["items"]] == [PUMP]
    sid = ship(client, ONE)
    d = hs_findings(confirm(client, sid, PUMP))[0]
    client.post(f"/api/shipments/{sid}/discrepancies/{d['id']}", json={"action": "edit", "value": PUMP})
    s = client.get(f"/api/shipments/{sid}").json()
    assert not hs_findings(s) and {i["hs_code"] for x in s["documents"] for i in x["fields"]["items"]} == {PUMP}


def test_right_code_raises_nothing(client):
    sid = ship(client, ONE)
    assert not hs_findings(confirm(client, sid, RICE)) and approve(client, sid).status_code == 200


@pytest.mark.parametrize("first_for_all", [False, True])
def test_two_products_each_with_its_own_code(client, first_for_all):
    sid = ship(client, [*ONE, ("Porcelain floor tiles", TILE, 500, 3.0)])
    s = confirm(client, sid, RICE, None if first_for_all else "1121 Basmati Rice")
    assert len(hs_findings(s)) == 1 and "Porcelain" in hs_findings(s)[0]["message"] and approve(client, sid).status_code == 409
    s = confirm(client, sid, TILE, "Porcelain floor tiles")
    assert not hs_findings(s)
    assert approve(client, sid).status_code == 200
    bill = client.get(f"/api/shipments/{sid}/generate/shipping_bill_json").json()
    assert [i["ritc"] for i in bill["items"]] == [RICE, TILE]
    import fitz

    text = "".join(p.get_text() for p in fitz.open(stream=client.get(f"/api/shipments/{sid}/proof-pack.pdf").content))
    part = text[text.index("2. HS code"):text.index("3. Differences found")]
    assert RICE in part and TILE in part


def test_lines_without_a_code_on_the_papers(client):
    sid = ship(client, [("1121 Basmati Rice", "", 1000, 1.5)])
    confirm(client, sid, RICE)
    assert approve(client, sid).status_code == 200
    assert client.get(f"/api/shipments/{sid}/generate/shipping_bill_json").json()["items"][0]["ritc"] == RICE
    sid = ship(client, [("1121 Basmati Rice", "", 1000, 1.5), ("Porcelain floor tiles", "", 500, 3.0)])
    assert len(hs_findings(confirm(client, sid, RICE))) == 2 and approve(client, sid).status_code == 409
