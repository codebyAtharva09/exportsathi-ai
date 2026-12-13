import { DocStackIcon } from "../../illustrations";
import { Fragment, useEffect, useRef, useState } from "react";
import type { DragEvent, ReactNode } from "react";
import { api, BASE, DOC_LABEL, DOC_SHORT, num } from "../../api";
import type { Correction, DocumentT, Highlight, Item, Shipment } from "../../api";
import { Badge, Heading, Icon, Panel, Spinner } from "../../ui";

const ACCEPT = ".pdf,.xlsx,.xlsm,.xls,.csv,.txt,.md,.docx,.eml,image/*";
/* ------------------------------------------------------------------ Documents */
/** Standard document names. UN/EDIFACT code list 1001 (document name code); Indian list from Foreign Trade Policy 2023, para 2.06. */
export const UN_CODE: Record<string, string> = { purchase_order: "220", proforma_invoice: "325", shipping_instructions: "340", commercial_invoice: "380", packing_list: "271",
  supplier_invoice: "380", shipping_bill: "830", transport_document: "705", letter_of_credit: "700" };
const STANDARD_DOCS: [string, string, string][] = [
  ["Purchase order", "220", "read"], ["Proforma invoice", "325", "read"], ["Shipping instructions", "340", "read"],
  ["Commercial invoice", "380", "read and made"], ["Packing list", "271", "read and made"], ["Shipping Bill (goods declaration for export)", "830", "read, draft made"],
  ["Bill of lading", "705", "read"], ["Air waybill", "740", "read"], ["Phytosanitary certificate", "851", "listed when required"], ["Certificate of origin", "861", "listed when required"],
];
function DocStandards() {
  return (
    <Panel>
      <details>
        <summary style={{ padding: "10px 12px", cursor: "pointer", fontWeight: 600, color: "var(--navy)" }}>Standard document names</summary>
        <div className="panel-body stack" style={{ fontSize: 13 }}>
          <div><b>India, mandatory for every export</b> (Foreign Trade Policy 2023, para 2.06): 1. Bill of lading, airway bill, lorry, railway or postal receipt. 2. Commercial invoice cum packing list (separate ones accepted). 3. Shipping Bill or Bill of Export. Other goods-specific documents are added by the regulator concerned.</div>
          <table className="t">
            <thead><tr><th>Document</th><th>UN code</th><th>In LogiSEAL</th></tr></thead>
            <tbody>{STANDARD_DOCS.map(([n, c, st]) => <tr key={c}><td>{n}</td><td>{c}</td><td className={st === "not yet" ? "faint" : ""}>{st}</td></tr>)}</tbody>
          </table>
          <div className="faint">UN codes: UN/EDIFACT code list 1001, document name code. Shipping terms follow Incoterms 2020.</div>
        </div>
      </details>
    </Panel>
  );
}

const pageOf = (loc?: string) => { const m = loc?.match(/page\s+(\d+)/i); return m ? Number(m[1]) : undefined; };

export function Documents({ s, reload, onToast }: { s: Shipment; reload: () => void; onToast: (m: string) => void }) {
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [upErr, setUpErr] = useState("");
  const [sel, setSel] = useState<number | null>(s.documents[0]?.id ?? null);
  const input = useRef<HTMLInputElement>(null);
  // Newly added documents appear one after another.
  const seenDocs = useRef<Set<number> | null>(null);
  const [fresh, setFresh] = useState<Record<number, number>>({});
  useEffect(() => {
    const seen = seenDocs.current;
    if (seen) {
      const added = s.documents.filter((d) => !seen.has(d.id));
      if (added.length) setFresh((f) => { const n = { ...f }; added.forEach((d, i) => { n[d.id] = i; }); return n; });
    }
    seenDocs.current = new Set(s.documents.map((d) => d.id));
  }, [s.documents]);

  const upload = async (files: File[]) => {
    if (!files.length) return;
    setBusy(true); setUpErr("");
    try {
      const docs = await api.upload(s.id, files);
      onToast(docs.length ? `Read ${docs.length} document(s): ${docs.map((d) => DOC_SHORT[d.doc_type] ?? "Unclassified").join(", ")}` : "Already uploaded to this shipment; nothing was added.");
      await reload();
      setSel(docs[0]?.id ?? null);
    } catch (e) { setUpErr((e as Error).message); } finally { setBusy(false); if (input.current) input.current.value = ""; }
  };
  const remove = async (d: DocumentT) => {
    if (!window.confirm(`Remove ${d.filename} from this shipment? The stored file is deleted and cannot be restored. The history keeps its name and fingerprint.`)) return;
    try { await api.removeDocument(d.id); setSel(null); await reload(); onToast(`${d.filename} removed. The shipment was checked again.`); }
    catch (e) { setUpErr((e as Error).message); }
  };
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); upload(Array.from(e.dataTransfer.files)); };
  const doc = s.documents.find((d) => d.id === sel);

  return (
    <div className="grid" style={{ gridTemplateColumns: "minmax(260px, .7fr) minmax(0, 2.3fr)" }}>
      <div className="grid" style={{ alignContent: "start" }}>
        {upErr && <div className="error" role="alert" style={{ margin: 0 }}>Not done: {upErr}</div>}
        <div className={`dropzone ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
          <DocStackIcon size={64} />
          <div style={{ fontWeight: 600, marginTop: 6 }}>{busy ? "Reading documents…" : "Drop trade documents here"}</div>
          <div className="faint">Purchase order, proforma invoice, supplier invoice, commercial invoice, packing list, shipping instructions, shipping bill, bill of lading or air waybill, or an email with attachments</div>
          <div className="formats"><Badge>PDF</Badge><Badge>Word</Badge><Badge>Excel / CSV</Badge><Badge>Scan / photo (OCR)</Badge><Badge>Email .eml</Badge></div>
          <button className="btn primary sm" style={{ marginTop: 12 }} onClick={() => input.current?.click()} disabled={busy}>{busy ? <Spinner /> : <Icon name="upload" size={15} />}Choose files</button>
          <input ref={input} type="file" multiple hidden accept={ACCEPT} onChange={(e) => upload(Array.from(e.target.files ?? []))} />
        </div>
        {s.documents.length === 0 && <SampleHint />}
        <DocStandards />
        {s.documents.map((d) => (
          <Panel key={d.id} className={`doc-card ${sel === d.id ? "selected" : ""}${fresh[d.id] !== undefined ? " doc-new" : ""}`} style={fresh[d.id] !== undefined ? ({ "--di": fresh[d.id] } as React.CSSProperties) : undefined}>
            <div className="row" onClick={() => setSel(d.id)}>
              <span className={`fmt ${d.source_format}`}>{d.source_format === "excel" ? "XLS" : d.source_format === "email" ? "EML" : d.source_format === "image" ? "IMG" : d.source_format === "word" ? "DOC" : d.source_format.toUpperCase()}</span>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div className="fname" title={d.filename} role="button" tabIndex={0} aria-pressed={sel === d.id} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSel(d.id); } }}>{d.filename}</div>
                <div className="row" style={{ marginTop: 4, flexWrap: "wrap", gap: 6 }}>
                  <Badge tone="blue">{DOC_LABEL[d.doc_type] ?? d.doc_type}{UN_CODE[d.doc_type] ? ` · UN ${UN_CODE[d.doc_type]}` : ""}</Badge>
                  <Badge>{d.extraction_method}</Badge>
                  {d.parent_id && <Badge>email attachment</Badge>}
                  {d.status === "needs_review" && <Badge tone="warning">needs review</Badge>}
                </div>
              </div>
              <button className="btn ghost sm" aria-label={`Remove ${d.filename}`} title="Remove this document" onClick={(e) => { e.stopPropagation(); remove(d); }}><Icon name="trash" size={15} /></button>
            </div>
            <div className="row faint" onClick={() => setSel(d.id)}>
              <span>Type confidence</span><div className="conf" style={{ flex: 1 }}><i style={{ width: `${d.doc_type_confidence * 100}%` }} /></div><span>{Math.round(d.doc_type_confidence * 100)}%</span>
            </div>
          </Panel>
        ))}
      </div>
      <div>{doc ? <DocDetail key={doc.id} d={doc} /> : <div className="empty">Select a document to see what LogiSEAL extracted.</div>}</div>
    </div>
  );
}

function SampleHint() {
  const [list, setList] = useState<{ name: string }[]>([]);
  useEffect(() => { api.samples().then(setList).catch(() => undefined); }, []);
  if (!list.length) return null;
  return (
    <Panel className="panel-body">
      <b>No documents handy?</b> Download the sample set (deliberately inconsistent) and drop it above:
      <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
        {list.map((f) => <a key={f.name} className="btn sm" href={api.sampleUrl(f.name)}><Icon name="download" size={14} />{f.name}</a>)}
      </div>
    </Panel>
  );
}

/** Find the correction recorded for a field path (exact path, or a path below it such as buyer.name). */
const findCorr = (cs: Correction[] | undefined, path: string) => cs?.find((c) => c.path === path || c.path.startsWith(path + "."));
const shown = (v: unknown) => (v == null || v === "" ? "empty" : typeof v === "number" ? num(v) : String(v));

function DocDetail({ d }: { d: DocumentT }) {
  const [text, setText] = useState<string | null>(null);
  const [textErr, setTextErr] = useState("");
  const [prov, setProv] = useState<Record<string, string>>({});
  const [page, setPage] = useState<number | undefined>();
  const [focusKey, setFocusKey] = useState<string | null>(null);
  const [hl, setHl] = useState<Highlight | null>(null);
  const [hlMsg, setHlMsg] = useState("");
  const boxRef = useRef<HTMLDivElement>(null);
  useEffect(() => { if (hl && boxRef.current) boxRef.current.scrollIntoView({ block: "center", behavior: "smooth" }); }, [hl]);
  useEffect(() => { api.provenance(d.id).then(setProv).catch(() => setProv({})); }, [d.id, d.created_at]);
  const f = d.fields;
  const cs = f._corrections;
  const loc = (key?: string) => (key ? prov[key] ?? prov[key + ".name"] : undefined);
  const rows: [string, ReactNode, string?][] = [
    ["Document no.", f.doc_no, "doc_no"], ["Date", f.date, "date"], ["Buyer / consignee", f.buyer?.name, "buyer"], ["Buyer address", f.buyer?.address],
    ["Seller / exporter", f.seller?.name, "seller"], ["IEC", f.seller?.iec], ["GSTIN", f.seller?.gstin], ["Currency", f.currency, "currency"],
    ["Incoterm", f.incoterm, "incoterm"], ["Port of loading", f.port_loading, "port_loading"], ["Port of discharge", f.port_discharge, "port_discharge"],
    ["Destination", f.destination_country, "destination_country"], ["Payment terms", f.payment_terms, "payment_terms"], ["Bank account", f.bank_account, "bank_account"], ["SWIFT code", f.swift, "swift"], ["HS codes", f.hs_codes?.join(", "), "hs_codes"],
  ];
  const src = api.fileUrl(d.id);
  const original = d.source_format === "pdf" || d.source_format === "image";
  const focus = async (k: string, l: string) => {
    setFocusKey(k); setHlMsg(""); setHl(null);
    const p = pageOf(l);
    if (p) setPage(p);
    if (!original) return; // spreadsheets and text: the cell or line reference is the highlight
    try { setHl(await api.highlight(d.id, k)); }
    catch { setHlMsg(`The exact spot could not be marked${p ? `; showing page ${p}` : ""}.`); }
  };
  const Loc = ({ k }: { k?: string }) => {
    const l = loc(k);
    if (!l || !k) return null;
    const on = focusKey === k;
    return <button className="link loc" aria-pressed={on} onClick={() => focus(k, l)} title={original ? "Show this value on the original" : "Where this value was read"}>{on ? <mark>{l}</mark> : l}</button>;
  };
  const Was = ({ path }: { path?: string }) => {
    const c = path ? findCorr(cs, path) : undefined;
    return c ? <span className="was" title={c.reason}>was {shown(c.from)}, corrected</span> : null;
  };

  const extracted = (
    <Panel>
      <Heading title={DOC_LABEL[d.doc_type] ?? "Document"} sub={<>{d.filename} · read via <b>{d.extraction_method}</b></>}
        right={<a className="btn sm" href={src} target="_blank" rel="noreferrer"><Icon name="link" size={14} />Original</a>} />
      <div className="panel-body">
        {f._warnings?.map((w) => <div className="error" key={w}>{w}</div>)}
        <dl className="kv">
          {rows.filter(([, v]) => v).map(([k, v, key]) => (
            <Fragment key={k}><dt>{k}</dt><dd>{v}{key && d.field_confidence[key] !== undefined && <span className="faint"> · {Math.round(d.field_confidence[key] * 100)}%</span>}<Loc k={key} /><Was path={key} /></dd></Fragment>
          ))}
        </dl>
        <h3 style={{ fontSize: 13.5, margin: "18px 0 8px" }}>Line items ({f.items?.length ?? 0})</h3>
        <ItemsTable items={f.items ?? []} cs={cs} Loc={Loc} />
        {f.totals && Object.keys(f.totals).length > 0 && (
          <div className="row" style={{ flexWrap: "wrap", gap: 6, marginTop: 10 }}>
            {Object.entries(f.totals).map(([k, v]) => <span key={k}><Badge tone="blue">{k.replace("_kg", " (kg)").replace("_", " ")}: {num(v)}</Badge><Loc k={`totals.${k}`} /><Was path={`totals.${k}`} /></span>)}
          </div>
        )}
        {cs && cs.length > 0 && <div className="note" style={{ marginTop: 12 }}>{cs.length} value(s) corrected from the suggested fixes. The uploaded file itself is never changed.</div>}
        <div style={{ marginTop: 16 }}>
          {text === null ? <button className="btn sm" onClick={() => { setTextErr(""); api.docText(d.id).then((r) => setText(r.text)).catch((e) => setTextErr(`The text could not be loaded: ${(e as Error).message}`)); }}><Icon name="doc" size={14} />Show text read from the file</button>
            : <pre className="srcbox mono">{text || "(no text)"}</pre>}
          {textErr && <div className="error" role="alert">{textErr}</div>}
        </div>
      </div>
    </Panel>
  );
  if (!original) return extracted;
  return (
    <div className="grid doc-pair" style={{ alignItems: "start" }}>
      {extracted}
      <Panel>
        <Heading title="Original" sub={d.filename} />
        <div className="panel-body">
          {hlMsg && <div className="note" role="status" style={{ marginTop: 0 }}>{hlMsg}</div>}
          {hl ? (
            <div>
              <div className="row" style={{ marginBottom: 6 }}>
                <span className="faint">Page {hl.page}. {hl.boxes.length ? "The value is boxed." : "The exact spot could not be marked on this page."}</span>
                <span className="spacer" /><button className="btn sm" onClick={() => { setHl(null); setFocusKey(null); }}>Show whole file</button>
              </div>
              <div style={{ position: "relative", maxHeight: 620, overflow: "auto", border: "1px solid var(--line)" }}>
                <div style={{ position: "relative" }}>
                  <img alt={`Page ${hl.page} of ${d.filename}`} src={hl.image.startsWith("http") ? hl.image : BASE + hl.image} style={{ width: "100%", display: "block" }} />
                  {hl.boxes.map((b, i) => (
                    <div key={i} ref={i === 0 ? boxRef : undefined} className="hlbox"
                      style={{ left: `${(b[0] / hl.width) * 100}%`, top: `${(b[1] / hl.height) * 100}%`, width: `${((b[2] - b[0]) / hl.width) * 100}%`, height: `${((b[3] - b[1]) / hl.height) * 100}%` }} />
                  ))}
                </div>
              </div>
            </div>
          ) : d.source_format === "pdf"
            ? <iframe key={page ?? 0} className="orig" title={`Original ${d.filename}`} src={`${src}${page ? `#page=${page}` : ""}`} />
            : <img className="orig" alt={`Original ${d.filename}`} src={src} />}
        </div>
      </Panel>
    </div>
  );
}

function ItemsTable({ items, cs, Loc }: { items: Item[]; cs?: Correction[]; Loc: (p: { k?: string }) => ReactNode }) {
  if (!items.length) return <div className="faint">No line items found.</div>;
  const cell = (i: number, k: string, v: ReactNode) => {
    const c = findCorr(cs, `items.${i}.${k}`);
    return <>{v}{c && <div className="was" title={c.reason}>was {shown(c.from)}, corrected</div>}</>;
  };
  return (
    <div style={{ overflowX: "auto" }}>
      <table className="t">
        <thead><tr><th>Description</th><th>HS</th><th className="num">Qty</th><th className="num">Unit price</th><th className="num">Amount</th><th className="num">Net kg</th><th className="num">Gross kg</th><th className="num">Pkgs</th></tr></thead>
        <tbody>{items.map((it, i) => (
          <tr key={i}><td>{it.description}<div><Loc k={`items.${i}`} /></div></td><td className="mono">{cell(i, "hs_code", it.hs_code ?? "—")}</td><td className="num">{cell(i, "qty", <>{num(it.qty)} {it.unit ?? ""}</>)}</td>
            <td className="num">{cell(i, "unit_price", num(it.unit_price))}</td><td className="num">{cell(i, "amount", num(it.amount))}</td>
            <td className="num">{cell(i, "net_wt_kg", num(it.net_wt_kg))}</td><td className="num">{cell(i, "gross_wt_kg", num(it.gross_wt_kg))}</td><td className="num">{cell(i, "packages", num(it.packages))}</td></tr>
        ))}</tbody>
      </table>
    </div>
  );
}

