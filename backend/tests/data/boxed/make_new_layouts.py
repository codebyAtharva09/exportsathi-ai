"""Three more boxed invoices (N1 to N3), written after the reader was finished to see how it does on layouts it was not tuned on.
Other companies, another order of boxes, other labels and goods. Every name and number is invented."""
from pathlib import Path

import openpyxl
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

HERE = Path(__file__).parent
S = ParagraphStyle("s", fontName="Helvetica", fontSize=7.5, leading=9)
H = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=13, leading=16, alignment=1)
GRID = [("GRID", (0, 0), (-1, -1), 0.6, "black"), ("VALIGN", (0, 0), (-1, -1), "TOP")]
P = lambda t: Paragraph(t.replace("&", "&amp;").replace("\n", "<br/>"), S)  # noqa: E731


def pdf(name, title, blocks, foot):
    flow = [Paragraph(title, H)]
    for rows, widths, spans in blocks:
        flow.append(Table([[P(c) for c in r] for r in rows], colWidths=widths, style=TableStyle(GRID + [("SPAN", *s) for s in spans])))
    SimpleDocTemplate(str(HERE / name), pagesize=A4, leftMargin=30, rightMargin=30, topMargin=30).build(flow + [Paragraph(f.replace("&", "&amp;"), S) for f in foot])


pdf("N1_invoice.pdf", "INVOICE", [
    ([["Invoice Number & Date\nKTX-0457/26 dated 18-Nov-2026", "Shipper / Exporter\nKAVERI TEXTILE MILLS LLP\n88 Avinashi Road, Tiruppur 641603\nTamil Nadu, India"],
      ["Buyer's Order No.\nBF/2026/3391", "IEC No.\n0417556612"],
      ["Consignee\nBRAEMAR FASHION WAREHOUSE\nUnit 7, Dock Road, Felixstowe IP11 3SY\nUnited Kingdom", "Buyer (if other than Consignee)\nBRAEMAR FASHION PLC\n14 Queen Street, Glasgow G1 3ED\nUnited Kingdom"],
      ["Port of Loading\nChennai", "Port of Discharge\nFelixstowe"], ["Country of Origin\nIndia", "Country of Destination\nUnited Kingdom"],
      ["Vessel / Voyage No.\nTBA", "Terms of Delivery\nFOB Chennai"], ["L/C No.\nNot applicable", "Terms of Payment\n45 days from B/L date"]], [267, 267], []),
    ([["Marks & Numbers", "Description of Goods", "HSN Code", "Qty (PCS)", "Unit Price GBP", "Amount GBP"], ["BF 1-120", "Men's cotton T-shirt, knitted, navy", "61091000", "4,800", "2.35", "11,280.00"],
      ["BF 121-200", "Men's cotton T-shirt, knitted, white", "61091000", "3,200", "2.10", "6,720.00"], ["", "TOTAL", "", "8,000", "", "18,000.00"]], [70, 190, 60, 60, 74, 80], [])],
    ["Amount in words: Pounds sterling eighteen thousand only", "Gross weight: 1,480 kg   Net weight: 1,320 kg"])

pdf("N2_invoice.pdf", "EXPORT INVOICE", [
    ([["Exporter (Name & Address)\nMALABAR SPICE TRADERS\n5/211 Mattancherry, Kochi 682002, India", "Invoice No.\nMST/26-27/118", "Invoice Date\n03/12/2026"],
      ["", "Buyer's Order No. & Date\nPO 70455 / 12.10.2026", "Reference No.\nMST-EX-9"],
      ["Consignee\nTO THE ORDER OF NORDLAND BANK", "Notify Party\nOSTSEE GEWUERZ HANDELS GMBH\nSpeicherstrasse 9, 20457 Hamburg, Germany", "Importer\nOSTSEE GEWUERZ HANDELS GMBH\nSpeicherstrasse 9, 20457 Hamburg, Germany"],
      ["Mode of Transport\nSea", "Place of Receipt\nKochi", "Port of Loading\nCochin"], ["Port of Discharge\nHamburg", "Place of Delivery\nHamburg", "Country of Final Destination\nGermany"],
      ["Delivery Terms\nCFR Hamburg", "Payment Terms\nLC at sight", "Currency\nEUR"]], [210, 162, 162], [((0, 0), (0, 1))]),
    ([["No.", "Product", "No. of Bags", "Quantity (MT)", "Rate per MT", "Value"], ["1", "Black pepper garbled, MG1\n(HS Code 09041120)", "240", "12", "6,150.00", "73,800.00"],
      ["2", "Green cardamom, bold\n(HS Code 09083120)", "40", "2", "21,500.00", "43,000.00"], ["", "Freight", "", "", "", "1,450.00"], ["", "Grand Total", "280", "14", "", "118,250.00"]], [30, 200, 66, 74, 80, 84], [])],
    ["Total Gross Weight: 14,280 kg"])

wb = openpyxl.Workbook()
ws = wb.active
for ref, v in {"B2": "COMMERCIAL INVOICE", "B4": "Invoice No. & Date", "D4": "Buyer's Order No. & Date", "F4": "Exporter's Ref. No.", "B5": "RCT/EX/2026/092 DT 25.11.2026", "D5": "GT-5521 DT 01.10.2026", "F5": "RCT-92",
               "B7": "Manufacturer & Exporter", "E7": "Consignee", "B8": "M/s. Rajkot Ceramic Tiles Pvt. Ltd.", "E8": "Gulf Tiling Trading FZE", "B9": "Survey 114, Morbi Highway", "E9": "Warehouse 22, Jebel Ali Free Zone",
               "B10": "Morbi 363642, Gujarat, India", "E10": "Dubai, United Arab Emirates", "E12": "Buyer (if other than consignee)", "E13": "Same as Consignee", "B15": "Pre-carriage by", "C15": "Place of receipt",
               "D15": "Port of Loading", "E15": "Port of Discharge", "F15": "Final Destination", "B16": "Truck", "C16": "Morbi", "D16": "Mundra", "E16": "Jebel Ali", "F16": "Dubai, UAE", "B18": "Terms of Delivery and Payment",
               "B19": "CIF Jebel Ali", "B20": "Payment: 20% advance, balance against scan of B/L", "B22": "Sr.", "C22": "Goods", "D22": "ITC HS", "E22": "Boxes", "F22": "Qty SQM", "G22": "Price USD", "H22": "Amount USD"}.items():
    ws[ref] = v
for r in ("B2:H2", "B4:C4", "B5:C5", "D4:E4", "D5:E5", "B7:D7", "B8:D8", "E7:H7", "E8:H8", "E12:H12", "E13:H13", "B18:H18"):
    ws.merge_cells(r)
for i, row in enumerate([(1, "Porcelain floor tiles 600x600 ivory", "69072100", 1500, 2160, 4.2, 9072), (2, "Ceramic wall tiles 300x600 white", "69072300", 900, 1296, 3.1, 4017.6), ("", "Total", "", 2400, 3456, "", 13089.6)]):
    for c, v in zip("BCDEFGH", row):
        ws[f"{c}{23 + i}"] = v
wb.save(HERE / "N3_invoice.xlsx")
