"""Live DGFT check: reading the list, matching shipments, and behaving when the site is down. No network is used."""
import os
import tempfile

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/watch.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import dgft_watch as w  # noqa: E402


def row(i, num, year, title, day, href="https://content.dgft.gov.in/Website/dgftprod/aaaaaaaa-0000-0000-0000-000000000000/Notification No-54 (1).pdf"):
    return (f'<tr><td>{i}</td><td>{num}</td><td>{year}</td><td>{title}</td><td>{day}</td><td style="display:none">x</td>'
            f'<td><a href="{href}">Download</a></td></tr>')


def page():
    from datetime import date, timedelta
    d = (date.today() - timedelta(days=5)).strftime("%d/%m/%Y")
    return "<table><tr><th>Sl.No.</th></tr>" + "".join([
        row(1, "901/2026-27", "2026", "Amendment in import policy for raw sugar under Exim Code 170114 of Schedule-I (Import Policy) of ITC (HS), 2022", d),
        row(2, "902", "2026-27", "Amendment in Export Policy Condition under HSN 1006 of Schedule-II (Export Policy), ITC(HS) 2022", d),
        row(3, "903/2026-27", "2026-27", "Amendment in Export Policy of scrap under ITC (HS) 85491400", d, "https://evil.example/x.pdf"),
        row(4, "47", "2026-27", "Amendment in Export Policy Condition under HSN 1006 of Schedule-II (Export Policy), ITC(HS) 2022", d),
    ]) + "</table>"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "_cache", lambda: tmp_path / "dgft.json")
    with TestClient(app) as c:
        yield c


def test_subject_lines_give_topic_and_codes_not_years():
    assert w.topic("Amendment in import policy for raw sugar, Schedule-I (Import Policy)") == "Import only"
    assert w.topic("Extension of RoDTEP scheme") == "Incentive scheme"
    assert w.named_codes("Export Policy under HSN 1006 of Schedule-II, ITC(HS) 2022") == ({"1006"}, set())
    assert w.named_codes("Agarwood under Chapter 12, ITC (HS) Export Policy, 2022") == (set(), {"12"})


def test_check_warns_about_the_right_shipment_and_changes_nothing(client, monkeypatch):
    monkeypatch.setattr(w, "_fetch", page)
    assert client.get("/api/radar/dgft").json()["checked_at"] is None
    sid = client.post("/api/demo/seed", params={"set": "basmati"}).json()["shipment_id"]
    before = client.get(f"/api/shipments/{sid}").json()["analysis"]
    r = client.post("/api/radar/dgft").json()
    by = {n["number"]: n for n in r["notifications"]}
    assert r["checked_at"] and r["error"] is None and r["total"] == 4
    assert any(x["id"] == sid for x in by["902/2026-27"]["shipments"])
    assert by["901/2026-27"]["topic"] == "Import only" and by["901/2026-27"]["shipments"] == []
    assert by["903/2026-27"]["shipments"] == [] and by["903/2026-27"]["url"] is None  # not a DGFT address
    assert " " not in by["902/2026-27"]["url"]
    assert by["47/2026-27"]["reviewed"] and by["47/2026-27"]["shipments"] == []  # already in our stored sources
    assert client.get(f"/api/shipments/{sid}").json()["analysis"] == before


def test_site_down_keeps_the_last_result(client, monkeypatch):
    monkeypatch.setattr(w, "_fetch", page)
    good = client.post("/api/radar/dgft").json()

    def down():
        raise w.WatchError("The DGFT website could not be reached.")
    monkeypatch.setattr(w, "_fetch", down)
    r = client.post("/api/radar/dgft").json()
    assert "could not be reached" in r["error"] and r["checked_at"] == good["checked_at"] and len(r["notifications"]) == 4
    monkeypatch.setattr(w, "_fetch", lambda: "<html>changed</html>")
    assert "could not be read" in client.post("/api/radar/dgft").json()["error"]
