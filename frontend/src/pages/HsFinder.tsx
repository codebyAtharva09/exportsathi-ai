import { useRef, useState } from "react";
import { api } from "../api";
import type { Compliance, HsGuided, HsHit } from "../api";
import { Badge, Heading, Icon, Panel, Spinner } from "../ui";

const DESTS = ["UAE", "USA", "UK", "Germany", "Netherlands", "Australia"];

export default function HsFinder() {
  const [q, setQ] = useState("");
  const [dest, setDest] = useState("UAE");
  const [hits, setHits] = useState<HsHit[] | null>(null);
  const [guide, setGuide] = useState<HsGuided | null>(null);
  const [mark, setMark] = useState("");
  const [plan, setPlan] = useState<{ hs: string; dest: string; c: Compliance } | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const run = async () => { setBusy(true); setPlan(null); setErr(""); try { const g = await api.hsGuided(q); setGuide(g); setHits(g.results); setMark(""); } catch (e) { setErr((e as Error).message); setHits(null); setGuide(null); } finally { setBusy(false); } };
  const turn = useRef(0);
  const pick = async (hs: string, to = dest) => {
    const me = ++turn.current; // only the newest request may fill the panel
    try { const c = await api.compliance(hs, to); if (me === turn.current) { setPlan({ hs, dest: to, c }); setErr(""); } }
    catch (e) { if (me === turn.current) { setPlan(null); setErr((e as Error).message); } }
  };
  return (
    <>
      <div className="page-head"><div><h1>HS code finder</h1><p>Describe a product to get ranked 8-digit ITC-HS codes, then the export policy, registrations and destination rules.</p></div></div>
      {err && <div className="error">{err}</div>}
      <Panel>
        <div className="panel-body searchbar">
          <input className="inp" aria-label="Search" placeholder="e.g. golden sella basmati rice, cotton t-shirts, frozen shrimp, paracetamol tablets" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && run()} />
          <select className="inp" aria-label="Destination" value={dest} onChange={(e) => { setDest(e.target.value); if (plan) pick(plan.hs, e.target.value); }}>{DESTS.map((d) => <option key={d}>{d}</option>)}</select>
          <button className="btn primary" onClick={run} disabled={busy || q.length < 2}>{busy ? <Spinner /> : <Icon name="tag" />}Find HS code</button>
        </div>
      </Panel>
      <div className="grid g2" style={{ marginTop: 16 }}>
        <Panel>
          <Heading title="Suggested codes" sub="Pick one to see its compliance plan" />
          {guide?.memory_removed && <div className="warnbox panel-body" style={{ margin: 12 }}>{guide.memory_removed.label}</div>}
          {guide?.narrow && (
            <div className="panel-body stack">
              <b>{guide.narrow.question}</b>
              {guide.narrow.heading && <div className="faint">{guide.narrow.heading}</div>}
              <div className="form-row">{guide.narrow.options.map((o) => (
                <button key={o.hs_code} className={`btn sm${mark === o.hs_code ? " primary" : ""}`} aria-pressed={mark === o.hs_code} onClick={() => { setMark(o.hs_code); pick(o.hs_code); }}><b className="mono">{o.hs_code}</b> · {o.label}</button>))}
              </div>
              <div className="faint">Wording is taken from the official tariff. Choosing one highlights its code below.</div>
            </div>
          )}
          {!hits ? <div className="empty">Enter a product description.</div> : hits.length === 0 ? <div className="empty">No confident match for this description. Try the product's common trade name, its material or its use.</div> : (
            <table className="t">
              <thead><tr><th>HS code</th><th>Description</th><th>Policy</th><th className="num">Match</th></tr></thead>
              <tbody>{hits.map((h) => (
                <tr key={h.hs_code} className="click" style={mark === h.hs_code ? { background: "var(--blue-bg)" } : undefined} tabIndex={0} onKeyDown={(e) => { if (e.key === "Enter") { setMark(h.hs_code); pick(h.hs_code); } }} onClick={() => { setMark(h.hs_code); pick(h.hs_code); }}>
                  <td className="mono"><b>{h.hs_code}</b></td><td>{h.description}<div className="faint">{[h.epc, h.rodtep_rate ? `RoDTEP ${h.rodtep_rate}%` : "", h.drawback_rate ? `DBK ${h.drawback_rate}%` : ""].filter(Boolean).join(" · ")}</div>
                  {h.memory && <div><Badge tone="ok">Used before</Badge> <span className="faint">{h.memory.label}</span></div>}
                  {h.heading_only && <div className="faint">Heading only: the full 8-digit line is not identified.</div>}</td>
                  <td><Badge tone={h.policy === "Free" ? "ok" : "warning"}>{h.policy}</Badge>{h.policy === "Not reviewed" && <div className="warn-text">Export policy not reviewed</div>}</td><td className="num">{h.score}%</td>
                </tr>))}</tbody>
            </table>
          )}
        </Panel>
        <Panel>
          <Heading title={plan ? `Compliance plan · ${plan.hs} → ${plan.dest}` : "Compliance plan"} sub={plan?.c.fta ? `FTA: ${plan.c.fta}` : undefined} />
          {!plan ? <div className="empty">Select an HS code.</div> : (
            <ul className="checklist panel-body">
              {plan.c.policies.map((p) => <li key={p.hs_code}><Badge tone={p.severity === "action" ? "warning" : "ok"}>{p.policy}</Badge><div><b>{p.description}</b><div className="faint">{p.note || "No restrictions"} · {p.source}</div></div></li>)}
              {plan.c.registrations.map((r) => <li key={r.name}><Badge tone={r.severity === "action" ? "warning" : "neutral"}>{r.severity}</Badge><div><b>{r.name}</b><div className="faint">{r.source}</div></div></li>)}
              {plan.c.destination_rules.map((r) => <li key={r.name}><Badge tone={r.severity === "action" ? "warning" : "ok"}>{r.severity}</Badge><div><b>{r.name}</b><div className="faint">{r.source}</div></div></li>)}
              {plan.c.documents.map((d) => <li key={d.name}><Icon name="doc" size={16} /><div><b>{d.name}</b><div className="faint">{d.note}</div></div></li>)}
            </ul>
          )}
        </Panel>
      </div>
    </>
  );
}
