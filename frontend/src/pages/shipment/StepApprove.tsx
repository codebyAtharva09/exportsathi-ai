import { api } from "../../api";
import type { Shipment } from "../../api";
import { Heading, Icon, Panel } from "../../ui";
import Approval from "../Approval";

export function StepApprove({ s, onChange, onToast }: { s: Shipment; onChange: (x: Shipment) => void; onToast: (m: string) => void }) {
  const rd = s.analysis?.readiness_detail;
  const deducted = (rd?.factors ?? []).reduce((a, x) => a + x.points, 0);
  return (
    <div className="grid">
      <Panel>
        <Heading title={`Readiness ${Math.round(s.readiness_score)} out of 100`} sub="A preparation score, not customs clearance."
          right={<a className="btn sm" href={api.planUrl(s.id)} target="_blank" rel="noreferrer"><Icon name="download" size={14} />Export plan (PDF)</a>} />
        <div className="panel-body grid g2">
          <div>
            <h3 style={{ fontSize: 13.5, marginBottom: 6 }}>What is missing</h3>
            {(rd?.factors ?? []).length === 0 ? <div className="muted">Nothing is deducted.</div> : (
              <table className="t">
                <thead><tr><th>Reason</th><th className="num">Points lost</th><th>How to recover them</th></tr></thead>
                <tbody>{rd!.factors.map((x) => <tr key={x.key}><td>{x.label}</td><td className="num">−{x.points}</td><td>{x.fix}</td></tr>)}</tbody>
              </table>
            )}
            <p className="note">How the score is made up: start from 100 and subtract {deducted} point{deducted === 1 ? "" : "s"} for the items above. {rd?.method}</p>
          </div>
          <div>
            <h3 style={{ fontSize: 13.5, marginBottom: 6 }}>What is done</h3>
            {(rd?.completed_checks ?? []).length === 0 && (rd?.completed_actions ?? []).length === 0 ? <div className="muted">Nothing is complete yet.</div> : (
              <ul className="checks" style={{ columns: 1 }}>
                {[...(rd?.completed_checks ?? []), ...(rd?.completed_actions ?? []).map((a) => `${a} (marked done by you)`)].map((c) => <li key={c}>{c}</li>)}
              </ul>
            )}
            <h3 style={{ fontSize: 13.5, margin: "14px 0 6px" }}>What each action adds</h3>
            {(rd?.what_if ?? []).length === 0 && (rd?.pending_actions ?? []).length === 0 ? <div className="muted">No open actions.</div> : (
              <table className="t">
                <thead><tr><th>Action</th><th className="num">Adds</th><th className="num">Score after</th></tr></thead>
                <tbody>
                  {(rd?.pending_actions ?? []).map((a) => <tr key={a}><td>{a}</td><td className="num">+5</td><td className="num">{Math.min(100, Math.round(s.readiness_score) + 5)}</td></tr>)}
                  {(rd?.what_if ?? []).filter((w) => w.key !== "action").map((w) => <tr key={w.action}><td>{w.action}</td><td className="num">+{w.gain}</td><td className="num">{w.score_after}</td></tr>)}
                </tbody>
              </table>
            )}
          </div>
        </div>
      </Panel>
      <Approval s={s} onChange={onChange} onToast={onToast} />
    </div>
  );
}
