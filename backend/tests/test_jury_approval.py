"""Approval inputs must say something, and a broken seal stays broken until a person approves again. Names are invented."""
import os
import tempfile

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/jury_approval.db")

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.approval import real_reason
from tests.test_jury_hs import ONE, PERSON, PUMP, RICE, confirm, hs_findings, ship


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def ready(client):
    sid = ship(client, ONE)
    confirm(client, sid, RICE)
    return sid


@pytest.mark.parametrize("name,ok", [("  ", False), ("..", False), ("12", False), (" a ", False), ("", False), ("Jo", True), ("  Asha Rao ", True), ("आशा राव", True), ("李明", True)])
def test_approver_name(client, ready, name, ok):
    r = client.post(f"/api/shipments/{ready}/approve", json={"name": name, "role": "Manager"})
    assert r.status_code == (200 if ok else 422), r.text
    if ok:
        assert r.json()["approval"]["by"] == name.strip()


@pytest.mark.parametrize("text,ok", [(".....", False), ("..........", False), ("okokokokokok", False), ("1234 5678 90", False), ("ok     ok", False), ("  yes it  ", False), (None, False),
                                     ("Confirmed by accounts", True), ("खाता विभाग ने पुष्टि की", True)])
def test_reason(text, ok):
    assert bool(real_reason(text)) is ok


def test_ignoring_a_critical_difference_needs_a_real_reason(client, ready):
    d = hs_findings(confirm(client, ready, PUMP))[0]
    url = f"/api/shipments/{ready}/discrepancies/{d['id']}"
    for bad in (".....", "..........", "fine"):
        assert client.post(url, json={"action": "ignore", "reason": bad}).status_code == 422
    assert client.post(url, json={"action": "ignore", "reason": "Papers show the old code"}).status_code == 200


def status(c, sid):
    return c.get(f"/api/shipments/{sid}").json()["approval"]


def set_qty(c, sid, qty):
    d = next(x for x in c.get(f"/api/shipments/{sid}").json()["documents"] if x["doc_type"] == "packing_list")
    assert c.patch(f"/api/documents/{d['id']}", json={"fields": {"items": [{**d["fields"]["items"][0], "qty": qty}]}}).status_code == 200


def test_a_broken_seal_stays_broken_until_approved_again(client, ready):
    first = client.post(f"/api/shipments/{ready}/approve", json=PERSON).json()["approval"]
    for _ in range(2):  # looking, checking again and downloading change nothing
        client.post(f"/api/shipments/{ready}/analyze")
        client.get(f"/api/shipments/{ready}/proof-pack.pdf")
        client.get(f"/api/shipments/{ready}/generate/commercial_invoice")
        confirm(client, ready, RICE)
        set_qty(client, ready, 1000.0)
    assert status(client, ready)["status"] == "approved" and not status(client, ready)["broken_at"]
    set_qty(client, ready, 900.0)
    set_qty(client, ready, 1000.0)  # nobody opened the page in between
    a = status(client, ready)
    assert a["status"] == "superseded" and a["broken_at"] > first["at"]
    actions = [x["action"] for x in client.get(f"/api/shipments/{ready}/audit").json()]
    assert actions.count("approval_superseded") == 1
    import fitz

    text = " ".join("".join(p.get_text() for p in fitz.open(stream=client.get(f"/api/shipments/{ready}/proof-pack.pdf").content)).split())
    assert "Superseded. Approved by" in text and "nothing changed after approval" not in text
    again = client.post(f"/api/shipments/{ready}/approve", json=PERSON).json()["approval"]
    assert again["status"] == "approved" and not again["broken_at"] and again["at"] > first["at"]


def test_an_uploaded_then_removed_file_breaks_the_seal(client, ready):
    client.post(f"/api/shipments/{ready}/approve", json=PERSON)
    r = client.post(f"/api/shipments/{ready}/documents", files=[("files", ("note.txt", b"Holiday list 2026: 26 January, 15 August, 2 October"))])
    client.delete(f"/api/documents/{r.json()[0]['id']}")
    assert status(client, ready)["status"] == "superseded"


def test_approvals_of_older_versions_still_load(client, ready):
    from app.core.db import SessionLocal
    from app.models import Shipment

    client.post(f"/api/shipments/{ready}/approve", json=PERSON)
    with SessionLocal() as db:
        s = db.get(Shipment, ready)
        old = {k: s.approval[k] for k in ("by", "role", "at", "fingerprint")}
        s.approval = old
        db.commit()
    assert status(client, ready)["status"] == "approved"
    with SessionLocal() as db:
        db.get(Shipment, ready).approval = {**old, "superseded_logged": True}
        db.commit()
    assert status(client, ready)["status"] == "superseded"
