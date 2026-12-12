import { useEffect, useState } from "react";
import { api, fmtDate } from "../api";
import type { FxRates } from "../api";
import { Badge, Heading, Icon, Panel, Spinner } from "../ui";
import { fmtDateTime } from "../text";

/** Customs exchange rates read from ICEGATE. Also read in the background when the app starts and every few hours. */
export default function FxWatch() {
  const [f, setF] = useState<FxRates | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [all, setAll] = useState(false);
  useEffect(() => { api.fxLast().then(setF).catch(() => undefined); }, []);
  const check = async () => {
    setBusy(true); setErr("");
    try { setF(await api.fxCheck()); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const rows = all ? f?.rates ?? [] : (f?.rates ?? []).slice(0, 4);
  return (
    <Panel className="zone live">
      <Heading title="Live check: customs exchange rates" sub="Reads the newest exchange rate notification on ICEGATE. Rupee figures use the export rate; a shipment already approved keeps the rate it was approved with."
        right={<button className="btn primary" onClick={check} disabled={busy}>{busy ? <Spinner /> : <Icon name="clock" size={14} />}{busy ? "Reading ICEGATE" : "Check ICEGATE now"}</button>} />
      <div aria-live="polite">
        {err && <div className="error" style={{ margin: 12 }}>The check did not run: {err}</div>}
        {f?.error && <div className="warnbox" style={{ margin: 12 }}>{f.error} Still using notification {f.number}.</div>}
        {f && <>
          <div className="panel-body" style={{ paddingBottom: 8 }}>
            In use: <a href={f.source} target="_blank" rel="noreferrer">notification {f.number}</a>, effective {fmtDate(f.effective)}.{" "}
            {f.checked_at ? `Checked ${fmtDateTime(f.checked_at)}.` : "Stored copy; not checked live on this computer yet."}{" "}
            {f.changed && <Badge tone="green">updated from {f.changed.from}</Badge>}{f.shipments_updated > 0 && ` ${f.shipments_updated} shipment(s) worked out again.`}
          </div>
          <div style={{ overflowX: "auto" }}><table className="t">
            <thead><tr><th>Currency</th><th className="num">Export (₹)</th><th className="num">Import (₹)</th></tr></thead>
            <tbody>{rows.map((r) => <tr key={r.currency}><td><b>{r.currency}</b></td><td className="num">{r.export}</td><td className="num">{r.import}</td></tr>)}</tbody>
          </table></div>
          <div className="panel-body row" style={{ gap: 12, flexWrap: "wrap" }}>
            <button className="btn sm" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${f.rates.length}`}</button>
            <span className="faint">₹ per one unit. The Shipping Bill uses the rate in force on the day it is filed.</span>
          </div>
        </>}
      </div>
    </Panel>
  );
}
