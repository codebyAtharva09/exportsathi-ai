# Integration API

LogiSEAL is a standalone app. Other systems talk to it through a small, system-neutral REST API. Interactive
documentation is at `/docs`. Nothing is fetched from URLs and nothing is sent out: documents arrive in the request body.

## Authentication

If the server has `API_KEY` set, every `/api` request (except `/api/health`) must send the header `X-API-Key: <key>`.
Without it the server answers 401.

## 1. Send documents

`POST /api/v1/shipments`

```json
{"reference": "ORDER-1042", "title": "Basmati to Dubai",
 "documents": [{"filename": "invoice.pdf", "base64": "<file bytes, base64>"}]}
```

Posting again with the same `reference` adds documents to that shipment. The response is the result (below).
Errors: 422 base64 not valid, 413 file too large, 415 file refused (type not supported, content does not match the
extension, empty or damaged file). The whole batch is checked first, so a refused batch stores nothing.
Accepted: PDF, Excel (xlsx, xlsm, xls), CSV, Word (docx), e-mail (eml), text and images.

## 2. Read the result

`GET /api/v1/shipments/{reference}` returns `logiseal.shipment/v1`: exporter, buyer, terms, line items, totals,
approval state, open issues with suggested values, compliance requirements and the incentive assessment. Incentive
figures are empty unless the rate and the scheme are verified against an official source; the payload says why.
`approval.status` is `approved` only after a person approved the data in LogiSEAL; treat other values as draft.

## 3. Workbook

`GET /api/v1/shipments/{reference}/workbook` returns the same data as an Excel file (sheets: Shipment, Items,
Open issues, Source documents). Text that starts with `=`, `+`, `-` or `@` is written as plain text, never as a formula.

## 4. Embed the workspace

Open the web app with `?embed=1` (for example in an iframe) to hide the application chrome and show only the workspace.

## Connecting a specific system

The app includes a replica of the XportPRO stages (`/api/xport`), built by the team for demonstration; it is not the
Softlink product. An adapter for a real system would map this payload to that system's own format and call the
endpoints above. No such adapter is built yet; nothing in LogiSEAL claims an integration with any vendor.
