"""Supplier invoice, Shipping Bill and Bill of Lading / Air Waybill: classification, key fields and cross-checks.
All companies and numbers are invented."""
import os
import tempfile

_TMP = tempfile.mkdtemp()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP}/new_docs.db")
os.environ.setdefault("STORAGE_DIR", f"{_TMP}/files")

from app.services.extractor import classify, extract_fields
from app.services.reconcile import Doc, reconcile

BL = """BILL OF LADING
B/L No: MUNHAM2603871
Date of Issue: 20-03-2026
Shipper: Kesar Spice Exports Pvt Ltd, Unjha, Gujarat, India
Consignee: Nordmann Gewuerze GmbH, Hamburg, Germany
Notify Party: Nordmann Gewuerze GmbH, Hamburg, Germany
Vessel / Voyage: MSC LUCIANA / 614W
Port of Loading: Mundra, India
Port of Discharge: Hamburg, Germany
Description of Goods: Cumin seeds, 400 bags
No. of Packages: 400
Gross Weight: 10,450 KGS
Freight Prepaid
Shipped on board 20-03-2026
"""

AWB = """AIR WAYBILL
AWB No: 176-48210935
Date of Issue: 22-03-2026
Shipper: Kesar Spice Exports Pvt Ltd, Unjha, Gujarat, India
Consignee: Nordmann Gewuerze GmbH, Frankfurt, Germany
Airport of Departure: Ahmedabad, India
Airport of Destination: Frankfurt, Germany
Flight No: LH 763
Description of Goods: Cumin seeds
No. of Packages: 40
Gross Weight: 1,045 KGS
Freight Collect
"""

SB = """SHIPPING BILL FOR EXPORT
Shipping Bill No: 7314526
SB Date: 18-03-2026
Port Code: INMUN1
Exporter: Kesar Spice Exports Pvt Ltd, Unjha, Gujarat, India
IEC: 0812345678
AD Code: 6390001
Port of Loading: Mundra, India
Country of Final Destination: Germany
Currency: USD
Let Export Order (LEO) filed on ICEGATE
Incentive: RoDTEP, duty drawback

Description          ITC-HS      Quantity     Unit     FOB Value (USD)
Cumin seeds          09093129    10,000       KGS      32,000.00
Total FOB Value: USD 32,000.00
"""

SUPPLIER = """TAX INVOICE
Invoice No: AGR/25-26/0877
Invoice Date: 05-03-2026
Supplier: Unjha Farm Produce Co-op Ltd, Unjha, Gujarat
GSTIN: 24AAACU1234F1Z5
Bill To: Kesar Spice Exports Pvt Ltd, Unjha, Gujarat
GSTIN: 24AABCK5678G1Z2
Place of Supply: Gujarat (24)
Supply meant for export under LUT, IGST nil

Description          HSN         Quantity     Unit     Rate        Amount
Cumin seeds          09093129    9,000        KGS      210.00      1,890,000.00
Total: 1,890,000.00
Currency: INR
"""

CI = """COMMERCIAL INVOICE
Invoice No: KSE/EXP/0412
Invoice Date: 15-03-2026
Exporter: Kesar Spice Exports Pvt Ltd, Unjha, Gujarat, India
IEC: 0812345678
Consignee: Nordmann Gewuerze GmbH, Hamburg, Germany
Currency: USD
Incoterms: FOB
Port of Loading: Mundra, India
Port of Discharge: Hamburg, Germany
Country of Final Destination: Germany

Description          HS Code     Quantity     Unit     Rate        Amount
Cumin seeds          09093129    10,000       KGS      3.20        32,000.00
Total Invoice Value: USD 32,000.00
"""

PL = """PACKING LIST
Invoice No: KSE/EXP/0412
Packing List Date: 15-03-2026
Exporter: Kesar Spice Exports Pvt Ltd, Unjha, Gujarat, India
Consignee: Nordmann Gewuerze GmbH, Hamburg, Germany

Description          HS Code     Packages     Net Weight (KGS)     Gross Weight (KGS)
Cumin seeds          09093129    400          10,000               10,450
Total Packages: 400
Total Net Weight: 10,000 KGS
Total Gross Weight: 10,450 KGS
"""


def read(text, forced=None, i=[0]):
    t, _ = classify(text)
    i[0] += 1
    return Doc(i[0], forced or t, extract_fields(text, [], forced or t)[0])


def codes(findings):
    return {f.code: f for f in findings}


def test_classification():
    assert classify(BL)[0] == "transport_document"
    assert classify(AWB)[0] == "transport_document"
    assert classify(SB)[0] == "shipping_bill"
    assert classify(SUPPLIER)[0] == "supplier_invoice"
    assert classify(CI)[0] == "commercial_invoice"
    assert classify(PL)[0] == "packing_list"


def test_a_tax_invoice_with_an_export_term_stays_a_commercial_invoice():
    assert classify(CI.replace("COMMERCIAL INVOICE", "TAX INVOICE"))[0] == "commercial_invoice"


def test_bill_of_lading_fields():
    f = extract_fields(BL, [], "transport_document")[0]
    assert f["doc_no"] == "MUNHAM2603871"
    assert f["seller"]["name"].startswith("Kesar Spice")
    assert f["buyer"]["name"].startswith("Nordmann")
    assert f["port_loading"].startswith("Mundra") and f["port_discharge"].startswith("Hamburg")
    assert f["destination_country"] == "Germany"
    assert f["totals"]["gross_wt_kg"] == 10450 and f["totals"]["packages"] == 400
    assert f["vessel"].startswith("MSC LUCIANA") and f["freight_terms"] == "prepaid" and f["notify_party"].startswith("Nordmann")
    assert "items" not in f


def test_air_waybill_fields():
    f = extract_fields(AWB, [], "transport_document")[0]
    assert f["doc_no"] == "176-48210935"
    assert f["port_loading"].startswith("Ahmedabad") and f["port_discharge"].startswith("Frankfurt")
    assert f["totals"]["gross_wt_kg"] == 1045 and f["totals"]["packages"] == 40
    assert f["vessel"].startswith("LH 763") and f["freight_terms"] == "collect"


def test_shipping_bill_fields():
    f = extract_fields(SB, [], "shipping_bill")[0]
    assert f["doc_no"] == "7314526"
    assert f["seller"]["name"].startswith("Kesar Spice") and f["seller"]["iec"] == "0812345678"
    assert f["ad_code"] == "6390001" and f["port_code"] == "INMUN1"
    assert f["destination_country"] == "Germany" and f["currency"] == "USD"
    assert f["items"][0]["hs_code"] == "09093129" and f["items"][0]["qty"] == 10000 and f["items"][0]["amount"] == 32000
    assert f["totals"]["amount"] == 32000 and "RoDTEP" in f["incentive_claimed"]


def test_supplier_invoice_fields():
    f = extract_fields(SUPPLIER, [], "supplier_invoice")[0]
    assert f["doc_no"] == "AGR/25-26/0877"
    assert f["seller"]["name"].startswith("Unjha Farm Produce") and f["seller"]["gstin"] == "24AAACU1234F1Z5"
    assert f["buyer"]["name"].startswith("Kesar Spice")
    assert f["currency"] == "INR"
    assert f["items"][0]["hs_code"] == "09093129" and f["items"][0]["qty"] == 9000 and f["items"][0]["unit_price"] == 210


def clean_set():
    return [read(CI), read(PL), read(SB), read(BL), read(SUPPLIER.replace("9,000", "10,000").replace("1,890,000.00", "2,100,000.00"))]


def test_a_consistent_set_gives_no_difference():
    _, findings = reconcile(clean_set())
    assert [f.code for f in findings if f.severity in ("critical", "warning")] == []


def test_bill_of_lading_gross_weight_differs_from_packing_list():
    docs = [read(CI), read(PL), read(BL.replace("10,450", "10,900"))]
    _, findings = reconcile(docs)
    f = codes(findings)["total_gross_wt_kg_mismatch"]
    assert f.severity == "warning" and f.suggestion["value"] == 10450
    assert docs[2].id in f.suggestion["apply_to"] and "Packing List" in f.suggestion["reason"]


def test_shipping_bill_hs_code_differs_from_invoice():
    docs = [read(CI), read(PL), read(SB.replace("09093129", "09093290"))]
    _, findings = reconcile(docs)
    f = codes(findings)["item_hs_code_mismatch"]
    assert f.severity == "critical" and f.suggestion["value"] == "09093129"


def test_shipping_bill_port_destination_and_currency_are_compared():
    _, findings = reconcile([read(CI), read(SB.replace("Mundra", "Kandla").replace("Germany", "Austria").replace("USD", "EUR"))])
    got = codes(findings)
    assert {"port_loading_mismatch", "destination_country_mismatch", "currency_mismatch"} <= set(got)


def test_exported_quantity_above_supplier_invoice_is_a_warning():
    docs = [read(CI), read(PL), read(SUPPLIER)]  # supplier invoice says 9,000 kg, exported 10,000 kg
    _, findings = reconcile(docs)
    f = codes(findings)["item_qty_exceeds_supplier"]
    assert f.severity == "warning" and f.values["supplier_invoice"] == 9000 and "more than was bought" in f.message


def test_supplier_invoice_is_not_compared_on_party_price_or_currency():
    _, findings = reconcile([read(CI), read(SUPPLIER)])
    assert not {"buyer_mismatch", "seller_mismatch", "currency_mismatch", "item_unit_price_mismatch", "item_amount_mismatch",
                "total_amount_mismatch"} & {f.code for f in findings}


def test_missing_supplier_invoice_is_fine():
    _, findings = reconcile([read(CI), read(PL)])
    assert not [f for f in findings if "supplier" in f.code or f.severity != "info"]


def test_shipping_bill_value_is_not_compared_with_a_cif_total():
    _, findings = reconcile([read(CI.replace("FOB", "CIF").replace("32,000.00", "33,500.00")), read(SB)])
    assert "total_amount_mismatch" not in codes(findings)


def test_demo_basmati_counts_unchanged():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        r = c.post("/api/demo/seed", params={"set": "basmati"}).json()
        discs = c.get(f"/api/shipments/{r['shipment_id']}").json()["discrepancies"]
    assert len(discs) == 13 and r["readiness"] == 18


def test_spices_demo_reads_all_eight_documents_and_finds_the_two_planted_errors():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        r = c.post("/api/demo/seed", params={"set": "spices"}).json()
        s = c.get(f"/api/shipments/{r['shipment_id']}").json()
    assert len({d["doc_type"] for d in s["documents"]}) == 8
    assert sorted(d["code"] for d in s["discrepancies"]) == ["item_hs_code_mismatch", "total_gross_wt_kg_mismatch"]
