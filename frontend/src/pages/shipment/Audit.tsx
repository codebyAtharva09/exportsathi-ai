import { useEffect, useState } from "react";
import { api } from "../../api";
import type { Shipment } from "../../api";
import { Heading, Panel } from "../../ui";
import { fmtDateTime } from "../../text";

/* ------------------------------------------------------------------ Audit & similar */
export function Audit({ s }: { s: Shipment }) {
  const [rows, setRows] = useState<{ action: string; detail: Record<string, unknown>; at: string }[]>([]);
  const [sim, setSim] = useState<{ id: number; reference: string; title: string; reasons: string[] }[]>([]);
  useEffect(() => { api.audit(s.id).then(setRows); api.similar(s.id).then(setSim); }, [s.id, s.updated_at]);
  return (
    <div className="grid" style={{ gridTemplateColumns: "minmax(0, 2fr) minmax(0, 1fr)" }}>
      <Panel>
        <Heading title="Audit trail" sub="Every read, check, fix and generated document, in order" />
        <ul className="timeline panel-body">
          {rows.map((r, i) => (
            <li key={i}><span className="faint">{fmtDateTime(r.at)}</span>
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

