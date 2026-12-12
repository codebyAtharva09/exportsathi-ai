/** Typed client for the ExportSathi API. */
export const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? "";

export interface Party { name?: string; address?: string | null; country?: string | null; iec?: string | null; gstin?: string | null }
export interface Item {
  description?: string; hs_code?: string | null; qty?: number | null; unit?: string | null; unit_price?: number | null;
  amount?: number | null; net_wt_kg?: number | null; gross_wt_kg?: number | null; packages?: number | null; present_in?: string[];
}
export interface Fields {
  doc_no?: string; date?: string; buyer?: Party; seller?: Party; currency?: string; incoterm?: string; port_loading?: string;
  port_discharge?: string; destination_country?: string; payment_terms?: string; hs_codes?: string[]; items?: Item[];
  totals?: Record<string, number>; _warnings?: string[];
}
export interface DocumentT {
  id: number; shipment_id: number; filename: string; source_format: string; doc_type: string; doc_type_confidence: number;
  fields: Fields; field_confidence: Record<string, number>; extraction_method: string; status: string; parent_id: number | null; created_at: string;
}
export interface Discrepancy {
  id: number; code: string; severity: "critical" | "warning" | "info"; field: string; item_index: number | null; message: string;
  values: Record<string, unknown>; suggestion: { value?: unknown; reason?: string; apply_to?: number[] }; status: string;
}
export interface Compliance {
  rule_version: string; fta: string | null; action_count: number;
  policies: { hs_code: string; description: string; policy: string; note: string; epc: string; source: string; severity: string }[];
  documents: { name: string; note?: string; scope: string }[];
  registrations: { name: string; source?: string; severity: string; scope: string }[];
  destination_rules: { name: string; severity: string; source: string }[];
}
export interface Incentives {
  fx_rate: number; currency: string; total_benefit_inr: number; note: string;
  lines: { hs_code: string; description: string; fob_inr: number; schemes: { scheme: string; rate_pct: number; benefit_inr: number }[] }[];
  other_schemes: { code: string; name: string; source: string; basis: string }[];
}
export interface ShipmentSummary {
  id: number; reference: string; title: string; exporter: string; buyer: string; destination_country: string; status: string;
  readiness_score: number; created_at: string; updated_at: string; document_count: number; open_issues: number;
}
export interface Golden {
  buyer?: string; seller?: string; currency?: string; incoterm?: string; payment_terms?: string; port_loading?: string; port_discharge?: string;
  destination_country?: string; items?: Item[]; totals?: Record<string, number>; sources?: Record<string, string>;
  seller_details?: Party; buyer_details?: Party; [k: string]: unknown;
}
export interface Shipment extends ShipmentSummary {
  golden_record: Golden;
  analysis: { counts?: Record<string, number>; documents_used?: Record<string, number>; compliance?: Compliance; incentives?: Incentives; readiness?: number };
  documents: DocumentT[]; discrepancies: Discrepancy[];
}
export interface Stats { shipments: number; documents: number; verified: number; avg_readiness: number; issues_caught: number; issues_resolved: number; incentives_surfaced_inr: number }
export interface Health { status: string; app: string; llm: string; ocr: boolean; rule_version: string }
export interface SearchHit { doc_id: number; shipment_id: number; filename: string; doc_type: string; buyer: string; hs_codes: string; snip: string }
export interface HsHit { hs_code: string; description: string; chapter: string; policy: string; policy_note: string; epc: string; rodtep_rate: string; drawback_rate: string; score: number }

export interface XpStatus { mode: string; target: string | null; webhook_url: string; embed_url: string; schema: string; configured: boolean; signed_webhooks: boolean }
export interface XpOrder { export_order_ref: string; received_at: string; status: string; readiness: number; buyer: string; invoice_value: number; currency: string; open_issues: number; incentives_inr: number }

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(BASE + path, init);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail ?? msg; } catch { /* not json */ }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r.json() as Promise<T>;
}
const post = <T,>(path: string, body?: unknown) =>
  req<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });

export const api = {
  health: () => req<Health>("/api/health"),
  stats: () => req<Stats>("/api/stats"),
  shipments: () => req<ShipmentSummary[]>("/api/shipments"),
  shipment: (id: number) => req<Shipment>(`/api/shipments/${id}`),
  createShipment: (title: string) => post<ShipmentSummary>("/api/shipments", { title }),
  deleteShipment: (id: number) => req(`/api/shipments/${id}`, { method: "DELETE" }),
  upload: (id: number, files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    return req<DocumentT[]>(`/api/shipments/${id}/documents`, { method: "POST", body: fd });
  },
  act: (sid: number, did: number, action: "apply" | "ignore" | "reopen") => post<{ readiness: number }>(`/api/shipments/${sid}/discrepancies/${did}`, { action }),
  fixAll: (sid: number) => post<{ applied: number; readiness: number; status: string }>(`/api/shipments/${sid}/fix-all`),
  audit: (sid: number) => req<{ action: string; detail: Record<string, unknown>; at: string }[]>(`/api/shipments/${sid}/audit`),
  similar: (sid: number) => req<(ShipmentSummary & { reasons: string[] })[]>(`/api/shipments/${sid}/similar`),
  docText: (did: number) => req<{ text: string }>(`/api/documents/${did}/text`),
  shippingBill: (sid: number) => req<Record<string, unknown>>(`/api/shipments/${sid}/generate/shipping_bill_json`),
  search: (q: string, docType?: string) => req<SearchHit[]>(`/api/search?q=${encodeURIComponent(q)}${docType ? `&doc_type=${docType}` : ""}`),
  hs: (q: string) => req<HsHit[]>(`/api/hs/search?q=${encodeURIComponent(q)}&limit=6`),
  seed: (set = "basmati") => post<{ shipment_id: number }>(`/api/demo/seed?set=${set}`),
  samples: () => req<{ name: string; size: number }[]>("/api/demo/samples"),
  xpStatus: () => req<XpStatus>("/api/integrations/xportpro/status"),
  xpPush: (sid: number) => post<{ status: string; export_order_ref: string; response: Record<string, unknown> }>(`/api/integrations/xportpro/push/${sid}`),
  xpHistory: (sid: number) => req<{ id: number; direction: string; status: string; ref: string; at: string; response: Record<string, unknown> }[]>(`/api/integrations/xportpro/history/${sid}`),
  xpOrders: () => req<XpOrder[]>("/xportpro-sandbox/export-orders"),
  fileUrl: (did: number) => `${BASE}/api/documents/${did}/file`,
  genUrl: (sid: number, kind: string) => `${BASE}/api/shipments/${sid}/generate/${kind}`,
  sampleUrl: (name: string) => `${BASE}/api/demo/samples/${encodeURIComponent(name)}`,
};

export const DOC_LABEL: Record<string, string> = {
  purchase_order: "Purchase Order", commercial_invoice: "Commercial Invoice", packing_list: "Packing List",
  shipping_instructions: "Shipping Instructions", proforma_invoice: "Proforma Invoice", unknown: "Unclassified",
};
export const DOC_SHORT: Record<string, string> = {
  purchase_order: "PO", commercial_invoice: "Invoice", packing_list: "Packing List", shipping_instructions: "Shipping Instr.", proforma_invoice: "Proforma",
};
export const inr = (n?: number) => "₹" + Math.round(n ?? 0).toLocaleString("en-IN");
export const num = (n: unknown) => (typeof n === "number" ? n.toLocaleString("en-IN", { maximumFractionDigits: 2 }) : n == null ? "—" : String(n));
