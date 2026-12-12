import { Fragment, useState } from "react";
import { api, DOC_LABEL, num } from "../../api";
import type { IntakeFields, Shipment } from "../../api";
import { Badge, Heading, Panel, Spinner } from "../../ui";
import { FIELD_LABELS, fromDocuments, missingFields } from "./steps";

const INCOTERMS = ["EXW", "FCA", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP", "DDP"];
const MODES = ["Sea", "Air", "Road", "Rail"];

const show = (k: keyof IntakeFields, v: unknown): string => {
  if (v == null || v === "") return "";
  if (k === "quantity") { const q = v as { value: number; unit: string; kg?: number }; return `${q.value.toLocaleString("en-IN")} ${q.unit}${q.kg && q.unit !== "KG" ? ` (${q.kg.toLocaleString("en-IN")} kg)` : ""}`; }
  if (k === "fob_value") { const f = v as { amount: number; currency: string | null; basis?: string | null; inr?: number | null }; return `${f.currency ?? ""} ${f.amount.toLocaleString("en-IN")}${f.basis ? ` (on ${f.basis} terms)` : ""}`.trim(); }
  return String(v);
};

function Editor({ s, k, onSaved, onDone }: { s: Shipment; k: keyof IntakeFields; onSaved: (x: Shipment) => void; onDone: () => void }) {
  const f = s.intake.fields ?? {};
  const q = f.quantity, fob = f.fob_value;
  const [a, setA] = useState(k === "quantity" ? String(q?.value ?? "") : k === "fob_value" ? String(fob?.amount ?? "") : String(f[k] ?? ""));
  const [b, setB] = useState(k === "quantity" ? q?.unit ?? "" : k === "fob_value" ? fob?.currency ?? "" : "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const label = FIELD_LABELS.find(([x]) => x === k)?.[1] ?? String(k);
  const save = async () => {
    setBusy(true); setErr("");
    try {
      let val: unknown = a.trim();
      if (k === "quantity") { const n = Number(a); if (!(n > 0) || !b.trim()) throw new Error("Enter a quantity above zero and a unit."); val = { ...(q && q.unit === b.trim() ? q : {}), value: n, unit: b.trim() }; }
      if (k === "fob_value") { const n = Number(a); if (!(n > 0)) throw new Error("Enter a value above zero."); val = { ...(fob ?? {}), amount: n, currency: b.trim().toUpperCase() || null, inr: undefined }; }
      if (val === "") throw new Error("Enter a value, or cancel.");
      onSaved(await api.updateIntake(s.id, { [k]: val } as Partial<IntakeFields>)); onDone();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="form-row">
      {k === "incoterm" || k === "transport_mode" ? (
        <select className="inp" aria-label={label} value={a} onChange={(e) => setA(e.target.value)}><option value="">Choose…</option>{(k === "incoterm" ? INCOTERMS : MODES).map((x) => <option key={x}>{x}</option>)}</select>
      ) : (
        <input className="inp" aria-label={label} inputMode={k === "quantity" || k === "fob_value" ? "decimal" : undefined} value={a} onChange={(e) => setA(e.target.value)} />
      )}
      {(k === "quantity" || k === "fob_value") && <input className="inp" style={{ width: 90 }} aria-label={k === "quantity" ? "Unit" : "Currency"} placeholder={k === "quantity" ? "Unit, e.g. MT" : "e.g. USD"} value={b} onChange={(e) => setB(e.target.value)} />}
      <button className="btn primary sm" onClick={save} disabled={busy}>{busy ? <Spinner /> : null}Save</button>
      <button className="btn sm" onClick={onDone} disabled={busy}>Cancel</button>
      {err && <span className="warn-text" role="alert">{err}</span>}
    </div>
  );
}

export function StepDetails({ s, onChange, onToast }: { s: Shipment; onChange: (x: Shipment) => void; onToast: (m: string) => void }) {
  const [editing, setEditing] = useState<keyof IntakeFields | null>(null);
  const [catBusy, setCatBusy] = useState(false);
  const [fxRate, setFxRate] = useState("");
  const [fxRef, setFxRef] = useState("");
  const [fxMsg, setFxMsg] = useState("");
  const [catErr, setCatErr] = useState("");
  const inc = s.analysis?.incentives;
  const cats = inc?.exporter_categories ?? { DTA: "Domestic Tariff Area unit", AA: "Advance Authorisation holder", EOU: "Export Oriented Unit", SEZ: "Special Economic Zone unit" };

  const category = (
    <Panel>
      <Heading title="Exporter category" sub="Declared by you. It decides which RoDTEP appendix applies." />
      <div className="panel-body form-row">
        <label className="muted" htmlFor="cat">Category</label>
        <select id="cat" className="inp" value={inc?.exporter_category ?? ""} disabled={catBusy}
          onChange={async (e) => { if (!e.target.value) return; setCatBusy(true); setCatErr(""); try { onChange(await api.setCategory(s.id, e.target.value)); onToast("Exporter category saved"); } catch (x) { setCatErr((x as Error).message); } finally { setCatBusy(false); } }}>
          <option value="">Not selected</option>
          {Object.entries(cats).map(([k, v]) => <option key={k} value={k}>{k}: {v}</option>)}
        </select>
        {!inc?.exporter_category && <Badge tone="warning">needed for the incentive estimate</Badge>}
        {catErr && <span className="warn-text" role="alert">{catErr}</span>}
      </div>
      {s.golden_record?.currency && s.golden_record.currency !== "INR" && (
        <form className="panel-body form-row" style={{ borderTop: "1px solid var(--line, #e3e8ef)" }}
          onSubmit={async (e) => { e.preventDefault(); setFxMsg("");
            try { onChange(await api.setFx(s.id, s.golden_record.currency as string, Number(fxRate), fxRef)); onToast("Exchange rate saved"); setFxRate(""); setFxRef(""); }
            catch (x) { setFxMsg((x as Error).message); } }}>
          <label className="muted" htmlFor="fx">Exchange rate (₹ per {s.golden_record.currency})</label>
          <input id="fx" className="inp" style={{ width: 90 }} inputMode="decimal" value={fxRate} onChange={(e) => setFxRate(e.target.value)} placeholder={String(inc?.fx_rate ?? "")} />
          <input className="inp" style={{ minWidth: 260 }} value={fxRef} onChange={(e) => setFxRef(e.target.value)} placeholder="Source, e.g. CBIC notification no. and date" aria-label="Exchange rate source" />
          <button className="btn sm" disabled={!(Number(fxRate) > 0) || fxRef.trim().length < 3}>Use this rate</button>
          <span className="faint">{inc?.fx_rate ? `Now using ₹${inc.fx_rate}. ${inc.fx_note}` : "ICEGATE publishes no rate for this currency. Enter the rate used on the Shipping Bill."}</span>
          {fxMsg && <span className="warn-text" role="alert">{fxMsg}</span>}
        </form>
      )}
    </Panel>
  );

  if (fromDocuments(s)) {
    const g = s.golden_record, src = g.sources ?? {};
    const from = (k: string) => { const v = src[k]; return v ? (DOC_LABEL[v] ?? v.replace(/_/g, " ")) : ""; };
    const rows: [string, string, string][] = [
      ["Buyer", String(g.buyer ?? ""), "buyer"], ["Exporter", String(g.seller ?? ""), "seller"], ["Currency", String(g.currency ?? ""), "currency"], ["Incoterm", String(g.incoterm ?? ""), "incoterm"],
      ["Payment terms", String(g.payment_terms ?? ""), "payment_terms"], ["Port of loading", String(g.port_loading ?? ""), "port_loading"], ["Port of discharge", String(g.port_discharge ?? ""), "port_discharge"],
      ["Destination", String(g.destination_country ?? ""), "destination_country"], ["Total value", g.totals?.amount != null ? `${g.currency ?? ""} ${num(g.totals.amount)}` : "", "totals"],
    ];
    return (
      <div className="grid">
        <Panel>
          <Heading title="Shipment details" sub="Reconciled from your documents. Change a value by correcting it in step 5." />
          <div className="panel-body">
            {s.documents.length === 0 ? <div className="empty">This shipment was started from documents and none are uploaded yet. Upload them in step 4.</div> : (
              <dl className="kv">
                {rows.filter(([, v]) => v).map(([k, v, key]) => <Fragment key={k}><dt>{k}</dt><dd>{v}{from(key) && <span className="faint"> · from {from(key)}</span>}</dd></Fragment>)}
              </dl>
            )}
          </div>
        </Panel>
        {category}
      </div>
    );
  }

  const f = s.intake.fields ?? {};
  const miss = missingFields(s);
  const order = [...FIELD_LABELS].sort((a, b) => Number(!miss.includes(b[0])) - Number(!miss.includes(a[0])) || 0);
  const source = s.intake.source ?? {};
  return (
    <div className="grid">
      <Panel>
        <Heading title="Your request" sub="The text the details were read from" />
        <div className="panel-body"><blockquote style={{ margin: 0 }}>{s.intake.raw_text}</blockquote></div>
      </Panel>
      <Panel>
        <Heading title="Shipment details" sub={miss.length ? `${miss.length} detail${miss.length === 1 ? "" : "s"} missing. Fill them in so the requirements can be worked out.` : "All details present. Edit any value if it is wrong."}
          right={miss.length ? <Badge tone="warning">{miss.length} missing</Badge> : <Badge tone="ok">complete</Badge>} />
        <div className="panel-body">
          <dl className="kv" style={{ alignItems: "center" }}>
            {order.map(([k, label]) => {
              const v = show(k, f[k]);
              return (
                <Fragment key={k}>
                  <dt>{label}</dt>
                  <dd>
                    {editing === k ? <Editor s={s} k={k} onSaved={onChange} onDone={() => setEditing(null)} /> : (
                      <span className="row" style={{ flexWrap: "wrap", gap: 8 }}>
                        {v ? <span>{v}</span> : <Badge tone="warning">missing</Badge>}
                        {v && source[k] && source[k] !== "parsed" && <span className="faint">{source[k]}</span>}
                        <button className="btn sm" onClick={() => setEditing(k)}>{v ? "Edit" : "Add"}<span className="sr"> {label}</span></button>
                      </span>
                    )}
                  </dd>
                </Fragment>
              );
            })}
          </dl>
        </div>
      </Panel>
      {category}
    </div>
  );
}
