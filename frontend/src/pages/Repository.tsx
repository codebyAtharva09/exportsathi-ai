import { useState } from "react";
import { api, DOC_LABEL } from "../api";
import type { SearchHit } from "../api";
import { Badge, Heading, Icon, Panel, Spinner } from "../ui";

export default function Repository() {
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const run = async () => { setBusy(true); setErr(""); try { setHits(await api.search(q, type || undefined)); } catch (e) { setHits(null); setErr(`Search failed: ${(e as Error).message}. Check the server and try again.`); } finally { setBusy(false); } };
  const snip = (t: string) => t.split(/(\[[^\]]+\])/).map((p, i) => p.startsWith("[") ? <mark key={i}>{p.slice(1, -1)}</mark> : <span key={i}>{p}</span>);
  return (
    <>
      <div className="page-head"><div><h1>Documents</h1><p>Search every document ever read: buyers, products, HS codes, ports, invoice numbers, any word inside the file.</p></div></div>
      {err && <div className="error" role="alert">{err}</div>}
      <Panel>
        <div className="panel-body searchbar">
          <input className="inp" aria-label="Search" placeholder='e.g. "basmati jebel ali", "Al Noor", "1006.30", "SAAE/EXP"' value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && run()} />
          <select className="inp" aria-label="Document type" value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">All document types</option>
            {Object.entries(DOC_LABEL).filter(([k]) => k !== "unknown").map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <button className="btn primary" onClick={run} disabled={busy}>{busy ? <Spinner /> : <Icon name="search" />}Search</button>
        </div>
      </Panel>
      <div style={{ height: 16 }} />
      <Panel>
        <Heading title={hits ? `${hits.length} result(s)` : "Results"} sub={hits?.[0]?.partial ? "No document holds all of these words. These are the closest." : undefined} />
        {!hits ? <div className="empty">Type a word or number and press Search.</div> : hits.length === 0 ? <div className="empty">Nothing found.</div> : (
          <div style={{ overflowX: "auto" }}><table className="t">
            <thead><tr><th>Document</th><th>Type</th><th>Buyer</th><th>HS codes</th><th>Match</th></tr></thead>
            <tbody>{hits.map((h) => (
              <tr key={h.doc_id} className="click" onClick={() => { window.location.hash = `/shipments/${h.shipment_id}`; }}>
                <td><b>{h.filename}</b><div className="faint">shipment #{h.shipment_id}</div></td>
                <td><Badge tone="blue">{DOC_LABEL[h.doc_type] ?? h.doc_type}</Badge></td><td>{h.buyer || "—"}</td><td className="mono">{h.hs_codes || "—"}</td>
                <td className="muted" style={{ maxWidth: 420 }}>{snip(h.snip || "")}</td>
              </tr>))}</tbody>
          </table></div>
        )}
      </Panel>
    </>
  );
}
