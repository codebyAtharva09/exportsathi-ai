# ExportSathi ↔ XportPRO integration

ExportSathi is designed to run as the **AI document assistant inside XportPRO**. XportPRO keeps the export order;
ExportSathi reads its documents, cross-checks them, suggests fixes and returns verified data, compliance actions and
an incentive estimate. Integration uses plain HTTPS + JSON and an optional iframe.

## 1. Configuration (ExportSathi side, `.env`)

| Variable | Meaning |
|---|---|
| `XPORTPRO_MODE` | `sandbox` (built-in stand-in, default), `live`, or `off` |
| `XPORTPRO_BASE_URL` | XportPRO API base, e.g. `https://xportpro.example.com` |
| `XPORTPRO_API_KEY` | Bearer token ExportSathi uses when calling XportPRO |
| `XPORTPRO_WEBHOOK_SECRET` | Shared secret; XportPRO signs webhook bodies with HMAC-SHA256 |
| `PUBLIC_BASE_URL` | Public URL of ExportSathi (used in links and the webhook address) |

## 2. XportPRO → ExportSathi: send an export order's documents

`POST {EXPORTSATHI}/api/integrations/xportpro/webhook`
Header `X-XportPRO-Signature: sha256=<hex HMAC of the raw body>` (when a secret is configured).

```json
{
  "export_order_ref": "XP-EO-2026-0457",
  "title": "Basmati rice to Jebel Ali",
  "callback_url": "https://xportpro.example.com/api/ai/exportsathi/results",
  "documents": [
    {"filename": "PO.pdf", "url": "https://xportpro.example.com/files/123"},
    {"filename": "Invoice.pdf", "base64": "JVBERi0xLjQK..."}
  ]
}
```

Accepted formats: PDF (text or scanned), Excel/CSV, images (OCR), `.eml` emails with attachments.
Response: `{"shipment_id": 1, "status": "review", "readiness": 5, "callback": "sent", "workspace": "/#/shipments/1"}`.
Re-sending the same `export_order_ref` adds documents to the same shipment.

## 3. ExportSathi → XportPRO: results (callback or user push)

`POST {callback_url}` or `POST {XPORTPRO_BASE_URL}/api/ai/exportsathi/results`, `Authorization: Bearer {XPORTPRO_API_KEY}`.
Schema `exportsathi.xportpro/v1`:

```json
{
  "schema": "exportsathi.xportpro/v1",
  "export_order_ref": "XP-EO-2026-0457",
  "status": "verified",
  "readiness_score": 85,
  "exporter": {"name": "...", "iec": "0512345678", "gstin": "06AABCS1234F1Z5"},
  "buyer": {"name": "...", "country": "UAE"},
  "terms": {"currency": "USD", "incoterm": "FOB", "port_of_loading": "Nhava Sheva", "port_of_discharge": "Jebel Ali", "final_destination": "UAE"},
  "items": [{"line": 1, "description": "1121 Basmati Rice Golden Sella", "hs_code": "10063020", "quantity": 20000, "uom": "KG", "unit_price": 1.25, "amount": 25000}],
  "totals": {"amount": 36000, "net_wt_kg": 30000, "gross_wt_kg": 30240, "packages": 1200},
  "discrepancies": {"open": 0, "critical_open": 0, "items": []},
  "compliance": {"actions_required": 3, "fta": "India–UAE CEPA", "registrations": ["APEDA RCMC", "..."]},
  "incentives": {"estimated_total_inr": 27216},
  "links": {"workspace": "...", "commercial_invoice_pdf": "...", "shipping_bill_json": "..."}
}
```

Every exchange is stored in `integration_sync` (direction, status, payload, response) for audit and retry.

## 4. Embed ExportSathi in an XportPRO screen

```html
<iframe src="{EXPORTSATHI}/#/shipments/{shipmentId}?embed=1&tab=issues" width="100%" height="900"></iframe>
<script>
  window.addEventListener("message", (e) => {
    // {type: "exportsathi:analysed" | "exportsathi:verified", shipmentId, reference, readiness, openIssues}
    if (e.data?.type === "exportsathi:verified") { /* e.g. enable "Generate Shipping Bill" */ }
  });
</script>
```

`?embed=1` hides ExportSathi's own navigation; `&tab=` opens `documents`, `crosscheck`, `issues`, `compliance`, `generate` or `audit`.

## 5. Sandbox

With `XPORTPRO_MODE=sandbox`, results go to a built-in stand-in at `/xportpro-sandbox` and can be viewed at
`GET /xportpro-sandbox/export-orders` or on the **XportPRO Connector** page. Switching to the real XportPRO only
requires `XPORTPRO_MODE=live`, `XPORTPRO_BASE_URL` and `XPORTPRO_API_KEY`.
