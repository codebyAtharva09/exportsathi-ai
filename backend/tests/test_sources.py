"""Official-source RAG: manifest integrity, retrieval with page citations, and citation verification."""
import hashlib
import os
import tempfile

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/sources.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import evidence, rag  # noqa: E402

OFFICIAL_HOSTS = ("https://content.dgft.gov.in/", "https://apeda.gov.in/", "https://egazette.gov.in/")


def test_manifest_points_to_official_files():
    m = rag.manifest()
    for d in m["documents"]:
        # A copy from another host must say so; it may feed only figures labelled indicative (see evidence.rosctl).
        assert d["url"].startswith(OFFICIAL_HOSTS) or (d.get("official_host") is False and "SECONDARY COPY" in d["notes"]), d["id"]
        f = rag.SRC / d["file"]
        assert f.exists() and f.read_bytes()[:4] == b"%PDF", d["file"]
    assert all(u["status"] == "unavailable" and u["reason"] for u in m["unavailable"])


def test_retrieval_returns_page_citations():
    rag.build_index()
    hits = rag.search("10063020 Basmati rice", 10)
    assert hits and all(h["page"] >= 1 and h["url"] and h["title"] for h in hits)
    assert {("rodtep_appendix4r_2024", 21), ("rodtep_tariff_changes_2025", 1)} <= {(h["doc_id"], h["page"]) for h in hits}
    dbk = rag.search("drawback rice packed in plastic bags more than 20 kg", 5, doc_id="cbic_drawback_77_2023")
    assert any(h["page"] in (159, 160) for h in dbk)


def test_verification_rejects_wrong_page_or_figure():
    ok = rag.verify("rodtep_appendix4r_2024", 21, ["10063020", "Basmati rice", "0.9%"], window=60)
    assert ok["verification"] == "verified_on_page"
    assert rag.verify("rodtep_appendix4r_2024", 22, ["10063020"])["verification"] == "not_found_on_page"
    assert rag.verify("rodtep_appendix4r_2024", 21, ["10063020", "Basmati rice", "4.0%"], window=60)["verification"] == "not_found_on_page"
    assert rag.verify("india_uae_cepa_rules_of_origin", 1, ["origin"])["verification"] == "source_unavailable"


def test_every_evidence_citation_verifies():
    reg = evidence.register()
    sch = reg["schemes"]
    cites = [p["cite"] for p in sch["rodtep_periods"]] + [sch["drawback_77_2023"]["cite"], *reg["drawback"]["1006"]["cites"]]
    for m in sch["rodtep_modifiers"]:
        cites += [m["cite"], m["exclusion_cite"], m["superseded_by"]["cite"], m["superseded_by"]["corrigendum"]]
    for pc in reg["policy_conditions"]:
        cites += [pc["cite"]] + [x["cite"] for x in pc["supersedes"]]
    for line in reg["lines"].values():
        for key, blk in line.items():
            if key == "rodtep":
                cites += [b["cite"] for k, b in blk.items() if k in ("4R", "4RE")]
            else:
                cites += [c for c in (blk.get("cite"), blk.get("corroboration")) if c]
    for c in cites:
        assert evidence.cite(c)["verification"] == "verified_on_page", c


def test_tariff_omission_is_flagged_on_documents():
    with TestClient(app) as c:
        sid = c.post("/api/shipments", json={"title": "omitted-line check"}).json()["id"]
        files = [("files", (n, open(f"sample_docs/{n}", "rb"))) for n in ["01_Purchase_Order.pdf", "02_Commercial_Invoice.pdf"]]
        c.post(f"/api/shipments/{sid}/documents", files=files)
        s = c.get(f"/api/shipments/{sid}").json()
        omitted = [d for d in s["discrepancies"] if d["code"] == "hs_line_omitted"]
        assert omitted and "p.1" in omitted[0]["message"]
        ev = c.get("/api/evidence/10063020").json()
        assert ev["tariff_status"]["status"] == "omitted" and ev["tariff_status"]["verified"]
        src = c.get("/api/sources").json()
        assert src["index"]["status"] == "ready" and src["unavailable"]


def test_source_files_unchanged():
    # Guard against accidental edits of the downloaded official PDFs.
    for d in rag.manifest()["documents"]:
        assert hashlib.sha256((rag.SRC / d["file"]).read_bytes()).hexdigest() == d["sha256"], d["file"]
