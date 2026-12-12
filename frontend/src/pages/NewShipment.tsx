import { Fragment, useState } from "react";
import { api } from "../api";
import type { HsCandidate, IntakeParse } from "../api";
import { go } from "../App";
import { Badge, Heading, Icon, Panel, Spinner } from "../ui";

const EXAMPLES = [
  "Export 30 tonnes of basmati rice (1121 golden sella and Pusa steam) from Nhava Sheva to Jebel Ali, UAE by sea, FOB USD 36,000",
  "Export 20 tonnes of 1121 golden sella basmati rice from Nhava Sheva to Dubai by sea, FOB 25 lakh",
  "5,500 pcs cotton t-shirts from Chennai to London by sea, FOB GBP 16,150",
  "2 MT turmeric powder to USA by air worth $9,500 FOB",
  "sending rice to germany",
];
const LABELS: Record<string, string> = {
  product: "Product", quantity: "Quantity", fob_value: "FOB value", origin_country: "Origin", destination_country: "Destination",
  port_loading: "Port of loading", port_discharge: "Port of discharge", transport_mode: "Transport mode", incoterm: "Incoterm", specifications: "Specifications",
};

const show = (k: string, v: unknown): string => {
  if (v == null) return "—";
  if (k === "quantity") { const q = v as { value: number; unit: string; kg?: number }; return `${q.value.toLocaleString()} ${q.unit}${q.kg && q.unit !== "KG" ? ` (${q.kg.toLocaleString()} kg)` : ""}`; }
  if (k === "fob_value") { const f = v as { amount: number; currency: string | null; inr?: number | null }; return `${f.currency ?? "?"} ${f.amount.toLocaleString("en-IN")}${f.inr && f.currency !== "INR" ? ` (≈ ₹${f.inr.toLocaleString("en-IN")}, indicative)` : ""}`; }
  if (Array.isArray(v)) return v.join(", ");
  return String(v);
};

export function HsPicker({ cands, value, onChange }: { cands: HsCandidate[]; value: string; onChange: (hs: string) => void }) {
  return (
    <div className="grid" style={{ gap: 8 }}>
      {cands.map((c) => (
        <label key={c.hs_code} className="panel" style={{ padding: 12, cursor: "pointer", borderColor: value === c.hs_code ? "var(--blue)" : undefined, boxShadow: value === c.hs_code ? "0 0 0 3px rgba(31,120,193,.15)" : undefined }}>
          <div className="row">
            <input type="radio" name="hs" checked={value === c.hs_code} onChange={() => onChange(c.hs_code)} />
            <b className="mono" style={{ fontSize: 15 }}>{c.hs_code}</b>
            <span>{c.description}</span>
            <span className="spacer" />
            <Badge tone={c.confidence_label === "high" ? "ok" : c.confidence_label === "medium" ? "warning" : "red"}>{Math.round(c.confidence * 100)}% · {c.confidence_label}</Badge>
          </div>
          <div className="conf" style={{ margin: "8px 0" }}><i style={{ width: `${c.confidence * 100}%` }} /></div>
          <ul style={{ margin: 0, paddingLeft: 18 }} className="muted">{c.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
          <div className="faint" style={{ marginTop: 4 }}>{c.source}</div>
        </label>
      ))}
    </div>
  );
}

export default function NewShipment() {
  const [text, setText] = useState(EXAMPLES[0]);
  const [res, setRes] = useState<IntakeParse | null>(null);
  const [hs, setHs] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");

  const analyse = async () => {
    setBusy("parse"); setErr("");
    try { const r = await api.parseIntake(text); setRes(r); setHs(r.hs.needs_clarification ? "" : r.hs.candidates[0]?.hs_code ?? ""); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  const create = async () => {
    setBusy("create"); setErr("");
    try {
      let s = await api.fromIntake(text);
      if (hs) s = await api.confirmHs(s.id, hs);
      go(`/shipments/${s.id}?tab=plan`);
    } catch (e) { setErr((e as Error).message); setBusy(""); }
  };

  return (
    <>
      <div className="page-head"><div><h1>New shipment request</h1><p>Paste the shipment as received (customer email, order note). Product, quantity, value, ports and mode are read from it; anything missing is listed for you to fill.</p></div></div>
      {err && <div className="error">{err}</div>}
      <Panel>
        <div className="panel-body">
          <label className="muted" style={{ display: "block", marginBottom: 4 }}>Shipment description</label>
          <textarea className="inp" style={{ width: "100%", minHeight: 76, resize: "vertical" }} value={text} onChange={(e) => setText(e.target.value)} />
          <div className="row" style={{ flexWrap: "wrap", marginTop: 10 }}>
            <select className="inp" value="" onChange={(e) => { if (e.target.value) { setText(e.target.value); setRes(null); } }} style={{ maxWidth: 420 }}>
              <option value="">Fill with an example…</option>
              {EXAMPLES.map((x) => <option key={x} value={x}>{x.length > 70 ? x.slice(0, 70) + "…" : x}</option>)}
            </select>
            <span className="spacer" />
            <button className="btn primary" onClick={analyse} disabled={!!busy || text.trim().length < 3}>{busy === "parse" ? <Spinner /> : null}Analyse request</button>
          </div>
        </div>
      </Panel>

      {res && (
        <div className="grid g2" style={{ marginTop: 16 }}>
          <Panel>
            <Heading title="Extracted details" sub="Check each field; all of them can be edited later" right={res.missing.length ? <Badge tone="warning">{res.missing.length} missing</Badge> : <Badge tone="ok">complete</Badge>} />
            <div className="panel-body">
              <dl className="kv">
                {Object.keys(LABELS).map((k) => (
                  <Fragment key={k}><dt>{LABELS[k]}</dt>
                    <dd>{k in res.fields ? show(k, (res.fields as Record<string, unknown>)[k]) : <span style={{ color: "var(--red)" }}>missing</span>}
                      {res.source[k] && res.source[k] !== "parsed" && <span className="faint"> · {res.source[k]}</span>}</dd></Fragment>
                ))}
              </dl>
              {res.questions.length > 0 && <>
                <h3 style={{ fontSize: 13.5, margin: "16px 0 8px" }}>Questions before we can build the plan</h3>
                <ul className="checklist">{res.questions.map((q) => <li key={q.field + q.question}><Icon name="alert" size={16} /><span>{q.question}</span></li>)}</ul>
              </>}
            </div>
          </Panel>
          <Panel>
            <Heading title="HS code recommendation" sub={res.hs.rule} right={res.hs.needs_clarification ? <Badge tone="warning">needs your choice</Badge> : <Badge tone="ok">confident</Badge>} />
            <div className="panel-body">
              {res.hs.needs_clarification && res.hs.question && <div className="error" style={{ background: "var(--amber-bg)", color: "#8a5310" }}>{res.hs.question}</div>}
              {res.hs.candidates.length ? <HsPicker cands={res.hs.candidates} value={hs} onChange={setHs} /> : <div className="empty">Describe the product to get HS suggestions.</div>}
              <div className="row" style={{ marginTop: 14 }}>
                <span className="faint">{hs ? `You confirm ${hs}` : "Select the code that matches your product"}</span>
                <span className="spacer" />
                <button className="btn success" onClick={create} disabled={!!busy || !hs}>{busy === "create" ? <Spinner /> : <Icon name="check" />}Confirm HS &amp; create shipment</button>
              </div>
              {!hs && <button className="btn sm ghost" style={{ marginTop: 6 }} onClick={create} disabled={!!busy}>Create shipment without confirming yet</button>}
            </div>
          </Panel>
        </div>
      )}
    </>
  );
}
