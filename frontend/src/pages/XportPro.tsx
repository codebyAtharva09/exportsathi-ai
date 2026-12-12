import { useEffect, useState } from "react";
import { api, inr } from "../api";
import type { XpOrder, XpStatus } from "../api";
import { Badge, Heading, Icon, Panel } from "../ui";

const FLOW = [
  ["XportPRO", "Exporter creates an export order and attaches PO, invoice, packing list, shipping instructions"],
  ["Webhook → ExportSathi", "Documents arrive at /api/integrations/xportpro/webhook (file URLs or base64, HMAC-signed)"],
  ["ExportSathi AI", "Read · classify · extract · cross-check · suggest fixes · compliance · incentives"],
  ["Callback → XportPRO", "Verified data, open issues, compliance actions and ₹ estimate attached to the order"],
  ["Embedded assistant", "XportPRO shows the ExportSathi workspace inline (?embed=1) and listens for events"],
];

export default function XportPro() {
  const [st, setSt] = useState<XpStatus | null>(null);
  const [orders, setOrders] = useState<XpOrder[]>([]);
  useEffect(() => { api.xpStatus().then(setSt); api.xpOrders().then(setOrders).catch(() => undefined); }, []);
  const embed = `<iframe src="${window.location.origin}/#/shipments/{shipmentId}?embed=1" width="100%" height="900"></iframe>
<script>
  window.addEventListener("message", (e) => {
    if (e.data?.type === "exportsathi:verified") { /* unlock "Generate Shipping Bill" in XportPRO */ }
  });
</script>`;
  return (
    <>
      <div className="page-head">
        <div><h1>XportPRO Connector</h1><p>ExportSathi runs as the document assistant inside XportPRO. XportPRO sends documents; ExportSathi returns verified data and corrections.</p></div>
        <div className="actions">{st && <Badge tone={st.configured ? "ok" : "warning"}>{st.mode === "sandbox" ? "Sandbox mode" : st.mode === "live" ? "Live" : "Off"}</Badge>}</div>
      </div>
      <div className="grid g2">
        <Panel>
          <Heading title="How it plugs in" />
          <div className="panel-body pipeline" style={{ gap: 8 }}>
            {FLOW.map(([t, d], i) => (
              <div key={t} className="row" style={{ alignItems: "flex-start", padding: "8px 10px", border: "1px solid var(--line)", borderRadius: 10, background: i === 2 ? "var(--blue-bg)" : "#fff" }}>
                <span className="badge badge-blue" style={{ minWidth: 26, justifyContent: "center" }}>{i + 1}</span>
                <div><b>{t}</b><div className="faint">{d}</div></div>
              </div>
            ))}
          </div>
        </Panel>
        <Panel>
          <Heading title="Connection" sub="Configure in backend .env: XPORTPRO_MODE, XPORTPRO_BASE_URL, XPORTPRO_API_KEY, XPORTPRO_WEBHOOK_SECRET" />
          <div className="panel-body">
            {st && <dl className="kv">
              <dt>Mode</dt><dd>{st.mode}{st.mode === "sandbox" && <span className="faint"> · built-in XportPRO stand-in so the full loop works offline</span>}</dd>
              <dt>Sends results to</dt><dd className="mono">{st.target ?? "—"}</dd>
              <dt>Webhook (XportPRO → us)</dt><dd className="mono">{st.webhook_url}</dd>
              <dt>Signed webhooks</dt><dd>{st.signed_webhooks ? "HMAC-SHA256 enabled" : "not configured (development)"}</dd>
              <dt>Payload schema</dt><dd className="mono">{st.schema}</dd>
            </dl>}
            <h3 style={{ fontSize: 13.5, margin: "16px 0 8px" }}>Embed snippet for XportPRO screens</h3>
            <pre className="srcbox mono">{embed}</pre>
          </div>
        </Panel>
      </div>
      <div style={{ height: 16 }} />
      <Panel>
        <Heading title="Export orders on the XportPRO side" sub="What XportPRO has received from ExportSathi (sandbox view)"
          right={<button className="btn sm" onClick={() => api.xpOrders().then(setOrders)}><Icon name="clock" size={14} />Refresh</button>} />
        {orders.length === 0 ? <div className="empty">Nothing synced yet. Open a shipment → Generate &amp; file → Send to XportPRO.</div> : (
          <table className="t">
            <thead><tr><th>Export order</th><th>Buyer</th><th className="num">Invoice value</th><th className="num">Readiness</th><th className="num">Open issues</th><th className="num">Incentives</th><th>Review status</th><th>Received</th></tr></thead>
            <tbody>{orders.map((o) => (
              <tr key={o.export_order_ref}><td className="mono">{o.export_order_ref}</td><td>{o.buyer}</td><td className="num">{o.currency} {o.invoice_value?.toLocaleString()}</td>
                <td className="num"><b>{Math.round(o.readiness)}</b></td><td className="num">{o.open_issues}</td><td className="num">{inr(o.incentives_inr)}</td>
                <td><Badge tone={o.status === "verified" ? "ok" : "review"}>{o.status}</Badge></td><td className="faint">{new Date(o.received_at).toLocaleString()}</td></tr>))}</tbody>
          </table>
        )}
      </Panel>
    </>
  );
}
