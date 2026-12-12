import { useState } from "react";
import { api } from "../api";
import type { Compliance, HsHit } from "../api";
import { Badge, Heading, Icon, Panel, Spinner } from "../ui";

const DESTS = ["UAE", "USA", "UK", "Germany", "Netherlands", "Australia"];

export default function HsFinder() {
  const [q, setQ] = useState("");
  const [dest, setDest] = useState("UAE");
  const [hits, setHits] = useState<HsHit[] | null>(null);
  const [plan, setPlan] = useState<{ hs: string; c: Compliance } | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const run = async () => { setBusy(true); setPlan(null); setErr(""); try { setHits(await api.hs(q)); } catch (e) { setErr((e as Error).message); setHits(null); } finally { setBusy(false); } };
  const pick = async (hs: string) => {
    try { setPlan({ hs, c: await api.compliance(hs, dest) }); setErr(""); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <>
      <div className="page-head"><div><h1>HS code finder</h1><p>Describe a product to get ranked 8-digit ITC-HS codes, then the export policy, registrations and destination rules.</p></div></div>
      {err && <div className="error">{err}</div>}
      <Panel>
        <div className="panel-body searchbar">
          <input className="inp" aria-label="Search" placeholder="e.g. golden sella basmati rice, cotton t-shirts, frozen shrimp, paracetamol tablets" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && run()} />
          <select className="inp" aria-label="Destination" value={dest} onChange={(e) => setDest(e.target.value)}>{DESTS.map((d) => <option key={d}>{d}</option>)}</select>
          <button className="btn primary" onClick={run} disabled={busy || q.length < 2}>{busy ? <Spinner /> : <Icon name="tag" />}Find HS code</button>
        </div>
      </Panel>
      <div className="grid g2" style={{ marginTop: 16 }}>
        <Panel>
          <Heading title="Suggested codes" sub="Pick one to see its compliance plan" />
          {!hits ? <div className="empty">Enter a product description.</div> : hits.length === 0 ? <div className="empty">No confident match for this description. Try the product's common trade name, its material or its use.</div> : (
            <table className="t">
              <thead><tr><th>HS code</th><th>Description</th><th>Policy</th><th className="num">Match</th></tr></thead>
              <tbody>{hits.map((h) => (
                <tr key={h.hs_code} className="click" onClick={() => pick(h.hs_code)}>
                  <td className="mono"><b>{h.hs_code}</b></td><td>{h.description}<div className="faint">{[h.epc, h.rodtep_rate ? `RoDTEP ${h.rodtep_rate}%` : "", h.drawback_rate ? `DBK ${h.drawback_rate}%` : ""].filter(Boolean).join(" · ")}</div>
                  {h.heading_only && <div className="faint">Heading only: the full 8-digit line is not identified.</div>}</td>
                  <td><Badge tone={h.policy === "Free" ? "ok" : "warning"}>{h.policy}</Badge>{h.policy === "Not reviewed" && <div className="warn-text" style={{ fontSize: 11.5 }}>Export policy not reviewed</div>}</td><td className="num">{h.score}%</td>
                </tr>))}</tbody>
            </table>
          )}
        </Panel>
        <Panel>
          <Heading title={plan ? `Compliance plan · ${plan.hs} → ${dest}` : "Compliance plan"} sub={plan?.c.fta ? `FTA: ${plan.c.fta}` : undefined} />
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
