import { useEffect, useRef, useState } from "react";
import { api, DOC_LABEL } from "../api";
import type { SearchHit } from "../api";
import { Badge, Heading, Icon, Panel, Spinner } from "../ui";
import { fmtDateTime } from "../text";

export default function Repository() {
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [buyer, setBuyer] = useState("");
  const [approved, setApproved] = useState(false);
  const [buyers, setBuyers] = useState<string[]>([]);
  const [asked, setAsked] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const turn = useRef(0);
  const run = async () => {
    const me = ++turn.current;
    setBusy(true); setErr("");
    try { const r = await api.search(q, { type, buyer, approved }); if (me === turn.current) { setHits(r); setAsked(q.trim()); } }
    catch (e) { if (me === turn.current) { setHits(null); setErr(`Search failed: ${(e as Error).message}. Check the server and try again.`); } }
    finally { if (me === turn.current) setBusy(false); }
  };
  useEffect(() => { api.shipments().then((r) => setBuyers([...new Set(r.map((x) => x.buyer).filter(Boolean))].sort())).catch(() => setBuyers([])); }, []);
  useEffect(() => { run(); }, [type, buyer, approved]); // typing waits for Enter or the button
  const snip = (t: string) => t.split(/(\[[^\]]+\])/).map((p, i) => p.startsWith("[") ? <mark key={i}>{p.slice(1, -1)}</mark> : <span key={i}>{p}</span>);
  return (
    <>
      <div className="page-head"><div><h1>Documents</h1><p>Every document ever read, newest first. Search buyers, products, HS codes, ports, invoice numbers or any word inside the file.</p></div></div>
      {err && <div className="error" role="alert">{err}</div>}
      <Panel>
        <div className="panel-body searchbar" style={{ flexWrap: "wrap" }}>
          <input className="inp" aria-label="Search" placeholder='e.g. "basmati jebel ali", "Al Noor", "1006.30", "SAAE/EXP"' value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && run()} />
          <select className="inp" aria-label="Document type" value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">All document types</option>
            {Object.entries(DOC_LABEL).filter(([k]) => k !== "unknown").map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <select className="inp" aria-label="Buyer" value={buyer} onChange={(e) => setBuyer(e.target.value)}>
            <option value="">All buyers</option>
            {buyers.map((b) => <option key={b} value={b}>{b}</option>)}
          </select>
          <label style={{ display: "inline-flex", alignItems: "center", gap: 6, whiteSpace: "nowrap" }}><input type="checkbox" checked={approved} onChange={(e) => setApproved(e.target.checked)} />Approved only</label>
          <button className="btn primary" onClick={run} disabled={busy}>{busy ? <Spinner /> : <Icon name="search" />}Search</button>
        </div>
      </Panel>
      <div style={{ height: 16 }} />
      <Panel>
        <Heading title={!hits ? "Documents" : asked ? `${hits.length} result(s) for "${asked}"` : "Newest documents"} sub={hits?.[0]?.partial ? "No document holds all of these words. These are the closest." : hits?.length === 50 ? "Showing the first 50. Add a word or a filter to narrow them." : undefined} />
        {!hits ? <div className="empty">{busy ? "Loading documents…" : "Type a word or number and press Search."}</div> : hits.length === 0 ? <div className="empty">{asked || type || buyer || approved ? "Nothing found with these filters." : "No documents yet. Upload some on a shipment."}</div> : (
          <div style={{ overflowX: "auto" }}><table className="t">
            <thead><tr><th>Document</th><th>Type</th><th>Shipment</th><th>Buyer</th><th>HS codes</th>{asked && <th>Match</th>}</tr></thead>
            <tbody>{hits.map((h) => (
              <tr key={h.doc_id} className="click" onClick={() => { window.location.hash = `/shipments/${h.shipment_id}`; }}>
                <td><b>{h.filename}</b><div className="faint">{[h.doc_no && `No. ${h.doc_no}`, `added ${fmtDateTime(h.added)}`].filter(Boolean).join(" · ")}</div></td>
                <td><Badge tone="blue">{DOC_LABEL[h.doc_type] ?? h.doc_type}</Badge></td>
                <td><a href={`#/shipments/${h.shipment_id}`} className="mono" onClick={(e) => e.stopPropagation()}>{h.reference}</a>{h.approved && <> <Badge tone="green">approved</Badge></>}</td>
                <td>{h.buyer || h.shipment_buyer || "—"}</td><td className="mono">{h.hs_codes || "—"}</td>
                {asked && <td className="muted" style={{ maxWidth: 420 }}>{snip(h.snip || "")}</td>}
              </tr>))}</tbody>
          </table></div>
        )}
      </Panel>
    </>
  );
}
