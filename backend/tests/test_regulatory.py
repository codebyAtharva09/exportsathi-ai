"""Regulatory reconciliation: RoDTEP by exporter category and date, superseded notifications, rice policy conditions."""
import os
import tempfile
from datetime import date

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/reg.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import evidence, knowledge, rag  # noqa: E402

DEMO_DATE = date(2026, 12, 12)
FOB = 3_024_000  # USD 36,000 at the indicative 84


def test_dta_vs_aa_eou_sez_rates():
    for hs in ("10063012", "10063092"):  # both current basmati lines
        dta = evidence.rodtep(hs, FOB, DEMO_DATE, "DTA")
        assert dta["status"] == "estimated" and dta["appendix"] == "4R" and dta["rate_pct"] == 0.9 and dta["benefit_inr"] == 27216
        for cat in ("AA", "EOU", "SEZ"):
            r = evidence.rodtep(hs, FOB, DEMO_DATE, cat)
            assert r["status"] == "estimated" and r["appendix"] == "4RE" and r["rate_pct"] == 0.5 and r["benefit_inr"] == 15120
            assert r["citations"][0]["page"] == 9  # the 4RE table, never the 4R page


def test_wrong_category_rate_never_used(monkeypatch):
    reg = evidence.register()
    no_4re = {k: v for k, v in reg["lines"]["10063012"]["rodtep"].items() if k != "4RE"}
    monkeypatch.setitem(reg["lines"]["10063012"], "rodtep", no_4re)
    r = evidence.rodtep("10063012", FOB, DEMO_DATE, "SEZ")
    assert r["status"] == "rate_unavailable" and r["benefit_inr"] is None and r["rate_pct"] is None


def test_missing_exporter_category_blocks_calculation():
    r = evidence.rodtep("10063012", FOB, DEMO_DATE, None)
    assert r["status"] == "needs_input" and r["benefit_inr"] is None and "4RE" in r["message"]
    inc = knowledge.incentives([{"hs_code": "10063012", "amount": 36000}], "USD", on=DEMO_DATE)
    assert inc["status"] == "needs_input" and inc["total_benefit_inr"] is None


def test_scheme_expiry_and_gaps():
    assert evidence.scheme_validity(DEMO_DATE, "DTA")["period"]["id"] == "n41_2026"
    after = evidence.rodtep("10063012", FOB, date(2027, 1, 2), "DTA")
    assert after["status"] == "rate_found_not_applied" and "31.12.2026" in after["message"]
    # AA/EOU/SEZ had no RoDTEP between 01.01.2025 and 31.05.2025 (32/2024-25 ended 31.12.2024; 11/2025-26 restored 01.06.2025)
    assert not evidence.scheme_validity(date(2025, 3, 1), "SEZ")["in_force"]
    assert evidence.scheme_validity(date(2025, 3, 1), "DTA")["in_force"]


def test_superseded_rate_cut():
    # 60/2025-26 halved rates from 23.02.2026; corrigendum excluded Chapters 01-24; 66/2025-26 restored from 23.03.2026.
    f, _, notes = evidence._modifier("10063012", date(2026, 3, 1))
    assert f == 1.0 and "excluded" in notes[0]
    assert evidence._modifier("61091000", date(2026, 3, 1))[0] == 0.5
    assert evidence._modifier("61091000", date(2026, 3, 23))[0] == 1.0
    r = evidence.rodtep("10063012", FOB, date(2026, 3, 1), "DTA")
    assert r["rate_pct"] == 0.9 and r["benefit_inr"] == 27216


def test_omitted_code_rejected():
    r = evidence.rodtep("10063020", FOB, DEMO_DATE, "DTA")
    assert r["status"] == "rate_found_not_applied" and "omitted" in r["message"]
    with TestClient(app) as c:
        sid = c.post("/api/shipments/from-intake", json={"text": "Export 30 tonnes basmati rice to Dubai by sea FOB USD 36,000"}).json()["id"]
        assert c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063020"}).status_code == 422
        for hs in ("10063012", "10063092"):
            assert c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": hs}).status_code == 200


def test_category_endpoint_and_unsupported_calculations():
    with TestClient(app) as c:
        sid = c.post("/api/shipments/from-intake", json={"text": "Export 30 tonnes basmati rice to Dubai by sea FOB USD 36,000"}).json()["id"]
        s = c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063012"}).json()
        assert s["analysis"]["incentives"]["status"] == "needs_input"
        assert c.post(f"/api/shipments/{sid}/exporter-category", json={"category": "XYZ"}).status_code == 422
        s = c.post(f"/api/shipments/{sid}/exporter-category", json={"category": "SEZ"}).json()
        schemes = s["analysis"]["incentives"]["lines"][0]["schemes"]
        rod, dbk = schemes
        assert rod["appendix"] == "4RE" and rod["rate_pct"] == 0.5
        # Drawback stays uncalculated until amendments to 77/2023 are verified.
        assert dbk["benefit_inr"] is None and dbk["status"] != "estimated"
        # Category must not add a readiness deduction for missing intake fields that were never asked.
        assert s["analysis"]["incentives"]["exporter_category"] == "SEZ"


def test_incorrect_page_citation_fails():
    good = {"doc": "rodtep_notification_41_2026", "page": 1, "tokens": ["up to 31st December 2026"]}
    assert evidence.cite(good)["verification"] == "verified_on_page"
    assert evidence.cite(dict(good, page=2))["verification"] == "source_unavailable"  # page does not exist
    assert evidence.cite(dict(good, doc="rodtep_extension_35_2025"))["verification"] == "not_found_on_page"
    assert rag.verify("rodtep_tariff_changes_2025", 1, ["10063012", "Basmati rice", "kg", "0.5%"], window=40)["verification"] == "not_found_on_page"


def test_rice_policy_conditions_by_destination():
    uae = evidence.destination_conditions("10063012", "UAE")[0]
    assert uae["applies"] is False and uae["verified"]
    assert evidence.destination_conditions("10063092", "Germany")[0]["applies"] is True
    assert evidence.destination_conditions("10063012", "United Kingdom")[0]["applies"] is True
    assert "01.04.2027" in evidence.destination_conditions("10063012", "Serbia")[0]["note"]
    plan = knowledge.compliance_plan(["10063012"], "Germany")
    assert any(p.get("name", "") and "Certificate of Inspection" in p["name"] for p in plan["policies"])
    plan = knowledge.compliance_plan(["10063012"], "UAE")
    assert not any(p.get("name") and "Certificate of Inspection" in p["name"] for p in plan["policies"])


def test_drawback_and_rosctl_are_indicative_with_verified_pages():
    from app.services import evidence
    d = evidence.drawback("61091000", None, None, date(2026, 12, 8), fob_inr=994980, pieces=3000, description="Men's cotton crew-neck T-shirt")
    assert d["status"] == "indicative" and d["indicative_inr"] == 30844 and d["benefit_inr"] is None
    assert all(c["verification"] == "verified_on_page" for c in d["citations"])
    r = evidence.rosctl("61091000", 994980, 3000, "Men's cotton crew-neck T-shirt")
    assert r["status"] == "indicative" and r["indicative_inr"] == 48754 and r["benefit_inr"] is None  # 2.9% state (cap 13.8/pc) + 2.0% central
    assert evidence.rosctl("61091000", 994980, 3000, "polyester lycra T-shirt")["status"] == "rate_found_not_applied"
    rice = evidence.drawback("10063012", 20000, 25, date(2026, 12, 8))
    assert rice["indicative_inr"] == 150 and "plastic" in rice["message"]
