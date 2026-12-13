/** Typed client for the LogiSEAL API. */
export const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? "";

export interface Party { name?: string; address?: string | null; country?: string | null; iec?: string | null; gstin?: string | null }
export interface Item {
  description?: string; hs_code?: string | null; qty?: number | null; unit?: string | null; unit_price?: number | null;
  amount?: number | null; net_wt_kg?: number | null; gross_wt_kg?: number | null; packages?: number | null; present_in?: string[];
}
export interface Correction { path: string; from: unknown; to: unknown; reason?: string }
export interface Fields {
  doc_no?: string; date?: string; buyer?: Party; seller?: Party; currency?: string; incoterm?: string; port_loading?: string;
  port_discharge?: string; destination_country?: string; payment_terms?: string; bank_account?: string; swift?: string; hs_codes?: string[]; items?: Item[];
  totals?: Record<string, number>; _warnings?: string[];
  _corrections?: Correction[];
}
export interface DocumentT {
  id: number; shipment_id: number; filename: string; source_format: string; doc_type: string; doc_type_confidence: number;
  fields: Fields; field_confidence: Record<string, number>; extraction_method: string; status: string; parent_id: number | null; created_at: string;
}
export interface Impact { amount: number; currency: string; inr: number | null; rodtep_inr?: number | null; basis: string }
export interface AtStake { amount: number; currency: string; inr: number | null }
export interface Discrepancy {
  id: number; code: string; severity: "critical" | "warning" | "info"; field: string; item_index: number | null; message: string;
  impact?: Impact | null;
  values: Record<string, unknown>; suggestion: { value?: unknown; reason?: string; apply_to?: number[]; citation?: Citation }; status: string;
}
export interface Compliance {
  rule_version: string; fta: string | null; action_count: number;
  policies: { hs_code: string; name?: string | null; title?: string; description: string; policy: string; note: string; epc: string; source: string; severity: string; verified?: boolean; verification?: string; citations?: Citation[]; caveat?: string | null; replaced_by?: string[] }[];
  documents: { name: string; note?: string; scope: string }[];
  registrations: { name: string; source?: string; severity: string; scope: string; verified?: boolean; on_file?: boolean }[];
  destination_rules: { name: string; severity: string; source: string }[];
}
export interface Citation { doc_id: string; title: string; authority?: string; page: number; url: string; effective_date?: string | null; publication_date?: string | null; verification: "verified_on_page" | "not_found_on_page" | "source_unavailable"; missing?: string[] }
export interface Scheme { scheme: string; appendix?: string | null; status: "estimated" | "needs_input" | "rate_found_not_applied" | "rate_unavailable" | "indicative"; rate_pct: number | null; rate_text?: string; benefit_inr: number | null; basis: string; message?: string; reason?: string; source?: string | null; effective_date?: string | null; citations?: Citation[] }
export interface SourceDoc { id: string; file: string; title: string; authority: string; url: string; publication_date: string | null; effective_date: string | null; status: string; notes: string; pages?: number; text_layer?: string; sha256?: string }
export interface SourcesInfo { manifest_version: string; policy: string; index: { status: string; pages?: number; chunks?: number; ocr_pages?: number; retrieval: string; embeddings: string; error?: string | null }; documents: SourceDoc[]; unavailable: { id: string; title: string; authority: string; reason: string }[] }
export interface SourceHit extends Citation { score: number; snippet: string; file: string }
export interface Incentives {
  as_of?: string; exporter_category?: string | null; exporter_categories?: Record<string, string>;
  status: "verified" | "needs_input" | "cited_not_calculated" | "unavailable"; fx_rate: number | null; fx_note: string; fx_entered?: boolean; currency: string; total_benefit_inr: number | null; note: string;
  lines: { hs_code: string; description: string; fob_inr: number | null; schemes: Scheme[] }[];
  other_schemes: { code: string; name: string; source: string; basis: string }[];
}
export interface HsMemory { label: string; reference?: string; approved_at?: string; product?: string }
export interface HsNarrow { question: string; heading?: string; options: { hs_code: string; label: string }[] }
export interface HsMemoryRemoved extends HsMemory { hs_code: string; replaced_by: string[]; effective?: string }
export interface HsCandidate { memory?: HsMemory; hs_code: string; description: string; chapter: string; confidence: number; confidence_label: string; policy: string; policy_verified: boolean; reasons: string[]; source: string }
export interface HsRecommendation { candidates: HsCandidate[]; needs_clarification: boolean; question: string | null; rule?: string; no_match?: boolean; narrow?: HsNarrow; memory_removed?: HsMemoryRemoved }
export interface IntakeFields {
  product?: string; specifications?: string[]; quantity?: { value: number; unit: string; kg?: number }; fob_value?: { amount: number; currency: string | null; raw?: string; inr?: number | null; basis?: string | null };
  origin_country?: string; destination_country?: string; port_loading?: string; port_discharge?: string; transport_mode?: string; incoterm?: string;
}
export interface IntakeParse { raw_text: string; fields: IntakeFields; source: Record<string, string>; missing: string[]; questions: { field: string; question: string }[]; hs: HsRecommendation }
export interface Readiness {
  score: number; method: string; factors: { key: string; label: string; points: number; fix: string }[];
  what_if: { action: string; key: string; item?: string; gain: number; score_after: number }[];
  blocking: string[]; completed_checks: string[]; pending_actions: string[]; completed_actions: string[];
}
export interface ShipmentSummary {
  id: number; reference: string; title: string; exporter: string; buyer: string; destination_country: string; status: string;
  readiness_score: number; created_at: string; updated_at: string; document_count: number; open_issues: number;
  product?: string; approval_status?: "not_approved" | "approved" | "superseded"; step?: StepKey | "done"; next_action?: string; at_stake?: AtStake | null;
  priority?: { score: number; level: "high" | "medium" | "low" | "done"; reasons: string[] } | null;
}
export type StepKey = "details" | "hs" | "requirements" | "documents" | "check" | "approve";
export interface Activity { at: string; action: string; label?: string; shipment_id: number | null; reference: string | null; detail: Record<string, unknown> | string | null }
export interface Golden {
  buyer?: string; seller?: string; currency?: string; incoterm?: string; payment_terms?: string; port_loading?: string; port_discharge?: string;
  destination_country?: string; items?: Item[]; totals?: Record<string, number>; sources?: Record<string, string>;
  seller_details?: Party; buyer_details?: Party; purchase_order_doc_no?: string; commercial_invoice_doc_no?: string; [k: string]: unknown;
}
export interface Approval { status: "not_approved" | "approved" | "superseded"; by?: string | null; role?: string | null; at?: string | null; blockers: string[]; bank_change?: { now: string; before: string; reference: string; reason: string } | null; broken_at?: string | null }
export interface Shipment extends ShipmentSummary {
  approval?: Approval;
  intake: { raw_text?: string; fields?: IntakeFields; source?: Record<string, string>; completed_actions?: string[]; hs_lines?: Record<string, string> };
  hs_recommendation: HsRecommendation; confirmed_hs: string;
  golden_record: Golden;
  analysis: { counts?: Record<string, number>; documents_used?: Record<string, number>; compliance?: Compliance; incentives?: Incentives; readiness?: number; readiness_detail?: Readiness; credit?: CreditReport | null; root_causes?: RootCauseReport | null; covers?: string[] };
  documents: DocumentT[]; discrepancies: Discrepancy[];
}
export interface CreditReport {
  document_id: number; number: string | null; currency: string | null; amount: number | null; passed: number; problems: number; amend: number; unread: string[]; note: string;
  latest_shipment: string | null; expiry: string | null; present_by: string | null; days_to_present: number | null; checked_on: string;
  checks: { key: string; label: string; basis: string; credit: string; document: string; status: "ok" | "problem" | "unknown"; action: string; amend: boolean }[];
  documents: { kind: string; name: string; wording: string; status: string }[];
}
export interface RootCauseReport {
  differences: number; proofs: string[];
  causes: { title: string; detail: string; document_id: number | null; severity: string; covers: [string, string, number | null][]; effect?: { amount: number; currency: string } }[];
}
export interface Stats { shipments: number; documents: number; verified: number; avg_readiness: number; issues_caught: number; issues_resolved: number; incentives_surfaced_inr: number }
export interface Health { status: string; app: string; llm: string; ocr: boolean; rule_version: string }
export interface SearchHit { doc_id: number; shipment_id: number; filename: string; doc_type: string; buyer: string; hs_codes: string; snip: string; partial?: boolean; reference: string; title: string; shipment_buyer: string; approved: boolean; added: string; doc_no?: string | null; doc_date?: string | null }
export interface BuyerHistory { buyer: string; earlier: number; approved: number; rows: { label: string; now: string; before: string; same: boolean; note: string; alert: boolean; shipment_id: number; reference: string; approved_at: string }[]; mistakes: { label: string; shipments: number }[] }
export interface HsHit { hs_code: string; description: string; chapter: string; policy: string; policy_note: string; epc: string; rodtep_rate?: string | null; drawback_rate?: string | null; score: number; heading?: string; heading_only?: boolean; matched?: string; memory?: HsMemory }
export interface HsGuided { results: HsHit[]; narrow: HsNarrow | null; memory_removed: HsMemoryRemoved | null }


export interface GeneratedDoc { id: number; kind: string; title: string; version: number; approved_by: string | null; created_at: string; status: "draft" | "approved" | "superseded"; needs_regeneration: boolean }
export interface RadarAffected { id: number; reference: string; title: string; reason: string; impact_inr: number | null }
export interface RadarEvent { id: number | string; kind: string; title: string; effective: string; summary: string; chapters: string[]; citation: Citation | null; affected: RadarAffected[] }
export interface PassportEntry { id: number; kind: string; number: string; valid_to: string | null; days_left: number | null; status: "valid" | "expiring" | "expired" | "no expiry" }
export interface Passport { kinds: string[]; registrations: PassportEntry[]; shipments_rechecked?: number }
export interface WhatIf {
  hs_codes: string[]; note: string;
  markets: { destination: string; current: boolean; fta: string | null; origin_certificate: string | null; actions: string[] }[];
  categories: { category: string; label: string; total_inr: number | null; rates: number[] }[];
}
export interface DgftNotification { number: string; title: string; date: string; url: string | null; topic: string; codes: string[]; reviewed: boolean; shipments: { id: number; reference: string; title: string; reason: string }[] }
export interface FxRates { source: string; number: string; effective: string; checked_at: string | null; error: string | null; changed: { from: string; to: string } | null; shipments_updated: number; rates: { currency: string; export: number; import: number }[] }
export interface DgftWatch { source: string; checked_at: string | null; error: string | null; total: number; not_reviewed: number; notifications: DgftNotification[] }
export interface ReqNode { id: string; col: number; type: string; label: string; detail: string; verified: boolean; citations: Citation[]; source: string }
export interface ReqEdge { from: string; to: string; why: string }
export interface ReqMap { hs_code: string; destination: string; nodes: ReqNode[]; edges: ReqEdge[] }
export interface Masters {
  customers: { name: string; address?: string; country?: string; port_discharge?: string; incoterm?: string; currency?: string; shipments?: number; last_reference?: string }[];
  exporters: { name: string; address?: string; iec?: string; gstin?: string; country?: string; port_discharge?: string; incoterm?: string; currency?: string; shipments: number; last_reference?: string }[];
  products: { description: string; hs_code?: string; unit?: string; last_price?: number | null; currency?: string; last_reference?: string }[];
}

export type XStage = "inquiry" | "inward_po" | "pre_shipment" | "post_shipment" | "realization" | "closed";
export interface XRow {
  shipment_id: number; job_no: string | null; reference: string; title: string; buyer: string; destination: string; po_no: string | null; invoice_no: string | null;
  stage: XStage; next_action: string; stale: boolean; due_date: string | null; overdue: boolean;
  currency: string | null; invoice_value: number | null; received: number | null; balance: number | null;
}
export interface XRegister { stages: { key: XStage; label: string; count: number }[]; rows: XRow[]; outstanding: { currency: string; amount: number }[] }
export interface XHandoff {
  approval: { by: string | null }; exporter: Record<string, string>; buyer: Record<string, string>; terms: Record<string, string>; references: Record<string, string>; totals: Record<string, number>;
  items: { line: number; description?: string; hs_code?: string; quantity?: number; unit?: string; unit_price?: number; amount?: number }[];
}
export interface XJob extends XRow {
  stages: { key: XStage; label: string }[]; approval: { status: string; by: string | null; blockers: string[] };
  job: { data: XHandoff; received_at: string; values_filled: number; shipping: Record<string, string>; bank: { sent_date?: string; due_date?: string };
    receipts: { id: number; date: string; amount: number; reference: string }[]; found: Record<string, { value: string; from: string }> } | null;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(BASE + path, init).catch(() => { throw new Error("the LogiSEAL server could not be reached"); });
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail ?? msg; } catch { /* not json */ }
    if (Array.isArray(msg)) msg = msg.map((m: { loc?: unknown[]; msg?: string }) => `${(m.loc ?? []).filter((x) => x !== "body").join(".")}: ${m.msg ?? ""}`).join("; ");
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r.json() as Promise<T>;
}
const post = <T,>(path: string, body?: unknown) =>
  req<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
const put = <T,>(path: string, body: unknown) => req<T>(path, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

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
  act: (sid: number, did: number, action: "apply" | "ignore" | "reopen" | "review" | "edit", value?: string, reason?: string) => post<{ readiness: number }>(`/api/shipments/${sid}/discrepancies/${did}`, { action, value, reason }),
  removeDocument: (did: number) => req<{ removed: number; readiness: number }>(`/api/documents/${did}`, { method: "DELETE" }),
  fixAll: (sid: number) => post<{ applied: number; readiness: number; status: string }>(`/api/shipments/${sid}/fix-all`),
  audit: (sid: number) => req<{ action: string; detail: Record<string, unknown>; at: string }[]>(`/api/shipments/${sid}/audit`),
  similar: (sid: number) => req<(ShipmentSummary & { reasons: string[] })[]>(`/api/shipments/${sid}/similar`),
  docText: (did: number) => req<{ text: string }>(`/api/documents/${did}/text`),
  shippingBill: (sid: number) => req<Record<string, unknown>>(`/api/shipments/${sid}/generate/shipping_bill_json`),
  search: (q: string, f: { type?: string; buyer?: string; approved?: boolean } = {}) =>
    req<SearchHit[]>(`/api/search?q=${encodeURIComponent(q)}${f.type ? `&doc_type=${f.type}` : ""}${f.buyer ? `&buyer=${encodeURIComponent(f.buyer)}` : ""}${f.approved ? "&approved=true" : ""}`),
  history: (sid: number) => req<BuyerHistory>(`/api/shipments/${sid}/history`),
  hs: (q: string) => req<HsHit[]>(`/api/hs/search?q=${encodeURIComponent(q)}&limit=6`),
  hsGuided: (q: string) => req<HsGuided>(`/api/hs/search?q=${encodeURIComponent(q)}&limit=6&guided=true`),
  seed: (set = "basmati") => post<{ shipment_id: number }>(`/api/demo/seed?set=${set}`),
  samples: () => req<{ name: string; size: number }[]>("/api/demo/samples"),
  parseIntake: (text: string) => post<IntakeParse>("/api/intake/parse", { text }),
  fromIntake: (text: string) => post<Shipment>("/api/shipments/from-intake", { text }),
  updateIntake: (sid: number, fields: Partial<IntakeFields>) => req<Shipment>(`/api/shipments/${sid}/intake`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ fields }) }),
  confirmHs: (sid: number, hs_code: string, line?: string) => post<Shipment>(`/api/shipments/${sid}/hs/confirm`, line ? { hs_code, line } : { hs_code }),
  setFx: (sid: number, currency: string, rate: number, reference: string) => post<Shipment>(`/api/shipments/${sid}/exchange-rate`, { currency, rate, reference }),
  setCategory: (sid: number, category: string) => post<Shipment>(`/api/shipments/${sid}/exporter-category`, { category }),
  toggleAction: (sid: number, name: string, done: boolean) => post<Shipment>(`/api/shipments/${sid}/actions`, { name, done }),
  planUrl: (sid: number) => `${BASE}/api/shipments/${sid}/export-plan.pdf`,
  proofPackUrl: (sid: number) => `${BASE}/api/shipments/${sid}/proof-pack.pdf`,
  sources: () => req<SourcesInfo>("/api/sources"),
  sourceSearch: (q: string) => req<{ query: string; hits: SourceHit[] }>(`/api/sources/search?q=${encodeURIComponent(q)}&k=10`),
  sourceFileUrl: (docId: string, page?: number) => `${BASE}/api/sources/${docId}/file${page ? `#page=${page}` : ""}`,
  approve: (sid: number, name: string, role: string, bank_reason?: string) => post<Shipment>(`/api/shipments/${sid}/approve`, { name, role, bank_reason }),
  correctionRequest: (sid: number, docType: string) => req<{ to_role: string; subject: string; body: string; items: number }>(`/api/shipments/${sid}/correction-request?doc_type=${encodeURIComponent(docType)}`),
  highlight: (did: number, field: string) => req<Highlight>(`/api/documents/${did}/highlight?field=${encodeURIComponent(field)}`),
  quality: () => req<Record<string, unknown>>("/api/quality"),
  activity: (limit = 12) => req<Activity[]>(`/api/activity?limit=${limit}`),
  generated: (sid: number) => req<GeneratedDoc[]>(`/api/shipments/${sid}/generated`),
  generatedFileUrl: (gid: number) => `${BASE}/api/generated/${gid}/file`,
  workbookUrl: (ref: string) => `${BASE}/api/v1/shipments/${encodeURIComponent(ref)}/workbook`,
  provenance: (did: number) => req<Record<string, string>>(`/api/documents/${did}/provenance`),
  radar: () => req<{ events: RadarEvent[] }>("/api/radar"),
  fxLast: () => req<FxRates>("/api/radar/fx"),
  fxCheck: () => post<FxRates>("/api/radar/fx"),
  dgftLast: () => req<DgftWatch>("/api/radar/dgft"),
  dgftCheck: () => post<DgftWatch>("/api/radar/dgft"),
  passport: () => req<Passport>("/api/passport"),
  addRegistration: (kind: string, number: string, valid_to: string | null) => post<Passport>("/api/passport", { kind, number, valid_to }),
  deleteRegistration: (id: number) => req<Passport>(`/api/passport/${id}`, { method: "DELETE" }),
  whatIf: (sid: number) => req<WhatIf>(`/api/shipments/${sid}/what-if`),
  reqMap: (hs: string, destination: string, category?: string) => req<ReqMap>(`/api/requirement-map?hs=${encodeURIComponent(hs)}&destination=${encodeURIComponent(destination)}${category ? `&category=${encodeURIComponent(category)}` : ""}`),
  xRegister: () => req<XRegister>("/api/xport/register"),
  xJob: (sid: number) => req<XJob>(`/api/xport/jobs/${sid}`),
  xSend: (sid: number) => post<XJob>(`/api/xport/jobs/${sid}`),
  xShipping: (sid: number, b: Record<string, string>) => put<XJob>(`/api/xport/jobs/${sid}/shipping`, b),
  xBank: (sid: number, b: { sent_date: string; due_date: string }) => put<XJob>(`/api/xport/jobs/${sid}/bank`, b),
  xReceipt: (sid: number, b: { date: string; amount: number; reference: string }) => post<XJob>(`/api/xport/jobs/${sid}/receipts`, b),
  xRemoveReceipt: (sid: number, rid: number) => req<XJob>(`/api/xport/jobs/${sid}/receipts/${rid}`, { method: "DELETE" }),
  xAdviceUrl: (sid: number) => `${BASE}/api/xport/jobs/${sid}/shipment-advice.pdf`,
  masters: () => req<Masters>("/api/masters"),
  compliance: (hs: string, destination: string) => req<Compliance>(`/api/compliance?hs=${encodeURIComponent(hs)}&destination=${encodeURIComponent(destination)}`),
  fileUrl: (did: number) => `${BASE}/api/documents/${did}/file`,
  genUrl: (sid: number, kind: string) => `${BASE}/api/shipments/${sid}/generate/${kind}`,
  sampleUrl: (name: string) => `${BASE}/api/demo/samples/${encodeURIComponent(name)}`,
};

export const DOC_LABEL: Record<string, string> = {
  purchase_order: "Purchase Order", commercial_invoice: "Commercial Invoice", packing_list: "Packing List",
  shipping_instructions: "Shipping Instructions", proforma_invoice: "Proforma Invoice", supplier_invoice: "Supplier Invoice",
  shipping_bill: "Shipping Bill", transport_document: "Bill of Lading / Air Waybill", letter_of_credit: "Letter of Credit", unknown: "Unclassified",
};
export const DOC_SHORT: Record<string, string> = {
  purchase_order: "PO", commercial_invoice: "Invoice", packing_list: "Packing List", shipping_instructions: "Shipping Instr.", proforma_invoice: "Proforma",
  supplier_invoice: "Supplier inv.", shipping_bill: "Shipping Bill", transport_document: "BL / AWB", letter_of_credit: "Credit",
};
export interface Highlight { page: number; width: number; height: number; image: string; boxes: number[][] }
export const inr = (n?: number) => "₹" + Math.round(n ?? 0).toLocaleString("en-IN");
export const num = (n: unknown) => (typeof n === "number" ? n.toLocaleString("en-IN", { maximumFractionDigits: 2 }) : n == null ? "—" : String(n));
export const fmtDate = (d?: string | null) => (d ? new Date(d).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" }) : "—");
