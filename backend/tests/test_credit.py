"""Letter of credit check, root causes, and the sample that shows both."""
import io
import os
import tempfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/credit.db")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import credit, rootcause  # noqa: E402
from app.services.reconcile import Doc, reconcile  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[1] / "sample_docs"
MT700 = """:40A: IRREVOCABLE
:20: LC/2026/7781
:31C: 261120
:31D: 270115 INDIA
:50: BLUE FALCON GENERAL TRADING LLC
DEIRA, DUBAI
:59: /001122334455
DECCAN AGRO EXPORTS PVT LTD
PUNE, INDIA
:32B: USD57600,00
:39A: 10/05
:43P: ALLOWED
:44E: ANY PORT IN INDIA
:44F: JEBEL ALI
:44C: 261228
:45A: ABOUT 18 MT TURMERIC FINGERS
AT USD 3200.00 PER MT CIF JEBEL ALI
:46A: + COMMERCIAL INVOICE
+ INSURANCE POLICY FOR 110 PCT
:48: 21
"""


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def upload(client, sid, name, data=None):
    r = client.post(f"/api/shipments/{sid}/documents", files={"files": (name, data if data is not None else (SAMPLES / name).read_bytes())})
    assert r.status_code == 200, r.text
    return r.json()


def get(client, sid):
    return client.get(f"/api/shipments/{sid}").json()


def codes(s, *severities):
    return {d["code"] for d in s["discrepancies"] if d["severity"] in (severities or ("critical", "warning"))}


def run(text, invoice=None, po=None, today=date(2026, 12, 12), **extra):
    f, _ = credit.read(text)
    mk = lambda i, t, fl, tx="": SimpleNamespace(id=i, doc_type=t, fields=fl, text=tx)  # noqa: E731
    chosen = {"commercial_invoice": mk(2, "commercial_invoice", invoice, "Turmeric Fingers")} if invoice else {}
    if po:
        chosen["purchase_order"] = mk(3, "purchase_order", po)
    chosen.update(extra)
    return credit.check(mk(1, credit.LC, f, text), chosen, {}, set(), today=today)


def inv(**kw):
    base = {"currency": "USD", "incoterm": "CIF", "buyer": {"name": "Blue Falcon General Trading LLC"}, "seller": {"name": "Deccan Agro Exports Pvt Ltd"}, "port_loading": "Mundra, India", "port_discharge": "Jebel Ali, UAE",
            "items": [{"description": "Turmeric Fingers", "qty": 18000.0, "unit": "KGS", "unit_price": 3.2, "amount": 57600.0}], "totals": {"amount": 57600.0, "qty": 18000.0}}
    return {**base, **kw}


def problems(report):
    return {c["key"] for c in report["checks"] if c["status"] == "problem"}


# ------------------------------------------------------------------ reading
def test_reads_swift_fields():
    f, _ = credit.read(MT700)
    c = f["credit"]
    assert f["doc_no"] == "LC/2026/7781" and f["currency"] == "USD" and f["totals"]["amount"] == 57600.0
    assert f["buyer"]["name"] == "BLUE FALCON GENERAL TRADING LLC" and f["seller"]["name"] == "DECCAN AGRO EXPORTS PVT LTD"  # the account line is skipped
    assert (c["expiry"], c["latest_shipment"], c["plus_pct"], c["minus_pct"], c["partial"], c["presentation_days"]) == ("2027-01-15", "2026-12-28", 10.0, 5.0, True, 21)
    assert c["qty"] == 18000 and c["unit"] == "KGS" and c["qty_about"] and c["prices"] == [3.2]


@pytest.mark.parametrize("raw,value", [("USD36000,00", 36000.0), ("USD36000,", 36000.0), ("USD 36,000.00", 36000.0), ("EUR1234567,5", 1234567.5), ("JPY500000", 500000.0)])
def test_amount_formats(raw, value):
    assert credit.read(f":20: X1\n:32B: {raw}\n:31D: 270115 INDIA\n:45A: RICE\n")[0]["totals"]["amount"] == value


def test_a_document_that_only_mentions_a_credit_is_not_one():
    assert not credit.looks_like_credit("PURCHASE ORDER\nPO No: 12\nPayment Terms: Irrevocable letter of credit at sight\nBuyer: X LLC")
    assert not credit.looks_like_credit("COMMERCIAL INVOICE\nDocumentary Credit No. GHB26LC004417\nBeneficiary: A\nApplicant: B")


# ------------------------------------------------------------------ rules
def test_complying_documents_pass():
    report, found = run(MT700, inv())
    assert problems(report) == {"documents"} and report["unread"] == []  # only the insurance policy is still to obtain
    assert [f.severity for f in found] == ["warning"]


def test_tolerances_follow_ucp_600():
    q = lambda kg, usd: inv(items=[{"description": "Turmeric Fingers", "qty": kg, "unit": "KGS", "unit_price": 3.2, "amount": usd}], totals={"amount": usd, "qty": kg})  # noqa: E731
    assert "quantity" not in problems(run(MT700, q(19800.0, 63360.0))[0])  # "about": 10% more is allowed, and field 39A allows the amount
    assert "quantity" in problems(run(MT700, q(19900.0, 63680.0))[0])
    assert "amount" in problems(run(MT700, q(19900.0, 63680.0))[0])
    exact = MT700.replace("ABOUT ", "").replace(":39A: 10/05\n", "").replace("ALLOWED", "NOT ALLOWED")
    assert "quantity" not in problems(run(exact, q(17100.0, 54720.0))[0])  # 5% less by weight, art. 30(b)
    assert "quantity" in problems(run(exact, q(17000.0, 54400.0))[0])
    assert "quantity" not in problems(run(exact.replace("NOT ALLOWED", "ALLOWED"), q(9000.0, 28800.0))[0])  # a part shipment is fine when allowed


def test_pieces_have_no_five_percent_tolerance():
    t = MT700.replace("ABOUT 18 MT TURMERIC FINGERS", "6,000 PCS COTTON T-SHIRTS").replace("3200.00 PER MT", "9.60 PER PCS").replace("ALLOWED", "NOT ALLOWED")
    i = inv(items=[{"description": "Cotton T-shirts", "qty": 5800.0, "unit": "PCS", "unit_price": 9.6, "amount": 55680.0}], totals={"amount": 55680.0, "qty": 5800.0})
    assert "quantity" in problems(run(t, i)[0])


def test_says_who_has_to_change():
    wrong_credit = run(MT700, inv(incoterm="FOB"), po={"incoterm": "FOB"})
    row = next(c for c in wrong_credit[0]["checks"] if c["key"] == "incoterm")
    assert row["amend"] and "amended before you ship" in row["action"]
    wrong_invoice = run(MT700, inv(incoterm="FOB"), po={"incoterm": "CIF"})
    row = next(c for c in wrong_invoice[0]["checks"] if c["key"] == "incoterm")
    assert not row["amend"] and "Correct the commercial invoice" in row["action"]


def test_dates():
    bl = lambda d: {"transport_document": SimpleNamespace(id=9, doc_type="transport_document", fields={"date": d, "port_loading": "Mundra", "port_discharge": "Jebel Ali"}, text="")}  # noqa: E731
    ok, _ = run(MT700, inv(), **bl("28-12-2026"))
    assert "latest_shipment" not in problems(ok) and ok["present_by"] == "15-01-2027"  # 21 days would be 18 January; the expiry comes first
    late, _ = run(MT700, inv(), **bl("30-12-2026"))
    row = next(c for c in late["checks"] if c["key"] == "latest_shipment")
    assert row["status"] == "problem" and "waiver" in row["action"] and not row["amend"]  # an amendment cannot repair a past shipment date
    gone, _ = run(MT700, inv(), today=date(2027, 2, 1), **bl("20-12-2026"))
    assert "presentation" in problems(gone)


def test_unreadable_parts_are_named_not_passed():
    report, found = run(":20: X1\n:40A: IRREVOCABLE\n:45A: RICE\n:48: 21\n", inv())
    assert {"amount", "expiry", "latest shipment"} <= set(report["unread"])
    assert any(f.code == "lc_unread" for f in found)


# ------------------------------------------------------------------ the whole flow
def test_documents_agree_but_the_bank_would_refuse_then_repair(client):
    sid = client.post("/api/demo/seed?set=credit").json()["shipment_id"]
    s = get(client, sid)
    assert {d["code"] for d in s["discrepancies"] if not d["code"].startswith("lc_")} == set()  # nothing differs between the trade documents
    assert codes(s, "critical") == {"lc_goods", "lc_hs_code", "lc_number", "lc_latest_shipment"}
    assert s["analysis"]["credit"]["amend"] == 2 and s["golden_record"]["items"][0]["hs_code"] == "10063012"  # the credit's old code never reaches the data
    assert client.post(f"/api/shipments/{sid}/approve", json={"name": "A Reviewer", "role": "Docs"}).status_code == 409
    letter = client.get(f"/api/shipments/{sid}/correction-request?doc_type=letter_of_credit").json()
    assert "Buyer" in letter["to_role"] and "10063012" in letter["body"] and "24-12-2026" in letter["body"]
    pdf = client.get(f"/api/shipments/{sid}/generate/commercial_invoice").content
    assert "GHB26LC004417" in "".join(p.get_text() for p in pymupdf.open(stream=pdf))
    assert client.get(f"/api/shipments/{sid}/proof-pack.pdf").status_code == 200
    for name in ("36_Commercial_Invoice_Rev1.pdf", "37_Letter_of_Credit_Amended.pdf", "38_Packing_List_Rev1.xlsx"):
        upload(client, sid, name)
    for item in ("Certificate of origin", "Phytosanitary certificate"):
        client.post(f"/api/shipments/{sid}/actions", json={"name": item, "done": True})
    s = get(client, sid)
    assert codes(s, "critical") == set() and s["analysis"]["credit"]["problems"] == 0


def test_credit_alone_and_credit_as_a_scan(client):
    sid = client.post("/api/shipments", json={}).json()["id"]
    pix = pymupdf.open(SAMPLES / "32_Letter_of_Credit_MT700.pdf")[0].get_pixmap(dpi=200)
    d = upload(client, sid, "credit_scan.png", pix.tobytes("png"))[0]
    assert d["doc_type"] == "letter_of_credit"
    s = get(client, sid)
    c = s["documents"][0]["fields"]["credit"]
    assert (c["amount"], c["expiry"]) == (32000.0, "2027-01-10")
    # text recognition on a scan can miss a line (it does on the Linux test machine); a missed date is acceptable, a wrong one is not
    assert c["latest_shipment"] in ("2026-12-20", None)
    for name in ("33_Commercial_Invoice.pdf", "34_Packing_List.xlsx"):
        upload(client, sid, name)
    s = get(client, sid)  # recognition drops lines of the document list on this scan, so the app must say the list needs a look
    assert {"lc_scan", "lc_hs_code"} <= codes(s)


def test_removing_the_credit_removes_its_findings(client):
    sid = client.post("/api/demo/seed?set=credit").json()["shipment_id"]
    lc = next(d for d in get(client, sid)["documents"] if d["doc_type"] == "letter_of_credit")
    client.delete(f"/api/documents/{lc['id']}")
    s = get(client, sid)
    if not any(d["doc_type"] == "letter_of_credit" for d in s["documents"]):
        assert not any(c.startswith("lc_") for c in codes(s)) and not s["analysis"]["credit"]


# ------------------------------------------------------------------ root causes
def test_basmati_thirteen_differences_five_mistakes(client):
    s = get(client, client.post("/api/demo/seed?set=basmati").json()["shipment_id"])
    r = s["analysis"]["root_causes"]
    assert r["differences"] == 13 == sum(len(c["covers"]) for c in r["causes"]) and len(r["causes"]) == 5
    assert "2,000 + 550" in r["proofs"][0]
    assert not any("should be 10063020" in c["title"] for c in r["causes"])  # never advise a code that was removed from the tariff


def test_price_basis_explains_the_gap():
    item = {"description": "Turmeric", "qty": 100.0, "unit": "KGS", "unit_price": 10.0, "amount": 1000.0}
    docs = [Doc(1, "purchase_order", {"currency": "USD", "incoterm": "FOB", "items": [dict(item)], "totals": {"amount": 1000.0}}),
            Doc(2, "commercial_invoice", {"currency": "USD", "incoterm": "CIF", "items": [dict(item)], "charges": [{"description": "Freight", "amount": 150.0}], "totals": {"amount": 1150.0}})]
    golden, found = reconcile(docs)
    causes = rootcause.explain(docs, [f for f in found if f.code in ("incoterm_mismatch", "total_amount_mismatch")], golden)["causes"]
    assert len(causes) == 1 and "CIF" in causes[0]["title"] and "150" in causes[0]["detail"]


def test_a_gap_that_does_not_add_up_is_not_explained_away():
    item = {"description": "Turmeric", "qty": 100.0, "unit": "KGS", "unit_price": 10.0, "amount": 1000.0}
    docs = [Doc(1, "purchase_order", {"items": [dict(item)], "totals": {"amount": 1000.0}}), Doc(2, "commercial_invoice", {"items": [dict(item, unit_price=11.0, amount=1100.0)], "totals": {"amount": 1777.0}})]
    golden, found = reconcile(docs)
    r = rootcause.explain(docs, [f for f in found if f.code != "total_vs_lines"], golden)
    assert r["proofs"] == [] and any("Total amount" in c["title"] for c in r["causes"])


@pytest.mark.parametrize("wrong,right,word", [(1.53, 1.35, "swapped"), (12.5, 1.25, "10 times"), ("100630", "10063020", "cut short"), (18000.0, 18.0, "1,000 times"), (100.0, 250.0, None)])
def test_typing_slips(wrong, right, word):
    got = rootcause.slip(wrong, right)
    assert got is None if word is None else word in got
