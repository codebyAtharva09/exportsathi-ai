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
