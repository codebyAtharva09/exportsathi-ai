import { Fragment, useEffect, useState } from "react";
import { api, fmtDate, inr } from "../api";
import type { RadarEvent } from "../api";
import { prettyDates } from "../text";
import { Badge, Cites, Heading, Panel, Spinner } from "../ui";
import DgftWatch from "./DgftWatch";
import FxWatch from "./FxWatch";

export default function Radar() {
  const [events, setEvents] = useState<RadarEvent[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.radar().then((r) => setEvents(r.events)).catch((e) => setErr(e.message)); }, []);

  return (
    <>
      <div className="page-head"><div><h1>Regulatory updates</h1><p>Changes in tariff lines, export policy and scheme validity, matched against your shipments. Each row cites the official document.</p></div></div>
      {err && <div className="error">{err}</div>}
      <div style={{ marginBottom: 16 }}><FxWatch /></div>
      <div style={{ marginBottom: 16 }}><DgftWatch /></div>
      <Panel className="zone">
        <Heading title={`Changes already applied (${events?.length ?? 0})`} sub="Stored here: read by a person from the official documents and used in the checks." />
        {!events ? <div className="empty">{err ? "Not loaded." : <Spinner dark />}</div> : events.length === 0 ? <div className="empty">No changes recorded in the loaded official documents.</div> : (
          <div style={{ overflowX: "auto" }}><table className="t">
            <thead><tr><th>Effective</th><th>Type</th><th>What changed</th><th>Chapters</th><th className="num">Shipments affected</th><th className="num">Impact (₹)</th></tr></thead>
            <tbody>
              {events.map((ev) => {
                const k = String(ev.id);
                const impact = ev.affected.reduce((a, x) => a + (x.impact_inr ?? 0), 0);
                const anyImpact = ev.affected.some((x) => x.impact_inr != null);
                const isOpen = open === k;
                return (
                  <Fragment key={k}>
                    <tr>
                      <td><span className="when">{fmtDate(ev.effective)}</span></td>
                      <td>{ev.kind}</td>
                      <td>
                        <button className="link" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : k)}>{prettyDates(ev.title)}</button>
                        <div className="faint">{prettyDates(ev.summary)}</div>
                      </td>
                      <td>{ev.chapters.join(", ") || "—"}</td>
                      <td className="num">{ev.affected.length ? <span className="hit">{ev.affected.length}</span> : 0}</td>
                      <td className="num">{anyImpact ? inr(impact) : "—"}</td>
                    </tr>
                    {isOpen && (
                      <tr className="sub"><td colSpan={6}>
                        {ev.citation ? <div style={{ marginBottom: 6 }}>Source <Cites cites={[ev.citation]} /></div> : <div className="faint" style={{ marginBottom: 6 }}>No citation attached to this change.</div>}
                        {ev.affected.length === 0 ? <div className="faint">No shipment in the register is affected.</div> : (
                          <table className="t">
                            <thead><tr><th>Shipment</th><th>Title</th><th>Why affected</th><th className="num">Impact (₹)</th></tr></thead>
                            <tbody>{ev.affected.map((a) => (
                              <tr key={a.id}><td><a href={`#/shipments/${a.id}`} className="mono">{a.reference}</a></td><td>{a.title}</td><td>{prettyDates(a.reason)}</td>
                                <td className="num">{a.impact_inr != null ? inr(a.impact_inr) : "—"}</td></tr>
                            ))}</tbody>
                          </table>
                        )}
                      </td></tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table></div>
        )}
      </Panel>
      <p className="note"><Badge>note</Badge> Impact is shown only where the contract value can be tied to a verified RoDTEP estimate; otherwise it is left blank, not guessed.</p>
    </>
  );
}
