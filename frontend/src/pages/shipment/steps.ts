import type { IntakeFields, Shipment, ShipmentSummary, StepKey } from "../../api";

export const STEPS: { key: StepKey; label: string; short: string }[] = [
  { key: "details", label: "Details", short: "shipment details" },
  { key: "hs", label: "HS code", short: "the HS code" },
  { key: "requirements", label: "Requirements", short: "requirements" },
  { key: "documents", label: "Documents", short: "documents" },
  { key: "check", label: "Check and correct", short: "the check" },
  { key: "approve", label: "Approve and export plan", short: "approval" },
];

export const FIELD_LABELS: [keyof IntakeFields, string][] = [
  ["product", "Product"], ["quantity", "Quantity"], ["fob_value", "Value"], ["origin_country", "Origin"], ["destination_country", "Destination"],
  ["port_loading", "Port of loading"], ["port_discharge", "Port of discharge"], ["transport_mode", "Transport mode"], ["incoterm", "Incoterm"],
];
const REQUIRED: (keyof IntakeFields)[] = ["product", "quantity", "fob_value", "destination_country", "port_loading", "port_discharge", "transport_mode", "incoterm"];

export const fromDocuments = (s: Shipment) => !s.intake?.fields || !s.intake?.raw_text;
export const missingFields = (s: Shipment) => (fromDocuments(s) ? [] : REQUIRED.filter((k) => s.intake.fields?.[k] == null || s.intake.fields?.[k] === ""));

/** Map a server step name (or an old ?tab= value) to a step of this page. */
export function toStep(v: string | null | undefined): StepKey | null {
  switch (v) {
    case "details": case "hs": case "requirements": case "documents": case "check": case "approve": return v;
    case "done": case "plan": case "generate": return "approve";
    case "crosscheck": case "issues": return "check";
    case "compliance": case "whatif": return "requirements";
    default: return null;
  }
}

export const hasDocType = (s: Shipment, t: string) => s.documents.some((d) => d.doc_type === t) || (s.documents.length > 0 && !!s.analysis?.covers?.includes(t)); // an "invoice cum packing list" is both
export const openFindings = (s: Shipment) => s.discrepancies.filter((d) => (d.status === "open" || d.status === "review") && d.severity !== "info");

export const unconfirmedLines = (s: Shipment) => s.discrepancies.filter((d) => d.code === "hs_line_unconfirmed" && d.status === "open");

export function stepDone(s: Shipment, k: StepKey): boolean {
  switch (k) {
    case "details": return missingFields(s).length === 0 && (!fromDocuments(s) || s.documents.length > 0);
    case "hs": return !!s.confirmed_hs && !unconfirmedLines(s).length;
    case "requirements": return !!s.confirmed_hs && (s.analysis?.readiness_detail?.pending_actions ?? []).length === 0 && !!s.analysis?.compliance;
    case "documents": return hasDocType(s, "commercial_invoice") && hasDocType(s, "packing_list");
    case "check": return s.documents.length > 0 && openFindings(s).length === 0;
    case "approve": return s.approval?.status === "approved";
  }
}

/** The step the server says is next; falls back to a local guess while the field is absent. */
export function currentStep(s: ShipmentSummary | Shipment): StepKey {
  const t = toStep(s.step);
  if (t) return t;
  if ("documents" in s) {
    if (s.documents.length === 0) return fromDocuments(s) ? "documents" : "details";
    if (!s.confirmed_hs) return "hs";
    if (!stepDone(s, "documents")) return "documents";
    if (openFindings(s).length) return "check";
    return "approve";
  }
  return s.open_issues > 0 ? "check" : s.document_count === 0 ? "documents" : "approve";
}

export function nextAction(s: ShipmentSummary | Shipment): string {
  if (s.next_action) return s.next_action;
  const k = currentStep(s);
  return ({ details: "Complete the shipment details", hs: "Confirm the HS code", requirements: "Review the requirements", documents: "Upload the missing documents",
    check: "Resolve the differences between documents", approve: s.approval_status === "approved" ? "Hand off for filing" : "Approve the shipment data" } as const)[k];
}

export const stepLabel = (s: ShipmentSummary | Shipment) => (s.step === "done" ? "Done" : STEPS.find((x) => x.key === currentStep(s))?.label ?? "");
export const approvalOf = (s: ShipmentSummary) => s.approval_status ?? (s.status === "verified" ? "approved" : "not_approved");
