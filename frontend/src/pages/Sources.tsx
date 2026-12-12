import { useEffect, useState } from "react";
import { api } from "../api";
import type { SourceHit, SourcesInfo } from "../api";
import { Badge, Heading, Icon, Panel, Spinner } from "../ui";

const EXAMPLES = ["10063020", "registration of contracts basmati APEDA", "drawback rice plastic bags", "RoDTEP scheme extended till"];

/** Official regulatory sources: what is indexed, what could not be retrieved, and page-cited retrieval over it. */
export default function Sources() {
  const [info, setInfo] = useState<SourcesInfo | null>(null);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<SourceHit[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { api.sources().then(setInfo).catch((e) => setErr(`Official sources could not be loaded: ${e.message}. Check the server and reload.`)); }, []);
  const run = async (query = q) => {
    if (query.trim().length < 2) return;
    setQ(query); setBusy(true);
    setErr(""); try { setHits((await api.sourceSearch(query)).hits); } catch (e) { setErr(`Search failed: ${(e as Error).message}`); } finally { setBusy(false); }
  };
  const ix = info?.index;
  return (
    <>
      <div className="page-head"><div><h1>Official sources</h1>
        <p>Every compliance and incentive statement is tied to a page of an official DGFT, CBIC (Gazette) or APEDA document stored here, and re-checked against that page. <a href="#/quality">How accurate is the document reading?</a></p></div></div>
      {err && <div className="error" role="alert">{err}</div>}
      <Panel>
        <div className="panel-body searchbar">
          <input className="inp" aria-label="Search" placeholder="Search the official documents: a tariff code, a scheme, a condition…" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && run()} />
          <button className="btn primary" onClick={() => run()} disabled={busy || q.length < 2}>{busy ? <Spinner /> : <Icon name="search" />}Search sources</button>
        </div>
        <div className="panel-body" style={{ paddingTop: 0 }}>
          <span className="faint">Examples: </span>{EXAMPLES.map((e, i) => <span key={e}>{i > 0 && <span className="faint"> | </span>}<a href="#/sources" onClick={(ev) => { ev.preventDefault(); run(e); }}>{e}</a></span>)}
        </div>
      </Panel>

      {hits && (
        <Panel>
          <Heading title={`${hits.length} passages`} sub="Hybrid retrieval: BM25 full-text + TF-IDF vectors · every passage shows its document and page" />
          <div className="panel-body">
            {hits.length === 0 && <div className="empty">No passage in the official source set matches. ExportSathi does not answer from outside these documents.</div>}
            {hits.map((h, i) => (
              <div key={i} style={{ marginBottom: 14 }}>
                <div className="row" style={{ alignItems: "baseline", gap: 8 }}>
                  <a href={api.sourceFileUrl(h.doc_id, h.page)} target="_blank" rel="noreferrer"><b>{h.title}</b></a>
                  <Badge tone="blue">page {h.page}</Badge>
                  {h.effective_date && <span className="faint">w.e.f. {h.effective_date}</span>}
                </div>
                <div className="faint">{h.authority} · <a href={h.url} target="_blank" rel="noreferrer">original URL</a></div>
                <div className="snip">{h.snippet}</div>
              </div>
            ))}
          </div>
        </Panel>
      )}

      <div className="grid g2" style={{ marginTop: 16 }}>
        <Panel>
          <Heading title="Indexed official documents" sub={ix ? `${info?.documents.length} documents · ${ix.pages ?? "…"} pages · ${ix.chunks ?? "…"} chunks · ${ix.ocr_pages ?? 0} pages read by OCR` : "loading"}
            right={<Badge tone={ix?.status === "ready" ? "ok" : "warning"}>index {ix?.status ?? "…"}</Badge>} />
          <div className="panel-body">
            <table className="t"><thead><tr><th>Document</th><th>Dates</th><th className="num">Pages</th></tr></thead>
              <tbody>{info?.documents.map((d) => (
                <tr key={d.id}><td><a href={api.sourceFileUrl(d.id)} target="_blank" rel="noreferrer"><b>{d.title}</b></a>
                  <div className="faint">{d.authority} · <a href={d.url} target="_blank" rel="noreferrer">source</a>{d.text_layer === "scanned (OCR)" && " · scanned, OCR"}</div>
                  {d.notes && <div className="faint">{d.notes}</div>}</td>
                  <td className="faint" style={{ whiteSpace: "nowrap" }}>{d.publication_date && <>issued {d.publication_date}<br /></>}{d.effective_date && <>w.e.f. {d.effective_date}</>}{!d.publication_date && !d.effective_date && "not stated"}</td>
                  <td className="num">{d.pages}</td></tr>))}</tbody></table>
            {ix && <div className="faint" style={{ marginTop: 8 }}>Retrieval: {ix.retrieval}. Embeddings: {ix.embeddings}.</div>}
          </div>
        </Panel>
        <Panel>
          <Heading title="Not available - not used" sub="Needed, but not retrieved from an official host. No answer relies on these." right={<Badge tone="red">{info?.unavailable.length ?? 0} unavailable</Badge>} />
          <ul className="checklist panel-body">
            {info?.unavailable.map((u) => <li key={u.id}><Badge tone="red">unavailable</Badge><div style={{ flex: 1 }}><b>{u.title}</b><div className="faint">{u.authority} · {u.reason}</div></div></li>)}
          </ul>
          <div className="panel-body faint" style={{ paddingTop: 0 }}>{info?.policy}</div>
        </Panel>
      </div>
    </>
  );
}
