import { useEffect, useRef, useState } from "react";
import { api, DOC_LABEL, DOC_SHORT, num } from "../../api";
import type { Discrepancy, Shipment } from "../../api";
import { Badge, Cites, Heading, Icon, Panel, Spinner } from "../../ui";
import { CrossCheck } from "./CrossCheck";
import { BankCheck, RootCauses } from "./BankCheck";
import { stakeText } from "../../text";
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

const isOpen = (d: Discrepancy) => d.status === "open" || d.status === "review";
const cellText = (v: unknown) => (v == null || v === "" ? "blank" : Array.isArray(v) ? v.join(", ") : typeof v === "object" ? JSON.stringify(v) : num(v));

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
  const openCount = s.discrepancies.filter((d) => isOpen(d) && d.severity !== "info").length;

  return (
    <div className="grid">
      <BankCheck s={s} reload={reload} onToast={onToast} />
      <RootCauses s={s} />
      <Panel>
        <Heading title={openCount ? `${openCount} difference${openCount === 1 ? "" : "s"} to resolve` : "Differences between documents"}
          sub="Where your documents disagree with each other or with the rules. Apply the suggestion, or ignore it if the document is right."
          right={fixable > 0 ? <button className="btn success sm" onClick={fixAll} disabled={allBusy}>{allBusy ? <Spinner /> : null}Apply all suggested corrections ({fixable})</button> : undefined} />
        <div className="panel-body grid" style={{ gap: 10 }}>
          {s.discrepancies.length === 0 && <div className="empty">{s.documents.length ? "No differences found. These documents agree with each other." : "Upload documents in step 4 to start the check."}</div>}
          {sorted.map((d) => {
            const vals = Object.entries(d.values ?? {}).filter(([k]) => k !== "replaced_by");
            const repl = replacements(d);
            return (
              <Panel key={d.id} className={`disc ${d.severity} ${!isOpen(d) ? "resolved" : ""} ${flash[d.id] ?? ""}`}>
                <div className="bar" />
                <div className="body">
                  <div className="row" style={{ gap: 8, marginBottom: 4 }}>
                    <span title={d.code}><Badge tone={d.severity}>{d.severity}</Badge></span>
                    {d.status !== "open" && <Badge tone={d.status === "resolved" ? "green" : d.status === "review" ? "warning" : "neutral"}>{d.status === "review" ? "manual review" : d.status === "resolved" ? "corrected" : d.status}</Badge>}
                  </div>
                  <div className="msg">{prettyDates(d.message)}</div>
                  <div className="faint">Basis: {basisOf(d.code)}. <a href="#/how">How we check</a></div>
                  {d.impact && d.impact.amount !== 0 && (
                    <div style={{ margin: "4px 0" }}><b>{impactLine(d.impact)}</b>
                      {d.impact.rodtep_inr != null && d.impact.rodtep_inr !== 0 && <> · RoDTEP estimate changes by ₹{Math.round(d.impact.rodtep_inr).toLocaleString("en-IN")}</>}
                      {d.impact.basis && <details><summary className="faint" style={{ cursor: "pointer" }}>How this is worked out</summary><div className="faint">{d.impact.basis}</div></details>}
                    </div>
                  )}
                  {vals.length > 0 && !d.code.startsWith("lc_") && (
                    <div style={{ overflowX: "auto", margin: "8px 0" }}>
                      <table className="t" style={{ width: "auto" }}>
                        <thead><tr>{vals.map(([k]) => <th key={k}>{DOC_SHORT[k] ?? k.replace(/_/g, " ")}</th>)}</tr></thead>
                        <tbody><tr>{vals.map(([k, v]) => <td key={k}>{cellText(v)}</td>)}</tr></tbody>
                      </table>
                    </div>
                  )}
                  {editing === d.id && (
                    <form className="form-row" style={{ margin: "8px 0" }} onSubmit={(e) => { e.preventDefault(); act(d, "edit", editVal); }}>
                      <label className="muted" htmlFor={`ed-${d.id}`}>Correct value</label>
                      <input id={`ed-${d.id}`} className="inp" style={{ maxWidth: 260 }} value={editVal} autoFocus onChange={(e) => setEditVal(e.target.value)} />
                      <button className="btn primary sm" disabled={busy === d.id || !editVal.trim()}>Save</button>
                      <button type="button" className="btn ghost sm" onClick={() => setEditing(null)}>Cancel</button>
                      <span className="faint">Written to the verified data; the uploaded file is not changed.</span>
                    </form>
                  )}
                  {excusing === d.id && (
                    <form className="form-row" style={{ margin: "8px 0" }} onSubmit={(e) => { e.preventDefault(); act(d, "ignore", undefined, why.trim()); }}>
                      <label className="muted" htmlFor={`why-${d.id}`}>Why is this acceptable?</label>
                      <input id={`why-${d.id}`} className="inp" style={{ minWidth: 280 }} value={why} autoFocus maxLength={500} onChange={(e) => setWhy(e.target.value)} />
                      <button className="btn primary sm" disabled={busy === d.id || why.trim().length < 5}>Ignore with this reason</button>
                      <button type="button" className="btn ghost sm" onClick={() => setExcusing(null)}>Cancel</button>
                      <span className="faint">Kept in the history and the proof pack.</span>
                    </form>
                  )}
                  {(d.suggestion.reason || d.suggestion.value !== undefined) && (
                    <div className="fix">
                      {repl.length > 0 && d.status === "open" && d.code === "item_hs_code_mismatch" ? <b>Confirm a current code first: {repl.join(", ")}</b> : (
                        <>{d.suggestion.value !== undefined && <>Suggested value: <span className="val">{cellText(d.suggestion.value)}</span></>}</>
                      )}
                      {d.suggestion.reason && <span className="muted">Why: {prettyDates(d.suggestion.reason)}</span>}
                      {d.suggestion.citation && <Cites cites={[d.suggestion.citation]} />}
                      {d.suggestion.apply_to && d.suggestion.apply_to.length > 0 && <span className="faint">Updates: {d.suggestion.apply_to.map(docName).join(", ")}</span>}
                    </div>
                  )}
                </div>
                <div className="acts">
                  {isOpen(d) ? <>
                    {repl.map((c) => <button key={c} className="btn success sm" disabled={busy === d.id} onClick={() => confirmHs(d, c)}>Confirm {c}</button>)}
                    {d.suggestion.value !== undefined && repl.length === 0 && <button className="btn success sm" disabled={busy === d.id} onClick={() => act(d, "apply")}>{busy === d.id ? <Spinner /> : <Icon name="check" size={14} />}Apply</button>}
                    {repl.length === 0 && d.field !== "documents" && d.field !== "credit" && <button className="btn sm" disabled={busy === d.id} onClick={() => { setEditing(d.id); setEditVal(d.suggestion.value != null ? String(d.suggestion.value) : ""); }}>Edit value</button>}
                    {d.status === "open" && <button className="btn sm" disabled={busy === d.id} onClick={() => act(d, "review")}>Needs review</button>}
                    <button className="btn sm" disabled={busy === d.id} onClick={() => { if (d.severity === "critical") { setExcusing(d.id); setWhy(""); } else act(d, "ignore"); }}>Ignore</button>
                  </> : <button className="btn ghost sm" onClick={() => act(d, "reopen")}>Reopen</button>}
                </div>
              </Panel>
            );
          })}
        </div>
      </Panel>
      <CorrectionRequest s={s} />
      <Panel>
        <details open>
          <summary style={{ padding: "10px 12px", cursor: "pointer", fontWeight: 600, color: "var(--navy)" }}>Reconciliation: every compared field, document by document</summary>
          <div className="panel-body"><CrossCheck s={s} /></div>
        </details>
      </Panel>
    </div>
  );
}
