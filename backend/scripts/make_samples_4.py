"""Create the fourth demo shipment (basmati rice paid by letter of credit, India -> Jebel Ali).

  31_Purchase_Order.pdf             buyer's PO, payment by letter of credit
  32_Letter_of_Credit_MT700.pdf     the credit as the advising bank prints it (SWIFT MT700 field tags)
  33_Commercial_Invoice.pdf         exporter's invoice
  34_Packing_List.xlsx              packing list
  35_Shipping_Instructions.eml      forwarder e-mail with the planned sailing
  36_Commercial_Invoice_Rev1.pdf    the invoice after correction       (not loaded with the sample: upload it to show the repair)
  37_Letter_of_Credit_Amended.pdf   the credit after amendment no. 1   (not loaded with the sample)

The order, invoice, packing list and instructions agree with each other on every value. The bank would still refuse them:
  * the credit quotes HS 1006 30 20, which India removed on 1 May 2025; the exporter's documents carry 1006 30 12
  * the planned sailing is 24-12-2026, four days after the latest shipment date in the credit
  * the credit's goods description says "CROP 2026"; the invoice does not
  * the credit asks for its number on all documents; the invoice and packing list do not show it
  * the credit asks for a certificate of origin and a phytosanitary certificate (to obtain)
All companies, banks and numbers are invented.
"""
from email.message import EmailMessage
from pathlib import Path

from make_samples_3 import pdf
from openpyxl import Workbook
from openpyxl.styles import Font
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Preformatted, SimpleDocTemplate

OUT = Path(__file__).resolve().parents[1] / "sample_docs"
BUYER = "Gulf Horizon Foodstuff Trading LLC"
SELLER = "Shree Annapurna Agro Exports Pvt Ltd"
LC_NO = "GHB26LC004417"
ITEM = "1121 Basmati Rice Golden Sella"
EXPORTER = [f"Exporter: {SELLER}", "Plot 14, Sector 3, HSIIDC Industrial Area, Karnal, Haryana 132001, India", "IEC Code: 0512345678", "GSTIN: 06AABCS1234F1Z5"]


def credit(path, latest, hs_line, amendment=""):
    text = f"""{'AMENDMENT NO. 1 - TEXT OF THE CREDIT AS AMENDED' if amendment else 'IRREVOCABLE DOCUMENTARY CREDIT'}
Advice of SWIFT message MT700, Issue of a Documentary Credit
Issuing bank: Gulf Horizon Bank (sample, invented)

:27: Sequence of Total
     1/1
:40A: Form of Documentary Credit
     IRREVOCABLE
:20: Documentary Credit Number
     {LC_NO}
:31C: Date of Issue
     261126
:40E: Applicable Rules
     UCP LATEST VERSION
:31D: Date and Place of Expiry
     270110 INDIA
:50: Applicant
     GULF HORIZON FOODSTUFF TRADING LLC
     OFFICE 12, AL RAS, DEIRA, DUBAI, UNITED ARAB EMIRATES
:59: Beneficiary
     SHREE ANNAPURNA AGRO EXPORTS PVT LTD
     PLOT 14, SECTOR 3, HSIIDC INDUSTRIAL AREA, KARNAL, INDIA
:32B: Currency Code, Amount
     USD32000,00
:39A: Percentage Credit Amount Tolerance
     05/05
:41D: Available With ... By ...
     ANY BANK IN INDIA BY NEGOTIATION
:43P: Partial Shipments
     NOT ALLOWED
:43T: Transhipment
     ALLOWED
:44E: Port of Loading
     NHAVA SHEVA, INDIA
:44F: Port of Discharge
     JEBEL ALI, UAE
:44C: Latest Date of Shipment
     {latest}
:45A: Description of Goods
     25,000 KGS 1121 BASMATI RICE GOLDEN SELLA, CROP 2026
     {hs_line}PACKED IN 25 KG BAGS
     AT USD 1.28 PER KG FOB NHAVA SHEVA
:46A: Documents Required
     + SIGNED COMMERCIAL INVOICE IN 3 ORIGINALS
     + PACKING LIST IN 2 ORIGINALS
     + FULL SET OF CLEAN ON BOARD OCEAN BILLS OF LADING MARKED FREIGHT COLLECT
     + CERTIFICATE OF ORIGIN ISSUED BY A CHAMBER OF COMMERCE IN INDIA
     + PHYTOSANITARY CERTIFICATE
:47A: Additional Conditions
     ALL DOCUMENTS MUST QUOTE THE CREDIT NUMBER.
:48: Period for Presentation
     15 DAYS AFTER THE DATE OF SHIPMENT
"""
    SimpleDocTemplate(str(path), pagesize=A4, topMargin=40, leftMargin=50, rightMargin=40).build([Preformatted(text, ParagraphStyle("m", fontName="Courier", fontSize=9, leading=11.5))])


def invoice(path, no, description, extra=()):
    pdf(path, "COMMERCIAL INVOICE",
        [f"Invoice No: {no}", "Invoice Date: 10-12-2026", "Buyer's Order No: GHF/PO/2026/207", *extra, *EXPORTER, f"Consignee: {BUYER}, Dubai, UAE",
         "Currency: USD", "Incoterms: FOB Nhava Sheva", "Port of Loading: Nhava Sheva, India", "Port of Discharge: Jebel Ali, UAE",
         "Country of Final Destination: United Arab Emirates", "Payment Terms: Irrevocable letter of credit at sight"],
        [["S.No", "Description", "HS Code", "Quantity", "Unit", "Unit Price (USD)", "Amount (USD)"], ["1", description, "1006.30.12", "25,000", "KGS", "1.28", "32,000.00"]],
        ["Total Invoice Value: USD 32,000.00", "Total Packages: 1,000 bags of 25 kg", "Total Net Weight: 25,000 KGS", "Total Gross Weight: 25,200 KGS"])


def main():
    pdf(OUT / "31_Purchase_Order.pdf", "PURCHASE ORDER",
        ["PO No: GHF/PO/2026/207", "PO Date: 20-11-2026", f"Buyer: {BUYER}, Office 12, Al Ras, Deira, Dubai, United Arab Emirates", f"Supplier: {SELLER}, Karnal, India",
         "Currency: USD", "Incoterms: FOB Nhava Sheva", "Port of Loading: Nhava Sheva, India", "Port of Discharge: Jebel Ali, UAE",
         "Payment Terms: Irrevocable letter of credit at sight", "Please supply the following goods."],
        [["S.No", "Description", "Quantity", "Unit", "Unit Price (USD)", "Amount (USD)"], ["1", ITEM, "25,000", "KGS", "1.28", "32,000.00"]],
        ["Total Amount: USD 32,000.00"])
    credit(OUT / "32_Letter_of_Credit_MT700.pdf", "261220", "HS CODE 1006.30.20, ")
    credit(OUT / "37_Letter_of_Credit_Amended.pdf", "261231", "HS CODE 1006.30.12, ", "1")
    invoice(OUT / "33_Commercial_Invoice.pdf", "SAAE/EXP/2026/052", ITEM)
    invoice(OUT / "36_Commercial_Invoice_Rev1.pdf", "SAAE/EXP/2026/052 Rev 1", f"{ITEM}, Crop 2026", [f"Documentary Credit No. {LC_NO} dated 26-11-2026"])

    for name, extra in (("34_Packing_List.xlsx", []), ("38_Packing_List_Rev1.xlsx", [["Documentary Credit No.", LC_NO], ["Revision", "Revision 1"]])):
        wb = Workbook()
        ws = wb.active
        ws.title = "Packing List"
        for r in [["PACKING LIST"], ["Invoice No", "SAAE/EXP/2026/052"], ["Date", "10-12-2026"], *extra, ["Exporter", SELLER], ["Consignee", f"{BUYER}, Dubai, UAE"], [],
                  ["S.No", "Description", "HS Code", "Quantity", "Unit", "No. of Bags", "Net Weight (KG)", "Gross Weight (KG)"],
                  [1, ITEM, "10063012", 25000, "KG", 1000, 25000, 25200], ["", "TOTAL", "", 25000, "", 1000, 25000, 25200]]:
            ws.append(r)
        ws["A1"].font = Font(bold=True, size=14)
        for col, w in zip("ABCDEFGH", (24, 40, 14, 12, 8, 14, 18, 18)):
            ws.column_dimensions[col].width = w
        wb.save(OUT / name)

    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = "Shipping Instructions - Booking GLF/BKG/90417", "docs@forwarder.example.com", "exports@exporter.example.com"
    m.set_content(f"""Dear Sir,

Please find the shipping instructions for booking GLF/BKG/90417.

Shipper: {SELLER}, Karnal, India
Consignee: {BUYER}, Dubai, UAE
Port of Loading: Nhava Sheva, India
Port of Discharge: Jebel Ali, UAE
Final Destination: United Arab Emirates
Incoterms: FOB Nhava Sheva
Total Packages: 1,000
Net Weight: 25,000 KGS
Gross Weight: 25,200 KGS
ETD: 24-12-2026

Regards,
Documentation desk
""")
    (OUT / "35_Shipping_Instructions.eml").write_bytes(bytes(m))


if __name__ == "__main__":
    main()
    print("Wrote the letter of credit sample to", OUT)
