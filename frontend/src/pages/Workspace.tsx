import { useCallback, useEffect, useRef, useState } from "react";
import { api, num } from "../api";
import type { Shipment, StepKey } from "../api";
import { go } from "../App";
import { Badge, Gauge, Panel, Skeleton } from "../ui";
import { Seal } from "../illustrations";
import { readinessWord, stakeText } from "../text";
import { Documents } from "./shipment/Documents";
import { Audit } from "./shipment/Audit";
import { StepDetails } from "./shipment/StepDetails";
import { StepHs } from "./shipment/StepHs";
import { StepRequirements } from "./shipment/StepRequirements";
import { StepCheck } from "./shipment/StepCheck";
import { StepApprove } from "./shipment/StepApprove";
import { currentStep, hasDocType, missingFields, nextAction, openFindings, STEPS, stepDone, toStep, unconfirmedLines } from "./shipment/steps";

const hashParams = () => new URLSearchParams(window.location.hash.split("?")[1] ?? "");

export default function Workspace({ id }: { id: number }) {
  const [s, setS] = useState<Shipment | null>(null);
  const [pick, setPick] = useState<StepKey | null>(() => toStep(hashParams().get("step")) ?? toStep(hashParams().get("tab")));
  const [history, setHistory] = useState(() => hashParams().get("tab") === "audit");
  const [err, setErr] = useState("");
  const [toast, setToast] = useState("");

  const load = useCallback(() => api.shipment(id).then((x) => {
    setS(x); setErr("");
    // When embedded in another page, tell the host page what happened.
    if (window.parent !== window) {
      window.parent.postMessage({ type: x.approval?.status === "approved" ? "logiseal:approved" : "logiseal:analysed", shipmentId: x.id,
        reference: x.reference, readiness: x.readiness_score, openIssues: x.discrepancies.filter((d) => d.status === "open").length }, "*");
    }
  }).catch((e) => setErr(`Could not load this shipment: ${e.message}. Check the server is running, then reload the page.`)), [id]);
  useEffect(() => { load(); }, [load]);
  // A link to another step of the shipment that is already open.
  useEffect(() => {
    const on = () => {
      if (!window.location.hash.startsWith(`#/shipments/${id}`)) return;
      setPick(toStep(hashParams().get("step")) ?? toStep(hashParams().get("tab"))); setHistory(hashParams().get("tab") === "audit");
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, [id]);
  useEffect(() => { if (toast) { const t = setTimeout(() => setToast(""), 4200); return () => clearTimeout(t); } }, [toast]);
  // Keep the toast mounted briefly so it can fade out.
  const [shownToast, setShownToast] = useState("");
  const [leaving, setLeaving] = useState(false);
  useEffect(() => {
    if (toast) { setShownToast(toast); setLeaving(false); return; }
    setLeaving(true);
    const t = setTimeout(() => { setShownToast(""); setLeaving(false); }, 260);
    return () => clearTimeout(t);
  }, [toast]);
  // Remember which steps just turned done so their check mark can pop once.
  const prevDone = useRef<{ id: number; keys: Set<string> } | null>(null);
  const [popped, setPopped] = useState<string[]>([]);
  useEffect(() => {
    if (!s) return;
    const keys = new Set(STEPS.filter((x) => stepDone(s, x.key)).map((x) => x.key as string));
    const prev = prevDone.current;
    if (prev && prev.id === s.id) {
      const fresh = [...keys].filter((k) => !prev.keys.has(k));
      setPopped((p) => [...p.filter((k) => keys.has(k)), ...fresh]);
    } else setPopped([]);
    prevDone.current = { id: s.id, keys };
  }, [s]);

  if (err && !s) return <div className="error" role="alert">{err}</div>;
  if (!s) return <Skeleton label="Loading shipment…" rows={6} />;

  const serverStep = currentStep(s);
  const step: StepKey = pick ?? serverStep;
  const idx = STEPS.findIndex((x) => x.key === step);
  const goStep = (k: StepKey) => {
    setPick(k); setHistory(false);
    history_replace(id, k);
    window.scrollTo({ top: 0 });
  };

  const open = openFindings(s);
  const critical = open.filter((d) => d.severity === "critical").length, warnings = open.length - critical;
  const approval = s.approval ?? { status: "not_approved" as const, blockers: [] };
  const approved = approval.status === "approved";
  const g = s.golden_record;

  // What stops the user moving on from the current step. "hard" disables Continue.
  const blocker = ((): { hard: boolean; text: string } | null => {
    if (step === "details") { const m = missingFields(s).length; return m ? { hard: false, text: `${m} detail${m === 1 ? " is" : "s are"} still missing. You can continue and fill them in later.` } : null; }
    if (step === "hs") return !s.confirmed_hs ? { hard: true, text: "Confirm an HS code to continue. The requirements depend on it." }
      : unconfirmedLines(s).length ? { hard: true, text: "Confirm the HS code for each goods line. One line's code is never copied to another." } : null;
    if (step === "requirements") { const p = (s.analysis?.readiness_detail?.pending_actions ?? []).length; return p ? { hard: false, text: `${p} requirement${p === 1 ? " is" : "s are"} still marked as action needed.` } : null; }
    if (step === "documents") {
      if (!s.documents.length) return { hard: true, text: "Upload at least one document to continue." };
      const miss = [!hasDocType(s, "commercial_invoice") && "commercial invoice", !hasDocType(s, "packing_list") && "packing list"].filter(Boolean);
      return miss.length ? { hard: false, text: `Not uploaded yet: ${miss.join(", ")}.` } : null;
    }
    if (step === "check") return critical ? { hard: false, text: `${critical} critical difference${critical === 1 ? "" : "s"} still open. Approval is not possible until they are resolved.` } : null;
    return null;
  })();

  return (
    <>
      {err && <div className="error" role="alert">{err}</div>}
      <Panel className="ws-head">
        <div className="ws-id">
          <div className="row" style={{ flexWrap: "wrap" }}>
            <button className="btn ghost sm" onClick={() => go("/shipments")}>← Shipments</button>
            <span className={`sealchip ${approval.status}`}><Seal state={approval.status} size={26} />
              {approved ? `Approved by ${approval.by ?? "—"}` : approval.status === "superseded" ? "Approval superseded, data changed" : "Not approved"}
            </span>
            <button className="link" onClick={() => setHistory(!history)}>{history ? "Back to the steps" : "History"}</button>
          </div>
          <h1>{s.title || s.product || "Export shipment"}</h1>
          <div className="manifest">
            <span>Shipment ref <b className="mono">{s.reference}</b></span>
            <span>Inward PO no. <b className="mono">{g.purchase_order_doc_no || "—"}</b></span>
            <span>Invoice no. <b className="mono">{g.commercial_invoice_doc_no || "—"}</b></span>
            <span>Exporter <b>{s.exporter || "—"}</b></span>
            <span>Buyer <b>{s.buyer || "—"}</b></span>
            <span>Destination <b>{s.destination_country || "—"}</b></span>
            <span>Incoterm <b>{g.incoterm || s.intake?.fields?.incoterm || "—"}</b></span>
            {g.totals?.amount != null && <span>Value <b>{g.currency} {num(g.totals.amount)}</b></span>}
            {s.at_stake && s.at_stake.amount !== 0 && <span className="stake">At stake <b>{stakeText(s.at_stake)}</b> Difference between the invoice total and the agreed total.</span>}
          </div>
        </div>
        <aside className="ws-rail" aria-label="Shipment status">
          <div className="gauge">
            <Gauge value={s.readiness_score} size={72} />
            <div>
              <div className="lbl">Readiness {Math.round(s.readiness_score)} out of 100</div>
              <div className="word">{readinessWord(s.readiness_score, s.discrepancies.some((d) => d.severity === "critical" && (d.status === "open" || d.status === "review")))}</div>
              <div className="row" style={{ flexWrap: "wrap", gap: 6, marginTop: 4 }}>
                <Badge tone={critical ? "critical" : "neutral"}>{critical} critical open</Badge>
                <Badge tone={warnings ? "warning" : "neutral"}>{warnings} warning{warnings === 1 ? "" : "s"} open</Badge>
              </div>
            </div>
          </div>
          <div className="lbl">Readiness is a preparation score, not customs clearance.</div>
          <div className="next">
            <div><span className="lbl">Next action</span><div className="do">{nextAction(s)}</div></div>
            {serverStep !== step || history ? <button className="btn primary" onClick={() => goStep(serverStep)}>Go to {STEPS.find((x) => x.key === serverStep)?.label}</button> : <span className="lbl">You are on this step.</span>}
          </div>
        </aside>
      </Panel>

      <div>
          <nav aria-label="Shipment steps">
            <ol className="steps">
              {STEPS.map((x, i) => {
                const done = stepDone(s, x.key), cur = !history && x.key === step;
                const pend = (s.analysis?.readiness_detail?.pending_actions ?? []).length;
                const open = x.key === "requirements" && !done && !!s.confirmed_hs && pend > 0 ? `${pend} action${pend === 1 ? "" : "s"} open` : null;
                const word = cur ? (done ? "Current, done" : open ?? "Current") : done ? "Done" : open ?? "To do";
                return (
                  <li key={x.key} className={`${cur ? "cur" : ""} ${done ? "done" : ""}`}>
                    <button onClick={() => goStep(x.key)} aria-current={cur ? "step" : undefined}>
                      <span className={`n${popped.includes(x.key) ? " pop" : ""}`}>{done ? "✓" : i + 1}</span>
                      <span className="t"><b>{x.label}</b><span>{word}</span></span>
                    </button>
                  </li>
                );
              })}
            </ol>
          </nav>

          <Panel className="step-body">
            <div className="panel-body">
              {history ? <Audit s={s} /> : (
                <>
                  <h2 className="step-title">Step {idx + 1} of {STEPS.length}: {STEPS[idx].label}</h2>
                  {step === "details" && <StepDetails s={s} onChange={setS} onToast={setToast} />}
                  {step === "hs" && <StepHs s={s} onChange={setS} onToast={setToast} />}
                  {step === "requirements" && <StepRequirements s={s} onChange={setS} onToast={setToast} goStep={goStep} />}
                  {step === "documents" && <Documents s={s} reload={load} onToast={setToast} />}
                  {step === "check" && <StepCheck s={s} reload={load} onToast={setToast} setErr={setErr} />}
                  {step === "approve" && <StepApprove s={s} onChange={setS} onToast={setToast} />}
                </>
              )}
            </div>
            {!history && (
              <footer className="step-foot">
                <button className="btn" disabled={idx === 0} onClick={() => goStep(STEPS[idx - 1].key)}>Back{idx > 0 ? `: ${STEPS[idx - 1].label}` : ""}</button>
                {blocker && <span className={blocker.hard ? "warn-text" : "muted"} role="status">{blocker.text}</span>}
                <span className="spacer" />
                {idx < STEPS.length - 1 && <button className="btn primary" disabled={blocker?.hard} onClick={() => goStep(STEPS[idx + 1].key)}>Continue to {STEPS[idx + 1].label}</button>}
              </footer>
            )}
          </Panel>
      </div>
      {shownToast && <div className={`toast${leaving ? " out" : ""}`} role="status">{shownToast}</div>}
    </>
  );
}

function history_replace(id: number, k: StepKey) {
  window.history.replaceState(null, "", `#/shipments/${id}?step=${k}`);
}
