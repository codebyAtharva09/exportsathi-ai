"""Intake, HS intelligence, data integrity and readiness tests."""
import os
import tempfile

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/intake.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import knowledge  # noqa: E402
from app.services.intake import hs_recommend, parse  # noqa: E402

REQUEST = "Export 30 tonnes of basmati rice (1121 golden sella and Pusa steam) from Nhava Sheva to Jebel Ali, UAE by sea, FOB USD 36,000"


def test_parse_structured_fields():
    f = parse("Export 20 tonnes of 1121 golden sella basmati rice from Nhava Sheva to Dubai by sea, FOB 25 lakh")["fields"]
    assert f["quantity"] == {"value": 20.0, "unit": "MT", "kg": 20000.0}
    assert f["fob_value"]["amount"] == 2_500_000 and f["fob_value"]["currency"] == "INR"
    assert f["destination_country"] == "UAE" and f["transport_mode"] == "Sea" and f["incoterm"] == "FOB"
    assert f["port_loading"].startswith("Nhava Sheva") and f["origin_country"] == "India"


def test_missing_fields_produce_questions():
    r = parse("sending rice to germany")
    assert set(r["missing"]) == {"quantity", "fob_value", "transport_mode", "incoterm"}
    assert any(q["field"] == "hs_code" for q in r["questions"])


def test_hs_needs_clarification_when_ambiguous():
    plain = hs_recommend("rice")
    assert plain["needs_clarification"] and {"10063020", "10063090"} <= {c["hs_code"] for c in plain["candidates"]}
    clear = hs_recommend("1121 golden sella basmati rice")
    assert not clear["needs_clarification"] and clear["candidates"][0]["hs_code"] == "10063020"
    assert clear["candidates"][0]["reasons"]


def test_no_fabricated_incentive_rates():
    inc = knowledge.incentives([{"hs_code": "10063020", "amount": 36000, "description": "basmati"}], "USD")
    assert inc["total_benefit_inr"] is None and inc["status"] == "unavailable"
    assert all(sc["message"] == "Rate unavailable for verification" for sc in inc["lines"][0]["schemes"])


def test_full_flow_request_to_verified():
    with TestClient(app) as c:
        s = c.post("/api/shipments/from-intake", json={"text": REQUEST}).json()
        sid = s["id"]
        assert s["status"] == "draft" and any(f["key"] == "hs" for f in s["analysis"]["readiness_detail"]["factors"])
        assert c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "123"}).status_code == 422
        s = c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063020"}).json()
        pending = s["analysis"]["readiness_detail"]["pending_actions"]
        assert "APEDA RCMC" in pending
        before = s["readiness_score"]
        s = c.post(f"/api/shipments/{sid}/actions", json={"name": "APEDA RCMC"}).json()
        assert s["readiness_score"] == before + 5
        files = [("files", (n, open(f"sample_docs/{n}", "rb"))) for n in ["01_Purchase_Order.pdf", "02_Commercial_Invoice.pdf", "03_Packing_List.xlsx"]]
        c.post(f"/api/shipments/{sid}/documents", files=files)
        r = c.post(f"/api/shipments/{sid}/fix-all").json()
        assert r["status"] == "verified"
        pdf = c.get(f"/api/shipments/{sid}/export-plan.pdf")
        assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
