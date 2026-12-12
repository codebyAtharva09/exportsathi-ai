import { useEffect, useState } from "react";
import { api, inr } from "../api";
import type { ShipmentSummary, Stats } from "../api";
import { go } from "../App";
import { Badge, Heading, Icon, Kpi, Panel, Spinner, statusTone } from "../ui";

const STEPS = [
  ["Describe", "One sentence: product, quantity, value, destination; HS code recommended for you to confirm"],
  ["Upload", "PO, invoice, packing list, shipping instructions: PDF, Excel, scans or email"],
  ["Understand", "Classify each document and extract buyer, seller, items, HS, qty, price, weights"],
  ["Cross-check", "Compare every document against the others; flag what does not match"],
  ["Correct", "Explainable fix suggestions from the source of truth, applied in one click"],
  ["File & claim", "Generate verified documents, Shipping Bill hand-off, compliance and ₹ incentives"],
];

export default function Dashboard() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [rows, setRows] = useState<ShipmentSummary[]>([]);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");

  useEffect(() => {
    api.stats().then(setStats).catch((e) => setErr(e.message));
    api.shipments().then(setRows).catch(() => undefined);
  }, []);

  const demo = async (set: string) => {
    setBusy(set);
    try { const r = await api.seed(set); go(`/shipments/${r.shipment_id}`); } catch (e) { setErr((e as Error).message); setBusy(""); }
  };

  return (
    <>
      {err && <div className="error">{err}</div>}
      <section className="hero">
        <div>
          <Badge tone="blue">LogiTHON 3.0 · AI-Powered Export Documentation &amp; Intelligence</Badge>
          <h1 style={{ marginTop: 12 }}>Every export document, understood and cross-checked before it reaches ICEGATE.</h1>
          <p>ExportSathi reads purchase orders, invoices, packing lists and shipping instructions in any format, catches every mismatch,
            suggests the fix with its reason, and hands verified data to filing, with compliance actions and incentives in ₹.</p>
          <div className="row" style={{ flexWrap: "wrap" }}>
            <button className="btn primary" onClick={() => demo("basmati")} disabled={!!busy}>{busy === "basmati" ? <Spinner /> : <Icon name="play" />}Demo: Basmati rice → Dubai</button>
            <button className="btn" onClick={() => demo("apparel")} disabled={!!busy}>{busy === "apparel" ? <Spinner /> : <Icon name="play" />}Demo: T-shirts → UK (scanned PL)</button>
            <button className="btn" onClick={() => go("/new")}><Icon name="spark" />Start from a shipment request</button>
          </div>
        </div>
        <div className="pipeline">
          {STEPS.map(([t, d], i) => (
            <div className="step" key={t}><span className="n">{i + 1}</span><span><b>{t}</b> · {d}</span></div>
          ))}
        </div>
      </section>

      <div className="grid g6" style={{ marginBottom: 18 }}>
        <Kpi label="Shipments" value={stats?.shipments ?? "—"} hint={`${stats?.verified ?? 0} verified`} icon="ship" />
        <Kpi label="Documents read" value={stats?.documents ?? "—"} hint="PDF · Excel · scan · email" icon="doc" />
        <Kpi label="Issues caught" value={stats?.issues_caught ?? "—"} hint="before filing" icon="alert" />
        <Kpi label="Issues fixed" value={stats?.issues_resolved ?? "—"} hint="with cited suggestions" icon="check" />
        <Kpi label="Avg readiness" value={stats ? `${stats.avg_readiness}` : "—"} hint="out of 100" icon="shield" />
        <Kpi label="Incentives surfaced" value={stats && stats.incentives_surfaced_inr ? inr(stats.incentives_surfaced_inr) : "—"} hint="only from verified rates" icon="rupee" />
      </div>

      <Panel>
        <Heading title="Recent shipments" sub="Open a shipment to see its documents, cross-checks and fixes"
          right={<button className="btn sm" onClick={() => go("/shipments")}>View all</button>} />
        {rows.length === 0 ? (
          <div className="empty">No shipments yet. Run the live demo to see ExportSathi catch real document errors.</div>
        ) : (
          <table className="t">
            <thead><tr><th>Reference</th><th>Shipment</th><th>Buyer</th><th>Destination</th><th className="num">Docs</th><th className="num">Open issues</th><th className="num">Readiness</th><th>Status</th></tr></thead>
            <tbody>
              {rows.slice(0, 8).map((s) => (
                <tr key={s.id} className="click" onClick={() => go(`/shipments/${s.id}`)}>
                  <td className="mono">{s.reference}</td><td>{s.title || "—"}</td><td>{s.buyer || "—"}</td><td>{s.destination_country || "—"}</td>
                  <td className="num">{s.document_count}</td><td className="num">{s.open_issues}</td><td className="num"><b>{Math.round(s.readiness_score)}</b></td>
                  <td><Badge tone={statusTone(s.status)}>{s.status}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    </>
  );
}
