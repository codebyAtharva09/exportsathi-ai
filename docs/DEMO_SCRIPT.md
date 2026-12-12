# ExportSathi AI · Finale demo script (about 6 minutes)

Open http://localhost:8000 (or the deployed URL) before the judges arrive. Have `backend/sample_docs` open in a file window.

## 0:00 · The problem (30 s, Dashboard)
"An MSME exporter types the same shipment into a PO, an invoice, a packing list and shipping instructions.
One wrong number means a port hold, demurrage or a rejected incentive claim. ExportSathi reads all of them,
catches every mismatch and fixes it before anything reaches ICEGATE."

## 0:30 · Upload real documents in four formats (60 s)
1. **Shipments → Create shipment** "Basmati rice to Dubai".
2. Drag in all four files from `sample_docs`: `01_Purchase_Order.pdf`, `02_Commercial_Invoice.pdf`,
   `03_Packing_List.xlsx`, `04_Shipping_Instructions.eml`.
3. Point at the document cards: each one auto-classified (PO, Invoice, Packing List, Shipping Instructions),
   formats PDF / Excel / Email, confidence bars. Click the invoice: IEC, GSTIN, ports, Incoterm, line items extracted.
   Click **Show text read from the file** to prove it is real extraction.

## 1:30 · Cross-check matrix (60 s, the wow moment)
Open **Cross-check matrix**. "Every field of every document side by side. Red is wrong."
- Incoterm: invoice says **CIF**, PO and shipping instructions say **FOB**.
- 1121 Sella price: invoice **1.35**, PO **1.25**.
- Pusa Steam quantity: invoice **10,500**, PO and packing list **10,000**.
- Weights and cartons on the invoice disagree with the packing list.

## 2:30 · Explainable fixes (60 s)
Open **Issues & fixes**. Read one aloud: "Suggested value 1.25 · Purchase Order is the source of truth for price".
Another: "FOB · agreed by 2 of 3 documents". Click **Apply fix** on one, show readiness rise.
Then **Fix all with AI suggestions**: toast shows "Applied 11 fixes · readiness 5 → 85 · verified".
"Rules decide, the AI explains. Every fix names its evidence; nothing is a black box."

## 3:30 · Compliance and money (45 s)
Open **Compliance & incentives**: basmati needs APEDA RCMC and contract registration (RCAC), India–UAE CEPA
certificate of origin, and **₹27,216** of RoDTEP + Drawback surfaced on this one shipment.

## 4:15 · Approve, generate and hand off (60 s)
Open **Generate & file**: the PDFs are stamped DRAFT until a named person approves the data. Click **Approve data**
(it is refused while critical issues are open), then download the Commercial Invoice again: version 2, header
"Data approved by ...", no watermark (show FOB, 1.25, 10,000). Change any value and the approval shows as superseded.
Open `/api/v1/shipments/EXP-DEMO-BASMATI` and the `/workbook` link: the same verified data as structured JSON and
as an Excel workbook, ready for any export or filing system.

## 5:15 · It is not one template (30 s)
Dashboard → **Demo: T-shirts → UK (scanned PL)**: a buyer's Excel PO, a grid-style invoice, a **scanned** packing
list read by OCR, and an email. It catches GBP vs USD, 2,500 vs 2,400 pieces, a 6-digit HS code and 410 vs 400 cartons.

## 5:45 · Close (15 s)
"Deploy-ready today: one Docker image, PostgreSQL, API docs at /docs, 9 automated tests, offline OCR and rules,
optional free LLM. ExportSathi makes sure every shipment you file is the right shipment."

---
### If a judge asks…
- **"Does it work on my document?"** Upload it. Text PDFs, Excel, scans and emails all go through the same pipeline;
  anything not found shows as a missing field to fill, never a guess.
- **"Where is the AI?"** Document understanding (classification, layout reading, OCR, item alignment) plus optional
  LLM gap-filling; decisions use transparent rules so every fix is auditable.
- **"How does it reach our system?"** A neutral REST API (`/api/v1`): send documents, read the versioned JSON
  (`exportsathi.shipment/v1`) or the workbook, or embed the workspace. See `docs/API_INTEGRATION.md`. No vendor adapter is built yet.
- **"Incentive numbers?"** Indicative rates from our master, clearly labelled; production reads the current
  RoDTEP Appendix 4R and Drawback schedule.
