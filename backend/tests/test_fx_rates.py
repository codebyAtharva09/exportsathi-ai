"""ICEGATE exchange rates: reading the public table, refusing odd ones, and updating shipments. No network is used."""
import copy
import os
import tempfile

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/fx.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import fx_rates as fx  # noqa: E402


def raw(number="35/2026", day="05-12-2026", usd=93.0, aed=24.8):
    c = lambda code, exp, units="1.0": {"currencyCode": code, "currencyDesc": code, "cbicImport": exp * 1.02, "cbicExport": exp, "units": units}  # noqa: E731
    return {"notificationNumber": number, "status": 1, "notPublishDate": day, "currencyDetail": [c("USD", usd), c("AED", aed), c("JPY", 57.0, "100.0")], "error": None}


@pytest.fixture()
def site(tmp_path, monkeypatch):
    """A stand-in for ICEGATE. Change `tables` to change what it publishes."""
    tables = {"34/2026": raw("34/2026", "04-12-2026", 92.0)}
    monkeypatch.setattr(fx, "_cache", lambda: tmp_path / "fx.json")

    def post(path, body=None):
        if tables.get("down"):
            raise fx.FxError("ICEGATE could not be reached.")
        return [{"notificationNumber": n, "notPublishDate": "x"} for n in tables] if path == "getnotdetails" else copy.deepcopy(tables[body["notNum"]])

    monkeypatch.setattr(fx, "_post", post)
    return tables


@pytest.fixture()
def client(site):
    with TestClient(app) as c:
        yield c


def ready(c):
    return c.post("/api/demo/seed?set=spices").json()["shipment_id"]


def test_shipped_table_is_the_official_one():
    t = fx._load(fx.SHIPPED)
    assert t["number"] == "34/2026" and t["effective"] == "2026-12-04" and t["rates"]["USD"] == {"export": 92.0, "import": 93.7}
    assert t["rates"]["JPY"]["export"] == 0.568  # published per 100 yen


def test_new_notification_updates_open_shipments_and_is_logged(client, site):
    sid = ready(client)
    cur = client.get(f"/api/shipments/{sid}").json()["golden_record"]["currency"]
    site["35/2026"] = raw()
    site["35/2026"]["currencyDetail"].append({"currencyCode": "EUR", "currencyDesc": "EUR", "cbicImport": 101.0, "cbicExport": 99.5, "units": "1.0"})
    r = client.post("/api/radar/fx").json()
    assert r["error"] is None and r["changed"] == {"from": "34/2026", "to": "35/2026"} and r["checked_at"] and r["shipments_updated"] >= 1
    inc = client.get(f"/api/shipments/{sid}").json()["analysis"]["incentives"]
    assert inc["fx_rate"] == {"USD": 93.0, "EUR": 99.5}[cur] and "35/2026" in inc["fx_note"]
    assert "exchange_rate_updated" in {a["action"] for a in client.get(f"/api/shipments/{sid}/audit").json()}
    assert client.post("/api/radar/fx").json()["shipments_updated"] == 0  # nothing new the second time


def test_an_approved_shipment_keeps_its_rate_and_its_approval(client, site, monkeypatch):
    from app.services import approval

    sid = ready(client)
    before = client.get(f"/api/shipments/{sid}").json()["analysis"]["incentives"]
    monkeypatch.setattr(approval, "blockers", lambda s: [])
    assert client.post(f"/api/shipments/{sid}/approve", json={"name": "Asha Rao", "role": "Export manager"}).status_code == 200
    site["35/2026"] = raw(aed=25.0)
    client.post("/api/radar/fx")
    s = client.get(f"/api/shipments/{sid}").json()
    assert s["analysis"]["incentives"]["fx_rate"] == before["fx_rate"] and s["approval_status"] == "approved"


def test_a_typed_rate_is_never_replaced(client, site):
    sid = ready(client)
    cur = client.get(f"/api/shipments/{sid}").json()["golden_record"]["currency"]
    client.post(f"/api/shipments/{sid}/exchange-rate", json={"currency": cur, "rate": 88.5, "reference": "Bank advice 12"})
    site["35/2026"] = raw()
    client.post("/api/radar/fx")
    assert client.get(f"/api/shipments/{sid}").json()["analysis"]["incentives"]["fx_rate"] == 88.5


@pytest.mark.parametrize("bad", [raw(usd=930.0), raw(usd=-1), {**raw(), "notificationNumber": "1/2026"}, {"notificationNumber": "35/2026"}, {**raw(), "notPublishDate": "soon"}])
def test_odd_tables_are_refused_and_the_old_rate_stays(client, site, bad):
    site["35/2026"] = bad
    r = client.post("/api/radar/fx").json()
    assert r["error"] and r["number"] == "34/2026" and fx.rate("USD") == 92.0


def test_site_down_keeps_the_stored_rate(client, site):
    site["down"] = True
    r = client.post("/api/radar/fx").json()
    assert "could not be reached" in r["error"] and r["number"] == "34/2026"


def test_a_table_for_a_future_day_waits(client, site):
    site["35/2026"] = raw(day="01-01-2099")
    r = client.post("/api/radar/fx").json()
    assert r["error"] is None and r["number"] == "34/2026"


def test_unlisted_currency_has_no_rate():
    assert fx.rate("XYZ") is None and fx.rate("INR") == 1.0 and fx.rate(None) == 1.0
