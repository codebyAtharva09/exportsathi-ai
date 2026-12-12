import { useEffect, useState } from "react";
import { api } from "../api";
import type { DgftWatch as Watch } from "../api";
import { fmtDate } from "../api";
import { Badge, Heading, Icon, Panel, Spinner } from "../ui";

const SHORT = 6;
const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

/** Live check of DGFT's public notification list. It warns only; nothing in the rules changes from here. */
export default function DgftWatch() {
  const [w, setW] = useState<Watch | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [all, setAll] = useState(false);
  useEffect(() => { api.dgftLast().then(setW).catch(() => undefined); }, []);
  const check = async () => {
    setBusy(true); setErr("");
    try { setW(await api.dgftCheck()); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  // Shipments that may be affected first, then the newest; import-only notices do not concern exports.
  const rows = (w?.notifications ?? []).filter((n) => n.topic !== "Import only")
    .sort((a, b) => Number(b.shipments.length > 0) - Number(a.shipments.length > 0));
  const imports = (w?.notifications.length ?? 0) - rows.length;
  const newest = w?.notifications[0];
  const hit = rows.filter((n) => n.shipments.length).length;
  return (
    <Panel className="zone live">
      <Heading title="Live check: DGFT notifications" sub="Reads the list on dgft.gov.in and compares it with the documents stored here. It only warns: a person reads the notification before any rule changes."
        right={<button className="btn primary" onClick={check} disabled={busy}>{busy ? <Spinner /> : <Icon name="clock" size={14} />}{busy ? "Reading dgft.gov.in" : "Check DGFT now"}</button>} />
      <div aria-live="polite">
        {err && <div className="error" style={{ margin: 12 }}>The check did not run: {err}</div>}
        {w?.error && <div className="warnbox" style={{ margin: 12 }}>{w.error} {w.checked_at ? `Showing the last check, ${when(w.checked_at)}.` : "There is no earlier check to show."}</div>}
        {!w?.checked_at ? !w?.error && <div className="idle">Not checked on this computer yet. Press "Check DGFT now".</div> : (
          <>
            <div className="panel-body" style={{ paddingBottom: 8 }}>
              Checked {when(w.checked_at)}.{newest && <> Newest on DGFT's list: {newest.number}, {fmtDate(newest.date)}.</>}{" "}<b>{w.not_reviewed} notifications from the last 12 months are not in our stored sources.</b>{" "}
              {hit ? `${hit} may affect your shipments.` : "None of them names an HS code or chapter used in your shipments."}
              {" "}<span className="faint">{imports} import-only notices are left out.</span>
            </div>
            <div style={{ overflowX: "auto" }}>
              <table className="t">
                <thead><tr><th>Date</th><th>Number</th><th>Subject</th><th>Type</th><th>Status</th><th>May affect</th></tr></thead>
                <tbody>{(all ? rows : rows.slice(0, SHORT)).map((n) => (
                  <tr key={n.number}>
                    <td><span className="when">{fmtDate(n.date)}</span></td><td className="mono" style={{ whiteSpace: "nowrap" }}>{n.number}</td>
                    <td>{n.url ? <a href={n.url} target="_blank" rel="noreferrer">{n.title}</a> : n.title}</td>
                    <td>{n.topic}</td>
                    <td>{n.reviewed ? <Badge tone="green">In our sources</Badge> : <Badge tone="warning">Not reviewed</Badge>}</td>
                    <td>{n.shipments.length ? n.shipments.slice(0, 4).map((s) => <div key={s.id}><a className="mono" href={`#/shipments/${s.id}`}>{s.reference}</a><div className="faint">{s.reason}</div></div>) : <span className="faint">{n.reviewed ? "—" : "No match in the subject"}</span>}
                      {n.shipments.length > 4 && <div className="faint">and {n.shipments.length - 4} more</div>}</td>
                  </tr>))}</tbody>
              </table>
            </div>
            <div className="panel-body row" style={{ gap: 12, flexWrap: "wrap" }}>
              {rows.length > SHORT && <button className="btn sm" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${rows.length}`}</button>}
              <span className="faint">Matching uses the subject line only, so read the notification to be sure. Covers DGFT, not CBIC or APEDA.</span>
            </div>
          </>
        )}
      </div>
    </Panel>
  );
}
