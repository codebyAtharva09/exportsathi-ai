import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { DragEvent, ReactNode } from "react";
import { api, DOC_LABEL, DOC_SHORT, inr, num } from "../api";
import type { Discrepancy, DocumentT, Item, Shipment } from "../api";
import { go } from "../App";
import { Badge, Cites, Gauge, Heading, Icon, Panel, Spinner, statusTone } from "../ui";
import { HsPicker } from "./NewShipment";

type Tab = "plan" | "documents" | "crosscheck" | "issues" | "compliance" | "generate" | "audit";
const ORDER = ["purchase_order", "proforma_invoice", "commercial_invoice", "packing_list", "shipping_instructions"];

export default function Workspace({ id }: { id: number }) {
  const [s, setS] = useState<Shipment | null>(null);
  const [tab, setTab] = useState<Tab>(() => (new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("tab") as Tab) || "plan");
  const [err, setErr] = useState("");
  const [toast, setToast] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => api.shipment(id).then((x) => {
    setS(x);
    // When embedded inside XportPRO, tell the host page what happened.
    if (window.parent !== window) {
      window.parent.postMessage({ type: x.status === "verified" ? "exportsathi:verified" : "exportsathi:analysed", shipmentId: x.id,
        reference: x.reference, readiness: x.readiness_score, openIssues: x.discrepancies.filter((d) => d.status === "open").length }, "*");
    }
  }).catch((e) => setErr(e.message)), [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (toast) { const t = setTimeout(() => setToast(""), 4200); return () => clearTimeout(t); } }, [toast]);

  if (err && !s) return <div className="error">{err}</div>;
  if (!s) return <div className="empty"><Spinner dark /></div>;

  const open = s.discrepancies.filter((d) => d.status === "open" && d.severity !== "info");
  const counts = s.analysis?.counts ?? {};
  const hasDocs = s.documents.length > 0;
  const stage = !hasDocs ? 0 : s.status === "verified" ? 4 : open.length ? 2 : 3;

  const fixAll = async () => {
    setBusy(true);
    const before = s.readiness_score;
    try {
      const r = await api.fixAll(id);
      await load();
      setToast(`Applied ${r.applied} fixes · readiness ${Math.round(before)} → ${Math.round(r.readiness)} · ${r.status}`);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <>
      {err && <div className="error">{err}</div>}
      <Panel className="ws-head">
        <div>
          <div className="row">
            <button className="btn ghost sm" onClick={() => go("/shipments")}>← Shipments</button>
            <span className="mono muted">{s.reference}</span>
            <Badge tone={statusTone(s.status)}>{s.status}</Badge>
          </div>
          <h1 style={{ fontSize: 21, marginTop: 6 }}>{s.title || "Export shipment"}</h1>
          <div className="ws-meta">
            <span>Exporter <b>{s.exporter || "—"}</b></span>
            <span>Buyer <b>{s.buyer || "—"}</b></span>
            <span>Destination <b>{s.destination_country || "—"}</b></span>
            <span>Incoterm <b>{s.golden_record.incoterm || "—"}</b></span>
            <span>Value <b>{s.golden_record.currency} {num(s.golden_record.totals?.amount)}</b></span>
          </div>
          <div className="stepper" style={{ marginTop: 14, maxWidth: 640 }}>
            {["Uploaded", "Extracted", "Cross-checked", "Corrected", "Verified"].map((t, i) => (
              <div key={t} className={`s ${i < stage || stage === 4 ? "done" : i === stage ? "now" : ""}`}>{t}</div>
            ))}
          </div>
        </div>
        <div className="gauge">
          <Gauge value={s.readiness_score} />
          <div>
            <div className="lbl">Filing readiness</div>
            <div style={{ display: "flex", gap: 6, marginTop: 6, flexWrap: "wrap" }}>
              <Badge tone="critical">{counts.critical ?? 0} critical</Badge>
              <Badge tone="warning">{counts.warning ?? 0} warnings</Badge>
            </div>
            {open.length > 0 && (
              <button className="btn success" style={{ marginTop: 10 }} onClick={fixAll} disabled={busy}>
                {busy ? <Spinner /> : <Icon name="wand" />}Fix all with AI suggestions
              </button>
            )}
          </div>
        </div>
      </Panel>

      <Panel>
        <div className="tabs">
          {([["plan", "Plan & readiness", "shield"], ["documents", "Documents", "doc"], ["crosscheck", "Cross-check matrix", "grid"], ["issues", "Issues & fixes", "alert"],
             ["compliance", "Compliance & incentives", "layers"], ["generate", "Generate & file", "download"], ["audit", "History", "clock"]] as const)
            .map(([k, label, ic]) => (
              <button key={k} className={tab === k ? "active" : ""} onClick={() => setTab(k)}>
                <Icon name={ic} size={16} />{label}{k === "issues" && open.length > 0 && <span className="count">{open.length}</span>}
              </button>
            ))}
        </div>
        <div className="panel-body">
          {tab === "plan" && <PlanTab s={s} setS={setS} onToast={setToast} />}
          {tab === "documents" && <Documents s={s} reload={load} onToast={setToast} />}
          {tab === "crosscheck" && <CrossCheck s={s} />}
          {tab === "issues" && <Issues s={s} reload={load} onToast={setToast} />}
          {tab === "compliance" && <ComplianceTab s={s} onChange={setS} />}
          {tab === "generate" && <Generate s={s} />}
          {tab === "audit" && <Audit s={s} />}
        </div>
      </Panel>
      {toast && <div className="toast">{toast}</div>}
    </>
  );
}

/* ------------------------------------------------------------------ Documents */
function Documents({ s, reload, onToast }: { s: Shipment; reload: () => void; onToast: (m: string) => void }) {
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [sel, setSel] = useState<number | null>(s.documents[0]?.id ?? null);
  const input = useRef<HTMLInputElement>(null);

  const upload = async (files: File[]) => {
    if (!files.length) return;
    setBusy(true);
    try {
      const docs = await api.upload(s.id, files);
      onToast(`Read ${docs.length} document(s): ${docs.map((d) => DOC_SHORT[d.doc_type] ?? "Unclassified").join(", ")}`);
      await reload();
      setSel(docs[0]?.id ?? null);
    } catch (e) { onToast((e as Error).message); } finally { setBusy(false); }
  };
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); upload(Array.from(e.dataTransfer.files)); };
  const doc = s.documents.find((d) => d.id === sel);

  return (
    <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1.25fr)" }}>
      <div className="grid" style={{ alignContent: "start" }}>
        <div className={`dropzone ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
          <Icon name="upload" size={26} />
          <div style={{ fontWeight: 600, marginTop: 6 }}>{busy ? "Reading documents…" : "Drop trade documents here"}</div>
          <div className="faint">Purchase order, commercial invoice, packing list, shipping instructions, or an email with attachments</div>
          <div className="formats"><Badge>PDF</Badge><Badge>Excel / CSV</Badge><Badge>Scan / photo (OCR)</Badge><Badge>Email .eml</Badge></div>
          <button className="btn primary sm" style={{ marginTop: 12 }} onClick={() => input.current?.click()} disabled={busy}>{busy ? <Spinner /> : <Icon name="upload" size={15} />}Choose files</button>
          <input ref={input} type="file" multiple hidden onChange={(e) => upload(Array.from(e.target.files ?? []))} />
        </div>
        {s.documents.length === 0 && <SampleHint />}
        {s.documents.map((d) => (
          <Panel key={d.id} className={`doc-card ${sel === d.id ? "selected" : ""}`}>
            <div className="row" onClick={() => setSel(d.id)}>
              <span className={`fmt ${d.source_format}`}>{d.source_format === "excel" ? "XLS" : d.source_format === "email" ? "EML" : d.source_format === "image" ? "IMG" : d.source_format.toUpperCase()}</span>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div className="fname">{d.filename}</div>
                <div className="row" style={{ marginTop: 4, flexWrap: "wrap", gap: 6 }}>
                  <Badge tone="blue">{DOC_LABEL[d.doc_type] ?? d.doc_type}</Badge>
                  <Badge>{d.extraction_method}</Badge>
                  {d.parent_id && <Badge>email attachment</Badge>}
                  {d.status === "needs_review" && <Badge tone="warning">needs review</Badge>}
                </div>
              </div>
            </div>
            <div className="row faint" onClick={() => setSel(d.id)}>
              <span>Type confidence</span><div className="conf" style={{ flex: 1 }}><i style={{ width: `${d.doc_type_confidence * 100}%` }} /></div><span>{Math.round(d.doc_type_confidence * 100)}%</span>
            </div>
          </Panel>
        ))}
      </div>
      <div>{doc ? <DocDetail d={doc} /> : <div className="empty">Select a document to see what ExportSathi extracted.</div>}</div>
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

function DocDetail({ d }: { d: DocumentT }) {
  const [text, setText] = useState<string | null>(null);
  useEffect(() => { setText(null); }, [d.id]);
  const f = d.fields;
  const rows: [string, ReactNode, string?][] = [
    ["Document no.", f.doc_no, "doc_no"], ["Date", f.date, "date"], ["Buyer / consignee", f.buyer?.name, "buyer"], ["Buyer address", f.buyer?.address],
    ["Seller / exporter", f.seller?.name, "seller"], ["IEC", f.seller?.iec], ["GSTIN", f.seller?.gstin], ["Currency", f.currency, "currency"],
    ["Incoterm", f.incoterm, "incoterm"], ["Port of loading", f.port_loading, "port_loading"], ["Port of discharge", f.port_discharge, "port_discharge"],
    ["Destination", f.destination_country, "destination_country"], ["Payment terms", f.payment_terms, "payment_terms"], ["HS codes", f.hs_codes?.join(", "), "hs_codes"],
  ];
  return (
    <Panel>
      <Heading title={DOC_LABEL[d.doc_type] ?? "Document"} sub={<>{d.filename} · read via <b>{d.extraction_method}</b></>}
        right={<a className="btn sm" href={api.fileUrl(d.id)} target="_blank" rel="noreferrer"><Icon name="link" size={14} />Original</a>} />
      <div className="panel-body">
        {f._warnings?.map((w) => <div className="error" key={w}>{w}</div>)}
        <dl className="kv">
          {rows.filter(([, v]) => v).map(([k, v, key]) => (
            <Fragment key={k}><dt>{k}</dt><dd>{v}{key && d.field_confidence[key] !== undefined && <span className="faint"> · {Math.round(d.field_confidence[key] * 100)}%</span>}</dd></Fragment>
          ))}
        </dl>
        <h3 style={{ fontSize: 13.5, margin: "18px 0 8px" }}>Line items ({f.items?.length ?? 0})</h3>
        <ItemsTable items={f.items ?? []} />
        {f.totals && Object.keys(f.totals).length > 0 && (
          <div className="row" style={{ flexWrap: "wrap", gap: 6, marginTop: 10 }}>
            {Object.entries(f.totals).map(([k, v]) => <Badge key={k} tone="blue">{k.replace("_kg", " (kg)").replace("_", " ")}: {num(v)}</Badge>)}
          </div>
        )}
        <div style={{ marginTop: 16 }}>
          {text === null ? <button className="btn sm" onClick={() => api.docText(d.id).then((r) => setText(r.text))}><Icon name="doc" size={14} />Show text read from the file</button>
            : <pre className="srcbox mono">{text || "(no text)"}</pre>}
        </div>
      </div>
    </Panel>
  );
}

function ItemsTable({ items }: { items: Item[] }) {
  if (!items.length) return <div className="faint">No line items found.</div>;
  return (
    <div style={{ overflowX: "auto" }}>
      <table className="t">
        <thead><tr><th>Description</th><th>HS</th><th className="num">Qty</th><th className="num">Unit price</th><th className="num">Amount</th><th className="num">Net kg</th><th className="num">Gross kg</th><th className="num">Pkgs</th></tr></thead>
        <tbody>{items.map((it, i) => (
          <tr key={i}><td>{it.description}</td><td className="mono">{it.hs_code ?? "—"}</td><td className="num">{num(it.qty)} {it.unit ?? ""}</td><td className="num">{num(it.unit_price)}</td>
            <td className="num">{num(it.amount)}</td><td className="num">{num(it.net_wt_kg)}</td><td className="num">{num(it.gross_wt_kg)}</td><td className="num">{num(it.packages)}</td></tr>
        ))}</tbody>
      </table>
    </div>
  );
}

/* ------------------------------------------------------------------ Cross-check matrix */
const norm = (v: unknown) => String(v ?? "").toLowerCase().replace(/\b(pvt|private|ltd|limited|llc|l l c|co|inc|the|port|of)\b/g, " ").replace(/[^a-z0-9]/g, "");
const tokens = (v: unknown) => new Set(String(v ?? "").toLowerCase().replace(/\(.*?\)/g, " ").replace(/\b([a-z])\.(?=[a-z]\.)/g, "$1")
  .split(/[^a-z0-9]+/).map((t) => t.replace(/s$/, "")).filter((t) => t.length > 1 && !["pvt", "private", "ltd", "limited", "llc", "co", "inc", "the", "port", "of"].includes(t)));
function agree(a: unknown, b: unknown) {
  if (a == null || b == null || a === "" || b === "") return null;
  if (typeof a === "number" && typeof b === "number") return Math.abs(a - b) <= Math.max(0.005 * Math.max(Math.abs(a), Math.abs(b)), 0.01);
  const x = norm(a), y = norm(b);
  if (x === y || x.includes(y) || y.includes(x)) return true;
  const A = tokens(a), B = tokens(b);
  const inter = [...A].filter((t) => B.has(t)).length;
  return Math.min(A.size, B.size) > 0 && inter / Math.min(A.size, B.size) >= 0.75;
}

function CrossCheck({ s }: { s: Shipment }) {
  const docs = useMemo(() => {
    const used = s.analysis?.documents_used ?? {};
    const pick = Object.values(used).map((id) => s.documents.find((d) => d.id === id)).filter(Boolean) as DocumentT[];
    return pick.sort((a, b) => ORDER.indexOf(a.doc_type) - ORDER.indexOf(b.doc_type));
  }, [s]);
  const g = s.golden_record;
  if (!docs.length) return <div className="empty">Upload documents to see the cross-check.</div>;

  const itemOf = (d: DocumentT, gi: Item) => {
    const items = d.fields.items ?? [];
    return items.find((it) => norm(it.description) === norm(gi.description)) ??
      items.find((it) => norm(it.description).includes(norm(gi.description).slice(0, 10)));
  };
  type Row = { label: string; gold: unknown; get: (d: DocumentT) => unknown } | { section: string };
  const rows: Row[] = [
    { section: "Parties & terms" },
    { label: "Buyer / consignee", gold: g.buyer, get: (d) => d.fields.buyer?.name },
    { label: "Seller / exporter", gold: g.seller, get: (d) => d.fields.seller?.name },
    { label: "Currency", gold: g.currency, get: (d) => d.fields.currency },
    { label: "Incoterm", gold: g.incoterm, get: (d) => d.fields.incoterm },
    { label: "Payment terms", gold: g.payment_terms, get: (d) => d.fields.payment_terms },
    { section: "Logistics" },
    { label: "Port of loading", gold: g.port_loading, get: (d) => d.fields.port_loading },
    { label: "Port of discharge", gold: g.port_discharge, get: (d) => d.fields.port_discharge },
    { label: "Destination country", gold: g.destination_country, get: (d) => d.fields.destination_country },
  ];
  (g.items ?? []).forEach((gi, i) => {
    rows.push({ section: `Item ${i + 1}: ${gi.description}` });
    ([["HS code", "hs_code"], ["Quantity", "qty"], ["Unit price", "unit_price"], ["Amount", "amount"], ["Net weight (kg)", "net_wt_kg"], ["Gross weight (kg)", "gross_wt_kg"], ["Packages", "packages"]] as const)
      .forEach(([label, k]) => { if (gi[k] != null) rows.push({ label, gold: gi[k], get: (d) => itemOf(d, gi)?.[k] }); });
  });
  rows.push({ section: "Totals" });
  ([["Total value", "amount"], ["Total quantity", "qty"], ["Total net weight (kg)", "net_wt_kg"], ["Total gross weight (kg)", "gross_wt_kg"], ["Total packages", "packages"]] as const)
    .forEach(([label, k]) => { if (g.totals?.[k] != null) rows.push({ label, gold: g.totals[k], get: (d) => d.fields.totals?.[k] }); });

  return (
    <>
      <p className="muted" style={{ marginTop: 0 }}>Every field of every document, side by side. <Badge tone="red">red</Badge> = disagrees with the verified value, <Badge tone="green">green</Badge> = agrees. The last column is the verified value ExportSathi will use.</p>
      <div style={{ overflowX: "auto" }}>
        <table className="t matrix">
          <thead><tr><th>Field</th>{docs.map((d) => <th key={d.id}>{DOC_SHORT[d.doc_type] ?? d.doc_type}<div className="faint" style={{ textTransform: "none", letterSpacing: 0 }}>{d.source_format}</div></th>)}<th>Verified value</th></tr></thead>
          <tbody>
            {rows.map((r, i) => "section" in r
              ? <tr key={i} className="section"><td colSpan={docs.length + 2}>{r.section}</td></tr>
              : <tr key={i}><td className="muted">{r.label}</td>
                  {docs.map((d) => { const v = r.get(d); const ok = agree(v, r.gold);
                    return <td key={d.id} className={`cell ${ok === false ? "bad" : ok ? "good" : ""}`}>{v == null || v === "" ? <span className="faint">—</span> : num(v)}</td>; })}
                  <td className="cell gold">{num(r.gold)}</td></tr>)}
          </tbody>
        </table>
      </div>
    </>
  );
}

/* ------------------------------------------------------------------ Issues */
function Issues({ s, reload, onToast }: { s: Shipment; reload: () => void; onToast: (m: string) => void }) {
  const [busy, setBusy] = useState<number | null>(null);
  const docName = (id: number) => DOC_SHORT[s.documents.find((d) => d.id === id)?.doc_type ?? ""] ?? `doc ${id}`;
  const act = async (d: Discrepancy, action: "apply" | "ignore" | "reopen") => {
    setBusy(d.id);
    try {
      const before = s.readiness_score;
      const r = await api.act(s.id, d.id, action);
      await reload();
      if (action === "apply") onToast(`Fixed: ${d.field} · readiness ${Math.round(before)} → ${Math.round(r.readiness)}`);
    } finally { setBusy(null); }
  };
  if (!s.discrepancies.length) return <div className="empty">{s.documents.length ? "No discrepancies. These documents agree with each other." : "Upload documents to start the cross-check."}</div>;
  const sorted = [...s.discrepancies].sort((a, b) => Number(a.status !== "open") - Number(b.status !== "open"));
  return (
    <div className="grid" style={{ gap: 10 }}>
      {sorted.map((d) => (
        <Panel key={d.id} className={`disc ${d.severity} ${d.status !== "open" ? "resolved" : ""}`}>
          <div className="bar" />
          <div className="body">
            <div className="row" style={{ gap: 8, marginBottom: 4 }}>
              <Badge tone={d.severity}>{d.severity}</Badge><span className="faint mono">{d.code}</span>
              {d.status !== "open" && <Badge tone={d.status === "resolved" ? "green" : "neutral"}>{d.status}</Badge>}
            </div>
            <div className="msg">{d.message}</div>
            {(d.suggestion.reason || d.suggestion.value !== undefined) && (
              <div className="fix">
                <Icon name="spark" size={15} />
                {d.suggestion.value !== undefined && <>Suggested value <span className="val">{num(d.suggestion.value)}</span></>}
                <span className="muted">{d.suggestion.reason}</span>{d.suggestion.citation && <Cites cites={[d.suggestion.citation]} />}
                {d.suggestion.apply_to && d.suggestion.apply_to.length > 0 && <span className="faint">→ updates {d.suggestion.apply_to.map(docName).join(", ")}</span>}
              </div>
            )}
          </div>
          <div className="acts">
            {d.status === "open" ? <>
              {d.suggestion.value !== undefined && <button className="btn success sm" disabled={busy === d.id} onClick={() => act(d, "apply")}>{busy === d.id ? <Spinner /> : <Icon name="check" size={14} />}Apply fix</button>}
              <button className="btn sm" disabled={busy === d.id} onClick={() => act(d, "ignore")}>Ignore</button>
            </> : <button className="btn ghost sm" onClick={() => act(d, "reopen")}>Reopen</button>}
          </div>
        </Panel>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ Compliance & incentives */
function ComplianceTab({ s, onChange }: { s: Shipment; onChange: (x: Shipment) => void }) {
  const c = s.analysis?.compliance, inc = s.analysis?.incentives;
  const [catBusy, setCatBusy] = useState(false);
  if (!c) return <div className="empty">Compliance appears once documents with HS codes are uploaded.</div>;
  const sev = (x: string) => (x === "action" ? <Badge tone="warning">action</Badge> : x === "ok" ? <Badge tone="ok">ok</Badge> : <Badge>check</Badge>);
  return (
    <div className="grid g2">
      <Panel>
        <Heading title="Export policy (ITC-HS)" sub={`Rule base v${c.rule_version}`} />
        <div className="panel-body">
          {c.policies.map((p) => (
            <div key={p.hs_code + (p.name ?? "")} className="row" style={{ alignItems: "flex-start", marginBottom: 10 }}>
              <span className="mono" style={{ fontWeight: 700 }}>{p.hs_code}</span>
              <div style={{ flex: 1 }}><b>{p.title ?? p.name ?? p.description}</b> · {p.policy}{p.note && <div className="faint">{p.note}</div>}
                {p.caveat && <div className="faint"><i>{p.caveat}</i></div>}
                <Cites cites={p.citations} />{!p.citations?.length && <div className="faint">Source: {p.source} · EPC: {p.epc}</div>}</div>
              {sev(p.severity)}<Verified ok={p.verified} />
            </div>
          ))}
        </div>
      </Panel>
      <Panel>
        <Heading title="Export incentives" sub="Potentially applicable schemes · estimates only where the rate is verified" right={<Badge tone={inc?.status === "verified" ? "ok" : "warning"}>{inc?.status === "verified" ? "rates verified" : inc?.status === "needs_input" ? "exporter category needed" : inc?.status === "cited_not_calculated" ? "rates cited · not calculated" : "rates not yet verified"}</Badge>} />
        <div className="panel-body">
          <div className="row" style={{ marginBottom: 10, gap: 8 }}>
            <span className="faint">Exporter category (declared by the exporter, selects Appendix 4R or 4RE):</span>
            <select className="inp" style={{ width: "auto" }} value={inc?.exporter_category ?? ""} disabled={catBusy}
              onChange={async (e) => { if (!e.target.value) return; setCatBusy(true); try { onChange(await api.setCategory(s.id, e.target.value)); } finally { setCatBusy(false); } }}>
              <option value="">— select —</option>
              {Object.entries(inc?.exporter_categories ?? { DTA: "Domestic Tariff Area unit", AA: "Advance Authorisation holder", EOU: "Export Oriented Unit", SEZ: "Special Economic Zone unit" }).map(([k, v]) => <option key={k} value={k}>{k} · {v}</option>)}
            </select>
          </div>
          {inc?.total_benefit_inr != null ? <><div className="money">{inr(inc.total_benefit_inr)}</div><div className="faint" style={{ marginBottom: 10 }}>estimate at {inc.currency} 1 = ₹{inc.fx_rate} · {inc.fx_note}</div></>
            : <div className="muted" style={{ marginBottom: 10 }}>No ₹ estimate{inc?.as_of ? ` for a shipment dated ${inc.as_of}` : ""}: a figure is shown only when the rate is verified on its official page and the line and scheme are confirmed in force on that date. ExportSathi never guesses a rate.</div>}
          <table className="t"><thead><tr><th>Product</th><th>Scheme</th><th className="num">Rate</th><th className="num">Estimate</th></tr></thead>
            <tbody>{inc?.lines.flatMap((l) => l.schemes.map((sc) => (
              <tr key={l.hs_code + l.description + sc.scheme}><td>{l.description}<div className="faint mono">{l.hs_code}</div></td><td>{sc.scheme}</td>
                <td className="num">{sc.rate_pct != null ? `${sc.rate_pct}%` : sc.rate_text ?? "—"}</td>
                <td className="num" style={{ maxWidth: 330 }}>{sc.benefit_inr != null ? <>{inr(sc.benefit_inr)}</> : sc.status === "needs_input" ? <Badge tone="blue">exporter category needed</Badge> : sc.status === "rate_found_not_applied" ? <Badge tone="blue">rate cited · not calculated</Badge> : <Badge tone="warning">Rate unavailable for verification</Badge>}
                  {(sc.message && sc.status !== "rate_unavailable" || sc.reason) && <div className="faint" style={{ textAlign: "left" }}>{sc.status === "rate_unavailable" ? sc.reason : sc.message}</div>}
                  <Cites cites={sc.citations} /></td></tr>)))}</tbody></table>
          <div style={{ marginTop: 10 }}>{[...new Map((inc?.lines ?? []).flatMap((l) => l.schemes).map((sc) => [sc.scheme, sc.basis])).entries()].map(([k, v]) => <div key={k} className="faint"><b>{k}:</b> {v}</div>)}</div>
          <div className="faint" style={{ marginTop: 8 }}>{inc?.note}</div>
          {inc?.other_schemes.map((o) => <div key={o.code} className="faint">Also assess <b>{o.name}</b> ({o.basis}) · {o.source}</div>)}
        </div>
      </Panel>
      <Panel>
        <Heading title="Registrations" sub={`${c.action_count} action(s) before shipping`} />
        <ul className="checklist panel-body">{c.registrations.map((r) => <li key={r.name}>{sev(r.severity)}<div style={{ flex: 1 }}><b>{r.name}</b><div className="faint">{r.source} · {r.scope}</div></div><Verified ok={r.verified} /></li>)}</ul>
      </Panel>
      <Panel>
        <Heading title="Documents & destination rules" sub={c.fta ? `FTA available: ${c.fta}` : "No FTA with this destination"} />
        <ul className="checklist panel-body">
          {c.destination_rules.map((r) => <li key={r.name}>{sev(r.severity)}<div><b>{r.name}</b><div className="faint">{r.source}</div></div></li>)}
          {c.documents.map((d) => <li key={d.name}><Icon name="doc" size={16} /><div><b>{d.name}</b><div className="faint">{d.note} · {d.scope}</div></div></li>)}
        </ul>
      </Panel>
    </div>
  );
}

/* ------------------------------------------------------------------ Generate */
function Generate({ s }: { s: Shipment }) {
  const [json, setJson] = useState<Record<string, unknown> | null>(null);
  const blocked = s.discrepancies.some((d) => d.status === "open" && d.severity === "critical");
  if (!s.documents.length) return <div className="empty">Upload documents first.</div>;
  return (
    <div className="grid g2">
      <Panel>
        <Heading title="Generate verified documents" sub="Built from the verified values, not from any single uploaded file" />
        <div className="panel-body grid" style={{ gap: 10 }}>
          {blocked && <div className="error">There are open critical issues. Fix them first, or generate now as a draft for review.</div>}
          {([["commercial_invoice", "Commercial Invoice"], ["packing_list", "Packing List"], ["shipping_bill_draft", "Shipping Bill draft (for ICEGATE)"]] as const).map(([k, t]) => (
            <a key={k} className="btn" href={api.genUrl(s.id, k)} target="_blank" rel="noreferrer" style={{ justifyContent: "flex-start" }}><Icon name="download" />{t} (PDF)</a>
          ))}
        </div>
      </Panel>
      <XportProSync s={s} />
      <Panel>
        <Heading title="Hand-off to filing" sub="Structured Shipping Bill payload for Live IMPEX / Logi-Sys"
          right={<button className="btn sm" onClick={() => api.shippingBill(s.id).then(setJson)}><Icon name="layers" size={14} />Build payload</button>} />
        <div className="panel-body">
          {json ? <pre className="srcbox mono">{JSON.stringify(json, null, 2)}</pre> : <div className="faint">ExportSathi does not replace filing. It sends clean, verified data to the system that files the Shipping Bill on ICEGATE.</div>}
        </div>
      </Panel>
    </div>
  );
}

/* ------------------------------------------------------------------ Audit & similar */
function Audit({ s }: { s: Shipment }) {
  const [rows, setRows] = useState<{ action: string; detail: Record<string, unknown>; at: string }[]>([]);
  const [sim, setSim] = useState<{ id: number; reference: string; title: string; reasons: string[] }[]>([]);
  useEffect(() => { api.audit(s.id).then(setRows); api.similar(s.id).then(setSim); }, [s.id, s.updated_at]);
  return (
    <div className="grid" style={{ gridTemplateColumns: "minmax(0, 2fr) minmax(0, 1fr)" }}>
      <Panel>
        <Heading title="Audit trail" sub="Every read, check, fix and generated document, in order" />
        <ul className="timeline panel-body">
          {rows.map((r, i) => (
            <li key={i}><span className="faint">{new Date(r.at).toLocaleString()}</span>
              <span><b>{r.action.replaceAll("_", " ")}</b> <span className="muted">{Object.entries(r.detail).filter(([, v]) => v !== null && v !== "").map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : String(v)}`).join(" · ")}</span></span></li>
          ))}
        </ul>
      </Panel>
      <Panel>
        <Heading title="Similar past shipments" sub="Same buyer or HS code" />
        <div className="panel-body">
          {sim.length === 0 ? <div className="faint">None yet.</div> : sim.map((x) => (
            <div key={x.id} style={{ marginBottom: 10 }}><a href={`#/shipments/${x.id}`} className="mono">{x.reference}</a> {x.title}<div className="faint">{x.reasons.join(" · ")}</div></div>
          ))}
        </div>
      </Panel>
    </div>
  );
}

/* ------------------------------------------------------------------ XportPRO sync */
function XportProSync({ s }: { s: Shipment }) {
  const [hist, setHist] = useState<{ id: number; direction: string; status: string; ref: string; at: string }[]>([]);
  const [mode, setMode] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const load = useCallback(() => { api.xpHistory(s.id).then(setHist); api.xpStatus().then((x) => setMode(x.mode)); }, [s.id]);
  useEffect(() => { load(); }, [load]);
  const push = async () => {
    setBusy(true);
    try { const r = await api.xpPush(s.id); setMsg(r.status === "sent" ? `Sent to XportPRO export order ${r.export_order_ref}` : `Failed: ${JSON.stringify(r.response)}`); load(); }
    catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Panel>
      <Heading title="Sync with XportPRO" sub={<>Attach this AI review to the export order in XportPRO · mode <b>{mode || "…"}</b></>}
        right={<button className="btn primary sm" onClick={push} disabled={busy}>{busy ? <Spinner /> : <Icon name="link" size={14} />}Send to XportPRO</button>} />
      <div className="panel-body">
        {msg && <div className="badge badge-ok" style={{ marginBottom: 10 }}>{msg}</div>}
        {hist.length === 0 ? <div className="faint">Not synced yet. Sends verified data, open issues, compliance actions and the incentive estimate.</div> : (
          <table className="t"><thead><tr><th>When</th><th>Direction</th><th>Order</th><th>Status</th></tr></thead>
            <tbody>{hist.map((h) => <tr key={h.id}><td className="faint">{new Date(h.at).toLocaleString()}</td><td>{h.direction}</td><td className="mono">{h.ref}</td><td><Badge tone={h.status === "failed" ? "red" : "ok"}>{h.status}</Badge></td></tr>)}</tbody></table>
        )}
      </div>
    </Panel>
  );
}

const Verified = ({ ok }: { ok?: boolean }) => ok ? <Badge tone="ok">verified</Badge> : <span title="Not yet checked against the named official document"><Badge>unverified</Badge></span>;

/* ------------------------------------------------------------------ Plan & readiness */
function PlanTab({ s, setS, onToast }: { s: Shipment; setS: (x: Shipment) => void; onToast: (m: string) => void }) {
  const rd = s.analysis?.readiness_detail;
  const f = s.intake?.fields ?? {};
  const [hs, setHs] = useState(s.confirmed_hs || "");
  const [busy, setBusy] = useState("");
  const run = async (key: string, fn: () => Promise<Shipment>, msg?: (x: Shipment) => string) => {
    setBusy(key);
    try { const before = s.readiness_score; const x = await fn(); setS(x); if (msg) onToast(msg(x)); else onToast(`Readiness ${Math.round(before)} → ${Math.round(x.readiness_score)}`); }
    catch (e) { onToast((e as Error).message); } finally { setBusy(""); }
  };
  const cands = s.hs_recommendation?.candidates ?? [];
  const pending = rd?.pending_actions ?? [], done = rd?.completed_actions ?? [];
  return (
    <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1.15fr) minmax(0, 1fr)" }}>
      <div className="grid" style={{ alignContent: "start" }}>
        <Panel>
          <Heading title={`Export readiness ${Math.round(s.readiness_score)}/100`} sub={rd?.method}
            right={<a className="btn primary sm" href={api.planUrl(s.id)} target="_blank" rel="noreferrer"><Icon name="download" size={14} />Export plan (PDF)</a>} />
          <div className="panel-body">
            {(rd?.factors ?? []).length === 0 ? <div className="badge badge-ok">No deductions: ready to hand off for filing</div> : (
              <table className="t"><thead><tr><th>Why points are deducted</th><th className="num">Points</th><th>How to recover them</th></tr></thead>
                <tbody>{rd!.factors.map((x) => <tr key={x.key}><td>{x.label}</td><td className="num" style={{ color: "var(--red)", fontWeight: 700 }}>−{x.points}</td><td className="muted">{x.fix}</td></tr>)}</tbody></table>
            )}
            {rd && rd.completed_checks.length > 0 && <div style={{ marginTop: 12 }}><b style={{ fontSize: 13 }}>Completed checks</b>
              <div className="row" style={{ flexWrap: "wrap", gap: 6, marginTop: 6 }}>{rd.completed_checks.map((c) => <Badge key={c} tone="ok">✓ {c}</Badge>)}</div></div>}
          </div>
        </Panel>
        <Panel>
          <Heading title="What-if: actions that raise readiness" sub="Tick an action when it is done; the score and the plan update" />
          <ul className="checklist panel-body">
            {pending.map((a) => (
              <li key={a}><input type="checkbox" checked={false} disabled={!!busy} onChange={() => run(a, () => api.toggleAction(s.id, a, true))} />
                <div style={{ flex: 1 }}><b>{a}</b><div className="faint">pending compliance action</div></div><Badge tone="blue">+5 → {Math.min(100, Math.round(s.readiness_score) + 5)}</Badge></li>
            ))}
            {done.map((a) => (
              <li key={a}><input type="checkbox" checked disabled={!!busy} onChange={() => run(a, () => api.toggleAction(s.id, a, false))} />
                <div style={{ flex: 1 }}><b style={{ textDecoration: "line-through" }}>{a}</b><div className="faint">marked done by exporter</div></div><Badge tone="ok">done</Badge></li>
            ))}
            {(rd?.what_if ?? []).filter((w) => w.key !== "action").map((w) => (
              <li key={w.action}><Icon name="spark" size={16} /><div style={{ flex: 1 }}>{w.action}</div><Badge tone="blue">+{w.gain} → {w.score_after}</Badge></li>
            ))}
            {pending.length + done.length + (rd?.what_if ?? []).length === 0 && <li className="muted">Nothing pending.</li>}
          </ul>
        </Panel>
      </div>
      <div className="grid" style={{ alignContent: "start" }}>
        <Panel>
          <Heading title="HS code" sub={s.confirmed_hs ? "Confirmed by the exporter" : "Recommended, awaiting your confirmation"}
            right={s.confirmed_hs ? <Badge tone="ok">{s.confirmed_hs}</Badge> : <Badge tone="warning">not confirmed</Badge>} />
          <div className="panel-body">
            {s.hs_recommendation?.question && !s.confirmed_hs && <div className="error" style={{ background: "var(--amber-bg)", color: "#8a5310" }}>{s.hs_recommendation.question}</div>}
            {cands.length ? <>
              <HsPicker cands={cands} value={hs} onChange={setHs} />
              <button className="btn success" style={{ marginTop: 10 }} disabled={!hs || hs === s.confirmed_hs || !!busy}
                onClick={() => run("hs", () => api.confirmHs(s.id, hs), (x) => `HS ${hs} confirmed · readiness ${Math.round(x.readiness_score)}`)}>{busy === "hs" ? <Spinner /> : <Icon name="check" />}Confirm {hs || "HS code"}</button>
            </> : <div className="faint">Created from documents. HS codes are taken from them; start from a shipment request to get recommendations.</div>}
          </div>
        </Panel>
        <Panel>
          <Heading title="Declared shipment details" sub={s.intake?.raw_text ? <>“{s.intake.raw_text}”</> : "No request text (created from documents)"} />
          <div className="panel-body">
            <dl className="kv">
              {([["Product", f.product], ["Quantity", f.quantity ? `${f.quantity.value.toLocaleString()} ${f.quantity.unit}` : null], ["FOB value", f.fob_value ? `${f.fob_value.currency ?? ""} ${f.fob_value.amount.toLocaleString("en-IN")}` : null],
                 ["Origin → destination", f.destination_country ? `${f.origin_country ?? "India"} → ${f.destination_country}` : null], ["Ports", f.port_loading || f.port_discharge ? `${f.port_loading ?? "—"} → ${f.port_discharge ?? "—"}` : null],
                 ["Mode / Incoterm", f.transport_mode || f.incoterm ? `${f.transport_mode ?? "—"} / ${f.incoterm ?? "—"}` : null]] as const).map(([k, v]) => (
                <Fragment key={k}><dt>{k}</dt><dd>{v ?? <span style={{ color: "var(--red)" }}>missing</span>}</dd></Fragment>
              ))}
            </dl>
            <IncotermEdit s={s} onSaved={(x) => { setS(x); onToast("Shipment details updated"); }} />
          </div>
        </Panel>
      </div>
    </div>
  );
}

function IncotermEdit({ s, onSaved }: { s: Shipment; onSaved: (x: Shipment) => void }) {
  const f = s.intake?.fields ?? {};
  const [inc, setInc] = useState(f.incoterm ?? "");
  const [mode, setMode] = useState(f.transport_mode ?? "");
  if (!s.intake?.fields) return null;
  return (
    <div className="row" style={{ marginTop: 12, flexWrap: "wrap" }}>
      <select className="inp" value={inc} onChange={(e) => setInc(e.target.value)}>
        <option value="">Incoterm…</option>{["EXW", "FCA", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP", "DDP"].map((x) => <option key={x}>{x}</option>)}
      </select>
      <select className="inp" value={mode} onChange={(e) => setMode(e.target.value)}>
        <option value="">Mode…</option>{["Sea", "Air", "Road", "Rail"].map((x) => <option key={x}>{x}</option>)}
      </select>
      <button className="btn sm" disabled={(inc || "") === (f.incoterm || "") && (mode || "") === (f.transport_mode || "")}
        onClick={() => api.updateIntake(s.id, { ...(inc ? { incoterm: inc } : {}), ...(mode ? { transport_mode: mode } : {}) }).then(onSaved)}>Save</button>
    </div>
  );
}
