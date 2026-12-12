"""Second demo shipment in different layouts, to prove the extractor is not tuned to one template.

Cotton T-shirts, Tirupur -> London Gateway (UK), buyer's own PO format.
  11_Buyer_PO.xlsx               Excel, buyer's layout ("Order Number", "Vendor", "Unit Cost")
  12_Invoice_grid.pdf            labels inside table cells (no "Label: value" lines)
  13_Packing_List_scan.png       scanned image (OCR)
  14_Booking_Confirmation.eml    forwarder email
Planted errors: invoice currency USD vs PO GBP; style B qty 2,400 vs PO 2,500; invoice HS 6109.10 (6 digits);
packing list carton count 410 vs invoice 400.
"""
from email.message import EmailMessage
from pathlib import Path

import fitz
from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = Path(__file__).resolve().parents[1] / "sample_docs"
OUT.mkdir(exist_ok=True)
ss = getSampleStyleSheet()


def grid_pdf(path, title, header_rows, items, footer):
    doc = SimpleDocTemplate(str(path), pagesize=A4, topMargin=36, leftMargin=36, rightMargin=36)
    h = Table(header_rows, colWidths=[110, 160, 110, 140])
    h.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                           ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EEF3F8")), ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#EEF3F8"))]))
    t = Table(items, repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#333333")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]))
    doc.build([Paragraph(title, ss["Title"]), h, Spacer(1, 10), t, Spacer(1, 8)] + [Paragraph(f, ss["Normal"]) for f in footer])


def main():
    wb = Workbook()
    ws = wb.active
    ws.title = "Order"
    for r in [["NORTHWIND APPAREL LTD - PURCHASE ORDER"], ["Order Number", "NWA-77821"], ["Order Date", "28/11/2026"],
              ["Vendor", "Tirupur Knits Private Limited, Tirupur, India"], ["Ship To", "Northwind Apparel Ltd, Unit 4, Thames Gateway Park, London, United Kingdom"],
              ["Currency", "GBP"], ["Delivery Terms", "FOB Chennai"], ["Port of Discharge", "London Gateway, UK"], [],
              ["Style", "Description", "HS Code", "Qty", "UOM", "Unit Cost", "Total"],
              ["TK-101", "Men's cotton crew-neck T-shirt", "61091000", 3000, "PCS", 2.80, 8400],
              ["TK-205", "Women's cotton V-neck T-shirt", "61091000", 2500, "PCS", 3.10, 7750],
              ["", "TOTAL", "", 5500, "PCS", "", 16150]]:
        ws.append(r)
    wb.save(OUT / "11_Buyer_PO.xlsx")

    grid_pdf(OUT / "12_Invoice_grid.pdf", "EXPORT INVOICE",
             [["Exporter", "Tirupur Knits Pvt Ltd", "Invoice No.", "TKP/EXP/26-27/219"],
              ["Address", "SF 12, Avinashi Rd, Tirupur", "Invoice Date", "05/12/2026"],
              ["IEC", "3312009876", "Buyer's Order", "NWA-77821"],
              ["GSTIN", "33AAKCT4521M1ZQ", "Terms of Delivery", "FOB Chennai"],
              ["Consignee", "Northwind Apparel Limited, London, UK", "Port of Loading", "Chennai, India"],
              ["Currency", "USD", "Port of Discharge", "London Gateway, United Kingdom"]],
             [["Marks & Nos", "Description of Goods", "HSN", "Quantity", "Rate", "Amount"],
              ["NWA/1-400", "Men's cotton crew-neck T-shirt", "61091000", "3,000 PCS", "2.80", "8,400.00"],
              ["", "Women's cotton V-neck T-shirt", "6109.10", "2,400 PCS", "3.10", "7,440.00"]],
             ["Total Amount: USD 15,840.00", "Total Cartons: 400", "Net Weight: 1,375 KGS", "Gross Weight: 1,520 KGS",
              "Country of Final Destination: United Kingdom"])

    tmp = OUT / "_pl.pdf"
    grid_pdf(tmp, "PACKING LIST",
             [["Shipper", "Tirupur Knits Pvt Ltd", "Invoice No.", "TKP/EXP/26-27/219"],
              ["Consignee", "Northwind Apparel Ltd, London", "Date", "05/12/2026"]],
             [["Description", "HS Code", "Qty", "Unit", "Cartons", "Net Wt (KG)", "Gross Wt (KG)"],
              ["Men's cotton crew-neck T-shirt", "61091000", "3,000", "PCS", "250", "750", "840"],
              ["Women's cotton V-neck T-shirt", "61091000", "2,500", "PCS", "160", "625", "680"]],
             ["Total Cartons: 410", "Total Net Weight: 1,375 KG", "Total Gross Weight: 1,520 KG"])
    fitz.open(tmp)[0].get_pixmap(dpi=170).save(OUT / "13_Packing_List_scan.png")
    tmp.unlink()

    msg = EmailMessage()
    msg["From"] = "bookings@coastline-logistics.example"
    msg["To"] = "shipping@tirupurknits.example"
    msg["Subject"] = "Booking confirmation & SI - NWA-77821 - Chennai to London Gateway"
    msg.set_content("""Hi,

Booking confirmed. Shipping instructions below.

Booking No: CLX/MAA/55120
Shipper: Tirupur Knits Pvt Ltd
Consignee: Northwind Apparel Ltd
Port of Loading: Chennai, India
Port of Discharge: London Gateway, UK
Final Destination: London, United Kingdom
Incoterms: FOB
Total Cartons: 400
Gross Weight: 1,520 KG

Please arrange the Bill of Lading accordingly.
Coastline Logistics
""")
    (OUT / "14_Booking_Confirmation.eml").write_bytes(bytes(msg))
    print("set 2 written")


if __name__ == "__main__":
    main()
