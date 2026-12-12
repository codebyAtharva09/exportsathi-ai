"""Create the third demo shipment (cumin seeds, India -> Hamburg) with all eight core export documents and two planted errors:

  21_Purchase_Order.pdf          buyer's PO
  22_Proforma_Invoice.pdf        exporter's proforma invoice
  23_Supplier_Invoice.pdf        tax invoice from the farm co-operative to the exporter (rupees, other parties)
  24_Commercial_Invoice.pdf      exporter's invoice
  25_Packing_List.xlsx           packing list
  26_Shipping_Instructions.eml   forwarder e-mail
  27_Shipping_Bill.pdf           Indian customs export declaration, as filed on ICEGATE
  28_Bill_of_Lading.pdf          ocean bill of lading

Planted errors the engine must catch (everything else agrees):
  * Bill of Lading gross weight 10,900 kg vs 10,450 kg on the packing list   (weight, warning)
  * Shipping Bill HS code 0909.32.00 vs 0909.31.29 on the invoice and PO     (HS code, critical)
All companies and numbers are invented.
"""
from email.message import EmailMessage
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = Path(__file__).resolve().parents[1] / "sample_docs"
OUT.mkdir(exist_ok=True)
ss = getSampleStyleSheet()
SELLER = ["Exporter: Kesar Spice Exports Pvt Ltd", "Plot 22, APMC Market Road, Unjha, Gujarat 384170, India", "IEC Code: 0812345678", "GSTIN: 24AABCK5678G1Z2"]
CONSIGNEE = "Consignee: Nordmann Gewuerze GmbH, Speicherstadt 14, Hamburg, Germany"
ITEM = "Cumin Seeds (Cuminum cyminum), cleaned"


def pdf(path, title, lines, table=None, totals=()):
    doc = SimpleDocTemplate(str(path), pagesize=A4, topMargin=40, leftMargin=40, rightMargin=40)
    story = [Paragraph(title, ss["Title"])] + [Paragraph(l, ss["Normal"]) for l in lines] + [Spacer(1, 10)]
    if table:
        t = Table(table, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F5C99")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                               ("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 9)]))
        story += [t, Spacer(1, 10)]
    story += [Paragraph(l, ss["Normal"]) for l in totals]
    doc.build(story)


def main():
    pdf(OUT / "21_Purchase_Order.pdf", "PURCHASE ORDER",
        ["PO No: NG/PO/2026/0331", "PO Date: 20-02-2026", "Buyer: Nordmann Gewuerze GmbH, Speicherstadt 14, Hamburg, Germany",
         "Supplier: Kesar Spice Exports Pvt Ltd, Unjha, Gujarat, India", "Currency: USD", "Incoterms: FOB Mundra", "Port of Loading: Mundra, India",
         "Port of Discharge: Hamburg, Germany", "Payment Terms: 100% against copy of BL", "Please supply the following goods as per the delivery schedule below."],
        [["S.No", "Description", "HS Code", "Quantity", "Unit", "Unit Price (USD)", "Amount (USD)"],
         ["1", ITEM, "0909.31.29", "10,000", "KGS", "3.20", "32,000.00"]],
        ["Total Amount: USD 32,000.00", "Packing: 25 kg PP bags, 400 bags in total"])

    pdf(OUT / "22_Proforma_Invoice.pdf", "PROFORMA INVOICE",
        ["Proforma Invoice No: KSE/PI/2026/019", "Date: 25-02-2026", *SELLER, "Buyer: Nordmann Gewuerze GmbH, Speicherstadt 14, Hamburg, Germany",
         "Currency: USD", "Incoterms: FOB Mundra", "Port of Loading: Mundra, India", "Port of Discharge: Hamburg, Germany",
         "Payment Terms: 100% against copy of BL"],
        [["S.No", "Description", "HS Code", "Quantity", "Unit", "Unit Price (USD)", "Amount (USD)"],
         ["1", ITEM, "09093129", "10,000", "KGS", "3.20", "32,000.00"]],
        ["Total Amount: USD 32,000.00"])

    pdf(OUT / "23_Supplier_Invoice.pdf", "TAX INVOICE",
        ["Invoice No: UFP/25-26/0877", "Invoice Date: 05-03-2026", "Supplier: Unjha Farm Produce Co-op Ltd, Unjha, Gujarat", "GSTIN: 24AAACU1234F1Z5",
         "Bill To: Kesar Spice Exports Pvt Ltd, Unjha, Gujarat", "GSTIN: 24AABCK5678G1Z2", "Place of Supply: Gujarat (24)",
         "Supply meant for export under LUT, IGST nil", "Currency: INR"],
        [["S.No", "Description", "HSN", "Quantity", "Unit", "Rate (INR)", "Amount (INR)"],
         ["1", ITEM, "09093129", "10,200", "KGS", "210.00", "2,142,000.00"]],
        ["Total: INR 2,142,000.00"])

    pdf(OUT / "24_Commercial_Invoice.pdf", "COMMERCIAL INVOICE",
        ["Invoice No: KSE/EXP/0412", "Invoice Date: 15-03-2026", *SELLER, CONSIGNEE, "Buyer's Order No: NG/PO/2026/0331", "Currency: USD",
         "Incoterms: FOB Mundra", "Port of Loading: Mundra, India", "Port of Discharge: Hamburg, Germany", "Country of Final Destination: Germany",
         "Payment Terms: 100% against copy of BL"],
        [["S.No", "Description of Goods", "HS Code", "Qty", "Unit", "Rate (USD)", "Amount (USD)"],
         ["1", ITEM, "09093129", "10,000", "KGS", "3.20", "32,000.00"]],
        ["Total Invoice Value: USD 32,000.00", "Total Net Weight: 10,000 KGS", "Total Gross Weight: 10,450 KGS", "Total Packages: 400 bags",
         "Declaration: We declare that this invoice shows the actual price of the goods described."])

    wb = Workbook()
    ws = wb.active
    ws.title = "Packing List"
    rows = [["PACKING LIST"], ["Invoice No: KSE/EXP/0412", "", "Date: 15-03-2026"], [SELLER[0]], [CONSIGNEE], ["Marks & Nos: NG/HAM/1-400"], [],
            ["S.No", "Description", "HS Code", "Quantity", "Unit", "No. of Bags", "Net Weight (KGS)", "Gross Weight (KGS)"],
            [1, ITEM, "09093129", 10000, "KGS", 400, 10000, 10450],
            ["", "TOTAL", "", 10000, "KGS", 400, 10000, 10450]]
    for r in rows:
        ws.append(r)
    for c in ws[7]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F5C99")
    ws.column_dimensions["B"].width = 38
    wb.save(OUT / "25_Packing_List.xlsx")

    msg = EmailMessage()
    msg["From"] = "ops@hansa-forwarders.example"
    msg["To"] = "exports@kesar-spice.example"
    msg["Subject"] = "Shipping Instructions - PO NG/PO/2026/0331 - Cumin Seeds to Hamburg"
    msg.set_content("""Dear Team,

Please find the shipping instructions for the below booking.

Shipping Instructions
Booking Ref: HAN/BKG/55120
Shipper: Kesar Spice Exports Pvt Ltd, Unjha, India
Consignee: Nordmann Gewuerze GmbH, Hamburg, Germany
Notify Party: Same as consignee
Port of Loading: Mundra, India
Port of Discharge: Hamburg, Germany
Final Destination: Germany
Vessel: MSC LUCIANA / Voyage 614W
Container: 1 x 20' GP
Total Packages: 400 bags
Total Gross Weight: 10,450 KGS
Total Net Weight: 10,000 KGS
Incoterms: FOB

Please arrange the Bill of Lading as per above and share the draft for approval.

Regards,
Hansa Forwarders, Ahmedabad
""")
    (OUT / "26_Shipping_Instructions.eml").write_bytes(bytes(msg))

    pdf(OUT / "27_Shipping_Bill.pdf", "SHIPPING BILL FOR EXPORT",
        ["Shipping Bill No: 7314526", "SB Date: 18-03-2026", "Port Code: INMUN1", *[s.replace("Exporter: ", "Exporter: ") for s in SELLER], "AD Code: 6390001",
         "Port of Loading: Mundra, India", "Country of Final Destination: Germany", "Currency: USD",
         "Let Export Order (LEO) filed on ICEGATE", "Incentive: RoDTEP, duty drawback"],
        [["S.No", "Description", "ITC-HS", "Quantity", "Unit", "FOB Value (USD)"],
         ["1", ITEM, "09093200", "10,000", "KGS", "32,000.00"]],
        ["Total FOB Value: USD 32,000.00"])

    pdf(OUT / "28_Bill_of_Lading.pdf", "BILL OF LADING",
        ["B/L No: MUNHAM2603871", "Date of Issue: 20-03-2026", "Shipper: Kesar Spice Exports Pvt Ltd, Unjha, Gujarat, India",
         "Consignee: Nordmann Gewuerze GmbH, Hamburg, Germany", "Notify Party: Nordmann Gewuerze GmbH, Hamburg, Germany",
         "Vessel / Voyage: MSC LUCIANA / 614W", "Port of Loading: Mundra, India", "Port of Discharge: Hamburg, Germany",
         "Description of Goods: Cumin seeds, 400 bags", "No. of Packages: 400", "Gross Weight: 10,900 KGS", "Freight Prepaid", "Shipped on board 20-03-2026"])
    print("samples written to", OUT)


if __name__ == "__main__":
    main()
