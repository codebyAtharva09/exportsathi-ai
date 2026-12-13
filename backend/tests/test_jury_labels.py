"""A printed form label is never read as data. All company names are invented."""
import pytest

from app.services.extractor import extract_fields, is_label


@pytest.mark.parametrize("v", ["Invoice No. & Date", "Exporter's Ref", "Buyer's Order No. & Date", "Other Reference(s)", "Consignee", "Buyer (if other than consignee)",
                               "Country of Origin of Goods", "Country of Final Destination", "Pre-Carriage by", "Place of Receipt by Pre-Carrier", "Vessel/Flight No.",
                               "Port of Loading", "Port of Discharge", "Final Destination", "Terms of Delivery and Payment", "Marks & Nos.", "PORT OF DISCHARGE:",
                               "Invoice No. & Date Exporter's Ref.", "Buyer (ifother than consignee)", "Marks and Nos"])
def test_labels(v):
    assert is_label(v)


@pytest.mark.parametrize("v", ["Global Port Services Ltd", "Buyer's Choice Trading LLC", "Consignee Logistics GmbH", "Final Destination Tours Ltd", "Vendor Union Foods", "Delivery Hero SE",
                               "Nhava Sheva", "HONG KONG", "MSF/EXP/0231/26-27", "Rate Field Mills Ltd", "Destination Foods LLC", "", None])
def test_names_are_not_labels(v):
    assert not is_label(v)


@pytest.mark.parametrize("name", ["Global Port Services Ltd", "Buyer's Choice Trading LLC", "Destination Foods LLC"])
def test_names_with_label_words_are_kept(name):
    f, _ = extract_fields(f"COMMERCIAL INVOICE\nInvoice No: A-12\nBuyer: {name}\nExporter: Vendor Union Foods Ltd", [], "commercial_invoice")
    assert f["buyer"]["name"] == name and f["seller"]["name"] == "Vendor Union Foods Ltd"


LABELS = [["Exporter", "Invoice No. & Date", "Exporter's Ref."], ["Consignee", "Buyer (if other than consignee)"], ["Port of Discharge", "Final Destination"],
          ["Vessel/Flight No.", "Port of Loading"], ["Pre-Carriage by", "Terms of Delivery and Payment"], ["Country of Final Destination", "Country of Origin of Goods"]]


@pytest.mark.parametrize("kind", ["commercial_invoice", "packing_list", "purchase_order", "transport_document", "shipping_instructions"])
@pytest.mark.parametrize("joiner", ["  ", ": "])
def test_rows_of_labels_give_nothing(kind, joiner):
    text = "\n".join(joiner.join(r) for r in LABELS)
    for tables in ([], [LABELS]):
        f, _ = extract_fields(text, tables, kind)
        assert not {"doc_no", "date", "buyer", "seller", "port_loading", "port_discharge", "destination_country", "vessel", "payment_terms"} & set(f), f


def test_same_as_consignee_uses_the_consignee():
    for order in (("Buyer: SAME AS CONSIGNEE", "Consignee: Harbour Grain Foods LLC, Dubai, UAE"), ("Consignee: Harbour Grain Foods LLC, Dubai, UAE", "Buyer: Same as consignee")):
        f, _ = extract_fields("COMMERCIAL INVOICE\n" + "\n".join(order), [], "commercial_invoice")
        assert f["buyer"]["name"] == "Harbour Grain Foods LLC"
    f, _ = extract_fields("COMMERCIAL INVOICE\nBuyer: SAME AS CONSIGNEE", [], "commercial_invoice")
    assert "buyer" not in f
