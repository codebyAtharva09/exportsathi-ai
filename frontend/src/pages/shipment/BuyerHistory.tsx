import { useEffect, useState } from "react";
import { api } from "../../api";
import type { BuyerHistory as History, Shipment } from "../../api";
import { Badge, Heading, Panel } from "../../ui";
import { fmtDateTime } from "../../text";

/** What approved earlier shipments to the same buyer used, next to this one. Shown for reference; it changes nothing. */
export function BuyerHistory({ s, alertOnly }: { s: Shipment; alertOnly?: boolean }) {
  const [h, setH] = useState<History | null>(null);
  useEffect(() => { let live = true; api.history(s.id).then((x) => { if (live) setH(x); }).catch(() => { if (live) setH(null); }); return () => { live = false; }; }, [s.id, s.updated_at]);
  if (!h || h.earlier === 0) return null;
  const alerts = h.rows.filter((r) => r.alert);
  if (alertOnly) return alerts.length === 0 ? null : (
    <div className="error" role="alert">{alerts.map((r) => <div key={r.label}><b>{r.label} changed:</b> {r.now}, but {r.before} on the last approved shipment ({r.reference}). {r.note}</div>)}</div>
  );
  const diff = h.rows.filter((r) => !r.same).length;
  return (
    <Panel>
      <Heading title="Compared with earlier shipments to this buyer"
        sub={h.approved === 0 ? `${h.earlier} earlier shipment(s), none approved yet. Only approved shipments are used as a reference.`
          : `${h.approved} approved shipment(s) to ${h.buyer}. ${diff === 0 ? "Nothing differs." : `${diff} value(s) differ.`} For reference only: a new price or term can be a new deal.`} />
      {h.rows.length > 0 && <div style={{ overflowX: "auto" }}><table className="t">
        <thead><tr><th>Value</th><th>This shipment</th><th>Last approved</th><th>From</th><th>Result</th></tr></thead>
        <tbody>{h.rows.map((r) => (
          <tr key={r.label}>
            <td><b>{r.label}</b></td><td>{r.now}</td><td>{r.before}</td>
            <td><a href={`#/shipments/${r.shipment_id}`} className="mono">{r.reference}</a><div className="faint">{fmtDateTime(r.approved_at)}</div></td>
            <td><Badge tone={r.same ? "green" : r.alert ? "critical" : "warning"}>{r.same ? "same" : r.alert ? "changed: confirm" : "different"}</Badge>{!r.same && r.note && <div className="muted">{r.note}</div>}</td>
          </tr>))}</tbody>
      </table></div>}
      {h.mistakes.length > 0 && <div className="panel-body"><b>Corrected before with this buyer:</b> {h.mistakes.map((m) => `${m.label} (${m.shipments} shipment${m.shipments === 1 ? "" : "s"})`).join(", ")}</div>}
    </Panel>
  );
}
