import { Fragment, useState } from "react";
import type { ReactNode } from "react";
import { api, inr } from "../../api";
import type { Citation, Shipment, StepKey } from "../../api";
import { Badge, Cites, Heading, Panel } from "../../ui";
import WhatIf from "../WhatIf";
import { hasDocType } from "./steps";
import { prettyDates } from "../../text";

type Status = "Done" | "Action needed" | "No action needed" | "Not verified";
interface Row { key: string; group: string; title: string; status: Status; reason: string; next: string; source?: string; cites?: Citation[]; caveat?: string | null; toggle?: string; done?: boolean }
const GROUPS = ["Export policy", "Registrations", "Destination", "Documents", "Incentives"];
const tone = (s: Status) => (s === "Done" ? "ok" : s === "Action needed" ? "warning" : s === "Not verified" ? "red" : "neutral");

export function buildRows(s: Shipment): Row[] {
  const c = s.analysis?.compliance, inc = s.analysis?.incentives, rd = s.analysis?.readiness_detail;
  if (!c) return [];
  const doneSet = new Set(rd?.completed_actions ?? []);
  const rows: Row[] = [];
  const decide = (verified: boolean, severity: string, completed: boolean): Status =>
    !verified ? "Not verified" : completed ? "Done" : severity === "ok" ? "No action needed" : "Action needed";

  c.policies.forEach((p, i) => {
    const name = p.name ?? undefined, completed = !!name && doneSet.has(name);
    const st = decide(p.verified === true, p.severity, completed);
    rows.push({ key: `p${i}`, group: "Export policy", title: p.title ?? p.name ?? p.description, status: st, toggle: name, done: completed,
      reason: `${p.policy}${p.note ? `. ${p.note}` : ""}${st === "Not verified" ? ". This rule has not been checked against the official document." : ""}`,
      next: st === "Done" ? "None" : st === "No action needed" ? "None" : st === "Not verified" ? "Confirm with your CHA or the source before relying on it" : "Complete this before shipping",
      source: p.source ? `${p.source}${p.epc ? `, EPC: ${p.epc}` : ""}` : undefined, cites: p.citations, caveat: p.caveat });
  });
  c.registrations.forEach((r, i) => {
    const completed = doneSet.has(r.name) || !!r.on_file;
    const st = decide(r.verified === true, r.severity, completed);
    rows.push({ key: `r${i}`, group: "Registrations", title: r.name, status: st, toggle: r.name, done: completed,
      reason: `${r.scope}${r.on_file ? ". On file in your registrations." : ""}${st === "Not verified" ? ". This requirement has not been checked against the official document." : ""}`,
      next: st === "Done" || st === "No action needed" ? "None" : st === "Not verified" ? "Confirm with your CHA or the source" : "Register, or add it under Registrations", source: r.source });
  });
  c.destination_rules.forEach((r, i) => {
    const completed = doneSet.has(r.name);
    const st: Status = completed ? "Done" : r.severity === "ok" ? "No action needed" : "Action needed";
    rows.push({ key: `d${i}`, group: "Destination", title: r.name, status: st, toggle: r.name, done: completed, reason: r.severity === "ok" ? "No action for this destination." : "Applies to this destination.",
      next: st === "Action needed" ? "Complete this before shipping" : "None", source: r.source });
  });
  const uploaded: Record<string, string> = { "Commercial Invoice": "commercial_invoice", "Packing List": "packing_list" };
  c.documents.forEach((d, i) => {
    const have = !!uploaded[d.name] && hasDocType(s, uploaded[d.name]);
    rows.push({ key: `x${i}`, group: "Documents", title: d.name, status: have ? "Done" : "Action needed", reason: (have ? "Uploaded and checked in step 5. " : "") + (d.note ?? d.scope),
      next: have ? "None" : "Prepare this document", source: d.scope });
  });
  inc?.lines.forEach((l, li) => l.schemes.forEach((sc, si) => {
    const st: Status = sc.status === "estimated" ? "Done" : sc.status === "needs_input" ? "Action needed" : "Not verified";
    rows.push({ key: `i${li}-${si}`, group: "Incentives", title: `${sc.scheme}, ${l.description || l.hs_code}`, status: st,
      reason: sc.benefit_inr != null ? `Estimate ${inr(sc.benefit_inr)}${sc.rate_pct != null ? ` at ${sc.rate_pct}%` : ""}. ${sc.basis}` : (sc.status === "rate_unavailable" ? sc.reason : sc.message) ?? sc.basis,
      next: st === "Action needed" ? "Choose your exporter category in step 1" : sc.status === "indicative" ? "Indicative amount: confirm the rate with your customs broker before claiming" : st === "Not verified" ? "No amount is shown until the rate is verified" : "Note it for your filing", source: sc.basis, cites: sc.citations });
  }));
  inc?.other_schemes.forEach((o, i) => rows.push({ key: `o${i}`, group: "Incentives", title: o.name, status: "Not verified", reason: `No amount worked out. ${o.basis}`, next: "Assess with your CHA or consultant", source: o.source }));
  return rows;
}

export function StepRequirements({ s, onChange, onToast, goStep }: { s: Shipment; onChange: (x: Shipment) => void; onToast: (m: string) => void; goStep: (k: StepKey) => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState("");
  const [compare, setCompare] = useState(false);
  const [err, setErr] = useState("");
  const c = s.analysis?.compliance, inc = s.analysis?.incentives;
  const rows = buildRows(s);

  const toggle = async (name: string, done: boolean) => {
    setBusy(name); setErr("");
    try { onChange(await api.toggleAction(s.id, name, done)); } catch (e) { setErr((e as Error).message); onToast("Could not save. " + (e as Error).message); } finally { setBusy(""); }
  };

  if (!c) return (
    <div className="empty">{s.confirmed_hs || s.documents.length ? "Requirements are being prepared. Reload this page in a moment." : "Requirements appear once an HS code is confirmed or documents with HS codes are uploaded."}
      <div style={{ marginTop: 10 }}><button className="btn" onClick={() => goStep("hs")}>Go to HS code</button></div></div>
  );

  const cell = (r: Row): ReactNode => (
    <>
      <tr>
        <td><button className="link" aria-expanded={open === r.key} onClick={() => setOpen(open === r.key ? null : r.key)}>{r.title}</button></td>
        <td><Badge tone={tone(r.status)}>{r.status}</Badge></td>
        <td>{prettyDates(r.reason)}</td>
        <td>{r.next}
          {r.toggle && (r.status === "Action needed" || r.done) && (
            <div><label className="faint"><input type="checkbox" checked={!!r.done} disabled={busy === r.toggle} onChange={(e) => toggle(r.toggle!, e.target.checked)} /> Mark as done</label></div>
          )}
        </td>
      </tr>
      {open === r.key && (
        <tr className="sub"><td colSpan={4}>
          {r.source && <div>Source: {r.source}</div>}
          {r.caveat && <div className="faint">{r.caveat}</div>}
          {r.cites && r.cites.length > 0 ? <Cites cites={r.cites} /> : <div className="faint">No official page is attached to this item.</div>}
        </td></tr>
      )}
    </>
  );

  return (
    <div className="grid">
      <Panel>
        <Heading title="Requirements for this shipment" sub={`${s.confirmed_hs ? `HS ${s.confirmed_hs}` : "HS code not confirmed"} to ${s.destination_country || "destination not set"}. Rule base v${c.rule_version}${c.fta ? `. Trade agreement: ${c.fta}` : ""}`}
          right={<button className="btn sm" aria-expanded={compare} onClick={() => setCompare(!compare)}>Compare markets</button>} />
        {err && <div className="error" role="alert" style={{ margin: 12 }}>{err}</div>}
        <div style={{ overflowX: "auto" }}>
          <table className="t">
            <thead><tr><th>Requirement</th><th>Status</th><th>Why</th><th>Next action</th></tr></thead>
            <tbody>
              {GROUPS.map((g) => {
                const rs = rows.filter((r) => r.group === g);
                return (
                  <Fragment key={g}>
                    <tr className="section"><td colSpan={4}>{g}</td></tr>
                    {rs.length === 0 ? <tr><td colSpan={4} className="faint">{g === "Incentives" ? (inc ? "No incentive schemes found for these lines." : "Not worked out yet.") : "None listed for this shipment."}</td></tr> : rs.map((r) => <Fragment key={r.key}>{cell(r)}</Fragment>)}
                    {g === "Incentives" && inc && (
                      <tr><td colSpan={4} className="faint">
                        {inc.total_benefit_inr != null ? <>Total estimate {inr(inc.total_benefit_inr)} at {inc.currency} 1 = ₹{inc.fx_rate}. {inc.fx_note} </> : "No total is shown: a figure needs a verified rate and a confirmed scheme and line. "}
                        {inc.note}
                      </td></tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </Panel>
      {compare && <Panel><Heading title="Compare markets" sub="The same goods to other destinations, and the requirement map" /><div className="panel-body"><WhatIf s={s} /></div></Panel>}
    </div>
  );
}
