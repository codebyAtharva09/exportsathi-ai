import { useEffect, useState } from "react";
import { api } from "../api";
import type { SourcesInfo } from "../api";
import { Heading, Panel } from "../ui";

const FLOW = [
  ["Read", "PDF, Excel, Word, e-mail and scans (offline OCR). Rules pick out the fields; no paid AI service is needed."],
  ["Compare", "Order, invoice, packing list, shipping instructions and transport documents, field by field."],
  ["Check", "Arithmetic, completeness, tariff line and export policy against official documents."],
  ["Approve", "A named person decides. Any later change cancels the approval."],
  ["Hand off", "Invoice, packing list, Shipping Bill draft, Excel and JSON for the filing system."],
];

const BASIS = [
  ["Your own documents", "Do the documents agree with each other? Buyer, price, quantity, weights, ports, terms.",
    "Real data: whatever you upload. When they disagree, the buyer's order decides price, quantity, terms and currency. Other fields follow the majority, then a priority order we set. Part shipments, amounts in different currencies and numbers only a scan supports are left for a person. That order is our assumption, so a person approves every change."],
  ["Official government documents", "Is the tariff line still in force? What does export policy say? Which RoDTEP rate is printed for it?",
    "Real data: DGFT, CBIC Gazette and APEDA files downloaded from government websites, stored with their file fingerprint and cited by page."],
  ["The letter of credit", "Would the bank pay? Amount, currency, parties, goods description, ports, dates and documents asked for.",
    "Real data: the credit you upload, tested with the articles of UCP 600, the rules of the International Chamber of Commerce that banks apply. The bank makes the decision."],
  ["Our own rule list", "Which registrations and certificates a product or destination usually needs.",
    "Written by the team. Entries not yet checked against their source are marked unverified on screen; treat them as a reminder, not as law."],
];

const VALUE = [
  ["For the exporter", "Mistakes are found before the Shipping Bill is filed, not after a customs query or a payment dispute."],
  ["For Xport-Pro", "Adds document understanding in front of document preparation: buyer and supplier files come in, checked data goes on."],
  ["For Logi-Sys and Live IMPEX", "Filing teams receive one approved record instead of retyping from four documents."],
];

const LIMITS = [
  "Accuracy is measured on invented test documents only. Poor scans, handwriting and other languages are not covered.",
  "Rupee figures use the newest customs export rate published on ICEGATE. The Shipping Bill uses the rate in force on the filing day, which can differ.",
  "Not connected to the live XportPRO or ICEGATE. The XportPRO screens here are our own replica, and nothing is filed from this app.",
];

function Rows({ rows }: { rows: string[][] }) {
  return <ul className="lines">{rows.map(([head, ...rest]) => <li key={head}><b>{head}</b>{rest.map((t, i) => <div key={t} className={i ? "meta" : ""}>{t}</div>)}</li>)}</ul>;
}

/** One screen for "what does it do, on what basis, and why does it matter". */
export default function HowWeCheck() {
  const [info, setInfo] = useState<SourcesInfo | null>(null);
  useEffect(() => { api.sources().then(setInfo).catch(() => setInfo(null)); }, []);
  return (
    <>
      <div className="page-head"><div><h1>How we check</h1>
        <p>The same shipment is typed into many documents. LogiSEAL finds where they disagree and says on what basis.</p></div></div>
      <ol className="flow">{FLOW.map(([h, t], i) => <li key={h}><span className="n">{i + 1}</span><b>{h}</b><p>{t}</p></li>)}</ol>
      <div className="grid g2">
        <Panel>
          <Heading title="On what basis is a value checked?" sub={info ? `${info.documents.length} official documents indexed` : undefined}
            right={<a className="faint" href="#/sources">See the documents</a>} />
          <Rows rows={BASIS} />
        </Panel>
        <div className="grid" style={{ alignContent: "start" }}>
          <Panel><Heading title="Value it adds" /><Rows rows={VALUE} /></Panel>
          <Panel><Heading title="What it does not do" right={<a className="faint" href="#/quality">Accuracy results</a>} />
            <ul className="lines">{LIMITS.map((t) => <li key={t}>{t}</li>)}</ul></Panel>
        </div>
      </div>
    </>
  );
}
