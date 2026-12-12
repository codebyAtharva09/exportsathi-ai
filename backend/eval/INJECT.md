# Fault injection results

One error planted at a time by a program (fixed seed) in invented shipments that otherwise agree. It measures the checks, not how often real documents go wrong.

| | Planted errors | Found | Harmless changes | False alarms |
|---|---|---|---|---|
| Cross-document checks | 331 | 331 | 100 | 0 |
| Letter of credit checks | 504 | 504 | 157 | 0 + 0 extra |

Recall 100.0%, precision 100.0%. 47 more errors were planted in values that no other document states; nothing can be compared there, so they are not counted.

One planted error raised 2.3 differences on average; the cause analysis named exactly one mistake in 241 of 331 cases.
The document to correct was named rightly in 202 of 331 cases. Of the 116 errors planted in the buyer's order it named the order in only 22: the order is the buyer's contract, so by rule the other documents are asked to follow it, and the reason says to ask the buyer if the order itself is wrong. That is why a person confirms every correction.

Limits: the same team wrote the checks and the planted errors, so a high score is expected. The invoice in the letter of credit part is given as data, not read from a file; the credit is read from text.

## Cross-document checks

| Change | Cases | Reported |
|---|---|---|
| unit price: two digits swapped | 24 | 24 |
| unit price: decimal slip (x10) | 30 | 30 |
| unit price: 2% off | 31 | 31 |
| quantity: two digits swapped | 21 | 21 |
| quantity: 1% off | 42 | 42 |
| total: two digits swapped | 16 | 16 |
| line left out | 46 | 46 |
| currency: another one | 16 | 16 |
| incoterm: another one | 16 | 16 |
| port discharge: another one | 24 | 24 |
| port loading: another one | 16 | 16 |
| buyer: another company | 24 | 24 |
| harmless: buyer in capitals | 24 | 0 |
| harmless: quantities in tonnes | 12 | 0 |
| harmless: lines in another order | 24 | 0 |
| harmless: port with country added | 24 | 0 |
| harmless: one cent rounding | 16 | 0 |
| HS code: two digits swapped | 14 | 14 |
| HS code: cut to 6 digits | 11 | 11 |

## Letter of credit checks

| Change | Cases | Reported |
|---|---|---|
| invoice above the credit | 36 | 36 |
| invoice in another currency | 36 | 36 |
| invoice to another company | 36 | 36 |
| another seller on the invoice | 36 | 36 |
| goods word missing | 36 | 36 |
| short shipment, partial not allowed | 36 | 36 |
| unit price changed | 36 | 36 |
| Incoterm changed | 36 | 36 |
| HS code differs | 36 | 36 |
| credit number missing | 36 | 36 |
| other port of loading | 36 | 36 |
| other port of discharge | 36 | 36 |
| sailing after the latest date | 36 | 36 |
| certificate asked for, not held | 36 | 36 |
| harmless: nothing changed | 36 | 0 |
| harmless: buyer in capitals | 36 | 0 |
| harmless: sails on the last day | 36 | 0 |
| harmless: goods in capitals | 36 | 0 |
| harmless: 3% less weight (art. 30(b)) | 13 | 0 |

