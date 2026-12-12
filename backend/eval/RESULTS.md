# Accuracy check (2026-12-12)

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
