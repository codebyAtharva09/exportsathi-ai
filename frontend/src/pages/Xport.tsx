import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { api, num } from "../api";
import type { XJob, XRegister, XRow, XStage } from "../api";
import { go } from "../App";
import { Badge, Heading, Icon, Panel, Skeleton, Spinner } from "../ui";
import { fmtDateTime } from "../text";

const Replica = () => (
  <div className="note" style={{ margin: "0 0 12px" }}>
    <Badge tone="warning">Replica</Badge> Built by our team from the stages XportPRO describes publicly, to show where LogiSEAL fits. It is not the Softlink product and is not connected to it.
  </div>
);
const money = (cur: string | null, v: number | null) => (v == null ? "—" : `${cur ?? ""} ${num(v)}`.trim());
const day = (d?: string | null) => (d ? d.split("-").reverse().join("-") : "—");

/** Register of every shipment, by XportPRO stage. */
export function XportRegister() {
  const [r, setR] = useState<XRegister | null>(null);
  const [tab, setTab] = useState<XStage | "all">("all");
  const [err, setErr] = useState("");
  useEffect(() => { api.xRegister().then(setR).catch((e) => setErr(`The register could not be loaded: ${e.message}`)); }, []);
  const rows = (r?.rows ?? []).filter((x) => tab === "all" || x.stage === tab);
  const label = (k: string) => r?.stages.find((s) => s.key === k)?.label ?? k;
  return (
    <>
      <div className="page-head">
        <div><h1>XportPRO workspace (replica)</h1><p>One job from inquiry to payment. LogiSEAL reads and checks the documents; approved data fills the job.</p></div>
        <div className="actions"><button className="btn primary" onClick={() => go("/new")}><Icon name="plus" />New inquiry or inward PO</button></div>
      </div>
      <Replica />
      {err && <div className="error" role="alert">{err}</div>}
      {!r ? !err && <Skeleton label="Loading the register…" rows={5} /> : (
        <Panel>
          <div className="tabs" role="tablist">
            <button role="tab" aria-selected={tab === "all"} className={tab === "all" ? "active" : ""} onClick={() => setTab("all")}>All ({r.rows.length})</button>
            {r.stages.map((s) => <button key={s.key} role="tab" aria-selected={tab === s.key} className={tab === s.key ? "active" : ""} onClick={() => setTab(s.key)}>{s.label} ({s.count})</button>)}
          </div>
          <Heading title="Shipment register" right={r.outstanding.length > 0 && <span className="muted">Payment outstanding: <b>{r.outstanding.map((o) => money(o.currency, o.amount)).join(" + ")}</b></span>} />
          {rows.length === 0 ? <div className="empty">{r.rows.length === 0 ? "No jobs yet. Add an inquiry or an inward PO to start one." : "No job is at this stage."}</div> : (
            <div style={{ overflowX: "auto" }}><table className="t">
              <thead><tr><th>Job no.</th><th>Shipment</th><th>Inward PO no.</th><th>Buyer</th><th>Destination</th><th className="num">Invoice value</th><th className="num">Balance</th><th>Stage</th><th>Next action</th></tr></thead>
              <tbody>{rows.map((x: XRow) => (
                <tr key={x.shipment_id}>
                  <td className="mono" style={{ whiteSpace: "nowrap" }}>{x.job_no ?? "—"}</td>
                  <td><a className="mono" href={`#/xport/${x.shipment_id}`}>{x.reference}</a></td>
                  <td className="mono">{x.po_no ?? "—"}</td><td>{x.buyer || "—"}</td><td>{x.destination || "—"}</td>
                  <td className="num">{money(x.currency, x.invoice_value)}</td><td className="num">{money(x.currency, x.balance)}</td>
                  <td><Badge tone={x.stage === "closed" ? "ok" : "blue"}>{label(x.stage)}</Badge></td>
                  <td>{x.next_action}{x.overdue && <div className="warn-text">Payment overdue since {day(x.due_date)}</div>}</td>
                </tr>))}</tbody>
            </table></div>
          )}
        </Panel>
      )}
    </>
  );
}

const Field = ({ id, label, children, hint }: { id: string; label: string; children: ReactNode; hint?: string }) => (
  <div className="xf"><label htmlFor={id}>{label}</label>{children}{hint && <span className="faint">{hint}</span>}</div>
);

/** One job: what LogiSEAL filled in, and the steps after approval. */
export function XportJob({ id }: { id: number }) {
  const [x, setX] = useState<XJob | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [ship, setShip] = useState({ sb_no: "", sb_date: "", bl_no: "", bl_date: "", vessel: "" });
  const [bank, setBank] = useState({ sent_date: "", due_date: "" });
  const [pay, setPay] = useState({ date: "", amount: "", reference: "" });

  const take = (d: XJob) => {
    setX(d);
    const s = d.job?.shipping ?? {}, f = d.job?.found ?? {};
    const pick = (k: keyof typeof ship) => s[k] ?? f[k]?.value ?? "";
    setShip({ sb_no: pick("sb_no"), sb_date: pick("sb_date"), bl_no: pick("bl_no"), bl_date: pick("bl_date"), vessel: pick("vessel") });
    setBank({ sent_date: d.job?.bank.sent_date ?? "", due_date: d.job?.bank.due_date ?? "" });
  };
  useEffect(() => { setX(null); api.xJob(id).then(take).catch((e) => setErr(`This job could not be loaded: ${e.message}`)); }, [id]);
  const run = async (f: () => Promise<XJob>, then?: () => void) => {
    setBusy(true); setErr("");
    try { take(await f()); then?.(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  if (!x) return err ? <div className="error" role="alert">{err}</div> : <Skeleton label="Loading the job…" rows={6} />;
  const at = x.stages.findIndex((s) => s.key === x.stage), job = x.job, d = job?.data;
  const approved = x.approval.status === "approved", locked = busy || x.stale;
  const reached = (k: XStage) => at >= x.stages.findIndex((s) => s.key === k);
  const hint = (k: string) => (!job?.shipping[k] && job?.found[k] ? `Read from ${job.found[k].from}. Check, then save.` : undefined);
  const inp = (k: keyof typeof ship, type = "text") => <input id={k} className="inp" type={type} value={ship[k]} disabled={locked} onChange={(e) => setShip({ ...ship, [k]: e.target.value })} />;

  return (
    <>
      <div className="page-head">
        <div><button className="btn ghost sm" onClick={() => go("/xport")}>← Register</button>
          <h1 style={{ marginTop: 4 }}>{x.job_no ? `${x.job_no}: ` : ""}{x.title || x.reference}</h1>
          <p>{x.buyer || "Buyer not known yet"}{x.destination ? `, ${x.destination}` : ""} · Shipment <span className="mono">{x.reference}</span></p></div>
        <div className="actions"><a className="btn" href={`#/shipments/${id}`}><Icon name="shield" size={15} />Open in LogiSEAL</a></div>
      </div>
      <Replica />
      <ol className="xstages" aria-label="Job stages">{x.stages.map((s, i) => (
        <li key={s.key} className={i < at || x.stage === "closed" ? "done" : i === at ? "cur" : ""} aria-current={i === at ? "step" : undefined}><b>{s.label}</b><span>{i < at || x.stage === "closed" ? "Done" : i === at ? "Now" : "Later"}</span></li>))}
      </ol>
      {err && <div className="error" role="alert" ref={(el) => el?.scrollIntoView({ block: "center" })}>{err}</div>}
      {x.stale && <div className="warnbox">The shipment data changed after it was sent here, so this job is on hold. {approved ? "The new data is approved." : "Approve the new data in LogiSEAL first."}
        {approved && <> <button className="btn sm" disabled={busy} onClick={() => run(() => api.xSend(id))}>Send the new data</button></>}</div>}

      {!job || !d ? (
        <Panel>
          <Heading title={x.stage === "inquiry" ? "Inquiry" : "Inward PO"} />
          <div className="panel-body stack">
            <div>{x.next_action}.</div>
            {!approved && x.approval.blockers.length > 0 && <ul style={{ margin: 0, paddingLeft: 18 }}>{x.approval.blockers.map((b) => <li key={b}>{b}</li>)}</ul>}
            <div className="form-row">
              {approved ? <button className="btn primary" disabled={busy} onClick={() => run(() => api.xSend(id))}>{busy && <Spinner />}Send approved data to Pre-Shipment</button>
                : <a className="btn primary" href={`#/shipments/${id}`}>{x.stage === "inquiry" ? "Add documents in LogiSEAL" : "Check documents in LogiSEAL"}</a>}
            </div>
          </div>
        </Panel>
      ) : (
        <div className="grid g2" style={{ alignItems: "start" }}>
          <div className="grid xcol">
            <Panel>
              <Heading title="Pre-Shipment details" sub={`${job.values_filled} values filled from approved data, none typed here`} right={d.approval.by && <Badge tone={x.stale ? "warning" : "ok"}>{x.stale ? "Out of date" : `Approved by ${d.approval.by}`}</Badge>} />
              <dl className="kv panel-body">
                {([["Exporter", d.exporter.name], ["IEC / GSTIN", [d.exporter.iec, d.exporter.gstin].filter(Boolean).join(" / ")], ["Buyer", [d.buyer.name, d.buyer.address].filter(Boolean).join(", ")],
                  ["Inward PO no. / date", [d.references.buyer_order_no, d.references.buyer_order_date].filter(Boolean).join(" / ")], ["Invoice no. / date", [d.references.invoice_no, d.references.invoice_date].filter(Boolean).join(" / ")],
                  ["Route", [d.terms.port_of_loading, d.terms.port_of_discharge].filter(Boolean).join(" → ")], ["Terms", [d.terms.incoterm, d.terms.payment_terms].filter(Boolean).join(", ")],
                  ["Packages", num(d.totals.packages)], ["Net / gross weight", `${num(d.totals.net_wt_kg)} / ${num(d.totals.gross_wt_kg)} kg`]] as [string, string | undefined][])
                  .map(([k, v]) => [<dt key={k}>{k}</dt>, <dd key={`${k}v`}>{v || "—"}</dd>])}
              </dl>
              <div style={{ overflowX: "auto" }}><table className="t">
                <thead><tr><th>Product</th><th>HS code</th><th className="num">Quantity</th><th className="num">Rate</th><th className="num">Amount</th></tr></thead>
                <tbody>{d.items.map((i) => <tr key={i.line}><td>{i.description}</td><td className="mono">{i.hs_code ?? "—"}</td><td className="num">{num(i.quantity)} {i.unit}</td><td className="num">{num(i.unit_price)}</td><td className="num">{num(i.amount)}</td></tr>)}</tbody>
              </table></div>
            </Panel>
            <Panel>
              <Heading title="Documents" sub="Generated from the same approved data, so they agree with each other" />
              <div className="panel-body form-row">
                {([["commercial_invoice", "Commercial Invoice"], ["packing_list", "Packing List"], ["shipping_instructions", "Shipping Instructions"], ["shipping_bill_draft", "Shipping Bill draft"]] as const)
                  .map(([k, t]) => <a key={k} className="btn" href={api.genUrl(id, k)} target="_blank" rel="noreferrer"><Icon name="doc" size={15} />{t}</a>)}
                {reached("post_shipment") && !x.stale && <a className="btn" href={api.xAdviceUrl(id)} target="_blank" rel="noreferrer"><Icon name="doc" size={15} />Shipment Advice</a>}
              </div>
            </Panel>
          </div>

          <div className="grid xcol">
            <Panel>
              <Heading title="Shipping details" sub="Enter these after customs filing and loading. Saving moves the job to Post-Shipment." />
              <form className="panel-body stack" onSubmit={(e) => { e.preventDefault(); run(() => api.xShipping(id, ship)); }}>
                <div className="xform">
                  <Field id="sb_no" label="Shipping Bill no." hint={hint("sb_no")}>{inp("sb_no")}</Field><Field id="sb_date" label="Shipping Bill date" hint={hint("sb_date")}>{inp("sb_date", "date")}</Field>
                  <Field id="bl_no" label="BL / AWB no." hint={hint("bl_no")}>{inp("bl_no")}</Field><Field id="bl_date" label="BL / AWB date" hint={hint("bl_date")}>{inp("bl_date", "date")}</Field>
                  <Field id="vessel" label="Vessel or flight (optional)" hint={hint("vessel")}>{inp("vessel")}</Field>
                </div>
                <div><button className="btn primary" disabled={locked || !ship.sb_no.trim() || !ship.sb_date || !ship.bl_no.trim() || !ship.bl_date}>Save shipping details</button></div>
              </form>
            </Panel>
            {reached("post_shipment") && <Panel>
              <Heading title="Post-Shipment: documents to bank" sub="Saving moves the job to Realization." />
              <form className="panel-body stack" onSubmit={(e) => { e.preventDefault(); run(() => api.xBank(id, bank)); }}>
                <div className="xform">
                  <Field id="sent" label="Documents sent on"><input id="sent" className="inp" type="date" value={bank.sent_date} disabled={locked} onChange={(e) => setBank({ ...bank, sent_date: e.target.value })} /></Field>
                  <Field id="due" label="Payment due on" hint={d.terms.payment_terms ? `Terms: ${d.terms.payment_terms}` : undefined}><input id="due" className="inp" type="date" value={bank.due_date} disabled={locked} onChange={(e) => setBank({ ...bank, due_date: e.target.value })} /></Field>
                </div>
                <div><button className="btn primary" disabled={locked || !bank.sent_date || !bank.due_date}>Save bank details</button></div>
              </form>
            </Panel>}
            {reached("realization") && <Panel>
              <Heading title="Realization / payment collection" right={x.overdue ? <Badge tone="critical">Overdue since {day(x.due_date)}</Badge> : x.stage === "closed" ? <Badge tone="ok">Fully received</Badge> : undefined} />
              <div className="summary" style={{ gridTemplateColumns: "repeat(3, 1fr)", border: 0, margin: 0 }}>
                {([["Invoice value", x.invoice_value], ["Received", x.received], ["Balance", x.balance]] as const).map(([k, v]) => <div key={k}><div className="label">{k}</div><div className="value" style={{ fontSize: 16 }}>{money(x.currency, v)}</div></div>)}
              </div>
              {job.receipts.length > 0 && <table className="t"><thead><tr><th>Date</th><th>Bank reference</th><th className="num">Amount</th><th><span className="sr">Remove</span></th></tr></thead>
                <tbody>{job.receipts.map((r) => <tr key={r.id}><td>{day(r.date)}</td><td className="mono">{r.reference || "—"}</td><td className="num">{num(r.amount)}</td>
                  <td><button className="btn ghost sm" aria-label={`Remove receipt of ${r.amount}`} disabled={busy} onClick={() => run(() => api.xRemoveReceipt(id, r.id))}><Icon name="trash" size={14} /></button></td></tr>)}</tbody></table>}
              {x.stage === "realization" && <form className="panel-body stack" onSubmit={(e) => { e.preventDefault(); run(() => api.xReceipt(id, { ...pay, amount: Number(pay.amount) }), () => setPay({ date: "", amount: "", reference: "" })); }}>
                <div className="xform">
                  <Field id="pd" label="Received on"><input id="pd" className="inp" type="date" value={pay.date} disabled={locked} onChange={(e) => setPay({ ...pay, date: e.target.value })} /></Field>
                  <Field id="pa" label={`Amount (${x.currency ?? "invoice currency"})`}><input id="pa" className="inp" type="number" min="0.01" step="0.01" value={pay.amount} disabled={locked} onChange={(e) => setPay({ ...pay, amount: e.target.value })} /></Field>
                  <Field id="pr" label="Bank reference (optional)"><input id="pr" className="inp" value={pay.reference} disabled={locked} onChange={(e) => setPay({ ...pay, reference: e.target.value })} /></Field>
                </div>
                <div><button className="btn primary" disabled={locked || !pay.date || !(Number(pay.amount) > 0)}>Record payment</button></div>
              </form>}
            </Panel>}
            <div className="faint">Received from LogiSEAL on {fmtDateTime(job.received_at)}.</div>
          </div>
        </div>
      )}
    </>
  );
}
