import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { GeneratedDoc, Shipment } from "../api";
import { fmtDateTime } from "../text";
import { Badge, Heading, Icon, Panel, Spinner } from "../ui";

const KINDS = [["commercial_invoice", "Commercial Invoice"], ["packing_list", "Packing List"], ["shipping_bill_draft", "Shipping Bill draft"], ["shipping_instructions", "Shipping Instructions"]] as const;
const when = fmtDateTime;

export default function Approval({ s, onChange, onToast }: { s: Shipment; onChange: (x: Shipment) => void; onToast: (m: string) => void }) {
  const ap = s.approval ?? { status: "not_approved" as const, blockers: [] };
  const approved = ap.status === "approved";
  const [name, setName] = useState("");
  const [role, setRole] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [docs, setDocs] = useState<GeneratedDoc[] | null>(null);

  const loadDocs = useCallback(() => { api.generated(s.id).then(setDocs).catch(() => setDocs([])); }, [s.id]);
  useEffect(() => { loadDocs(); }, [loadDocs, s.updated_at, ap.status]);
  useEffect(() => { // generated PDFs open in another tab; refresh the list when the user returns
    window.addEventListener("focus", loadDocs);
    return () => window.removeEventListener("focus", loadDocs);
  }, [loadDocs]);

  const approve = async () => {
    setBusy(true); setErr("");
    try { onChange(await api.approve(s.id, name.trim(), role.trim())); onToast("Data approved"); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  if (!s.documents.length) return <div className="empty">Upload documents first.</div>;
  const blocked = ap.blockers.length > 0;

  return (
    <div className="grid g2">
      <div className="grid" style={{ alignContent: "start" }}>
        <Panel>
          <Heading title="Approval of shipment data" sub="Documents generated after approval carry the approver's name; before approval they are marked draft"
            right={<Badge tone={approved ? "ok" : ap.status === "superseded" ? "warning" : "neutral"}>{approved ? "Approved" : ap.status === "superseded" ? "Approval superseded" : "Not approved"}</Badge>} />
          <div className="panel-body stack">
            {approved && <div className="okbox pop-in" style={{ margin: 0 }}><b>Sealed.</b> Approved by <b>{ap.by}</b>{ap.role ? `, ${ap.role}` : ""}{ap.at ? ` on ${when(ap.at)}` : ""}. Any change to the documents or values withdraws this approval.</div>}
            {ap.status === "superseded" && <div className="warnbox" style={{ margin: 0 }}><b>Seal broken.</b> This data was approved by <b>{ap.by ?? "someone"}</b>{ap.role ? `, ${ap.role}` : ""}{ap.at ? ` on ${when(ap.at)}` : ""}, but the data has changed since. Approve again after checking the changes.</div>}
            {blocked && <div>
              <b>Cannot approve yet</b>
              <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>{ap.blockers.map((b) => <li key={b}>{b}</li>)}</ul>
            </div>}
            {err && <div className="error" style={{ margin: 0 }}>{err}</div>}
            {!approved && (
              <div className="form-row">
                <input className="inp" aria-label="Approver name" placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} />
                <input className="inp" aria-label="Approver role" placeholder="Role, e.g. Export manager" value={role} onChange={(e) => setRole(e.target.value)} />
                <button className="btn primary" onClick={approve} disabled={busy || blocked || !name.trim() || !role.trim()}>{busy ? <Spinner /> : <Icon name="check" size={15} />}Approve data</button>
              </div>
            )}
            <div className="note">The name and role are typed by you and are not verified: sign-in is not built yet, so anyone using this screen can enter any name. The approval is recorded in the history tab.</div>
          </div>
        </Panel>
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
      </div>
      <div className="grid" style={{ alignContent: "start" }}>
        <Panel>
          <Heading title="Generate documents" sub={approved ? "Built from the approved values" : "Marked DRAFT until the data is approved"} />
          <div className="panel-body stack">
            {KINDS.map(([k, t]) => (
              <a key={k} className="btn" href={api.genUrl(s.id, k)} target="_blank" rel="noreferrer" style={{ justifyContent: "flex-start" }}>
                <Icon name="download" size={15} />{t} (PDF){approved ? "" : ", draft"}
              </a>
            ))}
          </div>
        </Panel>
        <Panel>
          <Heading title="Generated documents" right={<button className="btn sm" onClick={loadDocs}>Refresh</button>} />
          {!docs ? <div className="empty"><Spinner dark /></div> : docs.length === 0 ? <div className="empty">Nothing generated yet.</div> : (
            <table className="t">
              <thead><tr><th>Document</th><th className="num">Version</th><th>Status</th><th>Approved by</th><th>Created</th><th /></tr></thead>
              <tbody>{docs.map((d) => (
                <tr key={d.id}>
                  <td>{d.title}</td><td className="num">v{d.version}</td>
                  <td><Badge tone={d.status === "approved" ? "ok" : d.status === "superseded" ? "warning" : "neutral"}>{d.status}</Badge>
                    {d.needs_regeneration && <div className="warn-text" style={{ fontSize: 11.5 }}>needs regeneration</div>}</td>
                  <td>{d.approved_by ?? <span className="faint">not approved</span>}</td>
                  <td className="faint">{when(d.created_at)}</td>
                  <td><a className="btn sm" href={api.generatedFileUrl(d.id)} target="_blank" rel="noreferrer">Open</a></td>
                </tr>
              ))}</tbody>
            </table>
          )}
        </Panel>
      </div>
    </div>
  );
}
