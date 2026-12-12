"""The buyer's order is the contract; removed HS codes are never suggested; HS codes are confirmed line by line.
All companies and numbers are invented."""
import os
import tempfile

_TMP = tempfile.mkdtemp()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP}/contract.db")
os.environ.setdefault("STORAGE_DIR", f"{_TMP}/files")

from fastapi.testclient import TestClient

from app.main import app
from app.services.reconcile import Doc, reconcile

ITEM = {"description": "Turmeric fingers", "hs_code": "09103020", "qty": 1000.0, "unit": "KGS", "unit_price": 2.0, "amount": 2000.0}


def _docs(po_term, inv_term, si_term):
    return [Doc(1, "purchase_order", {"currency": "USD", "incoterm": po_term, "items": [dict(ITEM)], "totals": {"amount": 2000.0}}),
            Doc(2, "commercial_invoice", {"currency": "USD", "incoterm": inv_term, "items": [dict(ITEM)], "totals": {"amount": 2000.0}}),
            Doc(3, "shipping_instructions", {"incoterm": si_term})]


def test_order_wins_over_a_majority():
    golden, found = reconcile(_docs("CIF", "FOB", "FOB"))
    f = next(x for x in found if x.code == "incoterm_mismatch")
    assert golden["incoterm"] == "CIF" and f.suggestion["value"] == "CIF"
    assert sorted(f.suggestion["apply_to"]) == [2, 3]  # the buyer's order is never the document to change
    assert "amended order" in f.suggestion["reason"] and "2 other documents agree on FOB" in f.suggestion["reason"]


def test_majority_agreeing_with_the_order_is_shown_as_support():
    golden, found = reconcile(_docs("FOB", "CIF", "FOB"))
    f = next(x for x in found if x.code == "incoterm_mismatch")
    assert f.suggestion["value"] == "FOB" and f.suggestion["apply_to"] == [2]
    assert f.suggestion["reason"].startswith("The Purchase Order is the buyer's contract; agreed by 2 of 3")


def test_weights_still_follow_the_packing_list():
    pl = {"items": [dict(ITEM)], "totals": {"gross_wt_kg": 1040.0}}
    docs = [Doc(1, "purchase_order", {"items": [dict(ITEM)], "totals": {"gross_wt_kg": 1100.0}}),
            Doc(2, "commercial_invoice", {"items": [dict(ITEM)], "totals": {"gross_wt_kg": 1100.0}}), Doc(3, "packing_list", pl)]
    golden, found = reconcile(docs)
    assert golden["totals"]["gross_wt_kg"] == 1100.0  # no contract rule for weights: 2 of 3 agree


def _basmati(c):
    sid = c.post("/api/demo/seed", params={"set": "basmati"}).json()["shipment_id"]
    return sid, c.get(f"/api/shipments/{sid}").json()


def test_removed_code_is_never_offered_and_lines_are_confirmed_one_by_one():
    with TestClient(app) as c:
        sid, s = _basmati(c)
        assert len(s["discrepancies"]) == 13 and s["readiness_score"] == 18
        for d in s["discrepancies"]:
            assert d["suggestion"].get("value") != "10063020"
        lines = [i["description"] for i in s["golden_record"]["items"]]
        assert len(lines) == 2
        s = c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063012", "line": lines[0]}).json()
        open_ = [d for d in s["discrepancies"] if d["status"] == "open"]
        unconfirmed = [d for d in open_ if d["code"] == "hs_line_unconfirmed"]
        assert len(unconfirmed) == 1 and lines[1] in unconfirmed[0]["message"]
        assert s["approval_status"] != "approved"
        items = {i["description"]: i.get("hs_code") for i in s["golden_record"]["items"]}
        assert items[lines[0]] == "10063012" and items[lines[1]] != "10063012"  # never copied to the other line
        s = c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063092", "line": lines[1]}).json()
        assert not any(d["code"] == "hs_line_unconfirmed" for d in s["discrepancies"])
        items = {i["description"]: i.get("hs_code") for i in s["golden_record"]["items"]}
        assert items == {lines[0]: "10063012", lines[1]: "10063092"}
        # one code for all lines, chosen as such, replaces the line-by-line choice
        s = c.post(f"/api/shipments/{sid}/hs/confirm", json={"hs_code": "10063012"}).json()
        assert {i.get("hs_code") for i in s["golden_record"]["items"]} == {"10063012"}
        assert s["intake"]["hs_lines"] == {}


def _line(q, p=None, **kw):
    return {"description": "1121 Basmati Rice", "hs_code": "10063012", "qty": q, "unit": "KGS", **({"unit_price": p, "amount": q * p} if p else {}), **kw}


def _set(inv_qty=15000.0, inv_price=1.2, inv_cur="USD", **line):
    inv = _line(inv_qty, inv_price, **line)
    return [Doc(1, "purchase_order", {"currency": "USD", "items": [_line(30000.0, 1.2)], "totals": {"amount": 36000.0, "qty": 30000.0}}),
            Doc(2, "commercial_invoice", {"currency": inv_cur, "items": [inv], "totals": {"amount": inv["amount"], "qty": inv_qty}}),
            Doc(3, "packing_list", {"items": [_line(inv_qty)], "totals": {"qty": inv_qty}})]


def test_part_shipment_is_not_raised_to_the_ordered_quantity():
    _, found = reconcile(_set())
    f = next(x for x in found if x.code == "partial_shipment")
    assert "50%" in f.message and "value" not in f.suggestion
    assert not any("value" in x.suggestion and x.field in ("qty", "totals.qty", "amount", "totals.amount") for x in found)


def test_part_shipment_still_checks_price_and_amount():
    _, found = reconcile(_set(inv_price=1.3))
    assert next(x for x in found if x.code == "item_unit_price_mismatch").suggestion["value"] == 1.2
    assert next(x for x in found if x.code == "item_amount_mismatch").suggestion["value"] == 18000.0


def test_amounts_in_another_currency_are_never_overwritten():
    _, found = reconcile(_set(inv_qty=30000.0, inv_price=4.41, inv_cur="AED"))
    assert any(x.code == "currency_mismatch" for x in found)
    assert not any("value" in x.suggestion for x in found if x.field in ("currency", "unit_price", "amount", "totals.amount"))


def test_mistyped_currency_code_still_gets_a_suggestion():
    _, found = reconcile(_set(inv_qty=30000.0, inv_cur="EUR"))
    assert next(x for x in found if x.code == "currency_mismatch").suggestion["value"] == "USD"


def test_scanned_order_never_corrects_typed_documents():
    docs = _set(inv_qty=30000.0, inv_price=1.3)
    docs[0].scanned = True
    golden, found = reconcile(docs)
    f = next(x for x in found if x.code == "item_unit_price_mismatch")
    assert "value" not in f.suggestion and "read from a scan" in f.suggestion["reason"]
    assert golden["items"][0]["unit_price"] == 1.3  # the misread number does not enter the record either


def test_misread_scan_is_called_out_by_its_arithmetic():
    docs = _set(inv_qty=30000.0)
    docs[0].scanned = True
    docs[0].fields["items"][0]["qty"] = 30.0  # 30 x 1.2 is not 36,000
    _, found = reconcile(docs)
    f = next(x for x in found if x.code == "arithmetic")
    assert "value" not in f.suggestion and "misread" in f.suggestion["reason"]
    assert not any("value" in x.suggestion for x in found if x.field in ("qty", "totals.qty"))


def test_proof_pack_notices_a_swapped_file(tmp_path):
    import hashlib

    from app.services.proofpack import changed_since_upload

    p = tmp_path / f"1_{hashlib.sha256(b'original').hexdigest()[:16]}_order.pdf"
    p.write_bytes(b"original")
    assert not changed_since_upload(str(p))
    p.write_bytes(b"swapped")
    assert changed_since_upload(str(p))


def test_cause_never_says_none():
    with TestClient(app) as c:
        _, s = _basmati(c)
        assert not any("None" in x["title"] for x in s["analysis"]["root_causes"]["causes"])


def test_reopened_sample_uses_todays_rules():
    from app.core.db import SessionLocal
    from app.models import Shipment

    with TestClient(app) as c:
        c.post("/api/demo/seed", params={"set": "apparel"})
        sid = c.post("/api/demo/seed", params={"set": "apparel"}).json()["shipment_id"]
        with SessionLocal() as db:
            db.get(Shipment, sid).readiness_score = 1  # as if an older version had stored it
            db.commit()
        again = c.post("/api/demo/seed", params={"set": "apparel"}).json()
        assert again["shipment_id"] == sid and again["readiness"] > 1
