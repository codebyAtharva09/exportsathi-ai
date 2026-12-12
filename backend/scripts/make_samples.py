"""Create a realistic demo shipment (basmati rice, India -> Dubai) in four formats with planted errors:

  01_Purchase_Order.pdf          buyer's PO (source of truth for price/qty)       -> PDF
  02_Commercial_Invoice.pdf      exporter's invoice with 4 deliberate mistakes     -> PDF
  03_Packing_List.xlsx           packing list                                      -> Excel
  04_Shipping_Instructions.eml   forwarder email                                   -> Email
  05_Purchase_Order_scan.png     scanned copy of the PO (OCR demo)                 -> Image

Planted discrepancies the engine must catch:
  * Invoice unit price for 1121 Sella is 1.35 vs PO 1.25            (price, critical)
  * Invoice qty for Pusa Steam is 10,500 kg vs PO/PL 10,000 kg       (quantity, critical)
  * Invoice Incoterm CIF vs PO FOB                                   (Incoterm, critical)
  * Invoice HS for Pusa Steam is 6-digit 1006.30                     (HS incomplete, warning)
  * Invoice total net weight 30,500 kg vs packing list 30,000 kg     (weight, warning)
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
SELLER = ["Seller: Shree Annapurna Agro Exports Pvt Ltd", "Plot 14, Sector 3, HSIIDC Industrial Area, Karnal, Haryana 132001, India",
          "IEC Code: 0512345678", "GSTIN: 06AABCS1234F1Z5"]
BUYER = ["Buyer: Al Noor Foodstuff Trading LLC", "Warehouse 7, Al Quoz Industrial Area 3, Dubai, United Arab Emirates"]


def pdf(path, title, lines, table, totals):
    doc = SimpleDocTemplate(str(path), pagesize=A4, topMargin=40, leftMargin=40, rightMargin=40)
    story = [Paragraph(title, ss["Title"])] + [Paragraph(l, ss["Normal"]) for l in lines] + [Spacer(1, 10)]
    t = Table(table, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F5C99")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 9)]))
    story += [t, Spacer(1, 10)] + [Paragraph(l, ss["Normal"]) for l in totals]
    doc.build(story)


def main():
    pdf(OUT / "01_Purchase_Order.pdf", "PURCHASE ORDER",
        ["PO No: ANF/PO/2026/118", "PO Date: 02-12-2026", *BUYER, "Supplier: Shree Annapurna Agro Exports Pvt Ltd, Karnal, India",
         "Currency: USD", "Incoterms: FOB Nhava Sheva", "Port of Loading: Nhava Sheva (JNPT), India", "Port of Discharge: Jebel Ali, UAE",
         "Payment Terms: 30% advance, 70% against copy of BL", "Please supply the following goods as per the delivery schedule below."],
        [["S.No", "Description", "HS Code", "Quantity", "Unit", "Unit Price (USD)", "Amount (USD)"],
         ["1", "1121 Basmati Rice Golden Sella", "1006.30.20", "20,000", "KG", "1.25", "25,000.00"],
         ["2", "Pusa Steam Basmati Rice", "1006.30.20", "10,000", "KG", "1.10", "11,000.00"]],
        ["Total Amount: USD 36,000.00", "Packing: 25 kg PP bags, 1,200 bags in total"])

    pdf(OUT / "02_Commercial_Invoice.pdf", "COMMERCIAL INVOICE",
        ["Invoice No: SAAE/EXP/2026/045", "Invoice Date: 08-12-2026", *SELLER, "Consignee: Al Noor Foodstuff Trading LLC, Dubai, UAE",
         "Buyer's Order No: ANF/PO/2026/118", "Currency: USD", "Incoterms: CIF Jebel Ali", "Port of Loading: Nhava Sheva, India",
         "Port of Discharge: Jebel Ali, UAE", "Country of Final Destination: United Arab Emirates", "Payment Terms: 30% advance, 70% against copy of BL"],
        [["S.No", "Description of Goods", "HS Code", "Qty", "Unit", "Rate (USD)", "Amount (USD)"],
         ["1", "1121 Basmati Rice Golden Sella", "10063020", "20,000", "KG", "1.35", "27,000.00"],
         ["2", "Pusa Steam Basmati Rice", "1006.30", "10,500", "KG", "1.10", "11,550.00"]],
        ["Total Invoice Value: USD 38,550.00", "Total Net Weight: 30,500 KG", "Total Gross Weight: 30,740 KG", "Total Packages: 1,220 bags",
         "Declaration: We declare that this invoice shows the actual price of the goods described."])

    wb = Workbook()
    ws = wb.active
    ws.title = "Packing List"
    rows = [["PACKING LIST"], ["Invoice No: SAAE/EXP/2026/045", "", "Date: 08-12-2026"], [SELLER[0]], ["Consignee: Al Noor Foodstuff Trading LLC, Dubai, UAE"],
            ["Marks & Nos: ANF/DXB/1-1200"], [],
            ["S.No", "Description", "HS Code", "Quantity", "Unit", "No. of Bags", "Net Weight (KG)", "Gross Weight (KG)"],
            [1, "1121 Basmati Rice Golden Sella", "10063020", 20000, "KG", 800, 20000, 20160],
            [2, "Pusa Steam Basmati Rice", "10063020", 10000, "KG", 400, 10000, 10080],
            ["", "TOTAL", "", 30000, "KG", 1200, 30000, 30240]]
    for r in rows:
        ws.append(r)
    for c in ws[7]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F5C99")
    ws.column_dimensions["B"].width = 34
    wb.save(OUT / "03_Packing_List.xlsx")

    msg = EmailMessage()
    msg["From"] = "ops@gulfline-forwarders.example"
    msg["To"] = "exports@annapurna-agro.example"
    msg["Subject"] = "Shipping Instructions - PO ANF/PO/2026/118 - Basmati Rice to Jebel Ali"
    msg.set_content("""Dear Team,

Please find the shipping instructions for the below booking.

Shipping Instructions
Booking Ref: GLF/BKG/88213
Shipper: Shree Annapurna Agro Exports Pvt Ltd, Karnal, India
Consignee: Al Noor Foodstuffs Trading L.L.C.
Notify Party: Same as consignee
Port of Loading: Nhava Sheva, India
Port of Discharge: Jebel Ali, UAE
Final Destination: Dubai, United Arab Emirates
Vessel: MSC ARIANE / Voyage 249W
Container: 2 x 20' GP
Total Packages: 1,200 bags
Total Gross Weight: 30,240 KG
Total Net Weight: 30,000 KG
Incoterms: FOB

Please arrange the Bill of Lading as per above and share the draft for approval.

Regards,
Gulfline Forwarders, Mumbai
""")
    (OUT / "04_Shipping_Instructions.eml").write_bytes(bytes(msg))

    import fitz
    page = fitz.open(OUT / "01_Purchase_Order.pdf")[0]
    page.get_pixmap(dpi=160).save(OUT / "05_Purchase_Order_scan.png")
    print("samples written to", OUT)


if __name__ == "__main__":
    main()
