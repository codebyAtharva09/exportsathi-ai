import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { api } from "../api";
import type { BuyerHistory, GeneratedDoc, Shipment } from "../api";
import { fmtDateTime, realName, realReason, REASON_RULE } from "../text";
import { Seal } from "../illustrations";
import { Badge, Heading, Icon, Panel, Spinner } from "../ui";

const KINDS = [["commercial_invoice", "Commercial Invoice"], ["packing_list", "Packing List"], ["shipping_bill_draft", "Shipping Bill draft"], ["shipping_instructions", "Shipping Instructions"]] as const;
const when = fmtDateTime;

export default function Approval({ s, onChange, onToast, children }: { children?: ReactNode; s: Shipment; onChange: (x: Shipment) => void; onToast: (m: string) => void }) {
  const ap = s.approval ?? { status: "not_approved" as const, blockers: [] };
  const approved = ap.status === "approved";
  const [name, setName] = useState("");
  const [role, setRole] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [docs, setDocs] = useState<GeneratedDoc[] | null>(null);
  const [bank, setBank] = useState<BuyerHistory["rows"][number] | null>(null);
  const [reason, setReason] = useState("");
  useEffect(() => { let live = true; api.history(s.id).then((h) => { if (live) setBank(h.rows.find((r) => r.alert) ?? null); }).catch(() => { if (live) setBank(null); }); return () => { live = false; }; }, [s.id, s.updated_at]);

  const loadDocs = useCallback(() => { api.generated(s.id).then(setDocs).catch(() => setDocs([])); }, [s.id]);
  useEffect(() => { loadDocs(); }, [loadDocs, s.updated_at, ap.status]);
  useEffect(() => { // generated PDFs open in another tab; refresh the list when the user returns
    window.addEventListener("focus", loadDocs);
    return () => window.removeEventListener("focus", loadDocs);
  }, [loadDocs]);

  // Play the stamp (or the break) only when the server's answer changes while this screen is open, not on every visit.
  const before = useRef(ap.status);
  const [move, setMove] = useState("");
  useEffect(() => {
    if (before.current !== ap.status) setMove(ap.status === "approved" ? "engage" : ap.status === "superseded" ? "break" : "");
    before.current = ap.status;
  }, [ap.status]);

  const sending = useRef(false); // two clicks in the same instant must not approve twice
  const approve = async () => {
    if (sending.current) return;
    sending.current = true; setBusy(true); setErr("");
    try { onChange(await api.approve(s.id, name.trim(), role.trim(), bank ? reason.trim() : undefined)); onToast("Data approved"); }
    catch (e) { setErr((e as Error).message); } finally { sending.current = false; setBusy(false); }
  };
  if (!s.documents.length) return <div className="empty">Upload documents first.</div>;
  const blocked = ap.blockers.length > 0;

  return (
    <div className="grid">
      <section className={`sealbox ${ap.status} ${move}`} aria-label="Approval of shipment data">
        <div className="art"><Seal state={ap.status} size={164} /></div>
        <div className="txt" aria-live="polite">
          <h2 className="state">{approved ? "Sealed" : ap.status === "superseded" ? "Seal broken" : "Not sealed yet"}</h2>
          {approved && <p className="who">Shipment data <b className="mono">{s.reference}</b> approved by <b>{ap.by}</b>{ap.role ? `, ${ap.role}` : ""}{ap.at ? ` on ${when(ap.at)}` : ""}.<br />Any change to the documents or values withdraws this approval.</p>}
          {ap.status === "superseded" && <p className="who">This data was approved by <b>{ap.by ?? "someone"}</b>{ap.role ? `, ${ap.role}` : ""}{ap.at ? ` on ${when(ap.at)}` : ""}, but the data was changed after that{ap.broken_at ? ` (${when(ap.broken_at)})` : ""}. Approve again after checking the changes.</p>}
          {ap.status === "not_approved" && <p className="who">Documents generated after approval carry the approver's name; before approval they are marked draft.</p>}
          {blocked && <div><b>Cannot approve yet</b><ul>{ap.blockers.map((b) => <li key={b}>{b}</li>)}</ul></div>}
          {approved && ap.bank_change && <p className="who">Bank account changed, {ap.bank_change.before} to {ap.bank_change.now}. Reason given: <b>{ap.bank_change.reason}</b></p>}
          {!approved && bank && (
            <div className="error" role="alert" style={{ margin: 0 }}>
              <b>Bank account changed.</b> This invoice says {bank.now}. The last approved order to this buyer ({bank.reference}) said {bank.before}. {bank.note}
              <label style={{ display: "block", marginTop: 8 }}>What did you check? (needed to approve)
                <input className="inp" style={{ width: "100%" }} maxLength={500} placeholder="For example: new account confirmed by the accounts head" value={reason} onChange={(e) => setReason(e.target.value)} />
              </label>
              {!realReason(reason) && <div className="faint">{REASON_RULE}</div>}
            </div>
          )}
          {err && <div className="error" role="alert" style={{ margin: 0 }}>{err}</div>}
          {!approved && (
            <div className="sign">
              <label>Approver name<input className="inp" placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} /></label>
              <label>Approver role<input className="inp" placeholder="Role, e.g. Export manager" value={role} onChange={(e) => setRole(e.target.value)} /></label>
              <button className="btn primary" onClick={approve} disabled={busy || blocked || !realName(name) || !role.trim() || (!!bank && !realReason(reason))}>{busy ? <Spinner /> : <Icon name="check" size={15} />}Approve data</button>
            </div>
          )}
          {!approved && name !== "" && !realName(name) && <p className="note" role="alert">Enter the approver's name: at least 2 characters, with a letter.</p>}
          <p className="note">This approves the shipment data. It is not customs clearance. The name and role are typed by you and are not verified: sign-in is not built yet, so anyone using this screen can enter any name. The approval is recorded in the history tab.</p>
        </div>
      </section>
      {children}
    <div className="grid g2">
        <Panel>
          <Heading title="Hand-off" sub="Nothing leaves this app. XportPRO here is our replica, not the live product." />
          <div className="panel-body stack">
            {!approved && <div className="note" style={{ margin: 0 }}>Data is not approved yet. These files carry the current values and should be treated as drafts.</div>}
            <div className="form-row">
              {approved && <a className="btn primary" href={`#/xport/${s.id}`}>Continue in XportPRO replica</a>}
              <a className="btn" href={api.proofPackUrl(s.id)} target="_blank" rel="noreferrer"><Icon name="download" size={15} />Download proof pack (PDF)</a>
              <a className="btn" href={api.workbookUrl(s.reference)} download><Icon name="download" size={15} />Excel workbook (.xlsx)</a>
              <a className="btn" href={api.genUrl(s.id, "shipping_bill_json")} download={`${s.reference}-shipping-bill.json`}><Icon name="download" size={15} />Shipping Bill data (JSON)</a>
            </div>
          </div>
        </Panel>
        <Panel>
          <Heading title="Generate documents" sub={approved ? "Built from the approved values" : "Marked DRAFT until the data is approved"} />
          <div className="panel-body form-row">
            {KINDS.map(([k, t]) => (
              <a key={k} className="btn" href={api.genUrl(s.id, k)} target="_blank" rel="noreferrer">
                <Icon name="download" size={15} />{t} (PDF){approved ? "" : ", draft"}
              </a>
            ))}
          </div>
        </Panel>
    </div>
        <Panel>
          <Heading title="Generated documents" right={<button className="btn sm" onClick={loadDocs}>Refresh</button>} />
          {!docs ? <div className="empty"><Spinner dark /></div> : docs.length === 0 ? <div className="empty">Nothing generated yet.</div> : (
            <table className="t">
              <thead><tr><th>Document</th><th className="num">Version</th><th>Status</th><th>Approved by</th><th>Created</th><th /></tr></thead>
              <tbody>{docs.map((d) => (
                <tr key={d.id}>
                  <td>{d.title}</td><td className="num">v{d.version}</td>
                  <td><Badge tone={d.status === "approved" ? "ok" : d.status === "superseded" ? "warning" : "neutral"}>{d.status}</Badge>
                    {d.needs_regeneration && <div className="warn-text">needs regeneration</div>}</td>
                  <td>{d.approved_by ?? <span className="faint">not approved</span>}</td>
                  <td className="faint">{when(d.created_at)}</td>
                  <td><a className="btn sm" href={api.generatedFileUrl(d.id)} target="_blank" rel="noreferrer">Open</a></td>
                </tr>
              ))}</tbody>
            </table>
          )}
        </Panel>
    </div>
  );
}
