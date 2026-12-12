import { useMemo } from "react";
import { DOC_SHORT, num } from "../../api";
import type { DocumentT, Item, Shipment } from "../../api";
import { Badge } from "../../ui";

// The supplier invoice (other parties, other price) is left out of the matrix; it is only checked for the quantity bought.
const ORDER = ["purchase_order", "proforma_invoice", "commercial_invoice", "packing_list", "shipping_instructions", "shipping_bill", "transport_document"];
// The Shipping Bill and the Bill of Lading / Air Waybill are compared only on the fields they state (same rule as the server).
const ONLY: Record<string, string[]> = {
  transport_document: ["buyer", "seller", "port_loading", "port_discharge", "destination_country", "totals.gross_wt_kg", "totals.packages"],
  shipping_bill: ["seller", "port_loading", "port_discharge", "destination_country", "currency", "hs_code", "qty", "totals.amount"],
};
const takesPart = (d: DocumentT, key: string) => !ONLY[d.doc_type] || ONLY[d.doc_type].includes(key);
/* ------------------------------------------------------------------ Cross-check matrix */
const country = (v: unknown) => String(v ?? "").toLowerCase().replace(/united kingdom|great britain/g, "uk").replace(/united arab emirates|\bu\.a\.e\.?/g, "uae").replace(/united states( of america)?/g, "usa");
const norm = (v: unknown) => country(v).replace(/\b(pvt|private|ltd|limited|llc|l l c|co|inc|the|port|of)\b/g, " ").replace(/[^a-z0-9]/g, "");
const tokens = (v: unknown) => new Set(country(v).replace(/\(.*?\)/g, " ").replace(/\b([a-z])\.(?=[a-z]\.)/g, "$1")
  .split(/[^a-z0-9]+/).map((t) => t.replace(/s$/, "")).filter((t) => t.length > 1 && !["pvt", "private", "ltd", "limited", "llc", "co", "inc", "the", "port", "of"].includes(t)));
// Only rounding is forgiven, with the same limits as the server (services/reconcile.py).
const rounding = (key: string, m: number) => key.endsWith("amount") ? Math.max(0.01, Math.min(1, 0.005 * m), 0.0001 * m)
  : key.endsWith("unit_price") || key.endsWith("wt_kg") ? Math.max(0.001 * m, 0.0001) : key.endsWith("packages") ? 0.01 : Math.max(0.001, 0.0001 * m);
// Codes must match exactly: a 6-digit HS code does not agree with the 8-digit one.
const EXACT = ["hs_code", "currency", "incoterm"];
export function agree(a: unknown, b: unknown, key = "") {
  if (a == null || b == null || a === "" || b === "") return null;
  if (typeof a === "number" && typeof b === "number") return Math.abs(a - b) <= rounding(key, Math.max(Math.abs(a), Math.abs(b))) + 1e-9;
  if (EXACT.includes(key)) return String(a).trim().toUpperCase() === String(b).trim().toUpperCase();
  const x = norm(a), y = norm(b);
  if (x === y || x.includes(y) || y.includes(x)) return true;
  const A = tokens(a), B = tokens(b);
  const inter = [...A].filter((t) => B.has(t)).length;
  return Math.min(A.size, B.size) > 0 && inter / Math.min(A.size, B.size) >= 0.75;
}

export function CrossCheck({ s }: { s: Shipment }) {
  const docs = useMemo(() => {
    const used = s.analysis?.documents_used ?? {};
    const pick = (Object.values(used).map((id) => s.documents.find((d) => d.id === id)).filter(Boolean) as DocumentT[]).filter((d) => ORDER.includes(d.doc_type));
    return pick.sort((a, b) => ORDER.indexOf(a.doc_type) - ORDER.indexOf(b.doc_type));
  }, [s]);
  const g = s.golden_record;
  if (!docs.length) return <div className="empty">Upload documents to see the cross-check.</div>;

  const itemOf = (d: DocumentT, gi: Item) => {
    const items = d.fields.items ?? [];
    return items.find((it) => norm(it.description) === norm(gi.description)) ??
      items.find((it) => norm(it.description).includes(norm(gi.description).slice(0, 10)));
  };
  type Row = { label: string; key: string; gold: unknown; get: (d: DocumentT) => unknown } | { section: string };
  const rows: Row[] = [
    { section: "Parties & terms" },
    { label: "Buyer / consignee", key: "buyer", gold: g.buyer, get: (d) => d.fields.buyer?.name },
    { label: "Seller / exporter", key: "seller", gold: g.seller, get: (d) => d.fields.seller?.name },
    { label: "Currency", key: "currency", gold: g.currency, get: (d) => d.fields.currency },
    { label: "Incoterm", key: "incoterm", gold: g.incoterm, get: (d) => d.fields.incoterm },
    { label: "Payment terms", key: "payment_terms", gold: g.payment_terms, get: (d) => d.fields.payment_terms },
    { section: "Logistics" },
    { label: "Port of loading", key: "port_loading", gold: g.port_loading, get: (d) => d.fields.port_loading },
    { label: "Port of discharge", key: "port_discharge", gold: g.port_discharge, get: (d) => d.fields.port_discharge },
    { label: "Destination country", key: "destination_country", gold: g.destination_country, get: (d) => d.fields.destination_country },
  ];
  (g.items ?? []).forEach((gi, i) => {
    rows.push({ section: `Item ${i + 1}: ${gi.description}` });
    ([["HS code", "hs_code"], ["Quantity", "qty"], ["Unit price", "unit_price"], ["Amount", "amount"], ["Net weight (kg)", "net_wt_kg"], ["Gross weight (kg)", "gross_wt_kg"], ["Packages", "packages"]] as const)
      .forEach(([label, k]) => { if (gi[k] != null) rows.push({ label, key: k, gold: gi[k], get: (d) => itemOf(d, gi)?.[k] }); });
  });
  rows.push({ section: "Totals" });
  ([["Total value", "amount"], ["Total quantity", "qty"], ["Total net weight (kg)", "net_wt_kg"], ["Total gross weight (kg)", "gross_wt_kg"], ["Total packages", "packages"]] as const)
    .forEach(([label, k]) => { if (g.totals?.[k] != null) rows.push({ label, key: `totals.${k}`, gold: g.totals[k], get: (d) => d.fields.totals?.[k] }); });

  return (
    <>
      <p className="muted" style={{ marginTop: 0 }}>Every field of every document, side by side. <Badge tone="red">red</Badge> = disagrees with the verified value, <Badge tone="green">green</Badge> = agrees. The last column is the verified value LogiSEAL will use.</p>
      <div style={{ overflowX: "auto" }}>
        <table className="t matrix" style={{ minWidth: docs.length > 4 ? (docs.length + 3) * 104 : undefined }}>
          <thead><tr><th>Field</th>{docs.map((d) => <th key={d.id}>{DOC_SHORT[d.doc_type] ?? d.doc_type}<div className="faint">{d.source_format}</div></th>)}<th>Status</th><th>Verified value</th></tr></thead>
          <tbody>
            {rows.map((r, i) => "section" in r
              ? <tr key={i} className="section"><td colSpan={docs.length + 3}>{r.section}</td></tr>
              : <tr key={i}><td className="muted">{r.label}</td>
                  {docs.map((d) => { if (!takesPart(d, r.key)) return <td key={d.id} className="cell"><span className="faint">n/a</span></td>;
                    const v = r.get(d); const ok = agree(v, r.gold, r.key);
                    return <td key={d.id} className={`cell ${ok === false ? "bad" : ok ? "good" : ""}`}>{v == null || v === "" ? <span className="faint">—</span> : <>{ok === false && <span aria-label="differs: ">≠ </span>}{num(v)}</>}</td>; })}
                  <td>{(() => { const vs = docs.filter((d) => takesPart(d, r.key)).map((d) => r.get(d)); const bad = vs.some((v) => agree(v, r.gold, r.key) === false); const have = vs.filter((v) => v != null && v !== "").length;
                    return bad ? <Badge tone="red">Mismatch</Badge> : have === 0 ? <Badge tone="warning">Not found</Badge> : <Badge tone="green">Agrees</Badge>; })()}</td>
                  <td className="cell gold">{num(r.gold)}</td></tr>)}
          </tbody>
        </table>
      </div>
    </>
  );
}

