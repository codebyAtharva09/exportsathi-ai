# Accuracy check (2026-12-13)

Synthetic documents written the way different exporters write them (labels, dates, units, freight and insurance lines, totals in words, multi-page tables, European number formats), frozen in `eval/sets/`, then measured. Every company, number and address is invented; identifiers are placeholders and e-mails use example.com. These numbers describe this synthetic collection only; they are not a promise for real documents.

## Before and after the extractor and reconciliation fixes (first run on 2026-12-12)

|  | Before | After |
|---|---|---|
| Fields read correctly | 1630 / 2103 (77.5%) | 2103 / 2103 (100.0%) |
| Planted errors caught | 7 / 14 | 11 / 14 |
| Caught with the right fix suggested | 3 | 9 |
| False alarms on clean sets | 62 | 0 |
| Clean sets with no false alarm | 0 / 7 | 7 / 7 |
| False alarms on sets with planted errors | 69 | 0 |

## Field accuracy by document format

| Format | Correct | Total | Accuracy (before -> after) | Planted errors caught | False alarms (before -> after) |
|---|---|---|---|---|---|
| csv | 100 | 100 | 0.0% -> 100.0% | 1 / 2 | 0 -> 0 |
| docx | 126 | 126 | 93.7% -> 100.0% | 2 / 2 | 9 -> 0 |
| eml | 52 | 52 | 50.0% -> 100.0% | 1 / 1 | 2 -> 0 |
| pdf_grid | 1030 | 1030 | 97.2% -> 100.0% | 2 / 3 | 66 -> 0 |
| pdf_plain | 328 | 328 | 28.4% -> 100.0% | 2 / 2 | 19 -> 0 |
| png | 74 | 74 | 43.2% -> 100.0% | 1 / 1 | 13 -> 0 |
| xlsx | 393 | 393 | 91.6% -> 100.0% | 2 / 3 | 39 -> 0 |

False alarms are attributed to the format of every document the finding involves, so one alarm can count under two formats.

## Field accuracy by field (weakest first)

| Field | Correct | Total | Accuracy |
|---|---|---|---|
| doc_type | 43 | 43 | 100.0% |
| doc_no | 43 | 43 | 100.0% |
| date | 43 | 43 | 100.0% |
| buyer | 43 | 43 | 100.0% |
| seller | 43 | 43 | 100.0% |
| currency | 27 | 27 | 100.0% |
| incoterm | 29 | 29 | 100.0% |
| port_discharge | 43 | 43 | 100.0% |
| payment_terms | 28 | 28 | 100.0% |
| item_count | 42 | 42 | 100.0% |
| item.description | 273 | 273 | 100.0% |
| item.qty | 273 | 273 | 100.0% |
| item.unit | 224 | 224 | 100.0% |
| item.unit_price | 182 | 182 | 100.0% |
| item.amount | 182 | 182 | 100.0% |
| totals.amount | 28 | 28 | 100.0% |
| totals.qty | 42 | 42 | 100.0% |
| seller_iec | 12 | 12 | 100.0% |
| seller_gstin | 12 | 12 | 100.0% |
| destination_country | 14 | 14 | 100.0% |
| port_loading | 29 | 29 | 100.0% |
| item.hs_code | 133 | 133 | 100.0% |
| item.net_wt_kg | 91 | 91 | 100.0% |
| item.gross_wt_kg | 91 | 91 | 100.0% |
| item.packages | 91 | 91 | 100.0% |
| totals.net_wt_kg | 14 | 14 | 100.0% |
| totals.gross_wt_kg | 14 | 14 | 100.0% |
| totals.packages | 14 | 14 | 100.0% |

## Planted errors

| Set | Error | What was planted | Result | Found by | Right fix suggested |
|---|---|---|---|---|---|
| s02_tea_uk_errors | price_invoice_line2 | unit price of line 2 is 1.95 on the invoice, 1.75 on the order | caught | item_unit_price_mismatch | yes |
| s02_tea_uk_errors | packages_pl_line1 | packing list shows 330 chests for line 1, the others imply 300 | MISSED |  | n/a |
| s04_tools_sg_errors | hs_short_invoice | invoice HS code for the hoe has 6 digits | caught | hs_incomplete | n/a |
| s04_tools_sg_errors | gross_below_net_pl | gross weight 420 kg below net 450 kg for the hand shovel | caught | weight_logic | n/a |
| s04_tools_sg_errors | incoterm_invoice | invoice says FCA, order and packing details say FOB | caught | incoterm_mismatch | yes |
| s06_tiles_nl_errors | total_typo_invoice | invoice total written 34.440,00 but lines add up to 42.720,00 | caught | total_amount_mismatch | yes |
| s06_tiles_nl_errors | packages_pl_line2 | packing list shows 1.344 cartons for line 2, the order implies 1.334 | MISSED |  | n/a |
| s08_furniture_au_errors | qty_pl_line1 | packing list shows 110 tables, order and invoice show 120 | caught | item_qty_mismatch | yes |
| s08_furniture_au_errors | dest_invoice | invoice names New Zealand as final destination, the port of discharge is Sydney | caught | destination_country_mismatch | yes |
| s10_autoparts_ke_errors | amount_stale_invoice | line 2 amount written 8,000.00 but 2,000 x 4.25 = 8,500.00 | caught | item_amount_mismatch | yes |
| s10_autoparts_ke_errors | qty_pl_line1 | packing list shows 1,400 pressure plates, order and invoice show 1,500 | caught | item_qty_mismatch | yes |
| s11_masala_sa_errors | pod_si | shipping instructions name Jeddah, the order and invoice say Dammam | caught | port_discharge_mismatch | yes |
| s13_spices_multipage_errors | price_invoice_line25 | unit price of line 25 is higher on the invoice than on the order | caught | item_unit_price_mismatch | yes |
| s13_spices_multipage_errors | packages_pl_line4 | packing list shows 7 more bags for line 4 | MISSED |  | n/a |

## False alarms (open critical or warning findings that match no planted error)

None.

## Fields still read wrongly

0 of 2103 fields. Grouped by field and format:

| Field | Format | Count | Example |
|---|---|---|---|

## Held-out sets (s15 to s17)

Written after the first round of fixes, in layouts not used in s01-s14, and run once before any further change (the 'first run' column). They are the fairer estimate of how the app behaves on documents it has not been tuned on.

|  | First run on these sets | Now |
|---|---|---|
| Fields read correctly | 200 / 219 (91.3%) | 217 / 219 (99.1%) |
| Planted errors caught | 4 / 4 | 4 / 4 |
| False alarms | 12 | 1 |

| Set | Error | Result |
|---|---|---|
| s15_cashew_ae_errors | price_invoice_line2 | caught |
| s15_cashew_ae_errors | packages_pl_line1 | caught |
| s16_tea_nl_word_errors | incoterm_invoice | caught |
| s16_tea_nl_word_errors | gross_below_net_pl | caught |

Fields still wrong in the held-out sets: PO.docx seller (expected `Kaveri Spice Exports Pvt Ltd`, got `None`); PackingList_scan.png seller (expected `Aravali Hand Tools Limited`, got `Aravali HandToolsLimited`)

## Notes

How to read this: the 14 development sets (s01 to s14) were written first and frozen. The first run (`baseline.json`, the "Before" column) used the application code exactly as it was before any change. The fixes below were then made while looking at those failures, so the "After" numbers on s01 to s14 are optimistic: the code has seen those documents. Sets s15 to s17 were written after that round, in layouts not used before, and measured once before any further change (first run: 217 fields were not yet right; see the held-out table). That first held-out run is the better estimate for unseen documents.

Order of events, so nothing is hidden:
1. Generator written, sets frozen, first run recorded. One generator defect was found by reading the first run's output (table header text overflowed its column in the PDFs). It was fixed in the generator and the sets were regenerated and re-measured before any application code changed. `baseline.json` is that second run.
2. Application fixes, all general (no sample-specific rules): CSV read with any delimiter and ragged rows (the whole file was unreadable before); tables without ruling lines in PDFs read from word positions; the description column chosen by its title, not "Item No."; a table that continues on the next page without a header; total rows read from the table; freight, insurance and similar lines kept as charges instead of line items and counted in the total check; European number formats (1.234,56, decided per document, with the semicolon CSV as a hint); dates such as "14th March 2026", "March 14, 2026", "14 March, 2026" and an ISO `date_iso` beside the raw date; lost leading zeros on HS codes and IEC numbers; a company printed at the top without an "Exporter:" label; "Name of Consignee" style labels, "Deliver To", "Port of Shipment", "PO Ref", "Date of Order"; party names split from their address on more suffixes (BV, Pte, Pty and others); order lines written as sentences in e-mails; header cells that OCR glues together; tonnes against kilograms compared in kilograms (suggested values converted back, or withheld when the documents use different units); OCR that drops spaces in a company name.
3. The held-out sets (s15 to s17) were run, the failures that were general were fixed (labels, glued OCR headers, a date format, spaces in OCR names), and the sets were run again.
4. One scoring edit after the fact: in s16 the planted incoterm error (invoice says CIF and adds a freight line, the order says FOB) also makes the invoice total differ from the order by the freight. That is a correct finding caused by the planted error, so `totals.amount` was added to that error's list of explained fields in EXPECTED.json and in gen.py. The documents were not changed.

What still fails or cannot be judged here:
- Three planted package-count errors (s02, s06, s13) are missed on purpose-built grounds: only the packing list states package counts in those sets, so there is nothing to cross-check them against. I wrote the sets that way before checking; the held-out set s15 states the package total on the invoice as well and the error is caught there, but the suggested fix points at the packing list value because the packing list is the authority for packages, which is wrong in that case.
- A seller printed as "From:" is not read (an e-mail header also starts with "From:", so reading it would take addresses for company names).
- OCR that drops the spaces of a company name ("HandToolsLimited") is still extracted wrongly; reconciliation now tolerates it, so no false alarm results.
- European-format numbers in a file that is not a semicolon CSV and contains only whole numbers (4.800 for 4,800) cannot be told from a three-decimal quantity; they are read as in the rest of the document.
- Everything here is synthetic, clean, English, printed documents. Real scans of poor quality, handwriting, stamps over text, other languages and unusual layouts are not covered, and the optional language-model fallback was off. The accuracy of real documents will be lower than these numbers.
