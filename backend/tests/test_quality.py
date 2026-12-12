"""Accuracy check on a small, fast subset of the frozen synthetic sets (the full run is `python eval/run.py`)."""
import json
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP}/quality.db")
os.environ.setdefault("STORAGE_DIR", f"{_TMP}/files")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

EVAL = Path(__file__).resolve().parents[1] / "eval"
sys.path.insert(0, str(EVAL))
import run  # noqa: E402

from app.main import app  # noqa: E402
from app.services import extractor  # noqa: E402

FAST = ["s01", "s05", "s06"]  # PDF grid and plain, Excel, CSV (comma and European semicolon); no OCR


@pytest.fixture(scope="module")
def result():
    return run.evaluate(FAST)


def test_frozen_sets_cover_formats_with_expected_files_and_clean_sets():
    metas = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((EVAL / "sets").glob("*/EXPECTED.json"))]
    assert len(metas) >= 12
    assert sum(1 for m in metas if not m["errors"]) >= 4 and sum(1 for m in metas if m["errors"]) >= 4
    assert {d["format"] for m in metas for d in m["documents"]} >= {"pdf_grid", "pdf_plain", "xlsx", "csv", "docx", "png", "eml"}
    for m in metas:
        for d in m["documents"]:
            assert (EVAL / "sets" / m["id"] / d["file"]).exists()


def test_fast_subset_reads_fields_and_catches_planted_errors(result):
    assert result["fields"]["accuracy_pct"] >= 95, [f for f in result["failures"]][:5]
    assert {"csv", "pdf_grid", "pdf_plain", "xlsx"} <= set(result["by_format"])
    caught = {e["id"] for st in result["sets"] for e in st["errors"] if e["caught"]}
    assert "total_typo_invoice" in caught  # a written total that disagrees with its own lines, in a European-format CSV


def test_clean_set_has_no_false_alarm(result):
    clean = next(s for s in result["sets"] if s["id"].startswith("s01"))
    assert clean["clean"] and clean["false_alarms"] == []
    assert result["false_alarms"]["alarms_in_clean_sets"] == 0


def test_quality_endpoint_serves_the_latest_results():
    with TestClient(app) as c:
        r = c.get("/api/quality")
        assert r.status_code in (200, 404)
        if r.status_code == 200:
            j = r.json()
            assert j["synthetic"] is True and j["fields"]["total"] > 0 and "by_format" in j and j["sets"] >= 12


# ------------------------------------------------------------------ the extractor rules the eval exposed
def test_european_numbers_dates_and_lost_zeros():
    tok = extractor._EU.set(True)
    try:
        assert extractor.to_number("12.450,00") == 12450.0 and extractor.to_number("6,35") == 6.35 and extractor.to_number("4.800") == 4800.0
    finally:
        extractor._EU.reset(tok)
    assert extractor.to_number("12,450.00") == 12450.0 and extractor.to_number("22.000") == 22.0
    assert extractor.eu_style("Total 30.480,00 and 6,35", []) and not extractor.eu_style("Total 30,480.00 and 6.35", [])
    assert extractor.to_date("14th March 2026").isoformat() == "2026-03-14" and extractor.to_date("March 14, 2026").isoformat() == "2026-03-14"
    assert extractor.to_date("14/03/26").isoformat() == "2026-03-14" and extractor.to_date("not a date") is None
    assert extractor.norm_hs("9024020") == "09024020" and extractor.norm_hs("0910.11.20") == "09101120"


def test_item_column_is_the_description_not_the_serial_number_and_freight_is_not_an_item():
    table = [["Item No.", "Item Description", "Qty", "UOM", "Unit Cost", "Line Total"], ["1", "Black tea", "100", "KGS", "2.00", "200.00"],
             ["", "Ocean freight to Felixstowe", "", "", "", "50.00"], ["", "TOTAL", "100", "", "", "250.00"]]
    items, charges, totals = extractor.parse_tables([table])
    assert [i["description"] for i in items] == ["Black tea"] and charges == [{"description": "Ocean freight to Felixstowe", "amount": 50.0}]
    assert totals == {"qty": 100.0, "amount": 250.0}


def test_tonnes_and_kilograms_are_compared_in_kilograms():
    from app.services.reconcile import Doc, reconcile

    mk = lambda unit, q, p: {"items": [{"description": "Garlic fresh", "qty": q, "unit": unit, "unit_price": p, "amount": 14080.0}], "totals": {"qty": q, "amount": 14080.0}}  # noqa: E731
    _, findings = reconcile([Doc(1, "purchase_order", mk("MT", 22.0, 640.0)), Doc(2, "commercial_invoice", mk("KGS", 22000.0, 0.64))])
    assert not [f for f in findings if f.code in ("item_qty_mismatch", "item_unit_price_mismatch", "total_qty_mismatch")]
    _, findings = reconcile([Doc(1, "purchase_order", mk("MT", 22.0, 640.0)), Doc(2, "commercial_invoice", mk("KGS", 21000.0, 0.64))])
    qty = next(f for f in findings if f.code == "item_qty_mismatch")
    assert "kilograms" in qty.message


def test_charges_count_towards_the_invoice_total():
    from app.services.reconcile import Doc, reconcile

    f = {"items": [{"description": "Tea", "qty": 100.0, "unit": "KGS", "unit_price": 2.0, "amount": 200.0}], "charges": [{"description": "Freight", "amount": 50.0}], "totals": {"amount": 250.0}}
    _, findings = reconcile([Doc(1, "commercial_invoice", f)])
    assert not [x for x in findings if x.code == "total_vs_lines"]
