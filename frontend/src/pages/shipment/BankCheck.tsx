import { useState } from "react";
import { api } from "../../api";
import type { Shipment } from "../../api";
import { Badge, Heading, Panel } from "../../ui";
import { stakeText } from "../../text";

/** The differences traced back to the mistakes behind them. Each link is proven by arithmetic on the server. */
export function RootCauses({ s }: { s: Shipment }) {
  const r = s.analysis.root_causes;
  const open = s.discrepancies.filter((d) => (d.status === "open" || d.status === "review") && d.severity !== "info").length;
  if (!r || !open || r.causes.length < 2 || r.causes.length >= r.differences) return null;
  return (
    <Panel>
      <Heading title={`${r.differences} differences come from ${r.causes.length} mistakes`} sub="Correct these and the rest follow. A difference is linked to a mistake only when the numbers add up." />
      <div style={{ overflowX: "auto" }}>
        <table className="t">
          <thead><tr><th>Mistake</th><th className="num">Differences it explains</th><th>Effect on the invoice total</th></tr></thead>
          <tbody>{r.causes.map((c) => (
            <tr key={c.title}><td><b>{c.title}</b>{c.detail && <div className="faint">{c.detail}</div>}</td><td className="num">{c.covers.length}</td>
              <td>{c.effect ? `${c.effect.amount > 0 ? "+" : "−"}${stakeText({ amount: Math.abs(c.effect.amount), currency: c.effect.currency, inr: null })}` : "—"}</td></tr>
          ))}</tbody>
        </table>
      </div>
      {r.proofs.map((p) => <div key={p} className="panel-body" style={{ paddingTop: 8 }}><b>Proof:</b> {p}</div>)}
    </Panel>
  );
}

const TONE: Record<string, string> = { ok: "ok", problem: "critical", unknown: "neutral" };
const SAY: Record<string, string> = { ok: "Complies", problem: "May be refused", unknown: "Not checked" };

/** Would the bank accept these documents? Every check against the letter of credit, with the rule behind it. */
export function BankCheck({ s, reload, onToast }: { s: Shipment; reload: () => Promise<unknown> | void; onToast: (m: string) => void }) {
  const r = s.analysis.credit;
  const [busy, setBusy] = useState("");
  const [all, setAll] = useState(false);
  if (!r) return null;
  const bad = r.checks.filter((c) => c.status === "problem");
  const rows = all ? [...bad, ...r.checks.filter((c) => c.status !== "problem")] : bad;
  const obtained = async (name: string) => {
    setBusy(name);
    try { await api.toggleAction(s.id, name, true); await reload(); onToast(`${name} marked as obtained`); }
    catch (e) { onToast((e as Error).message); } finally { setBusy(""); }
  };
  const agree = !s.discrepancies.some((d) => !d.code.startsWith("lc_") && d.field !== "documents" && d.severity === "critical" && d.status === "open");
  return (
    <Panel>
      <Heading title="Bank check: letter of credit" sub={`Credit ${r.number ?? "number not read"} · ${r.currency ?? ""} ${r.amount != null ? r.amount.toLocaleString("en-US") : ""}. The bank pays only if the documents match the credit.`}
        right={<Badge tone={bad.length ? "critical" : "ok"}>{bad.length ? `${bad.length} reason${bad.length === 1 ? "" : "s"} to refuse payment` : "No reason to refuse found"}</Badge>} />
      <div className="panel-body stack">
        {bad.length > 0 && agree && <div><b>Your documents agree with each other, and the bank could still refuse them.</b></div>}
        <div className="faint">Latest shipment {r.latest_shipment ?? "not read"} · Credit expires {r.expiry ?? "not read"} · Present documents by {r.present_by ?? "not known"}{r.days_to_present != null && r.days_to_present >= 0 ? ` (${r.days_to_present} days left)` : ""}</div>
        {r.unread.length > 0 && <div className="warn-text">Could not read: {r.unread.join(", ")}. Check these by hand.</div>}
      </div>
      {rows.length > 0 && <div style={{ overflowX: "auto" }}>
        <table className="t" style={{ width: "100%" }}>
          <thead><tr><th style={{ width: "20%" }}>Check</th><th>The credit says</th><th>Your documents</th><th>What to do</th></tr></thead>
          <tbody>{rows.map((c) => (
            <tr key={c.key}>
              <td><b>{c.label}</b><div className="faint">{c.basis}</div><Badge tone={TONE[c.status]}>{SAY[c.status]}</Badge></td><td style={{ overflowWrap: "anywhere" }}>{c.credit.length > 90 ? c.credit.slice(0, 88) + "…" : c.credit}</td><td>{c.document}</td>
              <td>{c.amend && <div><Badge tone="warning">Needs a credit amendment</Badge></div>}{c.action || "Nothing"}
                {c.key === "documents" && c.status === "problem" && <div className="form-row" style={{ marginTop: 6 }}>{r.documents.filter((d) => d.status === "to obtain").map((d) =>
                  <button key={d.wording} className="btn sm" disabled={busy === d.name} onClick={() => obtained(d.name)}>{d.name} obtained</button>)}</div>}
              </td>
            </tr>
          ))}</tbody>
        </table>
      </div>}
      <div className="panel-body form-row">
        <button className="btn sm" aria-expanded={all} onClick={() => setAll(!all)}>{all ? "Show problems only" : `Show all ${r.checks.length} checks (${r.passed} comply)`}</button>
        <span className="faint">{r.note}</span>
      </div>
    </Panel>
  );
}
