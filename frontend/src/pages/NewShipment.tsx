import { useEffect, useRef, useState } from "react";
import type { DragEvent } from "react";
import { api } from "../api";
import type { Masters } from "../api";
import { go } from "../App";
import { Badge, Heading, Icon, Panel, Spinner } from "../ui";
import { currentStep, openFindings } from "./shipment/steps";

const EXAMPLES = [
  "Export 30 tonnes of basmati rice (1121 golden sella and Pusa steam) from Nhava Sheva to Jebel Ali, UAE by sea, FOB USD 36,000",
  "5,500 pcs cotton t-shirts from Chennai to London by sea, FOB GBP 16,150",
  "2 MT turmeric powder to USA by air worth $9,500 FOB",
];
const ACCEPT = ".pdf,.xlsx,.xlsm,.xls,.csv,.txt,.md,.docx,.eml,image/*";

export default function NewShipment() {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [upErr, setUpErr] = useState("");
  const [over, setOver] = useState(false);
  const [customers, setCustomers] = useState<Masters["customers"]>([]);
  const [cust, setCust] = useState("");
  const [clause, setClause] = useState("");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { api.masters().then((m) => setCustomers(m.customers)).catch(() => undefined); }, []);

  const pickCustomer = (name: string) => {
    setCust(name);
    const c = customers.find((x) => x.name === name);
    const base = clause ? text.replace(clause, "") : text;
    const dest = c ? [c.port_discharge, c.country].filter(Boolean).join(", ") : "";
    const next = c && dest ? ` Destination: ${dest}.` : "";
    setClause(next); setText(base.trimEnd() + next);
  };

  const describe = async () => {
    setBusy("describe"); setErr("");
    try { const s = await api.fromIntake(text); go(`/shipments/${s.id}?step=details`); }
    catch (e) { setErr(`The shipment was not created: ${(e as Error).message}. Check the description and try again.`); setBusy(""); }
  };
  const fromFiles = async (files: File[]) => {
    if (!files.length) return;
    setBusy("files"); setUpErr("");
    let id: number | null = null;
    try {
      id = (await api.createShipment("New export shipment")).id;
      await api.upload(id, files);
      const s = await api.shipment(id);
      go(`/shipments/${id}?step=${openFindings(s).length ? "check" : currentStep(s)}`);
    } catch (e) {
      if (id != null) { // the shipment exists; open it so nothing is lost
        setUpErr(`Upload refused: ${(e as Error).message}`); setBusy("");
        if (window.confirm(`${(e as Error).message}\n\nThe empty shipment was created. Open it to try other files?`)) go(`/shipments/${id}?step=documents`);
        else api.deleteShipment(id).catch(() => undefined); // not wanted: do not leave an empty shipment in the list
      } else { setUpErr(`The shipment was not created: ${(e as Error).message}`); setBusy(""); }
    }
  };
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); fromFiles(Array.from(e.dataTransfer.files)); };

  return (
    <>
      <div className="page-head"><div><h1>New shipment</h1><p>Start from what you have: a description of the shipment, or the documents themselves.</p></div></div>
      <div className="grid g2" style={{ alignItems: "start" }}>
        <Panel>
          <Heading title="Describe the shipment" sub="Paste the customer's email or your order note. Product, quantity, value, ports and mode are read from it." />
          <div className="panel-body stack">
            {err && <div className="error" role="alert" style={{ margin: 0 }}>{err}</div>}
            {customers.length > 0 && (
              <div className="form-row">
                <label className="muted" htmlFor="cust">Customer</label>
                <select id="cust" className="inp" value={cust} onChange={(e) => pickCustomer(e.target.value)}>
                  <option value="">Not listed</option>{customers.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
                </select>
                <span className="faint">Adds the destination to the description.</span>
              </div>
            )}
            <label className="muted" htmlFor="desc">Shipment description</label>
            <textarea id="desc" className="inp" style={{ width: "100%", minHeight: 110, resize: "vertical" }} value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. 20 tonnes basmati rice from Nhava Sheva to Jebel Ali by sea, FOB USD 25,000" />
            <div className="form-row">
              <label className="muted" htmlFor="ex">Example</label>
              <select id="ex" className="inp" value="" onChange={(e) => { if (e.target.value) setText(e.target.value); }} style={{ maxWidth: 320 }}>
                <option value="">Fill with an example…</option>
                {EXAMPLES.map((x) => <option key={x} value={x}>{x.length > 60 ? x.slice(0, 60) + "…" : x}</option>)}
              </select>
              <span className="spacer" />
              <button className="btn primary" onClick={describe} disabled={!!busy || text.trim().length < 3}>{busy === "describe" ? <Spinner /> : null}Create shipment</button>
            </div>
          </div>
        </Panel>
        <Panel>
          <Heading title="Start from documents" sub="Upload the purchase order, invoice, packing list or an e-mail. The shipment is created from them." />
          <div className="panel-body stack">
            {upErr && <div className="error" role="alert" style={{ margin: 0 }}>{upErr}</div>}
            <div className={`dropzone ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
              <Icon name="upload" size={26} />
              <div style={{ fontWeight: 600, marginTop: 6 }}>{busy === "files" ? "Creating the shipment and reading documents…" : "Drop files here"}</div>
              <div className="formats"><Badge>PDF</Badge><Badge>Word</Badge><Badge>Excel / CSV</Badge><Badge>Scan / photo</Badge><Badge>Email .eml</Badge></div>
              <button className="btn primary sm" style={{ marginTop: 12 }} onClick={() => input.current?.click()} disabled={!!busy}>{busy === "files" ? <Spinner /> : <Icon name="upload" size={15} />}Choose files</button>
              <input ref={input} type="file" multiple hidden accept={ACCEPT} aria-label="Choose documents" onChange={(e) => { fromFiles(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
            </div>
            <div className="note" style={{ margin: 0 }}>If the documents disagree with each other, you go straight to the differences.</div>
          </div>
        </Panel>
      </div>
    </>
  );
}
