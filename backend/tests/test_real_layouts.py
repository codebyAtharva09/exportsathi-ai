"""Layouts of real export papers that the text rules alone read badly. All companies and numbers are invented.

1. A scanned invoice with a text layer: no table cells, each label above or beside its value, misprinted labels
   ("Buyer(if other then consigree)", "Exporter's Rer:", "Discription of Goods") and the exporter named only in the signature.
2. A boxed invoice drawn with ruling lines, as export software prints it: the date beside "Invoice No. & Date" and the number
   under it, and the goods stacked in one cell per column with an HS code and a weight under each line.
The PDFs are drawn here word by word at the positions such papers use.
"""
import io

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.services import extractor, ingest, layout

H = A4[1]


def _pdf(draw) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica", 8)
    draw(c)
    c.save()
    return buf.getvalue()


def _t(c, x, top, text, size=8):
    c.setFont("Helvetica", size)
    c.drawString(x, H - top - size, text)


def scanned_invoice(c):
    _t(c, 243, 20, "COMMERCIAL INVOICE", 10)
    _t(c, 301, 38, "Invoice No.:"), _t(c, 362, 38, "KTX/EXP/07/26-27"), _t(c, 465, 38, "Exporter's Rer:")
    _t(c, 302, 52, "Date:"), _t(c, 364, 52, "14.11.26")
    _t(c, 301, 66, "Buyer's Order No. & Date:")
    _t(c, 27, 122, "Consignee:"), _t(c, 301, 120, "Buyer(if other then consigree)")
    _t(c, 27, 134, "HARBOUR LINE TRADING LLC"), _t(c, 27, 148, "WAREHOUSE 4, AL QUOZ INDUSTRIAL AREA,"), _t(c, 27, 162, "DUBAI, UAE")
    _t(c, 301, 192, "Country of Origin of Goods:"), _t(c, 464, 192, "Country of Final destination:")
    _t(c, 301, 206, "INDIA"), _t(c, 464, 204, "UAE")
    _t(c, 26, 221, "Pre-carriage by:"), _t(c, 125, 220, "Place of Receipt by Pre-carrier:"), _t(c, 301, 219, "Terms of Delivery and Payment:")
    _t(c, 300, 231, "C&F")
    _t(c, 25, 247, "Vessel/Flight no.:"), _t(c, 126, 246, "Port of Loading:")
    _t(c, 26, 261, "BY SEA"), _t(c, 126, 260, "NHAVA SHEVA"), _t(c, 301, 260, "Nature of Payment:")
    _t(c, 26, 275, "Port of Discharge:"), _t(c, 126, 273, "Final Destination:"), _t(c, 301, 273, "90 DAYS")
    _t(c, 25, 286, "Jebel Ali"), _t(c, 125, 286, "UAE")
    _t(c, 44, 306, "Marks & Nos./"), _t(c, 129, 306, "No. & Kind"), _t(c, 468, 306, "Rate")
    _t(c, 258, 312, "Discription of Goods"), _t(c, 435, 312, "Qty"), _t(c, 509, 312, "Amount (C&F)")
    _t(c, 45, 320, "Container No."), _t(c, 135, 320, "of Pkgs."), _t(c, 466, 318, "(USD)")
    _t(c, 73, 365, "1"), _t(c, 223, 365, "LADIES COTTON KURTA PRINTED"), _t(c, 434, 365, "1200"), _t(c, 469, 365, "4.50"), _t(c, 524, 365, "5400.00")
    _t(c, 73, 417, "2"), _t(c, 223, 417, "LADIES VISCOSE KURTA PLAIN"), _t(c, 437, 417, "800"), _t(c, 469, 417, "4.50"), _t(c, 524, 417, "3600.00")
    _t(c, 240, 462, "LUT NO. AD2704230028021")
    _t(c, 22, 516, "Amount Chargeable:"), _t(c, 286, 516, "TOTAL"), _t(c, 432, 516, "2000"), _t(c, 520, 516, "9000.00")
    _t(c, 461, 584, "For KESAR TEXTILE EXPORTS LLP")
    _t(c, 480, 610, "AUTHORISED SIGNATORY")


def drawn_invoice(c):
    for x0, y0, x1, y1 in [(32, 54, 565, 54), (32, 54, 32, 700), (565, 54, 565, 700), (298, 54, 298, 342), (298, 98, 565, 98), (32, 126, 565, 126),
                           (298, 222, 565, 222), (298, 247, 565, 247), (32, 270, 298, 270), (169, 270, 169, 342), (32, 291, 298, 291),
                           (32, 320, 298, 320), (32, 342, 565, 342), (363, 342, 363, 600), (428, 342, 428, 600), (491, 342, 491, 600),
                           (32, 600, 565, 600), (32, 700, 565, 700)]:
        c.line(x0, H - y0, x1, H - y1)
    _t(c, 255, 27, "Commercial Invoice", 10)
    _t(c, 36, 58, "Exporter"), _t(c, 302, 58, "Invoice No. & Date"), _t(c, 391, 58, "02-12-2026"), _t(c, 439, 58, "Exporter's Ref")
    _t(c, 158, 68, "NORTHLINE PLASTICS"), _t(c, 302, 68, "NPL/EXP/00112/26-27")
    _t(c, 158, 77, "Plot 12, MIDC Taloja,"), _t(c, 158, 87, "NAVI MUMBAI, INDIA")
    _t(c, 302, 101, "Buyer's Order No. & Date")
    _t(c, 36, 128, "Consignee"), _t(c, 302, 128, "Buyer(if other than consignee)")
    _t(c, 36, 140, "LAKESIDE HOUSEWARES GMBH"), _t(c, 36, 150, "HAFENSTRASSE 8, 20457 HAMBURG"), _t(c, 36, 160, "GERMANY")
    _t(c, 302, 224, "Country of Origin of Goods"), _t(c, 439, 224, "Country of Final destination")
    _t(c, 306, 233, "INDIA"), _t(c, 442, 233, "GERMANY")
    _t(c, 302, 249, "Terms of Delivery and Payment"), _t(c, 304, 262, "FOB"), _t(c, 304, 280, "Advance Payment")
    _t(c, 36, 273, "Pre-carriage by"), _t(c, 172, 273, "Place of Receipt by Pre-carrier"), _t(c, 39, 281, "Road")
    _t(c, 36, 294, "Vessel/Flight No."), _t(c, 172, 294, "Port of Loading"), _t(c, 176, 303, "NHAVA SHEVA")
    _t(c, 36, 322, "Port of Discharge"), _t(c, 172, 322, "Final Destination"), _t(c, 39, 331, "Hamburg"), _t(c, 176, 331, "Hamburg")
    _t(c, 36, 345, "Marks & Nos./"), _t(c, 118, 345, "No. & Kind of Pkgs."), _t(c, 248, 345, "Description of Goods")
    _t(c, 383, 345, "Quantity"), _t(c, 453, 345, "Rate"), _t(c, 514, 345, "Amount")
    _t(c, 452, 353, "USD"), _t(c, 511, 353, "FOB USD")
    _t(c, 118, 389, "10 BOX"), _t(c, 181, 389, "Food Containers - 1 Ltr - Pack of 6 -"), _t(c, 382, 389, "500 NOS"), _t(c, 442, 389, "2.00 NOS"), _t(c, 535, 389, "1000.00")
    _t(c, 181, 398, "Reusable, BPA free"), _t(c, 181, 407, "HS CODE: 39241090"), _t(c, 181, 416, "Total Nt. Wt. 120.000 KGS")
    _t(c, 118, 436, "8 BOX"), _t(c, 181, 436, "Water Bottles - 750 ml - 4 colour pack"), _t(c, 384, 436, "300 SET"), _t(c, 445, 436, "4.00 SET"), _t(c, 535, 436, "1200.00")
    _t(c, 181, 445, "HS CODE: 39233090"), _t(c, 181, 454, "Total Nt. Wt. 90.000 KGS")
    _t(c, 181, 492, "Total Net Weight : 210.000 KGS"), _t(c, 181, 501, "Total Gross Weight : 260.000 KGS")
    _t(c, 36, 620, "Amount Chargeable (in words) FOB USD Two Thousand Two Hundred Only"), _t(c, 532, 620, "2200.00")
    _t(c, 480, 680, "For NORTHLINE PLASTICS")


def read(draw):
    data = _pdf(draw)
    r = ingest.ingest("invoice.pdf", data)
    kind, _ = extractor.classify(r.text, "invoice.pdf")
    return kind, extractor.extract_fields(r.text, r.tables, kind)[0]


def test_scanned_invoice_without_table_cells():
    kind, f = read(scanned_invoice)
    assert kind == "commercial_invoice"
    assert (f["doc_no"], f["date_iso"]) == ("KTX/EXP/07/26-27", "2026-11-14")
    assert f["buyer"]["name"] == "HARBOUR LINE TRADING LLC" and "AL QUOZ" in f["buyer"]["address"]
    assert f["seller"]["name"] == "KESAR TEXTILE EXPORTS LLP"  # named only in "For ... / Authorised Signatory"
    assert (f["port_loading"], f["port_discharge"], f["destination_country"]) == ("NHAVA SHEVA", "Jebel Ali", "UAE")
    assert (f["incoterm"], f["payment_terms"]) == ("CFR", "90 DAYS")
    assert [(i["description"], i["qty"], i["unit_price"], i["amount"]) for i in f["items"]] == [
        ("LADIES COTTON KURTA PRINTED", 1200, 4.5, 5400), ("LADIES VISCOSE KURTA PLAIN", 800, 4.5, 3600)]
    assert f["totals"]["amount"] == 9000 and f["totals"]["qty"] == 2000


def test_drawn_invoice_with_goods_stacked_per_column():
    kind, f = read(drawn_invoice)
    assert kind == "commercial_invoice"
    assert (f["doc_no"], f["date_iso"]) == ("NPL/EXP/00112/26-27", "2026-12-02")  # the date beside the label, the number under it
    assert f["seller"]["name"] == "NORTHLINE PLASTICS" and f["buyer"]["name"] == "LAKESIDE HOUSEWARES GMBH"
    assert (f["incoterm"], f["payment_terms"], f["port_loading"], f["destination_country"]) == ("FOB", "Advance Payment", "NHAVA SHEVA", "Germany")
    got = [(i["description"], i["hs_code"], i["qty"], i["unit"], i["unit_price"], i["amount"], i["net_wt_kg"]) for i in f["items"]]
    assert got == [("Food Containers - 1 Ltr - Pack of 6 - Reusable, BPA free", "39241090", 500, "NOS", 2.0, 1000, 120),
                   ("Water Bottles - 750 ml - 4 colour pack", "39233090", 300, "SET", 4.0, 1200, 90)]


def test_layout_tables_are_marked_and_plain_label_value_papers_get_none():
    data = _pdf(scanned_invoice)
    tables = ingest.ingest("invoice.pdf", data).tables
    assert any(t and t[0] == [layout.MARK] for t in tables)

    def plain(c):  # "Label: value" lines, as in our own sample papers: the text rules read those, the layout reader stays out
        for k, line in enumerate(["COMMERCIAL INVOICE", "Invoice No: AB/123", "Invoice Date: 08-12-2026", "Consignee: Al Noor LLC, Dubai",
                                  "Port of Loading: Nhava Sheva", "Port of Discharge: Jebel Ali", "Incoterms: FOB", "Payment Terms: Advance"]):
            _t(c, 40, 40 + 14 * k, line)
    tables = ingest.ingest("plain.pdf", _pdf(plain)).tables
    assert not any(t and t[0] == [layout.MARK] and len(t) > 1 and len(t[1]) == 1 for t in tables)


@pytest.mark.parametrize("value", ["Advance Payment", "Cash against Documents"])
def test_a_label_word_inside_a_value_is_not_a_label(value):
    words = []
    x = 100
    for w in value.split():
        words.append({"text": w, "x0": x, "x1": x + 6 * len(w), "top": 100, "bottom": 108})
        x += 6 * len(w) + 3
    assert layout._find_labels(layout._lines(words)) == []


def test_a_picture_of_a_boxed_invoice_is_read_from_the_boxes():
    import fitz

    png = fitz.open(stream=_pdf(drawn_invoice), filetype="pdf")[0].get_pixmap(dpi=200).tobytes("png")
    r = ingest.ingest("invoice_photo.png", png)
    kind, _ = extractor.classify(r.text, "invoice_photo.png")
    f = extractor.extract_fields(r.text, r.tables, kind)[0]
    assert kind == "commercial_invoice"
    assert (f["doc_no"], f["date_iso"], f["incoterm"]) == ("NPL/EXP/00112/26-27", "2026-12-02", "FOB")
    assert f["seller"]["name"].replace(" ", "") == "NORTHLINEPLASTICS" and f["buyer"]["name"].replace(" ", "") == "LAKESIDEHOUSEWARESGMBH"
    assert (f["port_loading"], f["destination_country"]) == ("NHAVA SHEVA", "Germany")
    assert [(i["qty"], i["amount"]) for i in f["items"]] == [(500, 1000), (300, 1200)]


def test_shipping_bill_checklist_as_brokers_print_it():
    text = """CLEARWAY CARGO AGENT
Checklist for Shipping Bill 1/3
SB No./Date 7123456 dt 05-Dec-2026 Party Ref
EXPORTER DETAILS
CONSIGNEE
AAKCK1234M GSTIN: 27AAKCK1234M1Z2
HARBOUR LINE TRADING LLC
KESAR TEXTILE EXPORTS LLP
Exporter Type: Manufacturer Exporter
Port Of Loading Nhava Sheva Sea(INNSA1) Nature of Cargo C- Containerised
Port Of Discharge Jebel Ali(AEJEA) Total Packages 40 PKG
Country of Dest UNITED ARAB EMIRATES
Gross Weight 1210.500 KGS
Net Weight 1105,250 KGS
Nature of contract C&F
Inv. Value
USD 9000.00 (INR 828000.00)
Nature Of Payment DA
Marks & Nos Period Of Payment 90 days"""
    f = extractor.extract_fields(text, [], "shipping_bill")[0]
    assert (f["doc_no"], f["date_iso"], f["incoterm"], f["currency"], f["payment_terms"]) == ("7123456", "2026-12-05", "CFR", "USD", "DA 90 days")
    assert (f["seller"]["name"], f["buyer"]["name"]) == ("KESAR TEXTILE EXPORTS LLP", "HARBOUR LINE TRADING LLC")
    assert (f["port_loading"], f["port_discharge"], f["destination_country"]) == ("Nhava Sheva", "Jebel Ali", "UAE")
    assert f["totals"] == {"packages": 40, "gross_wt_kg": 1210.5, "net_wt_kg": 1105.25, "amount": 9000}
    assert extractor.sb_checklist("COMMERCIAL INVOICE\nPort of Loading: Nhava Sheva") == {}
