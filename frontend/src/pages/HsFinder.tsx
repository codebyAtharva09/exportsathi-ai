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
  const run = async () => { setBusy(true); setPlan(null); try { setHits(await api.hs(q)); } finally { setBusy(false); } };
  const pick = async (hs: string) => {
    const r = await fetch(`/api/compliance?hs=${hs}&destination=${dest}`).then((x) => x.json());
    setPlan({ hs, c: r });
  };
  return (
    <>
      <div className="page-head"><div><h1>HS Code &amp; Compliance</h1><p>Describe a product to get ranked 8-digit ITC-HS codes, then the export policy, registrations and destination rules.</p></div></div>
      <Panel>
        <div className="panel-body searchbar">
          <input className="inp" placeholder="e.g. golden sella basmati rice, cotton t-shirts, frozen shrimp, paracetamol tablets" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && run()} />
          <select className="inp" value={dest} onChange={(e) => setDest(e.target.value)}>{DESTS.map((d) => <option key={d}>{d}</option>)}</select>
          <button className="btn primary" onClick={run} disabled={busy || q.length < 2}>{busy ? <Spinner /> : <Icon name="tag" />}Find HS code</button>
        </div>
      </Panel>
      <div className="grid g2" style={{ marginTop: 16 }}>
        <Panel>
          <Heading title="Suggested codes" sub="Pick one to see its compliance plan" />
          {!hits ? <div className="empty">Enter a product description.</div> : (
            <table className="t">
              <thead><tr><th>HS code</th><th>Description</th><th>Policy</th><th className="num">Match</th></tr></thead>
              <tbody>{hits.map((h) => (
                <tr key={h.hs_code} className="click" onClick={() => pick(h.hs_code)}>
                  <td className="mono"><b>{h.hs_code}</b></td><td>{h.description}<div className="faint">{h.epc} · RoDTEP {h.rodtep_rate}% · DBK {h.drawback_rate}%</div></td>
                  <td><Badge tone={h.policy === "Free" ? "ok" : "warning"}>{h.policy}</Badge></td><td className="num">{h.score}%</td>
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
