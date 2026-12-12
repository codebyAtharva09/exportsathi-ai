import { useEffect } from "react";
import { BrandMark, Seal } from "../illustrations";
import type { SealState } from "../illustrations";

/* The public entry page (#/welcome). Everything said here is something the workspace really does today;
   the pictures are explanations, not live data. The workspace stays the authority on any shipment. */

const STEPS: [string, string, string][] = [
  ["Bring documents together", "Purchase order, proforma, supplier and commercial invoices, packing list, shipping instructions, Shipping Bill and bill of lading or air waybill. PDF, Excel, Word, CSV, e-mail with attachments, and scans read offline.", "#/new"],
  ["Extract shipment information", "Buyer, seller, product, HS code, quantity, price, currency, ports, Incoterm and weights, each with the page it came from.", "#/new"],
  ["Cross-check and review", "The same field is compared across every document. Each difference shows the values side by side, a suggested correction and why that value was chosen.", "#/how"],
  ["Check regulatory context", "Export policy, registrations, destination rules and scheme rates, cited to a page of an official DGFT, CBIC or APEDA document. Anything not checked against its source is marked not verified.", "#/sources"],
  ["Approve and prepare hand-off", "A named person approves the reconciled data. Then: Commercial Invoice, Packing List, Shipping Instructions and Shipping Bill draft, a proof pack, an Excel workbook and JSON for your filing system.", "#/how"],
];

const CAPS: [string, string, string, string][] = [
  ["01", "Document intake and extraction", "Classifies each file and reads its fields into one shipment record.", "#/new"],
  ["02", "Cross-document comparison", "Header, line-item and total checks, plus arithmetic and weight logic inside each document.", "#/how"],
  ["03", "Explainable corrections", "Every suggestion names the documents that agree and the rule used. Apply, edit, mark for review or ignore with a reason.", "#/how"],
  ["04", "HS code confirmation", "Ranked 8-digit ITC-HS candidates from the tariff text. The exporter confirms the code; nothing is assumed.", "#/hs"],
  ["05", "Official-source references", "Requirements and rates link to the stored government page they rest on, with its verification state.", "#/sources"],
  ["06", "Approval and data integrity", "Approval is tied to the exact data reviewed. Any later change withdraws it.", "#/how"],
  ["07", "Document search and history", "Every document read is searchable, and each shipment keeps a full audit trail.", "#/repository"],
];

const SEALS: [SealState, string, string][] = [
  ["not_approved", "Not sealed", "Documents are still being read, checked or corrected. Generated documents are marked draft."],
  ["approved", "Sealed", "A named person approved this exact set of data. Documents generated now carry the approver's name."],
  ["superseded", "Seal broken", "A document or value changed after approval. The approval is withdrawn until someone reviews the change and approves again."],
];

/** One sheet in the hero picture. Lines stand for fields; the marked line is the one that disagrees. */
function Sheet({ x, y, title, bad }: { x: number; y: number; title: string; bad?: boolean }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect width="132" height="168" fill="#fff" stroke="#9FB0B9" />
      <rect width="132" height="26" fill="#1E3D52" />
      <text x="10" y="17" fontSize="12" fill="#fff">{title}</text>
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <g key={i} transform={`translate(10 ${42 + i * 20})`}>
          <rect width="38" height="6" y="2" fill="#CBD5DA" />
          <rect x="48" width={i % 2 ? 56 : 70} height="6" y="2" fill={bad && i === 2 ? "#AD3327" : "#8FA6B2"} />
          {bad && i === 2 && <rect x="-6" y="-5" width="124" height="20" fill="none" stroke="#AD3327" strokeWidth="2" />}
        </g>
      ))}
    </g>
  );
}

function HeroArt() {
  return (
    <svg className="lp-art" viewBox="0 0 520 330" role="img" aria-labelledby="lp-art-t">
      <title id="lp-art-t">Illustration: three export documents compared line by line. One line on the invoice disagrees and is marked. The checked data ends in an approval seal.</title>
      <path d="M40 300H480" stroke="#2D536B" strokeDasharray="8 7" strokeWidth="2" />
      <Sheet x={10} y={40} title="Purchase order" />
      <Sheet x={152} y={22} title="Invoice" bad />
      <Sheet x={294} y={40} title="Packing list" />
      {/* the compared line, across all three */}
      <path d="M142 128H152M284 110H294" stroke="#E6B37A" strokeWidth="2" />
      <g transform="translate(246 6)"><rect width="74" height="22" fill="#AD3327" /><text x="37" y="15" fontSize="12" textAnchor="middle" fill="#fff">≠ differs</text></g>
      <path d="M426 124C470 124 470 196 446 214" stroke="#D46A3A" strokeWidth="2" fill="none" markerEnd="url(#lp-arr)" />
      <defs><marker id="lp-arr" viewBox="0 0 10 10" refX="6" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 10 5 0 10z" fill="#D46A3A" /></marker></defs>
      <g transform="translate(370 196)"><Seal state="approved" size={112} /></g>
    </svg>
  );
}

const jump = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });

export default function Welcome() {
  useEffect(() => { window.scrollTo(0, 0); document.title = "LogiSEAL · No seal, no sail"; return () => { document.title = "LogiSEAL"; }; }, []);
  const anchor = (id: string, label: string) => <button type="button" className="lp-link" onClick={() => jump(id)}>{label}</button>;
  return (
    <div className="lp">
      <a className="lp-skip" href="#/welcome" onClick={(e) => { e.preventDefault(); document.getElementById("lp-main")?.focus(); }}>Skip to content</a>
      <header className="lp-head">
        <div className="lp-wrap lp-bar">
          <a className="lp-brand" href="#/welcome" aria-label="LogiSEAL home"><BrandMark size={30} /><span>LogiSEAL</span></a>
          <nav aria-label="On this page" className="lp-anchors">{anchor("why", "Why LogiSEAL")}{anchor("how", "How it works")}{anchor("caps", "Capabilities")}{anchor("seal", "The seal")}</nav>
          <a className="btn primary" href="#/">Open workspace</a>
        </div>
      </header>

      <main id="lp-main" tabIndex={-1}>
        <section className="lp-hero">
          <div className="lp-wrap lp-hero-in">
            <div>
              <p className="lp-kicker">Export document review for Indian exporters</p>
              <h1>Every document aligned. Every shipment accounted for.</h1>
              <p className="lp-sub">Prepare export shipments with document extraction, cross-document checks, explainable corrections and human-reviewed approval, all in one workflow.</p>
              <p className="lp-motto">No seal, no sail.</p>
              <div className="lp-ctas">
                <a className="btn primary lp-big" href="#/">Open workspace</a>
                <a className="btn lp-big lp-ghost" href="#/how">How it works</a>
                <a className="lp-textlink" href="#/new">Start a shipment <span aria-hidden="true">→</span></a>
              </div>
            </div>
            <HeroArt />
          </div>
        </section>

        <section id="why" className="lp-sec" aria-labelledby="why-h">
          <div className="lp-wrap">
            <p className="lp-num">01 · The problem</p>
            <h2 id="why-h">One shipment, typed into many documents</h2>
            <p className="lp-lead">The buyer's order, the invoice, the packing list and the shipping instructions all repeat the same facts. Checked one by one, a quantity, value, Incoterm, HS code or port that disagrees between them is easy to miss, and it tends to surface later, when it is harder to fix.</p>
            <div className="lp-vs">
              <div className="lp-vs-col">
                <h3>Checked separately</h3>
                <ul>
                  <li>Each document is read on its own, often by different people.</li>
                  <li>The same field is compared by eye, across files and formats.</li>
                  <li>Nobody records which value was right, or why.</li>
                </ul>
              </div>
              <div className="lp-vs-col good">
                <h3>Checked together in LogiSEAL</h3>
                <ul>
                  <li>Every document is read into one shipment record.</li>
                  <li>Each field is compared across all of them, with the differences listed first.</li>
                  <li>Every correction and approval is kept in the history.</li>
                </ul>
              </div>
            </div>
          </div>
        </section>

        <section id="how" className="lp-sec lp-dark" aria-labelledby="how-h">
          <div className="lp-wrap">
            <p className="lp-num">02 · How it works</p>
            <h2 id="how-h">From a pile of documents to approved data</h2>
            <ol className="lp-route">
              {STEPS.map(([h, t, href], i) => (
                <li key={h}><span className="lp-stop" aria-hidden="true">{i + 1}</span><h3>{h}</h3><p>{t}</p><a href={href}>{i === 3 ? "Official sources" : i < 2 ? "Start a shipment" : "How we check"} <span aria-hidden="true">→</span></a></li>
              ))}
            </ol>
            <p className="lp-caveat">Rules make the decisions and every one can be explained. A person approves the data; the software never does. Nothing is filed or sent from LogiSEAL: the hand-off files are for your own filing system or customs broker.</p>
          </div>
        </section>

        <section id="caps" className="lp-sec" aria-labelledby="caps-h">
          <div className="lp-wrap">
            <p className="lp-num">03 · Capabilities</p>
            <h2 id="caps-h">What the workspace does today</h2>
            <ul className="lp-manifest">
              {CAPS.map(([n, h, t, href]) => (
                <li key={n}><span className="n">{n}</span><a href={href}><b>{h}</b></a><span className="t">{t}</span></li>
              ))}
            </ul>
          </div>
        </section>

        <section id="seal" className="lp-sec lp-paper" aria-labelledby="seal-h">
          <div className="lp-wrap">
            <p className="lp-num">04 · The seal</p>
            <h2 id="seal-h">What "sealed" means</h2>
            <p className="lp-lead">The seal shows the approval state of a shipment's data. It is not customs clearance. These three pictures explain the states; the live state of any shipment is shown only in the workspace.</p>
            <ol className="lp-seals">
              {SEALS.map(([st, h, t]) => (
                <li key={st} className={st}><Seal state={st} size={124} /><h3>{h}</h3><p>{t}</p></li>
              ))}
            </ol>
          </div>
        </section>

        <section className="lp-sec" aria-labelledby="bounds-h">
          <div className="lp-wrap lp-bounds">
            <div>
              <p className="lp-num">05 · Boundaries</p>
              <h2 id="bounds-h">What LogiSEAL is, and is not</h2>
            </div>
            <ul>
              <li><b>It prepares and checks.</b> It supports shipment preparation and document review. It is not customs clearance and does not file anything.</li>
              <li><b>Regulatory information is cited, not certified.</b> Items not checked against their official source are marked not verified. Confirm with your customs broker before relying on them.</li>
              <li><b>Incentive figures are indicative.</b> A rate is used only when it is verified on its official page, and rupee figures use the newest customs export rate on ICEGATE, which can change before you file.</li>
              <li><b>Approval names are typed, not signed in.</b> The approver's name and role are recorded as entered.</li>
            </ul>
          </div>
        </section>

        <section className="lp-final">
          <div className="lp-wrap lp-final-in">
            <h2>Make the document set consistent before the shipment moves.</h2>
            <a className="btn primary lp-big" href="#/">Open workspace</a>
          </div>
        </section>
      </main>

      <footer className="lp-foot">
        <div className="lp-wrap lp-foot-in">
          <span><b>LogiSEAL</b>: export document review and shipment preparation. Team Regnum Carya, LogiTHON 3.0.</span>
          <nav aria-label="Footer"><a href="#/how">How we check</a><a href="#/sources">Official sources</a><a href="#/">Open workspace</a></nav>
        </div>
      </footer>
    </div>
  );
}
