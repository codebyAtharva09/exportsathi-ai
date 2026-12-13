import { useEffect, useRef, useState } from "react";
import { api, DOC_LABEL, DOC_SHORT, num } from "../../api";
import type { Discrepancy, Shipment } from "../../api";
import { Badge, Cites, Heading, Icon, Panel, Spinner } from "../../ui";
import { agree, CrossCheck } from "./CrossCheck";
import { BankCheck, RootCauses } from "./BankCheck";
import { BuyerHistory } from "./BuyerHistory";
import { stakeText, realReason, REASON_RULE } from "../../text";
import { prettyDates } from "../../text";

/** What a finding rests on, so nobody has to guess whether it is law, arithmetic or just two files disagreeing. */
const basisOf = (code: string) =>
  code.startsWith("lc_") ? "The letter of credit, tested with UCP 600 (the ICC rules banks apply)"
  : code === "hs_line_omitted" ? "Official government document (cited below)"
  : code === "arithmetic" || code === "total_vs_lines" || code === "weight_logic" ? "Arithmetic inside one document"
  : code === "hs_incomplete" ? "ITC(HS) codes have 8 digits"
  : code === "hs_unknown" ? "Tariff list built from DGFT schedules"
  : code.startsWith("missing") || ["unreadable_document", "older_version", "version_unclear", "several_documents"].includes(code) ? "Completeness of the files you uploaded"
  : code.startsWith("intake") ? "Compared with the details you declared"
  : "Your documents compared with each other";

/** Short name of the field in question, so a finding can be read from the back of the room. The full message stays below it. */
const FIELD: Record<string, string> = {
  incoterm: "Incoterm", currency: "Currency", payment_terms: "Payment terms", buyer: "Buyer", seller: "Seller", port_loading: "Port of loading", port_discharge: "Port of discharge",
  destination_country: "Destination country", hs_code: "HS code", qty: "Quantity", unit_price: "Unit price", amount: "Amount", net_wt_kg: "Net weight (kg)", gross_wt_kg: "Gross weight (kg)", packages: "Packages",
  "totals.amount": "Total value", "totals.qty": "Total quantity", "totals.net_wt_kg": "Total net weight (kg)", "totals.gross_wt_kg": "Total gross weight (kg)", "totals.packages": "Total packages", documents: "Documents",
};
const fieldName = (f: string) => FIELD[f] ?? f.replace(/^totals\./, "total ").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

const isOpen = (d: Discrepancy) => d.status === "open" || d.status === "review";
const cellText = (v: unknown) => (v == null || v === "" ? "not found" : Array.isArray(v) ? v.join(", ") : typeof v === "object" ? JSON.stringify(v) : num(v));

function CorrectionRequest({ s }: { s: Shipment }) {
  const types = [...new Set(s.documents.map((d) => d.doc_type))].filter((t) => t !== "unknown");
  const [open, setOpen] = useState<string | null>(null);
  const [draft, setDraft] = useState<{ to_role: string; subject: string; body: string } | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState("");
  if (!types.length || !s.discrepancies.length) return null;
  const draftFor = async (t: string) => {
    setBusy(t); setMsg(""); setOpen(t); setDraft(null);
    try { const r = await api.correctionRequest(s.id, t); setDraft(r); setSubject(r.subject); setBody(r.body); }
    catch (e) { setMsg(/404|not found|nothing/i.test((e as Error).message) ? `Nothing to correct in the ${(DOC_LABEL[t] ?? t).toLowerCase()}.` : `Could not draft the request: ${(e as Error).message}`); }
    finally { setBusy(""); }
  };
  const copy = async () => {
    const text = `Subject: ${subject}\n\n${body}`;
    try { await navigator.clipboard.writeText(text); setMsg("Copied. Paste it into your e-mail."); }
    catch { setMsg("Copy was blocked by the browser. Select the text and copy it by hand."); }
  };
  return (
    <Panel>
      <Heading title="Ask for corrected documents" sub="Draft an e-mail to whoever issued a document, listing what to correct. Nothing is sent from this app." />
      <div className="panel-body stack">
        <div className="form-row">
          {types.map((t) => <button key={t} className="btn sm" disabled={busy === t} aria-pressed={open === t} onClick={() => draftFor(t)}>{busy === t ? <Spinner dark /> : null}{t === "letter_of_credit" ? "Draft amendment request: Letter of Credit" : `Draft correction request: ${DOC_LABEL[t] ?? t}`}</button>)}
        </div>
        {msg && <div className="note" role="status" style={{ margin: 0 }}>{msg}</div>}
        {open && draft && (
          <div className="stack">
            <div className="faint">To: {draft.to_role || "the issuer of the document"}. Edit the text below before you copy it.</div>
            <label className="muted" htmlFor="cr-subject">Subject</label>
            <input id="cr-subject" className="inp" value={subject} onChange={(e) => setSubject(e.target.value)} />
            <label className="muted" htmlFor="cr-body">Message</label>
            <textarea id="cr-body" className="inp" style={{ minHeight: 200 }} value={body} onChange={(e) => setBody(e.target.value)} />
            <div className="form-row"><button className="btn primary" onClick={copy}>Copy</button><span className="warn-text">Nothing is sent from this app.</span></div>
          </div>
        )}
      </div>
    </Panel>
  );
}

const impactLine = (i: NonNullable<Discrepancy["impact"]>) =>
  `${i.amount > 0 ? "Overstated" : "Understated"} by ${stakeText({ amount: i.amount, currency: i.currency, inr: i.inr })}`;

export function StepCheck({ s, reload, onToast, setErr }: { s: Shipment; reload: () => Promise<unknown> | void; onToast: (m: string) => void; setErr: (m: string) => void }) {
  const [busy, setBusy] = useState<number | null>(null);
  const [allBusy, setAllBusy] = useState(false);
  const docName = (id: number) => DOC_SHORT[s.documents.find((d) => d.id === id)?.doc_type ?? ""] ?? `document ${id}`;
  const [editing, setEditing] = useState<number | null>(null);
  const [editVal, setEditVal] = useState("");
  const [excusing, setExcusing] = useState<number | null>(null);
  const [why, setWhy] = useState("");
  // Flash a card once when it moves from open to resolved/ignored.
  const prevSt = useRef<Map<number, boolean> | null>(null);
  const [flash, setFlash] = useState<Record<number, string>>({});
  useEffect(() => {
    const now = new Map(s.discrepancies.map((d) => [d.id, isOpen(d)] as const));
    const prev = prevSt.current;
    if (prev) setFlash((f) => {
      const n = { ...f };
      for (const d of s.discrepancies) {
        if (prev.get(d.id) && !isOpen(d)) n[d.id] = d.status === "resolved" ? "flash-ok" : "flash-grey";
        else if (isOpen(d)) delete n[d.id];
      }
      return n;
    });
    prevSt.current = now;
  }, [s.discrepancies]);
  const act = async (d: Discrepancy, action: "apply" | "ignore" | "reopen" | "review" | "edit", value?: string, reason?: string) => {
    setBusy(d.id);
    try {
      const before = s.readiness_score;
      const r = await api.act(s.id, d.id, action, value, reason);
      await reload();
      setEditing(null); setExcusing(null);
      if (action === "apply" || action === "edit") onToast(`Corrected ${d.field}. Readiness ${Math.round(before)} to ${Math.round(r.readiness)}`);
      if (action === "review") onToast(`${d.field} marked for manual review. It stays open until someone resolves it.`);
    } catch (e) { onToast((e as Error).message); } finally { setBusy(null); }
  };

  const omitted = s.discrepancies.filter((x) => x.code === "hs_line_omitted");
  const replacements = (d: Discrepancy): string[] => {
    const own = d.values?.replaced_by;
    if (d.code === "hs_line_omitted") return Array.isArray(own) && !(own as string[]).includes(s.confirmed_hs) ? (own as string[]) : [];
    if (d.code !== "item_hs_code_mismatch") return [];
    const hit = omitted.find((o) => Object.values(o.values ?? {}).some((v) => v === d.suggestion.value));
    const r = hit?.values?.replaced_by;
    return hit && Array.isArray(r) ? (r as string[]) : [];
  };
  const confirmHs = async (d: Discrepancy, code: string) => {
    setBusy(d.id);
    try { await api.confirmHs(s.id, code); await reload(); onToast(`HS ${code} confirmed`); }
    catch (e) { onToast((e as Error).message); } finally { setBusy(null); }
  };
  const fixable = s.discrepancies.filter((d) => isOpen(d) && d.suggestion.value !== undefined && replacements(d).length === 0).length;
  const fixAll = async () => {
    if (!window.confirm(`Apply all suggested corrections? ${fixable} value${fixable === 1 ? "" : "s"} will change in the verified data. The uploaded files are not modified, and you can reopen any item afterwards.`)) return;
    setAllBusy(true);
    const before = s.readiness_score;
    try {
      const r = await api.fixAll(s.id);
      await reload();
      onToast(`Applied ${r.applied} corrections. Readiness ${Math.round(before)} to ${Math.round(r.readiness)}`);
    } catch (e) { setErr((e as Error).message); } finally { setAllBusy(false); }
  };

  const rank = (d: Discrepancy) => (!isOpen(d) ? 3 : d.code === "hs_line_omitted" ? 0 : d.severity === "critical" ? 1 : d.severity === "warning" ? 2 : 2.5);
  const sorted = [...s.discrepancies].sort((a, b) => rank(a) - rank(b));
  const crit = s.discrepancies.filter((d) => isOpen(d) && d.severity === "critical").length;
  const warn = s.discrepancies.filter((d) => isOpen(d) && d.severity === "warning").length;
  const closed = s.discrepancies.filter((d) => !isOpen(d)).length;
  const table = useRef<HTMLDivElement>(null);
  const openCount = s.discrepancies.filter((d) => isOpen(d) && d.severity !== "info").length;

  return (
    <div className="grid">
      <BankCheck s={s} reload={reload} onToast={onToast} />
      <BuyerHistory s={s} alertOnly />
      <RootCauses s={s} />
      <Panel>
        <div className="tally">
          <h2>{openCount ? `${openCount} difference${openCount === 1 ? "" : "s"} to resolve` : "Differences between documents"}</h2>
          <div className="nums">
            <span><i className="c-crit" aria-hidden="true" /><b>{crit}</b> critical</span>
            <span><i className="tri" aria-hidden="true" /><b>{warn}</b> warning{warn === 1 ? "" : "s"}</span>
            <span><i className="c-done" aria-hidden="true" /><b>{closed}</b> closed</span>
          </div>
          {fixable > 0 ? <button className="btn success" onClick={fixAll} disabled={allBusy}>{allBusy ? <Spinner /> : null}Apply all suggested corrections ({fixable})</button> : <span />}
          {crit + warn + closed > 0 && <div className="bar" aria-hidden="true">{([["c-crit", crit], ["c-warn", warn], ["c-done", closed]] as const).filter(([, n]) => n > 0).map(([c, n]) => <i key={c} className={c} style={{ flex: n }} />)}</div>}
        </div>
        <div className="tally-sub">
          <span>Where your documents disagree with each other or with the rules. Apply the suggestion, or ignore it if the document is right.</span>
          {s.documents.length > 0 && <button className="link" onClick={() => table.current?.scrollIntoView({ block: "start" })}>See every field, document by document</button>}
        </div>
        <div>
          {s.discrepancies.length === 0 && <div className="empty">{s.documents.length ? "No differences found. These documents agree with each other." : "Upload documents in step 4 to start the check."}</div>}
          {sorted.map((d, i) => {
            const vals = Object.entries(d.values ?? {}).filter(([k]) => k !== "replaced_by");
            const repl = replacements(d);
            const item = d.code.startsWith("item_") && d.item_index != null ? s.golden_record.items?.[d.item_index]?.description : undefined;
            const hold = repl.length > 0 && d.status === "open" && d.code === "item_hs_code_mismatch";
            const suggestion = d.suggestion.value !== undefined && !hold ? cellText(d.suggestion.value) : "";
            return (
              <Panel key={d.id} className={`disc ${d.severity} ${!isOpen(d) ? `resolved ${d.status}` : ""} ${flash[d.id] ?? ""}`}>
                <div className="no" aria-hidden="true">{String(i + 1).padStart(2, "0")}</div>
                <div className="body">
                  <div className="top">
                    <h3>{fieldName(d.field)}{item ? `: ${item}` : ""}</h3>
                    <span title={d.code}><Badge tone={d.severity}>{d.severity}</Badge></span>
                    {d.status !== "open" && <Badge tone={d.status === "resolved" ? "green" : d.status === "review" ? "warning" : "neutral"}>{d.status === "review" ? "manual review" : d.status === "resolved" ? "corrected" : d.status}</Badge>}
                    {!isOpen(d) && <button className="btn ghost sm" style={{ marginLeft: "auto" }} onClick={() => act(d, "reopen")}>Reopen</button>}
                  </div>
                  <div className="msg">{prettyDates(d.message)}</div>
                  {d.impact && d.impact.amount !== 0 && (
                    <div className="impact"><b>{impactLine(d.impact)}</b>
                      {d.impact.rodtep_inr != null && d.impact.rodtep_inr !== 0 && <> · RoDTEP estimate changes by ₹{Math.round(d.impact.rodtep_inr).toLocaleString("en-IN")}</>}
                      {d.impact.basis && <details><summary>How this is worked out</summary><div className="faint">{d.impact.basis}</div></details>}
                    </div>
                  )}
                  {isOpen(d) && <div className="cmp">
                    {vals.map(([k, v]) => {
                      const ok = d.suggestion.value !== undefined && repl.length === 0 ? agree(v, d.suggestion.value, d.field) : null;
                      const text = cellText(v);
                      return <div key={k} className={`plate ${ok === false ? "differs" : ok ? "same" : ""}`}><span className="from">{DOC_SHORT[k] ?? k.replace(/_/g, " ")}{ok === false ? <b>differs</b> : ok ? <b>✓<span className="sr"> matches</span></b> : null}</span><span className={`val ${text.length > 18 ? "long" : ""}`}>{text}</span></div>;
                    })}
                    {suggestion && <>{vals.length > 0 && <span className="arrow" aria-hidden="true">→</span>}<div className="plate suggest"><span className="from">Suggested value</span><span className={`val ${suggestion.length > 18 ? "long" : ""}`}>{suggestion}</span></div></>}
                    <div className="acts">
                      {repl.map((c) => <button key={c} className="btn success" disabled={busy === d.id} onClick={() => confirmHs(d, c)}>Confirm {c}</button>)}
                      {d.suggestion.value !== undefined && repl.length === 0 && <button className="btn success" disabled={busy === d.id} onClick={() => act(d, "apply")}>{busy === d.id ? <Spinner /> : <Icon name="check" size={14} />}Apply</button>}
                      {repl.length === 0 && d.field !== "documents" && d.field !== "credit" && <button className="btn" disabled={busy === d.id} onClick={() => { setEditing(d.id); setEditVal(d.suggestion.value != null ? String(d.suggestion.value) : ""); }}>Edit value</button>}
                      {d.status === "open" && <button className="btn" disabled={busy === d.id} onClick={() => act(d, "review")}>Needs review</button>}
                      <button className="btn" disabled={busy === d.id} onClick={() => { if (d.severity === "critical") { setExcusing(d.id); setWhy(""); } else act(d, "ignore"); }}>Ignore</button>
                    </div>
                  </div>}
                  {editing === d.id && (
                    <form className="form-row" style={{ marginTop: 10 }} onSubmit={(e) => { e.preventDefault(); act(d, "edit", editVal); }}>
                      <label className="muted" htmlFor={`ed-${d.id}`}>Correct value</label>
                      <input id={`ed-${d.id}`} className="inp" style={{ maxWidth: 260 }} value={editVal} autoFocus onChange={(e) => setEditVal(e.target.value)} />
                      <button className="btn primary sm" disabled={busy === d.id || !editVal.trim()}>Save</button>
                      <button type="button" className="btn ghost sm" onClick={() => setEditing(null)}>Cancel</button>
                      <span className="faint">Written to the verified data; the uploaded file is not changed.</span>
                    </form>
                  )}
                  {excusing === d.id && (
                    <form className="form-row" style={{ marginTop: 10 }} onSubmit={(e) => { e.preventDefault(); act(d, "ignore", undefined, why.trim()); }}>
                      <label className="muted" htmlFor={`why-${d.id}`}>Why is this acceptable?</label>
                      <input id={`why-${d.id}`} className="inp" style={{ minWidth: 280 }} value={why} autoFocus maxLength={500} onChange={(e) => setWhy(e.target.value)} />
                      <button className="btn primary sm" disabled={busy === d.id || !realReason(why)}>Ignore with this reason</button>
                      <button type="button" className="btn ghost sm" onClick={() => setExcusing(null)}>Cancel</button>
                      <span className="faint">{REASON_RULE} Kept in the history and the proof pack.</span>
                    </form>
                  )}
                  <div className="why">
                    {repl.length > 0 && d.status === "open" && d.code === "item_hs_code_mismatch" && <b>Confirm a current code first: {repl.join(", ")}</b>}
                    {d.suggestion.reason && <span><b>Why:</b> {prettyDates(d.suggestion.reason)}</span>}
                    {d.suggestion.apply_to && d.suggestion.apply_to.length > 0 && <span><b>Updates:</b> {d.suggestion.apply_to.map(docName).join(", ")}</span>}
                    <span><b>Basis:</b> {basisOf(d.code)}. <a href="#/how">How we check</a></span>
                    {d.suggestion.citation && <Cites cites={[d.suggestion.citation]} />}
                  </div>
                </div>
              </Panel>
            );
          })}
        </div>
      </Panel>
      <BuyerHistory s={s} />
      <CorrectionRequest s={s} />
      <div ref={table} style={{ scrollMarginTop: 60 }}><Panel>
        <details open>
          <summary style={{ padding: "12px 16px", cursor: "pointer", fontWeight: 600, fontSize: 18, color: "var(--navy)" }}>Reconciliation: every compared field, document by document</summary>
          <div className="panel-body"><CrossCheck s={s} /></div>
        </details>
      </Panel></div>
    </div>
  );
}
