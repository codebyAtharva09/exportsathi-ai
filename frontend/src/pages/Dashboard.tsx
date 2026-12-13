import { useEffect, useRef, useState } from "react";
import { api, fmtDate } from "../api";
import type { Passport, RadarEvent, ShipmentSummary } from "../api";
import { go } from "../App";
import { Badge, Heading, Icon, Panel, Ready, Spinner, Skeleton } from "../ui";
import { describeActivity, fmtDateTime, prettyDates, stakeText } from "../text";
import { PortScene } from "../illustrations";
import { approvalOf, nextAction, stepLabel, currentStep } from "./shipment/steps";

const SAMPLES = [
  { set: "basmati", label: "Basmati rice, Nhava Sheva to Jebel Ali", note: "PO, invoice (PDF), packing list (Excel), shipping instructions" },
  { set: "apparel", label: "Cotton T-shirts, Chennai to London", note: "Excel PO, grid invoice, scanned packing list, email" },
  { set: "spices", label: "Cumin seeds, Mundra to Hamburg", note: "All eight documents, including supplier invoice, shipping bill and bill of lading" },
  { set: "credit", label: "Basmati rice, paid by letter of credit", note: "Documents agree with each other, but the bank would refuse them" },
];
export default function Dashboard() {
  const [rows, setRows] = useState<ShipmentSummary[] | null>(null);
  const [events, setEvents] = useState<RadarEvent[] | null>(null);
  const [act, setAct] = useState<Parameters<typeof describeActivity>[0] | null>(null);
  const [pass, setPass] = useState<Passport | null>(null);
  const [busy, setBusy] = useState("");
  const [menu, setMenu] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    api.shipments().then(setRows).catch((e) => { setRows([]); setErr(`Shipments could not be loaded: ${e.message}. Check the server and reload.`); });
    api.radar().then((r) => setEvents(r.events)).catch(() => setEvents([]));
    api.activity(40).then(setAct).catch(() => setAct([]));
    api.passport().then(setPass).catch(() => undefined);
  }, []);

  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { // the menu closes with Escape or a click elsewhere
    if (!menu) return;
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setMenu(false); };
    const out = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setMenu(false); };
    document.addEventListener("keydown", key); document.addEventListener("mousedown", out);
    return () => { document.removeEventListener("keydown", key); document.removeEventListener("mousedown", out); };
  }, [menu]);

  const load = async (set: string) => {
    setBusy(set); setMenu(false); setErr("");
    try { const r = await api.seed(set); go(`/shipments/${r.shipment_id}`); } catch (e) { setErr(`The sample could not be loaded: ${(e as Error).message}`); setBusy(""); }
  };

  const list = rows ?? [];
  const inProgress = list.filter((s) => approvalOf(s) !== "approved").length;
  const awaiting = list.filter((s) => approvalOf(s) !== "approved" && s.step === "approve").length;
  const approved = list.filter((s) => approvalOf(s) === "approved").length;
  const needAction = inProgress - awaiting;
  const updates = [...(events ?? [])].sort((a, b) => b.affected.length - a.affected.length || b.effective.localeCompare(a.effective)).slice(0, 6);
  const dueSoon = (pass?.registrations ?? []).filter((r) => r.status === "expiring" || r.status === "expired");

  const sampleMenu = (
    <div className="menu" ref={box}>
      <button className="btn" aria-expanded={menu} onClick={() => setMenu(!menu)} disabled={!!busy}>{busy ? <Spinner dark /> : null}Load sample shipment ▾</button>
      {menu && <div className="pop">{SAMPLES.map((x) => <button key={x.set} onClick={() => load(x.set)}>{x.label}<span className="faint">{x.note}</span></button>)}</div>}
    </div>
  );

  return (
    <>
      {err && <div className="error" role="alert">{err}</div>}
      <section className="board">
        <div className="board-top">
          <div>
            <h1>Overview</h1>
            <p className="lead">Check export documents before they reach customs.</p>
            <div className="actions"><button className="btn primary" onClick={() => go("/new")}><Icon name="plus" size={15} />New shipment</button>{sampleMenu}</div>
          </div>
          <PortScene className="hero-art" />
        </div>
        {list.length > 0 && (
          <p className="counts" aria-label="Shipment counts">
            <span><b>{inProgress}</b> in progress</span><span className={needAction ? "hot" : ""}><b>{needAction}</b> need action</span><span><b>{awaiting}</b> awaiting approval</span><span><b>{approved}</b> approved</span>
          </p>
        )}
      </section>

      {!rows ? <Skeleton label="Loading shipments…" rows={5} /> : list.length === 0 ? (
        <Panel className="panel-body">
          <p style={{ margin: 0, maxWidth: 760, fontSize: 17 }}>LogiSEAL reads your export documents, finds where they disagree, works out the policy, registration and document requirements for the product and destination, and prepares approved data for filing.</p>
        </Panel>
      ) : (
        <>
          <div className="grid">
            <Panel>
              <Heading title="Your shipments" right={<button className="btn sm" onClick={() => go("/shipments")}>All shipments</button>} />
              <div style={{ overflowX: "auto" }}>
                <table className="t">
                  <thead><tr><th>Reference</th><th>Product</th><th>Destination</th><th>Step</th><th>Next action</th><th className="num">Readiness</th></tr></thead>
                  <tbody>
                    {list.slice(0, 10).map((s) => (
                      <tr key={s.id} className="click" tabIndex={0} onClick={() => go(`/shipments/${s.id}?step=${currentStep(s)}`)}
                        onKeyDown={(e) => { if (e.key === "Enter") go(`/shipments/${s.id}?step=${currentStep(s)}`); }}>
                        <td><a className="mono" href={`#/shipments/${s.id}?step=${currentStep(s)}`}>{s.reference}</a></td>
                        <td>{s.product || s.title || "—"}</td><td>{s.destination_country || "—"}</td>
                        <td>{approvalOf(s) === "approved" ? <Badge tone="ok">Approved</Badge> : stepLabel(s)}</td>
                        <td>{nextAction(s)}{s.at_stake && <div className="faint">At stake: {stakeText(s.at_stake)}</div>}</td><td className="num"><Ready value={s.readiness_score} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
            <div className="grid g2" style={{ alignItems: "start" }}>
            <Panel>
              <Heading title="Regulatory updates" right={<a href="#/radar" className="faint">All updates</a>} />
              <ul className="lines">
                {!events && <li><Skeleton label="Loading…" rows={2} /></li>}
                {events && updates.length === 0 && <li className="faint">No changes recorded in the loaded official documents.</li>}
                {updates.map((ev) => (
                  <li key={ev.id}>
                    <a href="#/radar">{prettyDates(ev.title)}</a>
                    <div className="meta">{ev.kind}, effective {fmtDate(ev.effective)}. {ev.affected.length ? <b>Affects {ev.affected.length === 1 ? "1 of your shipments" : `${ev.affected.length} of your shipments`}</b> : "Affects none of your shipments"}</div>
                  </li>
                ))}
                {dueSoon.length > 0 && <li><a href="#/passport" className="warn-text">Registrations: {dueSoon.map((r) => `${r.kind} ${r.status}`).join(", ")}</a></li>}
              </ul>
            </Panel>
            <Panel>
            <Heading title="Recent activity" />
            <ul className="lines">
              {!act && <li><Skeleton label="Loading…" rows={2} /></li>}
              {act && act.length === 0 && <li className="faint">No activity yet.</li>}
              {act && describeActivity(act).slice(0, 10).map((a) => (
                <li key={a.key}>{a.text}{a.reference && <> · <a className="mono" href={`#/shipments/${a.shipment_id}`}>{a.reference}</a></>}<div className="meta">{fmtDateTime(a.at)}</div></li>
              ))}
            </ul>
            </Panel>
            </div>
          </div>
        </>
      )}
    </>
  );
}
