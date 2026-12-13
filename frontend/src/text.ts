import { DOC_LABEL } from "./api";
import type { Activity } from "./api";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const asDate = (iso: string) => new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso + "Z"); // a stamp without a zone is UTC

/** "12 Dec, 3:46 pm" in the viewer's own time zone. */
export const fmtDateTime = (iso?: string | null) => {
  if (!iso) return "";
  const d = asDate(iso);
  return isNaN(+d) ? iso : d.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", hour12: true });
};

/** Turn every ISO date in a sentence into "1 May 2025". */
export const prettyDates = (t?: string | null) =>
  (t ?? "").replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g, (m, y, mo, d) => (+mo >= 1 && +mo <= 12 ? `${+d} ${MONTHS[+mo - 1]} ${y}` : m));

export const readinessWord = (v: number, blocked = false) => (blocked && v >= 90 ? "Not ready yet" : v >= 90 ? "Ready to hand off" : v >= 60 ? "Nearly ready" : "Not ready");

const niceFile = (f: string) => f.replace(/\.[a-z0-9]+$/i, "").replace(/^\d+[_\- ]+/, "").replace(/[_]+/g, " ").trim();
const docWord = (t?: unknown) => (typeof t === "string" ? (DOC_LABEL[t] ?? t.replace(/_/g, " ")).toLowerCase() : "");
const str = (v: unknown) => (typeof v === "string" || typeof v === "number" ? String(v) : "");

export interface ActivityLine { key: string; text: string; at: string; shipment_id: number | null; reference: string | null }

export function describeActivity(rows: Activity[]): ActivityLine[] {
  const out: (ActivityLine & { sig: string; n: number; one: string })[] = [];
  for (const a of rows) {
    const d = (a.detail && typeof a.detail === "object" ? a.detail : {}) as Record<string, unknown>;
    let one = a.label ?? a.action.replace(/_/g, " ");
    let many: ((n: number) => string) | null = null;
    switch (a.action) {
      case "document_processed": {
        const name = niceFile(str(d.filename)), t = docWord(d.doc_type);
        one = `Read ${name || "a document"}${t && t !== "unclassified" ? ` (${t})` : ""}`; many = (n) => `${n} documents read`; break;
      }
      case "document_generated": {
        const k = str(d.kind).replace(/_/g, " ");
        one = `Generated ${k || "a document"}${d.version ? `, version ${str(d.version)}` : ""}${d.approved === false ? ", draft" : ""}`; many = (n) => `${n} documents generated`; break;
      }
      case "hs_confirmed_by_exporter": one = `Confirmed HS code ${str(d.hs_code)}${d.line ? ` for ${str(d.line)}` : ""}`.trim(); break;
      case "suggestion_applied": one = "Applied a suggested correction"; many = (n) => `${n} corrections applied`; break;
      case "shipment_created": case "shipment_created_from_request": one = "Shipment created"; break;
      case "data_approved": one = `Data approved${str(d.by ?? d.name) ? ` by ${str(d.by ?? d.name)}` : ""}`; break;
      case "approval_superseded": one = "Approval withdrawn because the data changed"; break;
      case "sent_to_xport_replica": one = `Sent to the XportPRO replica${str(d.job) ? ` (${str(d.job)})` : ""}`; break;
      case "shipping_details_saved": one = "Shipping Bill and BL / AWB details saved"; break;
      case "bank_documents_sent": one = "Documents sent to the bank"; break;
      case "payment_recorded": one = "Payment recorded"; break;
      case "payment_removed": one = "Payment entry removed"; break;
      case "registration_saved": one = `Registration saved${str(d.kind) ? `: ${str(d.kind)}` : ""}`; break;
    }
    const minute = asDate(a.at).toISOString().slice(0, 16);
    const sig = `${a.action}|${a.shipment_id}|${minute}`;
    const prev = out[out.length - 1];
    if (many && prev && prev.sig === sig) { prev.n += 1; prev.text = many(prev.n); continue; }
    out.push({ key: `${sig}|${out.length}`, text: one, at: a.at, shipment_id: a.shipment_id, reference: a.reference, sig, n: 1, one });
  }
  return out;
}

export const stakeText = (a?: { amount: number; currency: string; inr: number | null } | null) =>
  a ? `${a.currency} ${Math.abs(a.amount).toLocaleString("en-IN", { maximumFractionDigits: 2 })}${a.inr != null ? ` (about ₹${Math.round(Math.abs(a.inr)).toLocaleString("en-IN")})` : ""}` : "";
export const plural = (n: number, one: string, many = one + "s") => `${n} ${n === 1 ? one : many}`;

/** Same rules as the server: a reason has at least 10 characters and 2 words, a name at least 2 characters, with letters of any language. */
export const REASON_RULE = "At least 10 characters and two words.";
export const realReason = (v: string) => v.trim().length >= 10 && v.trim().split(/\s+/).filter((w) => /\p{L}/u.test(w)).length >= 2;
export const realName = (v: string) => v.trim().length >= 2 && /\p{L}/u.test(v);
