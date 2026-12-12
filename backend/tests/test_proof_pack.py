"""Proof pack PDF: what an exporter hands over when customs raises a query."""
import os
import re
import tempfile

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/proof.db")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def pack_text(c, sid):
    r = c.get(f"/api/shipments/{sid}/proof-pack.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    with pymupdf.open(stream=r.content, filetype="pdf") as d:
        return " ".join(p.get_text() for p in d), r.content


def test_proof_pack_before_and_after_approval(client):
    c = client
    sid = c.post("/api/demo/seed", params={"set": "basmati"}).json()["shipment_id"]
    ref = c.get(f"/api/shipments/{sid}").json()["reference"]
    before, _ = pack_text(c, sid)
    assert "Not approved" in before and ref in before

    c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063012"})
    c.post(f"/api/shipments/{sid}/fix-all")
    assert c.post(f"/api/shipments/{sid}/approve", json={"name": "Asha Rao", "role": "Export manager"}).status_code == 200

    text, raw = pack_text(c, sid)
    if os.environ.get("PROOF_PACK_SAMPLE"):  # lets a person save a sample copy
        open(os.environ["PROOF_PACK_SAMPLE"], "wb").write(raw)
    flat = re.sub(r"\s+", " ", text)
    assert ref in flat and "10063012" in flat and "Asha Rao" in flat
    assert "Not approved" not in flat and "has not changed since approval" in flat
    assert "not customs clearance" in flat and "Not a customs decision" in flat
    assert re.search(r"[0-9a-f]{64}", re.sub(r"\s+", "", text))
    assert "Corrected" in flat or "corrected" in flat
    assert re.search(r"1,?000|10000|1\.25|11,?000", flat)  # an old or new value from a recorded correction
    assert f"ExportSathi proof pack · {ref} · page 1" in flat
    with pymupdf.open(stream=raw, filetype="pdf") as d:
        assert d.page_count >= 2
    c.delete(f"/api/shipments/{sid}")  # leave no approved demo shipment behind for other tests that share the database
