"""Faults found by clicking through every screen: values and next steps the web app shows must follow the data."""
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.services import intake

TEXT = "Export 30 tonnes of basmati rice from Nhava Sheva to Jebel Ali, UAE by sea, FOB USD 36,000"


def test_weight_follows_an_edited_quantity():
    with TestClient(app) as c:
        s = c.post("/api/shipments/from-intake", json={"text": TEXT}).json()
        assert s["intake"]["fields"]["quantity"]["kg"] == 30000
        r = c.patch(f"/api/shipments/{s['id']}/intake", json={"fields": {"quantity": {"value": 40, "unit": "MT", "kg": 30000}}}).json()
        assert r["intake"]["fields"]["quantity"]["kg"] == 40000
        assert r["golden_record"]["items"][0]["qty"] == 40000


def test_weight_is_only_given_for_weights():
    assert intake.with_kg({"value": 2, "unit": "tonnes"}) == {"value": 2, "unit": "MT", "kg": 2000}
    assert intake.with_kg({"value": 5, "unit": "KG", "kg": 1}) == {"value": 5, "unit": "KG", "kg": 5}
    assert "kg" not in intake.with_kg({"value": 100, "unit": "PCS", "kg": 30000})


def test_combined_invoice_and_packing_list_does_not_ask_for_a_packing_list():
    f = next(Path(__file__).parent.glob("data/**/B_inv_cum_pl.pdf"))
    with TestClient(app) as c:
        sid = c.post("/api/shipments", json={"title": "combined"}).json()["id"]
        c.post(f"/api/shipments/{sid}/documents", files=[("files", (f.name, f.read_bytes()))])
        s = c.get(f"/api/shipments/{sid}").json()
        assert {"commercial_invoice", "packing_list"} <= set(s["analysis"]["covers"])
        assert "packing list" not in s["next_action"]
