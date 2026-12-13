import { useEffect, useState } from "react";
import { api, fmtDate } from "../api";
import type { Passport as PassportT } from "../api";
import { Badge, Heading, Panel, Spinner } from "../ui";

const tone = (s: string) => (s === "valid" ? "ok" : s === "expiring" ? "warning" : s === "expired" ? "critical" : "neutral");

export default function Passport() {
  const [p, setP] = useState<PassportT | null>(null);
  const [kind, setKind] = useState("");
  const [number, setNumber] = useState("");
  const [validTo, setValidTo] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => api.passport().then(setP).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);

  const after = (r: PassportT, what: string) => {
    setP(r); setErr("");
    setMsg(`${what}. ${r.shipments_rechecked ?? 0} shipment(s) rechecked.`);
  };
  const add = async () => {
    setBusy(true); setErr(""); setMsg("");
    try { after(await api.addRegistration(kind, number.trim(), validTo || null), "Saved"); setNumber(""); setValidTo(""); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const del = async (id: number, k: string) => {
    if (!window.confirm(`Remove the ${k} entry? Shipments that need it will be rechecked.`)) return;
    setErr(""); setMsg("");
    try { after(await api.deleteRegistration(id), "Removed"); } catch (e) { setErr((e as Error).message); }
  };

  return (
    <>
      <div className="page-head"><div><h1>Registrations</h1><p>Your registrations and licences with validity dates. A valid entry counts as done for the matching registration in each shipment plan.</p></div></div>
      <div className="warnbox">Entries are typed by the exporter and are not checked online against DGFT, GST or any other portal. Keep the numbers and dates up to date yourself.</div>
      {err && <div className="error">{err}</div>}
      {msg && <div className="okbox">{msg}</div>}
      <Panel>
        <Heading title="Registrations on file" />
        {!p ? <div className="empty">{err ? "Not loaded." : <Spinner dark />}</div> : p.registrations.length === 0 ? <div className="empty">No registrations entered yet. Add one below.</div> : (
          <table className="t">
            <thead><tr><th>Registration</th><th>Number</th><th>Valid until</th><th className="num">Days left</th><th>Status</th><th /></tr></thead>
            <tbody>{p.registrations.map((r) => (
              <tr key={r.id}><td>{r.kind}</td><td className="mono">{r.number}</td><td>{fmtDate(r.valid_to)}</td>
                <td className="num">{r.days_left ?? "—"}</td><td><Badge tone={tone(r.status)}>{r.status}</Badge></td>
                <td><button className="btn sm" onClick={() => del(r.id, r.kind)}>Delete</button></td></tr>
            ))}</tbody>
          </table>
        )}
      </Panel>
      <Panel className="panel-body" >
        <h3 style={{ fontSize: 13.5, marginBottom: 8 }}>Add or update a registration</h3>
        <div className="form-row">
          <select className="inp" aria-label="Kind" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">Kind…</option>{(p?.kinds ?? []).map((k) => <option key={k}>{k}</option>)}
          </select>
          <input className="inp" aria-label="Number" placeholder="Number" value={number} onChange={(e) => setNumber(e.target.value)} />
          <label className="muted">Valid until <input className="inp" type="date" value={validTo} onChange={(e) => setValidTo(e.target.value)} /></label>
          <button className="btn primary" onClick={add} disabled={busy || !kind || !number.trim()}>{busy ? <Spinner /> : null}Save</button>
        </div>
        <div className="note">One entry per kind: saving again replaces the earlier one. Leave the date empty if the registration does not expire.</div>
      </Panel>
    </>
  );
}
