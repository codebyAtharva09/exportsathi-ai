import { useEffect, useState } from "react";
import { api, inr } from "../api";
import type { ShipmentSummary, SourcesInfo, Stats } from "../api";
import { go } from "../App";
import { Badge, Heading, Icon, Panel, Spinner, statusTone } from "../ui";

const SAMPLES = [
  { set: "basmati", label: "Basmati rice, Nhava Sheva to Jebel Ali", note: "PO, invoice (PDF), packing list (Excel), shipping instructions" },
  { set: "apparel", label: "Cotton T-shirts, Chennai to London", note: "Excel PO, grid invoice, scanned packing list, email" },
];

const fmtDate = (d: string | null) => (d ? new Date(d).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" }) : "");

export default function Dashboard() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [rows, setRows] = useState<ShipmentSummary[]>([]);
  const [src, setSrc] = useState<SourcesInfo | null>(null);
  const [busy, setBusy] = useState("");
  const [menu, setMenu] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    api.stats().then(setStats).catch((e) => setErr(e.message));
    api.shipments().then(setRows).catch(() => undefined);
    api.sources().then(setSrc).catch(() => undefined);
  }, []);

  const load = async (set: string) => {
    setBusy(set); setMenu(false);
    try { const r = await api.seed(set); go(`/shipments/${r.shipment_id}`); } catch (e) { setErr((e as Error).message); setBusy(""); }
  };

  const queue = rows.filter((s) => s.status !== "verified").sort((a, b) => a.readiness_score - b.readiness_score);
  const updates = [...(src?.documents ?? [])]
    .filter((d) => d.publication_date)
    .sort((a, b) => (b.publication_date ?? "").localeCompare(a.publication_date ?? ""))
    .slice(0, 6);
  const today = new Date().toLocaleDateString("en-GB", { weekday: "long", day: "2-digit", month: "long", year: "numeric" });

  return (
    <>
      {err && <div className="error">{err}</div>}
      <div className="page-head">
        <div><h1>Dashboard</h1><p>{today}</p></div>
        <div className="actions">
          <div className="menu">
            <button className="btn" onClick={() => setMenu(!menu)} disabled={!!busy}>{busy ? <Spinner dark /> : null}Load sample shipment ▾</button>
            {menu && (
              <div className="pop">
                {SAMPLES.map((x) => <button key={x.set} onClick={() => load(x.set)}>{x.label}<span className="faint">{x.note}</span></button>)}
              </div>
            )}
          </div>
          <button className="btn primary" onClick={() => go("/new")}><Icon name="plus" size={15} />New shipment</button>
        </div>
      </div>

      <div className="summary">
        <div><div className="label">Shipments</div><div className="value">{stats?.shipments ?? "–"}</div><div className="hint">{stats?.verified ?? 0} verified</div></div>
        <div><div className="label">Documents read</div><div className="value">{stats?.documents ?? "–"}</div><div className="hint">PDF, Excel, scans, email</div></div>
        <div><div className="label">Issues found</div><div className="value">{stats?.issues_caught ?? "–"}</div><div className="hint">before filing</div></div>
        <div><div className="label">Issues resolved</div><div className="value">{stats?.issues_resolved ?? "–"}</div><div className="hint">corrections applied</div></div>
        <div><div className="label">Average readiness</div><div className="value">{stats ? stats.avg_readiness : "–"}</div><div className="hint">out of 100</div></div>
        <div><div className="label">RoDTEP estimated</div><div className="value">{stats && stats.incentives_surfaced_inr ? inr(stats.incentives_surfaced_inr) : "–"}</div><div className="hint">verified rates only</div></div>
      </div>

      <div className="grid g-main" style={{ marginBottom: 12 }}>
        <Panel>
          <Heading title={`Needs attention (${queue.length})`} right={<button className="btn sm" onClick={() => go("/shipments")}>All shipments</button>} />
          {queue.length === 0 ? (
            <div className="empty">No open shipments. Create one or load a sample shipment.</div>
          ) : (
            <table className="t">
              <thead><tr><th>Reference</th><th>Shipment</th><th>Destination</th><th className="num">Open issues</th><th className="num">Readiness</th><th>Status</th></tr></thead>
              <tbody>
                {queue.slice(0, 8).map((s) => (
                  <tr key={s.id} className="click" onClick={() => go(`/shipments/${s.id}`)}>
                    <td className="mono">{s.reference}</td><td>{s.title || "–"}</td><td>{s.destination_country || "–"}</td>
                    <td className="num">{s.open_issues}</td><td className="num">{Math.round(s.readiness_score)}</td>
                    <td><Badge tone={statusTone(s.status)}>{s.status}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
        <Panel>
          <Heading title="Regulatory updates" right={<a href="#/sources" className="faint">Official sources</a>} />
          <ul className="lines">
            {updates.map((d) => (
              <li key={d.id}>
                <a href={api.sourceFileUrl(d.id)} target="_blank" rel="noreferrer">{d.title}</a>
                <div className="meta">{d.authority}, issued {fmtDate(d.publication_date)}{d.effective_date && d.effective_date !== d.publication_date ? `, effective ${fmtDate(d.effective_date)}` : ""}</div>
              </li>
            ))}
            {updates.length === 0 && <li className="faint">Loading…</li>}
          </ul>
        </Panel>
      </div>

      <Panel>
        <Heading title="Recent shipments" right={<button className="btn sm" onClick={() => go("/shipments")}>View all</button>} />
        {rows.length === 0 ? (
          <div className="empty">No shipments yet.</div>
        ) : (
          <table className="t">
            <thead><tr><th>Reference</th><th>Shipment</th><th>Buyer</th><th>Destination</th><th className="num">Docs</th><th className="num">Open issues</th><th className="num">Readiness</th><th>Status</th></tr></thead>
            <tbody>
              {rows.slice(0, 8).map((s) => (
                <tr key={s.id} className="click" onClick={() => go(`/shipments/${s.id}`)}>
                  <td className="mono">{s.reference}</td><td>{s.title || "–"}</td><td>{s.buyer || "–"}</td><td>{s.destination_country || "–"}</td>
                  <td className="num">{s.document_count}</td><td className="num">{s.open_issues}</td><td className="num">{Math.round(s.readiness_score)}</td>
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
