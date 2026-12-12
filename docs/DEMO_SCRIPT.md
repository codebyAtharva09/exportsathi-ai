# LogiSEAL · Finale demo script (about 2½ minutes)

Start the app (`Start_LogiSEAL.bat` or `docker compose up`) and open http://localhost:8000 before the judges arrive.
Browser zoom 110–125%, notifications off. Fresh sample if needed: **Overview → Load sample shipment**.

Every number below comes from the bundled sample documents, which the team made. The rules and rates are
official government data; the shipments are invented.

## 0:00 · The problem (20 s)
"An exporter types the same shipment into an order, an invoice, a packing list and shipping instructions.
When they disagree, the mistake is usually found late, by the customs broker, the bank or the buyer, and has to be
corrected under time pressure. LogiSEAL checks the documents against each other before anything is filed."

## 0:20 · Shipments list (10 s)
The basmati shipment is at the top, with its reason: the HS code on the documents was removed from the tariff.

## 0:30 · Documents (20 s)
Four files in four formats: `01_Purchase_Order.pdf`, `02_Commercial_Invoice.pdf`, `03_Packing_List.xlsx`,
`04_Shipping_Instructions.eml`. Each is recognised with its UN document code (220 order, 380 invoice), and every value
shows its confidence and the page it came from.

## 0:50 · HS code (20 s)
All three documents carry 10063020. DGFT removed that code on 1 May 2025; the government page is linked. LogiSEAL
does not choose the new code, and it does not copy one line's code to another: the table **One code per goods line**
asks for each line. Confirm 10063012 for the 1121 Sella line, then for the Pusa Steam line (both parboiled in this
invented sample). It never offers the removed code as a fix, even where most documents carry it.

## 1:10 · Check and correct (40 s)
- Incoterm: order and shipping instructions say **FOB**, the invoice says **CIF**. Suggests FOB because the buyer's
  order is the contract; the 2 of 3 agreement is shown as support. Had the invoice and shipping instructions both
  said CIF, it would still follow the order and tell the person to check for an amended order.
- Total: the invoice is **USD 2,550** higher than the agreed order. The mistakes panel shows how: 2,000 + 550.
- 13 differences trace back to 5 mistakes. Correct those and the rest follow.
- The person can apply, type another value, send for review, or ignore (a critical difference needs a reason).
  Original files are never changed; every correction is logged.

Click **Apply all suggested corrections**.

## 1:50 · Approve (25 s)
Readiness goes from **18 to 90**. The last 10 points are two APEDA registrations still to do. This is a preparation
score, not customs clearance. Type a name and role, click **Approve**: the data is sealed and the name goes on every
final document. Change one number in LogiSEAL and the seal breaks (it detects changes made through the app; it is not
tamper-proof against database access).

Downloads: invoice, packing list, Shipping Bill draft, Excel workbook, JSON (`logiseal.shipment/v1`).

## 2:15 · Close (10 s)
"LogiSEAL does not file and does not replace the forwarding system or the customs broker. It makes sure the data
handed to them is consistent, explained and approved by a person."

---
### If a judge asks…
- **"Where is the AI?"** "A neural network (RapidOCR, offline) reads scans and photos. Recognising each document and its fields uses scored keyword and layout rules, measured on layouts they had never seen. The comparison and the decisions are written rules on purpose: a customs decision must be explainable and give the same answer every time. AI reads, rules decide, official pages prove, people approve." Do not call the rules machine learning.
- **"What about scans?"** Open the T-shirt sample, whose packing list is a scan, already loaded. Do not take a new photo in the room.
- **"Booking, containers, vessels?"** They stay in the forwarding system. LogiSEAL reads the bill of lading and the Shipping Bill among its eight document types, and hands the customs broker a checked Shipping Bill draft plus JSON or Excel.
- **"Why no drawback amount?"** Its later amendments are not verified, so no number is shown rather than a wrong one. RoDTEP is shown because its rate is verified on the DGFT page.
- **"Does it work on my document?"** Upload it. Text PDFs, Excel, Word, scans and `.eml` e-mails go through the same
  pipeline; anything not found shows as a missing field, never a guess. Not supported: handwriting, `.msg`, `.doc`.
  It has not yet been tested on real company documents; that is the first step of a pilot.
- **"How does it reach XportPRO?"** Through a neutral REST API (`/api/v1`), JSON (`logiseal.shipment/v1`), the Excel
  workbook or an embedded view. The XportPRO screens in the app are our own replica. No adapter for the real product
  is built; it would be built with Softlink's data model. See `docs/API_INTEGRATION.md`.
- **"Part shipment, another currency, a blurry scan?"** No value is offered; the app says why and a person decides.
- **"Incentive numbers?"** (choose the exporter type in Requirements first; no amount is shown before that) RoDTEP only: 0.9% of FOB for this rice, ₹29,808 at the ICEGATE export rate of ₹92 per USD (notification 34/2026), for a
  Domestic Tariff Area exporter. Duty drawback and RoSCTL are shown without amounts, and India–UAE CEPA origin rules
  are marked unverified. See `docs/REGULATORY_AUDIT.md`.
- **"How accurate is it?"** On 3 unseen synthetic sets, first run: 200 of 219 fields, 4 of 4 planted errors, 12 false alarms; after fixes 217 of 219 and 1 false alarm.
  Fault injection (`backend/eval/INJECT.md`) measures the checks one planted error at a time. None of this is real data.

### Only if asked about letters of credit (35 s)
Load the sample **Basmati rice · Nhava Sheva → Jebel Ali (paid by letter of credit)**. Open **Check and correct →
Bank check**.

"Here the documents agree with each other, and the bank could still refuse them." Against the letter of credit
(SWIFT MT700, checked with UCP 600) it finds 5 problems, for example:
- the credit still names the removed HS code: correcting the invoice would be wrong, so it asks for a credit amendment;
- planned sailing 24-12-2026, after the latest shipment date of 20-12-2026: amendment needed before shipping;
- the credit number is missing on the invoice and packing list: correct the documents.

"The bank decides. This tells the exporter what to fix, and whether the fix is theirs or the buyer's, before shipping."
