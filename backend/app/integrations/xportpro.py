"""XportPRO connector.

ExportSathi runs as the AI document assistant *inside* XportPRO:
  1. Inbound:  XportPRO posts an export order's documents to /api/integrations/xportpro/webhook
               (file URLs or base64). ExportSathi reads, cross-checks and analyses them.
  2. Callback: ExportSathi posts the result (verified data, discrepancies, compliance, incentives)
               to the callback URL XportPRO supplied, or to {base_url}/api/ai/exportsathi/results.
  3. Outbound: a user can push a verified shipment to XportPRO at any time.
  4. Embed:    XportPRO can show the ExportSathi workspace in an iframe (?embed=1), which emits
               postMessage events (exportsathi:analysed / exportsathi:verified) to the host page.

Mode "sandbox" sends to the built-in mock (/xportpro-sandbox) so the full loop works offline;
mode "live" sends to XPORTPRO_BASE_URL with the API key. The payload schema is versioned.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..models import IntegrationSync, Shipment

log = logging.getLogger(__name__)
SCHEMA = "exportsathi.xportpro/v1"


def status() -> dict:
    s = get_settings()
    target = (s.xportpro_base_url or "").rstrip("/") if s.xportpro_mode == "live" else f"{s.public_base_url.rstrip('/')}/xportpro-sandbox"
    return {"mode": s.xportpro_mode, "target": target if s.xportpro_mode != "off" else None,
            "webhook_url": f"{s.public_base_url.rstrip('/')}/api/integrations/xportpro/webhook",
            "embed_url": "/#/shipments/{id}?embed=1", "schema": SCHEMA,
            "configured": s.xportpro_mode == "sandbox" or bool(s.xportpro_base_url and s.xportpro_api_key),
            "signed_webhooks": bool(s.xportpro_webhook_secret)}


def verify_signature(body: bytes, signature: str | None) -> bool:
    secret = get_settings().xportpro_webhook_secret
    if not secret:
        return True  # signing not configured (sandbox / development)
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return bool(signature) and hmac.compare_digest(expected, signature.removeprefix("sha256="))


def build_payload(s: Shipment, external_ref: str | None = None) -> dict[str, Any]:
    """Map the ExportSathi result onto the XportPRO export-order structure."""
    g, a = s.golden_record or {}, s.analysis or {}
    seller, buyer = g.get("seller_details") or {}, g.get("buyer_details") or {}
    inc, comp = a.get("incentives") or {}, a.get("compliance") or {}
    open_issues = [d for d in s.discrepancies if d.status == "open"]
    return {
        "schema": SCHEMA,
        "source": "ExportSathi AI",
        "export_order_ref": external_ref or s.reference,
        "exportsathi_shipment_id": s.id,
        "status": s.status,
        "readiness_score": s.readiness_score,
        "exporter": {"name": seller.get("name") or g.get("seller"), "iec": seller.get("iec"), "gstin": seller.get("gstin"), "address": seller.get("address")},
        "buyer": {"name": buyer.get("name") or g.get("buyer"), "address": buyer.get("address"), "country": g.get("destination_country")},
        "terms": {"currency": g.get("currency"), "incoterm": g.get("incoterm"), "payment_terms": g.get("payment_terms"),
                  "port_of_loading": g.get("port_loading"), "port_of_discharge": g.get("port_discharge"), "final_destination": g.get("destination_country")},
        "references": {"invoice_no": g.get("commercial_invoice_doc_no"), "invoice_date": g.get("commercial_invoice_date"), "buyer_po_no": g.get("purchase_order_doc_no")},
        "items": [{"line": i + 1, "description": it.get("description"), "hs_code": it.get("hs_code"), "quantity": it.get("qty"), "uom": it.get("unit"),
                   "unit_price": it.get("unit_price"), "amount": it.get("amount"), "net_weight_kg": it.get("net_wt_kg"),
                   "gross_weight_kg": it.get("gross_wt_kg"), "packages": it.get("packages")} for i, it in enumerate(g.get("items") or [])],
        "totals": g.get("totals") or {},
        "documents": [{"id": d.id, "filename": d.filename, "type": d.doc_type, "format": d.source_format, "extraction": d.extraction_method} for d in s.documents],
        "discrepancies": {"open": len(open_issues), "critical_open": sum(1 for d in open_issues if d.severity == "critical"),
                          "items": [{"severity": d.severity, "field": d.field, "message": d.message, "suggested_value": (d.suggestion or {}).get("value")} for d in open_issues]},
        "compliance": {"actions_required": comp.get("action_count"), "fta": comp.get("fta"),
                       "registrations": [r["name"] for r in comp.get("registrations", []) if r.get("severity") == "action"],
                       "required_documents": [d["name"] for d in comp.get("documents", [])]},
        "incentives": {"estimated_total_inr": inc.get("total_benefit_inr"), "note": inc.get("note")},
        "links": {"workspace": f"{get_settings().public_base_url.rstrip('/')}/#/shipments/{s.id}",
                  "commercial_invoice_pdf": f"/api/shipments/{s.id}/generate/commercial_invoice",
                  "packing_list_pdf": f"/api/shipments/{s.id}/generate/packing_list",
                  "shipping_bill_json": f"/api/shipments/{s.id}/generate/shipping_bill_json"},
    }


def send(db: Session, s: Shipment, direction: str = "outbound", url: str | None = None, external_ref: str | None = None) -> IntegrationSync:
    st = get_settings()
    payload = build_payload(s, external_ref)
    rec = IntegrationSync(shipment_id=s.id, direction=direction, external_ref=payload["export_order_ref"], payload=payload)
    db.add(rec)
    if st.xportpro_mode == "off":
        rec.status, rec.response = "failed", {"error": "XportPRO integration is switched off"}
        return rec
    target = url or (f"{st.xportpro_base_url.rstrip('/')}/api/ai/exportsathi/results" if st.xportpro_mode == "live"
                     else f"{st.public_base_url.rstrip('/')}/xportpro-sandbox/api/ai/exportsathi/results")
    if st.xportpro_mode == "sandbox" and not url:
        from .sandbox import receive  # in-process: no network needed for the demo
        rec.status, rec.response = "sent", receive(db, payload)
        return rec
    try:
        r = httpx.post(target, json=payload, timeout=20, headers={"Authorization": f"Bearer {st.xportpro_api_key}", "X-Source": "ExportSathi"})
        rec.status = "sent" if r.status_code < 300 else "failed"
        rec.response = {"http_status": r.status_code, "body": r.text[:2000]}
    except Exception as exc:
        rec.status, rec.response = "failed", {"error": str(exc)}
    return rec


def fetch_documents(spec: list[dict]) -> list[tuple[str, bytes]]:
    """Inbound documents arrive as {filename, base64} or {filename, url}."""
    st = get_settings()
    files = []
    for d in spec:
        name = d.get("filename") or "document"
        if d.get("base64"):
            files.append((name, base64.b64decode(d["base64"])))
        elif d.get("url"):
            headers = {"Authorization": f"Bearer {st.xportpro_api_key}"} if st.xportpro_api_key else {}
            r = httpx.get(d["url"], timeout=30, headers=headers, follow_redirects=True)
            r.raise_for_status()
            files.append((name, r.content))
    return files
