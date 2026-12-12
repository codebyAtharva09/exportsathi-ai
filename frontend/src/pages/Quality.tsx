import { useEffect, useState } from "react";
import { api } from "../api";
import { prettyDates } from "../text";
import { Heading, Panel, Spinner } from "../ui";

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => !!v && typeof v === "object" && !Array.isArray(v);
const scalar = (v: unknown) => v == null || ["string", "number", "boolean"].includes(typeof v);
const label = (k: string) => k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
const show = (v: unknown) => (v == null || v === "" ? "—" : typeof v === "number" ? (Number.isInteger(v) ? String(v) : v.toFixed(2)) : typeof v === "boolean" ? (v ? "yes" : "no") : prettyDates(String(v)));

/** Rows of a table: an array of objects, or an object whose values are objects (keyed by format). */
function rowsOf(v: unknown): Obj[] | null {
  if (Array.isArray(v) && v.length && v.every(isObj)) return v as Obj[];
  if (isObj(v)) { const es = Object.entries(v); if (es.length && es.every(([, x]) => isObj(x))) return es.map(([k, x]) => ({ format: k, ...(x as Obj) })); }
  return null;
}

function Table({ rows }: { rows: Obj[] }) {
  const cols = [...new Set(rows.flatMap((r) => Object.keys(r).filter((k) => scalar(r[k]))))];
  return (
    <div style={{ overflowX: "auto" }}>
      <table className="t">
        <thead><tr>{cols.map((c) => <th key={c} className={typeof rows[0][c] === "number" ? "num" : ""}>{label(c)}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c} className={typeof r[c] === "number" ? "num" : ""}>{show(r[c])}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

export default function Quality() {
  const [q, setQ] = useState<Obj | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.quality().then(setQ).catch((e) => setErr(`The accuracy results could not be loaded: ${e.message}. They appear once the accuracy check has been run on the server.`)); }, []);

  const facts = q ? Object.entries(q).filter(([, v]) => scalar(v)) : [];
  const tables = q ? Object.entries(q).filter(([k, v]) => !scalar(v) && rowsOf(v) && !/fail/i.test(k)) : [];
  const failKey = q ? Object.keys(q).find((k) => /fail/i.test(k)) : undefined;
  const fails = failKey ? (q![failKey] as unknown) : null;
  const failList: unknown[] = Array.isArray(fails) ? fails : isObj(fails) ? Object.entries(fails).flatMap(([k, v]) => (Array.isArray(v) ? v.map((x) => `${k}: ${typeof x === "string" ? x : JSON.stringify(x)}`) : [`${k}: ${show(v)}`])) : [];

  return (
    <>
      <div className="page-head"><div><h1>Accuracy</h1><p>How well documents are read and how often planted errors are caught, measured on test documents.</p></div>
        <div className="actions"><a className="btn" href="#/sources">Back to official sources</a></div></div>
      <div className="warnbox">The test documents are synthetic, made up for this check. Results on real exporter documents will differ, so treat these figures as a guide and not as a guarantee.</div>
      {err && <div className="error" role="alert">{err}</div>}
      {!q && !err && <div className="empty"><Spinner dark /> Loading results…</div>}
      {q && facts.length > 0 && (
        <Panel><Heading title="Summary" /><dl className="kv panel-body">{facts.map(([k, v]) => <div key={k} style={{ display: "contents" }}><dt>{label(k)}</dt><dd>{show(v)}</dd></div>)}</dl></Panel>
      )}
      {tables.map(([k, v]) => <Panel key={k}><Heading title={label(k)} /><Table rows={rowsOf(v)!} /></Panel>)}
      {q && (
        <Panel>
          <Heading title={`Failures (${failList.length})`} sub="Every miss and false alarm from the latest run, not hidden" />
          {failList.length === 0 ? <div className="empty">No failures were reported in the latest run.</div> : (
            <ul className="lines">{failList.map((f, i) => <li key={i}>{typeof f === "string" ? f : isObj(f) ? Object.entries(f).map(([k, x]) => `${label(k)}: ${show(x)}`).join(" · ") : String(f)}</li>)}</ul>
          )}
        </Panel>
      )}
    </>
  );
}
