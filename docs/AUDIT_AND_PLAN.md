# ExportSathi AI · Audit and execution plan (12 Dec 2026)

Audit method: read every module, ran the test suite (9/9 pass), ran the app end to end on two document sets
(PDF/Excel/email; Excel/grid-PDF/scan/email) and checked every screen in a browser.

## 1. Architecture (as built)

```
React + TS (Vite) web app ──/api──▶ FastAPI (one process, serves the built web app too)
                                     ├─ services/ingest.py      PDF (pdfplumber/PyMuPDF), Excel/CSV, OCR (RapidOCR, offline), .eml + attachments
                                     ├─ services/extractor.py   doc-type classifier + rules extractor → canonical record
                                     ├─ services/llm.py         optional Gemini/Groq/Ollama gap-filler (off by default)
                                     ├─ services/reconcile.py   cross-document comparison, suggestions, golden record, score
                                     ├─ services/knowledge.py   HS master, YAML rules engine, incentive estimator
                                     ├─ services/docgen.py      Commercial Invoice / Packing List / Shipping Bill draft PDFs + JSON
                                     ├─ services/pipeline.py    orchestration, audit log, FTS index
                                     └─ api/v1.py + services/handoff.py   neutral integration API: documents in, JSON / workbook out, embed mode
SQLite (default) / PostgreSQL via DATABASE_URL · Docker (single image) · docker-compose (app + Postgres)
```

## 2. Feature status against the master prompt

| # | Feature | Status | Evidence / gap |
|---|---|---|---|
| 1 | Natural-language shipment creation + structured extraction + validation | **NOT STARTED** | Shipments are created empty; data only comes from uploaded documents |
| 2 | HS top-3 with confidence, explanation, confirmation, clarifying questions | **PARTIALLY DONE** | `/api/hs/search` ranks codes (fuzzy + keywords); no explanation, no confirmation stored, no clarifying questions |
| 3 | RAG over official sources with citations + verification | **NOT STARTED** | Rules carry source *strings* only; no ingested official text, no retrieval, no citation check |
| 4 | Deterministic rules engine (versioned, sourced, effective dates) | **PARTIALLY DONE** | `rules.yaml` v2026.12.12 drives policy/registrations/docs/destination rules. **Several paragraph citations were written from memory and are unverified** (e.g. "FTP 2023 Para 2.54", "CGST Rule 96A"); no effective dates |
| 5 | Incentives from verified schedules, "Rate unavailable" fallback | **BROKEN (integrity)** | `hs_master.csv` RoDTEP/Drawback rates are **placeholder numbers, not taken from Appendix 4R / Drawback schedule**, yet the UI shows ₹ totals. Violates "never fabricate rates" |
| 6 | Document intelligence (invoice, packing list, OCR, mismatches, recommendations) | **DONE** | 4 formats, OCR, item alignment, 10+ check types, explainable fixes, fix-all; tested on 2 layout sets |
| 6b | Compare documents against the *shipment details* the exporter entered | **NOT STARTED** | Documents are compared with each other only |
| 7 | Transparent readiness score + blocking issues + actions | **PARTIALLY DONE** | Score exists (penalty formula) but no breakdown shown; no "completed checks" list |
| 8 | Export plan PDF (summary, HS, policy, docs, registrations, incentives, validation, score, citations, actions) | **NOT STARTED** | Only CI / PL / Shipping Bill draft PDFs |
| 9 | Softlink hand-off JSON, simulated integration clearly labelled | **DONE** | `shipping_bill_json` + neutral hand-off payload `exportsathi.shipment/v1` (`/api/v1`); no vendor connector |
| A | Readiness what-if | **NOT STARTED** | |
| B | Compliance knowledge graph | **NOT STARTED** | |
| C | Regulatory change radar (versioned sample changes) | **NOT STARTED** | |
| — | Persistence, API contracts, validation, errors, loading states, logging, env config | **DONE** | Pydantic schemas, HTTP errors, spinners/toasts, `.env` |
| — | Automated tests | **PARTIALLY DONE** | 9 end-to-end tests on documents; none yet for intake/HS/rules/incentives |
| — | Deployment | **PARTIALLY DONE** | Dockerfile + compose written, **not built here (Docker not installed on this laptop)**; no public URL yet |
| — | LLM layer | **PARTIALLY DONE** | Code present, never exercised (no key). App fully works without it |

## 3. Bugs / integration issues found
1. **Fabricated-looking incentive amounts** (₹27,216 on the demo) come from placeholder rates. Must be gated as unverified.
2. **Unverified paragraph-level citations** in `rules.yaml` presented as sources.
3. Shipment-level analysis needs documents; a shipment with only a description produces nothing.
4. Readiness score is not explained in the UI.
5. Docker image never built locally; deploy path unproven.

## 4. Risks
| Risk | Impact | Mitigation |
|---|---|---|
| Judges ask "where does this rate come from?" | Credibility loss | Verified-data flags; show "Rate unavailable for verification" until Member 2 loads Appendix 4R lines with source + effective date |
| Official PDFs unavailable offline at venue | RAG empty | Download DGFT/CBIC PDFs now (Member 2); pipeline degrades to "no supporting source found" rather than guessing |
| No LLM key | NL extraction weaker | Deterministic parser first; LLM optional |
| Deployment fails at the last minute | No live URL | Build Docker image on a teammate's machine early; Render/Railway as host |

## 5. Prioritised plan

**P0 (now → next 8 h)**
1. Integrity fix: verified/unverified flags on rates and citations; "Rate unavailable for verification".
2. NL shipment intake → structured fields → missing-field questions.
3. HS top-3 with explanations, confidence, clarifying question, exporter confirmation stored on the shipment.
4. Compare uploaded invoice/packing list against intake details.
5. Transparent readiness breakdown (factors, blocking issues, completed checks).
6. Export Plan PDF.
7. RAG: ingestion → chunks with metadata → BM25 retrieval (SQLite FTS5, no new dependency) → citation check. *(Member 2 supplies official PDFs)*
8. Build + deploy Docker image. *(Member 4)*

**P1**: what-if simulator, incentive eligibility conditions per scheme, better explanations (LLM optional).
**P2**: knowledge graph view (lightweight, from rules + HS master), change radar with labelled sample notifications, Hindi UI.

## 6. Team split (independent modules, clear inputs/outputs, no shared files)

| Member | Module | Input → Output | Files they own |
|---|---|---|---|
| 1 · AI/ML lead | Intake + HS intelligence QA, LLM key setup, integration | NL text → structured shipment; product text → HS top-3 | `services/intake.py` tests, `.env` |
| 2 · AI/backend | **Verified data**: download official PDFs (FTP 2023, HBP, ITC-HS Sch. 2 ch. 09/10/61, RoDTEP Appendix 4R, Drawback schedule, India–UAE CEPA RoO); fill rates with source + effective date | PDFs → `knowledge/sources/*.pdf`; rows → `knowledge/hs_master.csv` (`rate_verified=yes`) | `knowledge/` only |
| 3 · Frontend (beginner) | Polish screens, copy, empty states, responsive checks; demo rehearsal | Screens → screenshots for the deck | `frontend/src/styles.css`, page text |
| 4 · Docs/OCR/test/deploy (beginner) | Collect 5 real invoices/packing lists, run them through upload, log failures; Docker build + Render deploy | Real files → bug list; image → public URL | `backend/sample_docs/real/`, deploy notes |

## 7. Next coding task
Integrity fix (rates + citations), then NL intake + HS confirmation (backend → UI → tests).
