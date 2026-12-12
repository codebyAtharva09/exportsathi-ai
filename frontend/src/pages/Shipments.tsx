import { ContainerIcon } from "../illustrations";
import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type { ShipmentSummary } from "../api";
import { go } from "../App";
import { Badge, Heading, Icon, Panel, Spinner } from "../ui";
import { stakeText } from "../text";
import { approvalOf, currentStep, nextAction, stepLabel } from "./shipment/steps";

type Tab = "all" | "action" | "awaiting" | "approved";
const TABS: [Tab, string][] = [["all", "All"], ["action", "Needs action"], ["awaiting", "Awaiting approval"], ["approved", "Approved"]];
const inTab = (s: ShipmentSummary, t: Tab) =>
  t === "all" || (t === "approved" ? approvalOf(s) === "approved" : t === "awaiting" ? approvalOf(s) !== "approved" && s.step === "approve" : approvalOf(s) !== "approved" && s.step !== "approve");

export default function Shipments() {
  const [rows, setRows] = useState<ShipmentSummary[] | null>(null);
  const [q, setQ] = useState("");
  const [tab, setTab] = useState<Tab>("all");
  const [sort, setSort] = useState<"priority" | "date" | "readiness">("priority");
  const [err, setErr] = useState("");
  const load = () => api.shipments().then((r) => { setRows(r); setErr(""); }).catch((e) => { setRows([]); setErr(`Shipments could not be loaded: ${e.message}. Check the server and try again.`); });
  useEffect(() => { load(); }, []);

  const remove = async (id: number) => {
    if (!window.confirm("Delete this shipment and its documents? This cannot be undone.")) return;
    try { await api.deleteShipment(id); load(); } catch (e) { setErr(`Not deleted: ${(e as Error).message}`); }
  };

  const all = rows ?? [];
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase();
    const f = all.filter((s) => inTab(s, tab) && (!t || [s.reference, s.title, s.product, s.buyer, s.exporter, s.destination_country].some((x) => (x ?? "").toLowerCase().includes(t))));
    return f.sort((a, b) => (sort === "priority" ? (b.priority?.score ?? 0) - (a.priority?.score ?? 0) || (b.updated_at ?? "").localeCompare(a.updated_at ?? "") : sort === "readiness" ? a.readiness_score - b.readiness_score : (b.updated_at ?? "").localeCompare(a.updated_at ?? "")));
  }, [all, q, tab, sort]);

  return (
    <>
      <div className="page-head">
        <div><h1>Shipments</h1><p>Every shipment, most urgent first, with the reason and what to do next.</p></div>
        <div className="actions"><button className="btn primary" onClick={() => go("/new")}><Icon name="plus" />New shipment</button></div>
      </div>
      {err && <div className="error" role="alert">{err}</div>}
      <Panel>
        <div className="tabs" role="tablist">
          {TABS.map(([k, label]) => (
            <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "active" : ""} onClick={() => setTab(k)}>{label} ({all.filter((s) => inTab(s, k)).length})</button>
          ))}
        </div>
        <div className="panel-body form-row">
          <label className="muted" htmlFor="sq">Search</label>
          <input id="sq" className="inp" style={{ minWidth: 220 }} placeholder="Reference, product, buyer, destination" value={q} onChange={(e) => setQ(e.target.value)} />
          <label className="muted" htmlFor="ss">Sort by</label>
          <select id="ss" className="inp" value={sort} onChange={(e) => setSort(e.target.value as "priority" | "date" | "readiness")}>
            <option value="priority">Needs attention first</option><option value="date">Last updated</option><option value="readiness">Readiness, lowest first</option>
          </select>
        </div>
        <Heading title={`${shown.length} shipment${shown.length === 1 ? "" : "s"}`} />
        {!rows ? <div className="empty"><Spinner dark /> Loading shipments…</div> : shown.length === 0 ? (
          <div className="empty">{all.length === 0 && <ContainerIcon size={72} className="empty-art" />}{all.length === 0 ? "No shipments yet. Choose New shipment to start one." : "No shipment matches this search and tab. Clear the search or choose All."}</div>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table className="t">
              <thead><tr><th>Priority</th><th>Reference</th><th>Product</th><th>Buyer</th><th>Destination</th><th>Step</th><th>Next action</th><th className="num">Readiness</th><th><span className="sr">Delete</span></th></tr></thead>
              <tbody>
                {shown.map((s) => (
                  <tr key={s.id}>
                    <td style={{ minWidth: 180 }}>{s.priority ? <>
                      <Badge tone={{ high: "critical", medium: "warning", low: "neutral", done: "ok" }[s.priority.level]}>{{ high: "High", medium: "Medium", low: "Low", done: "Done" }[s.priority.level]}</Badge>
                      {s.priority.reasons[0] && <div className="faint" title={s.priority.reasons.join("\n")}>{s.priority.reasons[0]}{s.priority.reasons.length > 1 ? ` (+${s.priority.reasons.length - 1} more)` : ""}</div>}
                    </> : "—"}</td>
                    <td><a className="mono" href={`#/shipments/${s.id}?step=${currentStep(s)}`}>{s.reference}</a></td>
                    <td>{s.product || s.title || "—"}</td><td>{s.buyer || "—"}</td><td>{s.destination_country || "—"}</td>
                    <td>{approvalOf(s) === "approved" ? <Badge tone="ok">Approved</Badge> : stepLabel(s)}</td>
                    <td>{nextAction(s)}{s.at_stake && s.at_stake.amount !== 0 && <div className="faint">At stake: {stakeText(s.at_stake)}</div>}</td><td className="num"><b>{Math.round(s.readiness_score)}</b></td>
                    <td><button className="btn ghost sm" aria-label={`Delete ${s.reference}`} onClick={() => remove(s.id)}><Icon name="trash" size={15} /></button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </>
  );
}
