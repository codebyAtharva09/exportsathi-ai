import { useEffect, useState } from "react";
import { api } from "../api";
import type { ShipmentSummary } from "../api";
import { go } from "../App";
import { Badge, Heading, Icon, Panel, statusTone } from "../ui";

export default function Shipments() {
  const [rows, setRows] = useState<ShipmentSummary[]>([]);
  const [title, setTitle] = useState("");
  const [err, setErr] = useState("");
  const load = () => api.shipments().then(setRows).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);

  const create = async () => {
    try { const s = await api.createShipment(title || "New export shipment"); go(`/shipments/${s.id}`); } catch (e) { setErr((e as Error).message); }
  };
  const remove = async (id: number) => {
    if (!window.confirm("Delete this shipment and its documents?")) return;
    await api.deleteShipment(id); load();
  };

  return (
    <>
      <div className="page-head">
        <div><h1>Shipments</h1><p>Each shipment groups the trade documents that must agree before filing.</p></div>
        <div className="actions">
          <input className="inp" placeholder="Shipment title, e.g. Basmati rice to Dubai" value={title} onChange={(e) => setTitle(e.target.value)} style={{ width: 300 }} />
          <button className="btn primary" onClick={create}><Icon name="plus" />Create shipment</button>
        </div>
      </div>
      {err && <div className="error">{err}</div>}
      <Panel>
        <Heading title={`${rows.length} shipments`} />
        {rows.length === 0 ? <div className="empty">Create a shipment, then upload its documents.</div> : (
          <table className="t">
            <thead><tr><th>Reference</th><th>Title</th><th>Exporter</th><th>Buyer</th><th>Destination</th><th className="num">Docs</th><th className="num">Open issues</th><th className="num">Readiness</th><th>Status</th><th /></tr></thead>
            <tbody>
              {rows.map((s) => (
                <tr key={s.id} className="click" onClick={() => go(`/shipments/${s.id}`)}>
                  <td className="mono">{s.reference}</td><td>{s.title || "—"}</td><td>{s.exporter || "—"}</td><td>{s.buyer || "—"}</td><td>{s.destination_country || "—"}</td>
                  <td className="num">{s.document_count}</td><td className="num">{s.open_issues}</td><td className="num"><b>{Math.round(s.readiness_score)}</b></td>
                  <td><Badge tone={statusTone(s.status)}>{s.status}</Badge></td>
                  <td onClick={(e) => e.stopPropagation()}><button className="btn ghost sm" title="Delete" onClick={() => remove(s.id)}><Icon name="trash" size={15} /></button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    </>
  );
}
