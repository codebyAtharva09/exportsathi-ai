"""The boxed export invoice used in India: labels and values share a box. All companies and numbers are invented."""
import os
import tempfile
from pathlib import Path

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/boxed.db")

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import boxform, extractor, ingest

DATA = Path(__file__).parent / "data" / "boxed"


def read(name):
    r = ingest.ingest(name, (DATA / name).read_bytes())
    kind, _ = extractor.classify(r.text, name)
    return kind, extractor.extract_fields(r.text, r.tables, kind)[0]


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def upload(c, *names):
    sid = c.post("/api/shipments", json={"title": "Boxed"}).json()["id"]
    r = c.post(f"/api/shipments/{sid}/documents", files=[("files", (n, (DATA / n).read_bytes())) for n in names])
    assert r.status_code == 200, r.text
    return c.get(f"/api/shipments/{sid}").json()


@pytest.mark.parametrize("name", ["A_invoice.pdf", "A_invoice.xlsx"])
def test_boxed_invoice_header(name):
    kind, f = read(name)
    assert kind == "commercial_invoice"
    assert (f["doc_no"], f["date_iso"]) == ("MSF/EXP/0231/26-27", "2026-12-02")
    assert (f["seller"]["name"], f["buyer"]["name"]) == ("MERIDIAN SEAFOODS PRIVATE LIMITED", "PACIFIC HARVEST TRADING CO. LTD.")
    assert (f["port_loading"], f["port_discharge"], f["destination_country"]) == ("NHAVA SHEVA", "HONG KONG", "Hong Kong")
    assert (f["incoterm"], f["currency"], f["totals"]["amount"]) == ("CIF", "USD", 126000)
    assert [(i["description"], i["hs_code"]) for i in f["items"]] == [("FROZEN VANNAMEI SHRIMP HLSO 21/25", "03061720"), ("FROZEN CUTTLEFISH WHOLE CLEANED", "03074310")]


def test_boxed_packing_list_and_plain_order():
    kind, f = read("A_packing.pdf")
    assert kind == "packing_list" and f["seller"]["name"].startswith("MERIDIAN") and f["buyer"]["name"].startswith("PACIFIC")
    assert (f["port_loading"], f["port_discharge"], f["destination_country"]) == ("NHAVA SHEVA", "HONG KONG", "Hong Kong")
    kind, f = read("A_po.pdf")
    assert kind == "purchase_order" and f["doc_no"] == "PO-HK-7781" and f["buyer"]["name"] == "Pacific Harvest Trading Co. Ltd."


def test_the_planted_errors_are_still_found(client):
    s = upload(client, "A_po.pdf", "A_invoice.pdf", "A_packing.pdf")
    seen = {d["code"]: d["values"] for d in s["discrepancies"]}
    assert seen["item_unit_price_mismatch"] == {"purchase_order": 7.5, "commercial_invoice": 7.8}
    assert seen["item_qty_mismatch"]["commercial_invoice"] == 6000 and seen["item_qty_mismatch"]["packing_list"] == 5600
    assert any({600, 560} <= set(d["values"].values()) for d in s["discrepancies"] if d["field"] == "packages")
    assert not [d["message"] for d in s["discrepancies"] if d["code"] == "missing_field" and "Purchase Order" not in d["message"]]
    assert "total_qty_mismatch" in seen and seen["total_qty_mismatch"]["purchase_order"] == 18000
    assert not {"buyer_mismatch", "seller_mismatch", "port_discharge_mismatch", "destination_country_mismatch"} & set(seen)


def test_each_value_still_points_to_its_place(client):
    s = upload(client, "A_invoice.pdf", "A_packing.pdf")
    d = next(x for x in s["documents"] if x["doc_type"] == "commercial_invoice")
    where = client.get(f"/api/documents/{d['id']}/provenance").json()
    assert {"doc_no", "buyer", "seller", "port_loading", "port_discharge"} <= set(where.get("locations", where))
    for k in ("doc_no", "buyer", "port_loading"):
        r = client.get(f"/api/documents/{d['id']}/highlight", params={"field": k})
        assert r.status_code == 200 and r.json()["boxes"], k


@pytest.mark.parametrize("text,want", [("MSF/EXP/0231/26-27 DT. 02.12.2026", ("MSF/EXP/0231/26-27", "02.12.2026")), ("EXP-9 DATED 5 December 2026", ("EXP-9", "5 December 2026")),
                                       ("41/26-27 DATED 02.12.2026", ("41/26-27", "02.12.2026")), ("INV/77", ("INV/77", None)), ("02.12.2026", (None, "02.12.2026")), ("AS PER LIST", (None, None))])
def test_number_and_date(text, want):
    assert boxform.number_and_date([text]) == want


def test_buyers_order_is_never_the_invoice_number():
    f, _ = extractor.extract_fields("", [[["Buyer's Order No. & Date\nPO-9 DT. 05.11.2026", "Consignee\nTO ORDER"], ["Port of Loading\nCHENNAI", "Invoice No. & Date"]]], "commercial_invoice")
    assert "doc_no" not in f and "date" not in f and "buyer" not in f and f["port_loading"] == "CHENNAI"


def test_a_different_buyer_box_wins_over_the_consignee():
    f, _ = extractor.extract_fields("", [[["Consignee\nNorthgate Bank Warehouse", "Buyer (if other than consignee)\nHarbour Grain Foods LLC\nDubai, UAE"]]], "commercial_invoice")
    assert f["buyer"]["name"] == "Harbour Grain Foods LLC" and f["buyer"]["country"] == "UAE"


@pytest.mark.parametrize("tail", ["HS CODE: 03061720", "HSN 03061720", "ITC HS: 0306.17.20", "RITC 03061720", "(H.S. none)"])
def test_code_inside_the_description(tail):
    i = extractor.items_from_tables([[["Description of Goods", "Quantity KGS", "Rate", "Amount"], [f"Frozen shrimp\n{tail}", "10", "2", "20"]]])[0]
    assert (i["description"], i["hs_code"]) == (("Frozen shrimp", "03061720") if "none" not in tail else (f"Frozen shrimp {tail}", None))


# Three layouts made after the reader was finished. First run, before any further change: 29 of 33 header fields. N1 was taken for a transport
# document (so its number, date and goods lines were not read), and N3 had no seller because "Manufacturer & Exporter" was an unknown label.
NEW = {
    "N1_invoice.pdf": ("KTX-0457/26", "2026-11-18", "KAVERI TEXTILE MILLS LLP", "BRAEMAR FASHION PLC", "Chennai", "Felixstowe", "UK", "FOB", "GBP", 18000, "45 days from B/L date", ["61091000", "61091000"]),
    "N2_invoice.pdf": ("MST/26-27/118", "2026-12-03", "MALABAR SPICE TRADERS", "OSTSEE GEWUERZ HANDELS GMBH", "Cochin", "Hamburg", "Germany", "CFR", "EUR", 118250, "LC at sight", ["09041120", "09083120"]),
    "N3_invoice.xlsx": ("RCT/EX/2026/092", "2026-11-25", "Rajkot Ceramic Tiles Pvt. Ltd.", "Gulf Tiling Trading FZE", "Mundra", "Jebel Ali", "UAE", "CIF", "USD", 13089.6,
                        "20% advance, balance against scan of B/L", ["69072100", "69072300"]),
}


@pytest.mark.parametrize("name", NEW)
def test_layouts_not_tuned_on(name):
    kind, f = read(name)
    got = (f["doc_no"], f["date_iso"], f["seller"]["name"], f["buyer"]["name"], f["port_loading"], f["port_discharge"], f["destination_country"], f["incoterm"], f["currency"],
           f["totals"]["amount"], f["payment_terms"], [i["hs_code"] for i in f["items"]])
    assert kind == "commercial_invoice" and got == NEW[name]


def test_title_at_the_top_decides_the_type():
    assert read("A_invoice_scan.png")[0] == "commercial_invoice"
    body = "\nVessel: MV Test\nPort of Loading: Cochin\nPort of Discharge: Hamburg\nShipper: A\nConsignee: B\nNotify party: C\nPlace of receipt: D\nFreight prepaid"
    for title, kind in (("INVOICE CUM PACKING LIST", "commercial_invoice"), ("INVOICECUMPACKINGLIST", "commercial_invoice"), ("Invoice & Packing List", "commercial_invoice"),
                        ("COMMERCIALINVOICE", "commercial_invoice"), ("INVOICE", "commercial_invoice"), ("BILL OF LADING", "transport_document"), ("PACKING LIST", "packing_list")):
        assert extractor.classify(title + body)[0] == kind, title
    assert extractor.classify("OCEAN LINE LTD" + body)[0] == "transport_document"
    assert extractor.classify("From: a@example.com\nPacking List\nShipping instructions: please book the container, notify party X")[0] == "shipping_instructions"


def test_scan_of_a_boxed_invoice_reads_its_header():
    _, f = read("A_invoice_scan.png")  # the boxes are read from where the recognised text stands on the picture
    right = {"doc_no": "MSF/EXP/0231/26-27", "date_iso": "2026-12-02", "port_loading": "NHAVA SHEVA", "port_discharge": "HONG KONG",
             "destination_country": "Hong Kong", "incoterm": "CIF", "currency": "USD"}
    assert {k: f.get(k) for k in right} == right
    assert f["seller"]["name"].startswith("MERIDIAN SEAFOODS") and f["buyer"]["name"].startswith("PACIFIC HARVEST")
    assert f["totals"]["amount"] == 126000 and [i["hs_code"] for i in f["items"]] == ["03061720", "03074310"]


def test_invoice_cum_packing_list_is_both_documents(client):
    s = upload(client, "B_inv_cum_pl.pdf")
    d = s["documents"][0]
    t = d["fields"]["totals"]
    assert d["doc_type"] == "commercial_invoice" and (t["net_wt_kg"], t["gross_wt_kg"], t["packages"], t["amount"]) == (1425, 1530, 3, 9105)
    assert d["fields"]["currency"] == "EUR" and [i["hs_code"] for i in d["fields"]["items"]] == ["84139120", "84139120"]
    said = " ".join(x["message"] for x in s["discrepancies"])
    assert "No Commercial Invoice uploaded" not in said and "No Packing List uploaded" not in said and "No Purchase Order uploaded" in said
    assert not any("commercial invoice" in b or "packing list" in b for b in s["approval"]["blockers"])


def test_the_eight_document_types_are_still_recognised(client):
    folder = Path(__file__).resolve().parents[1] / "sample_docs"
    want = {"21_": "purchase_order", "22_": "proforma_invoice", "23_": "supplier_invoice", "24_": "commercial_invoice", "25_": "packing_list", "26_": "shipping_instructions",
            "27_": "shipping_bill", "28_": "transport_document"}
    for p in sorted(folder.iterdir()):
        if p.name[:3] in want:
            r = ingest.ingest(p.name, p.read_bytes())
            assert extractor.classify(r.text, p.name)[0] == want.pop(p.name[:3])
    assert not want


def test_german_total_row():
    _, f = read("B_po.pdf")
    assert [i["amount"] for i in f["items"]] == [6375, 2730] and f["totals"]["amount"] == 9105 and f["currency"] == "EUR"


HEAD = ["No.", "Description", "Qty", "Unit Price", "Amount"]


@pytest.mark.parametrize("label", ["Total", "TOTAL EUR", "Gesamt", "Gesamtbetrag", "Gesamt / Total EUR", "Grand Total", "Sub Total", "Total FOB value (USD)", "Total 20 cartons"])
def test_total_rows(label):
    items, _, totals = extractor.parse_tables([[HEAD, ["1", "Steel bracket", "10", "2", "20"], ["", label, "", "", "20"]]])
    assert len(items) == 1 and totals["amount"] == 20


@pytest.mark.parametrize("name", ["Total Station Tripod", "Total station, surveying"])
def test_a_product_called_total_stays_a_product(name):
    items, _, totals = extractor.parse_tables([[HEAD, ["1", name, "10", "2", "20"], ["", "Total", "10", "", "20"]]])
    assert [i["description"] for i in items] == [name] and totals["amount"] == 20
    text = f"No.  Description  Qty  Unit Price  Amount\n1  {name}  10  2.00  20.00\nTotal  20.00"
    assert [i["description"] for i in extractor.items_from_tables(extractor.tables_from_text(text))] == [name]


def test_a_money_total_is_never_read_as_a_quantity():
    _, f = read("A_po.pdf")
    assert (f["totals"]["qty"], f["totals"]["amount"]) == (18000, 122400) and [i["amount"] for i in f["items"]] == [90000, 32400]
    rows = "Item  Description  Qty (kg)  Unit price  Line sum\n10  Frozen shrimp  12,000  7.50  90,000.00\nOrder total (USD)  90,000.00"
    assert "qty" not in extractor.parse_tables(extractor.tables_from_text(rows))[2]


def test_scan_with_joined_words_matches_the_same_goods(client):
    s = upload(client, "A_po.pdf", "A_invoice_scan.png", "A_packing.pdf")
    assert not [d["message"] for d in s["discrepancies"] if d["code"] == "item_missing"]
    assert any(d["code"] == "item_unit_price_mismatch" for d in s["discrepancies"])
