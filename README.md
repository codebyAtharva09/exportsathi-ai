# LogiSEAL

**Pre-filing document intelligence for Indian exporters.** Team Regnum Carya · LogiTHON 3.0 · Problem Statement 2 (AI-Powered Export Documentation & Intelligence). Round 1 name: ExportSathi AI. Not a Softlink product.

LogiSEAL reads an exporter's trade documents in any format, extracts the shipment data, cross-checks the
Purchase Order, Commercial Invoice, Packing List and Shipping Instructions against each other, explains every
discrepancy with a cited fix, and generates corrected export documents plus a structured Shipping Bill hand-off for
any filing system. It then surfaces compliance actions and export incentives for the shipment.

## What it does (mapped to the PS2 brief)

| PS2 expectation | LogiSEAL |
|---|---|
| Extract from PDF, Excel, scanned documents and emails | `services/ingest.py`: pdfplumber (text + tables), pandas/openpyxl, offline OCR (RapidOCR), `.eml` with attachments |
| Identify buyer, seller, product, HS code, qty, price, currency, shipment details | `services/extractor.py`: document classifier + rules extractor into one canonical schema; optional LLM fills gaps |
| Compare PO, Invoice, Packing List, Shipping Instructions | `services/reconcile.py`: item alignment, header/item/total comparison |
| Find missing info and inconsistent qty, weights, prices | missing-field, mismatch, arithmetic, weight-logic and HS-validity checks with severity |
| AI suggestions to correct errors | the buyer's order decides price, quantity, terms and currency; other fields follow the majority, then the document that owns the field (packing list for weights, shipping instructions for ports). One-click apply or fix-all. No value is offered for a part shipment, amounts in different currencies, or a number only a scan supports: a person decides |
| Generate export documents from verified data | `services/docgen.py`: Commercial Invoice, Packing List, Shipping Bill draft (PDF) + JSON hand-off |
| Searchable repository with history | SQLite FTS5 full-text search, similar past shipments, full audit trail |
| Beyond the brief: will the bank pay? | `services/credit.py`: reads a letter of credit (SWIFT MT700) and tests the documents with UCP 600; says whether to correct a document or request an amendment |
| Beyond the brief: which mistake caused it? | `services/rootcause.py`: traces the differences back to the few mistakes behind them, linked only when the arithmetic adds up |
| Schemes and incentives | `services/knowledge.py`: ITC(HS) policy, registrations, destination/FTA rules, RoDTEP amount from the verified Appendix 4R rate (customs export rate read from ICEGATE, labelled); RoSCTL and duty drawback with indicative amounts for rice and cotton T-shirts, labelled and kept out of the total |

## Architecture

```
Upload (PDF · Excel · scan · email)
   └─▶ ingest  ─▶ classify ─▶ extract (rules → optional LLM) ─▶ index (FTS)
                                         │
Shipment ─▶ reconcile across documents ──┴─▶ discrepancies + suggestions ─▶ golden record
                                                    │                          │
                                     compliance rules engine        document generation / Shipping Bill JSON
                                     incentive estimator            readiness score · audit log
```

* **Deterministic first.** Rules decide; an optional LLM connection (Gemini, Groq or a local Ollama) could fill fields the rules miss. It is off by default and has not been tested.
* **Where the AI is.** A neural OCR model (RapidOCR, ONNX, runs offline) reads scans and photos, including tilted and sideways pages. Document type and fields are found by scored keyword and layout rules, measured on layouts they were not tuned on (`backend/eval/RESULTS.md`). Comparison, rules and amounts are deterministic, so every finding can be explained and repeated. Measured: on 3 unseen synthetic sets the first run read 200 of 219 fields and caught 4 of 4 planted errors; fault injection planted 835 errors, all found, with no false alarm on 257 harmless changes (`backend/eval/INJECT.md`). All test documents are invented; real-document accuracy is not yet measured.
* **Explainable.** Every suggestion names the documents that agree and the authority rule used.
* **Deployment.** Runs on one machine today; the Docker files are included but have not been built or tested yet. FastAPI, SQLAlchemy (SQLite or PostgreSQL), Docker + docker-compose, health check, optional API key, OpenAPI docs.

## Known limits

* The test sets were made by the team. Real papers tried so far: XportPRO's published sample invoice and packing list, and a scanned
  invoice, packing list and Shipping Bill checklist from a public customs record. Their boxes and goods are read from word positions (`services/layout.py`);
  a badly scanned packing list still loses its goods lines and some header fields, which are then shown as missing. Accuracy on real
  company documents at scale is not measured yet.
* No sign-in or roles: anyone using the app can approve under any name. An optional API key protects the API only.
* Scans and photos of boxed forms are read from the positions of the recognised text; a very poor scan can still lose fields, which are then shown as missing, not guessed.
* PostgreSQL and Docker are configured but untested; the PostgreSQL driver is not installed by `requirements.txt`.
* Drawback and RoSCTL amounts are indicative (see `docs/REGULATORY_AUDIT.md`); only RoDTEP is verified and totalled.
* Time saved has not been measured.

Tests: `python -m pytest -q` runs 316 tests (all passing on 13 Dec 2026).

## Integration API

LogiSEAL is standalone. Any export, ERP or filing system can send documents and read the result over a small
neutral API under `/api/v1` (documents as base64 in the request body, structured JSON and an Excel workbook back,
`X-API-Key` header when a key is configured). The workspace can also be embedded with `?embed=1`.
There is no vendor-specific connector. See [docs/API_INTEGRATION.md](docs/API_INTEGRATION.md).

## Web app

React + TypeScript (Vite). Landing page (`#/welcome`), Overview, Shipments, and a six-step shipment workspace:
Details · HS code · Requirements · Documents · Check and correct (with the bank check and root causes) · Approve and export plan.
Also: Documents (repository search), HS code finder, Regulatory updates (live DGFT and ICEGATE checks), Registrations,
Masters, Official sources and How we check. "XportPRO replica" is a mock-up built by the team, not the Softlink product.

## Run locally

```bash
cd backend
pip install -r requirements.txt
python scripts/make_samples.py          # demo documents with planted errors (samples 2 to 4: make_samples_2.py ... _4.py)
python eval/inject.py                   # fault injection, results in eval/INJECT.md
uvicorn app.main:app --reload           # http://localhost:8000/docs
python -m pytest -q                     # end-to-end tests
```

Web app (dev): `cd frontend && npm install && npm run dev` → http://localhost:5173 (proxies /api to :8000).
Web app (served by the API): `cd frontend && npm run build`, then open http://localhost:8000.

One-click demo: press **Run the live demo shipment** on the dashboard (or `POST /api/demo/seed`).

## Run with Docker

```bash
docker compose up --build               # web app + API on :8000, with PostgreSQL
```

## Key API endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/shipments` | create a shipment |
| POST | `/api/shipments/{id}/documents` | upload one or more files (multipart) |
| GET | `/api/shipments/{id}` | documents, extracted fields, discrepancies, golden record, compliance, incentives |
| POST | `/api/shipments/{id}/discrepancies/{did}` | apply / ignore a suggestion |
| POST | `/api/shipments/{id}/fix-all` | apply every concrete suggestion |
| GET | `/api/shipments/{id}/generate/{kind}` | `commercial_invoice`, `packing_list`, `shipping_bill_draft`, `shipping_bill_json` |
| GET | `/api/search?q=` | full-text repository search |
| GET | `/api/hs/search?q=` | HS code suggestions |
| GET | `/api/compliance?hs=&destination=` | compliance plan (each policy line with page citations) |
| GET | `/api/sources` | official-source manifest, index status, list of unavailable sources |
| GET | `/api/sources/search?q=` | retrieval over the official PDFs; every hit has document, page, URL |
| GET | `/api/sources/{doc_id}/pages/{n}` | indexed text of one page (to inspect a citation) |
| GET | `/api/evidence/{hs}?on=` | everything stated about a tariff line, each with page and live verification |

## Official sources and citations (RAG)

* `backend/app/knowledge/sources/` holds official PDFs downloaded from content.dgft.gov.in, apeda.gov.in and
  egazette.gov.in. `manifest.json` records title, authority, original URL, issue and effective dates, page count,
  SHA-256 and whether the PDF is scanned. It also lists the sources that were needed but could not be retrieved
  (`unavailable`). Those are never used.
* `services/rag.py` reads each page with PyMuPDF, falling back to RapidOCR for scanned pages. It splits pages into
  overlapping chunks and indexes them two ways: SQLite FTS5 (BM25) and TF-IDF vectors (scikit-learn). The two
  result lists are merged with reciprocal-rank fusion. No neural embedding model is used. The index is a derived
  file in `STORAGE_DIR` and is rebuilt on start-up only when a PDF or the manifest changes.
* `knowledge/evidence.yaml` ties each regulatory statement to a document and page, plus the strings that must
  appear there. `services/evidence.py` re-checks every citation against the indexed page each time it is used.
  The result is `verified_on_page`, `not_found_on_page` or `source_unavailable`.
* RoDTEP needs the exporter category (DTA uses Appendix 4R; AA/EOU/SEZ use 4RE). It is declared via `POST /api/shipments/{id}/exporter-category` and never inferred.
  See `docs/REGULATORY_AUDIT.md` for what is verified, unavailable and inferred.
* A ₹ incentive figure is produced only when the rate is verified on its page **and** the tariff line and the
  scheme are confirmed in force on the shipment date by an indexed official document. In every other case the
  cited rate is shown without a figure, or the line shows "Rate unavailable for verification".

## Data notes

Rates are never stored as bare numbers. They come from `evidence.yaml` and carry a page citation (see above).
`hs_master.csv` keeps the old `rate_*` columns, but they are blank and the app does not read them. The rule base
(`app/knowledge/rules.yaml`) is versioned, and every rule carries its source.
