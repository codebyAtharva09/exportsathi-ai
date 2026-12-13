# Regulatory verification audit: basmati rice, India to UAE (as of 12 Dec 2026)

Each status below is re-checked against the stored official PDF page by `services/evidence.py` every time it is shown. "Inferred" marks a conclusion that the sources support but do not state outright.

## Verified (statement found on the cited page of an official PDF)

| Topic | Finding | Source (page) |
|---|---|---|
| Tariff line | 10063020 omitted w.e.f. 01.05.2025; basmati is now 10063012 or 10063092 | DGFT tariff-item changes list (as on 30.05.2025), p.1 |
| RoDTEP, DTA (Appendix 4R) | 10063012 and 10063092: 0.9% of FOB, w.e.f. 01.05.2025 | same list, p.1 (Notification 10/2025-26) |
| RoDTEP, AA/EOU/SEZ (Appendix 4RE) | 10063012 and 10063092: 0.5% of FOB, w.e.f. 01.06.2025 | same list, p.9 (Notification 11/2025-26) |
| RoDTEP validity | DTA: 32/2024-25 (to 30.09.2025), 35/2025 (to 31.03.2026), 74/2025-26 (01.04–30.09.2026), 41/2026-27 (to 31.12.2026). AA/EOU/SEZ: to 31.12.2024; restored 01.06.2025 (11/2025-26); then 35, 74, 41 | each notification, p.1 |
| Rates carried forward | 74/2025-26 continues the rates as on 31.03.2026; 41/2026-27 continues the rates as on 30.09.2026 | p.1 of each |
| Superseded rate cut | 60/2025-26 (50% cut, 23.02.2026); its corrigendum excludes Chapters 01–24; superseded by 66/2025-26, restored from 23.03.2026 (corrigendum, p.2) | 60 p.1; corrigendum p.1; 66 pp.1–2 |
| 2026 schedule alignment | 10063012 and 10063092 do not appear in the 01.05.2026 change list (15/2026-27) | whole document checked |
| Rice export policy | 47/2026-27 (09.11.2026): Certificate of Inspection from EIC/EIA required for EU, UK, Iceland, Liechtenstein, Norway, Switzerland; not mandatory for other European countries till 01.04.2027. **No change for UAE.** Chain: 19/2024-25, 62/2024-25, 39/2025-26, 07/2026-27, 47/2026-27 | each notification, p.1 |
| APEDA contract registration | Required before shipment of basmati | APEDA Trade Notice 01.10.2025, p.1; ITC(HS) 2018 S.No.57, p.27 |
| Drawback rate (as originally notified) | Rice per MT, by bag size: up to 5 kg ₹20; 5–10 kg ₹15; 10–20 kg ₹10.50; over 20 kg ₹7.50; other packing Nil | Notification 77/2023-Customs (N.T.), pp.159–160 (in force 30.10.2023, p.155) |

**Calculations enabled:** RoDTEP only, when all of the following hold:

1. The exporter has declared a category (the app never infers it from the HS code).
2. The rate comes from the appendix for that category: 4R for DTA, 4RE for AA/EOU/SEZ.
3. A verified period covers that category on the shipment date.

Demo, USD 36,000 FOB, shipment dated 12.12.2026:

| Exporter category | Rate | Benefit |
|---|---|---|
| DTA | 0.9% | ₹27,216 |
| AA/EOU/SEZ | 0.5% | ₹15,120 |

These figures were recorded at ₹84 per USD. The app now uses the customs export rate from ICEGATE (₹92 per USD in notification 34/2026), so it shows ₹29,808 for the DTA line.

## Unavailable (not used)

- **Drawback:** amendments to 77/2023 (reported: 55/2024, 26/2025, 21/2026, 64/2026). The Drawback calculation stays **disabled**.
- **CEPA:** India–UAE CEPA Rules of Origin (39/2022-Customs (N.T.)). CEPA origin claims stay **unverified**.
- **Customs Tariff First Schedule** (Finance Act 2025): the sub-heading text for 1006 30 1x / 9x.
- **Base rice-policy notification:** DGFT 52/2023 (the notification that 19/2024-25 amends).
- **Appendix 4RE as amended after 10.10.2024:** the original Appendix 4RE w.e.f. 10.10.2024 is now in the source set (indexed, citable), but the 2025 and 2026 changes to 4RE are **not applied**, so 4RE rates are not used in any calculation. The 4RE rice rates come from the 4RE section of the May 2025 change list.
- **RoDTEP after 31.12.2026:** no continuation found.

## Still inferred

1. **APEDA contract registration is still required.** The five later rice notifications amend only the European inspection condition and do not remove it. The base notification 52/2023 was not retrieved.
2. **No other rate change for these lines between June 2025 and September 2026.** This rests on the DGFT notifications list as read on 12.12.2026 (which shows only 60, 66, 06 and 15 as rate or schedule changes in that window) and on the checks above. Notification 06/2026-27 (description of HS 73181500) was not downloaded.
3. **Which basmati line is parboiled.** 10063012 sits in the 1006 30 1x range, where 10063010 used to be "Rice, parboiled". The exporter must confirm the line.
4. **Embedded text layers.** For 41/2026-27, 74/2025-26 and 60/2025-26 the embedded text is unreliable. They are indexed with a fresh OCR pass as well. In the Effect paragraph of 74/2025-26, the embedded text says "01.03.2026" where the OCR reads "31.03.2026"; the app relies on para 2 ("as applicable on March 31, 2026").


## Indicative Drawback and RoSCTL amounts (13 Dec 2026)

- **Drawback:** an amount is shown for rice (by bag size, if plastic bags) and cotton T-shirts (610901: 3.1% of FOB, at most ₹12 a piece), from 77/2023 pp.159-160 and 208, each page re-checked. Amendments read on 13.12.2026 (26/2025 and 21/2026 from egazette.gov.in; 85/2026 as reported) change Chapter 71 jewellery rows only; 55/2024, 67/2025, 41/2026 and 64/2026 were not read. So the amount is labelled **indicative** and is not added to the total.
- **RoSCTL:** cotton T-shirts (610901): State levies 2.90% capped at ₹13.8 a piece (Schedule 1) plus Central levies 2.00% (Schedule 2), from the 8 March 2019 notification. The copy used is from abcaus.in, **not an official host**, so the amount is indicative. PIB (1 Apr 2026) says the scheme continues without change; the later extension to 31.12.2026 is reported but not in the source set.
- Other garment lines and other headings show no amount until their rows are added to `evidence.yaml`.
