# ExportSathi AI

**Pre-filing document intelligence for Indian exporters.** Team Regnum Carya · LogiTHON 3.0 · Problem Statement 2 (AI-Powered Export Documentation & Intelligence).

ExportSathi reads an exporter's trade documents in any format, extracts the shipment data, cross-checks the
Purchase Order, Commercial Invoice, Packing List and Shipping Instructions against each other, explains every
discrepancy with a cited fix, and generates corrected export documents plus a structured Shipping Bill hand-off for
filing systems such as Live IMPEX / Logi-Sys. It then surfaces compliance actions and export incentives for the shipment.

## What it does (mapped to the PS2 brief)

| PS2 expectation | ExportSathi |
|---|---|
| Extract from PDF, Excel, scanned documents and emails | `services/ingest.py`: pdfplumber (text + tables), pandas/openpyxl, offline OCR (RapidOCR), `.eml` with attachments |
| Identify buyer, seller, product, HS code, qty, price, currency, shipment details | `services/extractor.py`: document classifier + rules extractor into one canonical schema; optional LLM fills gaps |
| Compare PO, Invoice, Packing List, Shipping Instructions | `services/reconcile.py`: item alignment, header/item/total comparison |
| Find missing info and inconsistent qty, weights, prices | missing-field, mismatch, arithmetic, weight-logic and HS-validity checks with severity |
| AI suggestions to correct errors | majority vote + source-of-truth rules (PO for price, Packing List for weights, SI for logistics), one-click apply or fix-all |
| Generate export documents from verified data | `services/docgen.py`: Commercial Invoice, Packing List, Shipping Bill draft (PDF) + JSON hand-off |
| Searchable repository with history | SQLite FTS5 full-text search, similar past shipments, full audit trail |
| Schemes and incentives | `services/knowledge.py`: ITC(HS) policy, registrations, destination/FTA rules, RoDTEP/RoSCTL + Drawback estimate |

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

* **Deterministic first.** Rules decide; an LLM (free Gemini/Groq/local Ollama) is optional and only fills fields the rules miss.
* **Explainable.** Every suggestion names the documents that agree and the authority rule used.
* **Deploy-ready.** FastAPI, SQLAlchemy (SQLite or PostgreSQL), Docker + docker-compose, health check, optional API key, OpenAPI docs.

## XportPRO integration

ExportSathi plugs into **XportPRO** as its AI document assistant: XportPRO posts an export order's documents to a
signed webhook, ExportSathi analyses them and calls back with verified data, open issues, compliance actions and the
incentive estimate; users can also push results manually, and XportPRO can embed the workspace (`?embed=1`).
A built-in sandbox makes the full loop work offline. See [docs/XPORTPRO_INTEGRATION.md](docs/XPORTPRO_INTEGRATION.md).

## Web app

React + TypeScript (Vite) in a Softlink-style enterprise theme: Dashboard, Shipments, Shipment workspace
(Documents · Cross-check matrix · Issues & fixes · Compliance & incentives · Generate & file · History),
Document Repository, HS Code & Compliance, XportPRO Connector.

## Run locally

```bash
cd backend
pip install -r requirements.txt
python scripts/make_samples.py          # demo documents with planted errors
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
| GET | `/api/compliance?hs=&destination=` | compliance plan |

## Data notes

Incentive rates in `app/knowledge/hs_master.csv` are indicative and must be confirmed against the current RoDTEP
Appendix 4R and Drawback schedule. The rule base (`app/knowledge/rules.yaml`) is versioned and every rule carries its source.
