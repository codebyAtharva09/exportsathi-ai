import { useState } from "react";
import { api, DOC_LABEL } from "../../api";
import type { Shipment } from "../../api";
import { Badge, Cites, Heading, Panel, Spinner } from "../../ui";
import { prettyDates } from "../../text";

export function StepHs({ s, onChange, onToast }: { s: Shipment; onChange: (x: Shipment) => void; onToast: (m: string) => void }) {
  const allOmitted = s.discrepancies.filter((d) => d.code === "hs_line_omitted");
  const omittedCodes = new Set(allOmitted.flatMap((d) => Object.entries(d.values ?? {}).filter(([k]) => k !== "replaced_by").map(([, v]) => String(v))));
  const openOmitted = allOmitted.filter((d) => d.status === "open");
  const cands = (s.hs_recommendation?.candidates ?? []).filter((c) => !omittedCodes.has(c.hs_code)).slice(0, 3);
  const [pick, setPick] = useState(s.confirmed_hs || "");
  const [manual, setManual] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const docCodes = [...new Set(s.documents.flatMap((d) => d.fields.hs_codes ?? []))];
  // Several goods lines in one heading: each line gets its own confirmed code, never a copy of another line's.
  const items = s.golden_record?.items ?? [];
  const lineHeads = items.map((i) => (i.hs_code ?? "").slice(0, 4)).filter(Boolean);
  const multi = items.length > 1 && lineHeads.length > 1 && new Set(lineHeads).size < lineHeads.length;
  const hsLines = s.intake?.hs_lines ?? {};
  const unconfirmed = new Set(s.discrepancies.filter((d) => (d.code === "hs_line_unconfirmed" || d.code === "item_hs_confirmed_conflict") && d.status === "open").map((d) => d.item_index));
  const replacements = [...new Set(allOmitted.flatMap((d) => (Array.isArray(d.values?.replaced_by) ? (d.values.replaced_by as string[]) : [])))];
  const lineOptions = [...new Set([...replacements, ...cands.map((c) => c.hs_code), ...(pick ? [pick] : [])])].slice(0, 4);
  const lineCode = (desc: string, idx: number) => hsLines[desc] ?? (Object.keys(hsLines).length === 0 && s.confirmed_hs && !unconfirmed.has(idx) ? s.confirmed_hs : "");

  const confirm = async (code: string, line?: string) => {
    setBusy(true); setErr("");
    try { onChange(await api.confirmHs(s.id, code, line)); onToast(line ? `HS ${code} confirmed for ${line}` : `HS ${code} confirmed`); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  const notice = openOmitted.map((d) => {
    const entries = Object.entries(d.values ?? {}).filter(([k]) => k !== "replaced_by");
    const code = String(entries[0]?.[1] ?? "");
    const date = d.suggestion.citation?.effective_date ?? d.message.match(/w\.e\.f\. (\d{4}-\d{2}-\d{2})/)?.[1];
    const repl = Array.isArray(d.values?.replaced_by) ? (d.values.replaced_by as string[]) : [];
    return (
      <div key={d.id} className="warnbox" style={{ margin: 0 }}>
        <div style={{ fontWeight: 600, fontSize: 14 }}>The code on your documents, {code}, was removed from the tariff{date ? ` on ${prettyDates(date)}` : ""}.</div>
        {d.suggestion.citation && <Cites cites={[d.suggestion.citation]} />}
        <div style={{ margin: "6px 0" }}>Used in: {entries.map(([k]) => DOC_LABEL[k] ?? k.replace(/_/g, " ")).join(", ")}.</div>
        {repl.length > 0 && (
          <div className="form-row">
            <span>Current codes to choose from:</span>
            {repl.map((c) => <button key={c} className="btn success sm" disabled={busy} onClick={() => confirm(c)}>{multi ? `Use ${c} for every line` : s.confirmed_hs === c ? `${c} (confirmed)` : `Confirm ${c}`}</button>)}
          </div>
        )}
      </div>
    );
  });

  const perLine = items.length > 1 && (multi || new Set(lineHeads).size > 1 || unconfirmed.size > 0) && (
    <Panel>
      <Heading title="One code per goods line" sub={multi ? "These lines share a heading but may be different products. Confirm each one." : "These lines are different products. Confirm each one."} />
      <div className="panel-body" style={{ overflowX: "auto" }}>
        <table className="t">
          <caption className="sr">HS code for each goods line</caption>
          <thead><tr><th>Goods line</th><th>Code on the documents</th><th>Confirmed</th><th>Confirm for this line</th></tr></thead>
          <tbody>{items.map((it, idx) => {
            const desc = it.description ?? `Line ${idx + 1}`;
            const done = lineCode(desc, idx);
            return (
              <tr key={desc}>
                <td>{desc}</td>
                <td className="mono">{it.hs_code ?? "-"}{it.hs_code && omittedCodes.has(it.hs_code) && <span className="warn-text"> (no longer valid)</span>}</td>
                <td>{done ? <Badge tone="ok">{done}</Badge> : <Badge tone="warning">not confirmed</Badge>}</td>
                <td><div className="form-row">{[...new Set([...(/^\d{8}$/.test(it.hs_code ?? "") && !omittedCodes.has(it.hs_code!) ? [it.hs_code!] : []), ...lineOptions])].map((c) => (
                  <button key={c} className={`btn sm${done === c ? "" : " success"}`} disabled={busy || done === c} onClick={() => confirm(c, desc)}>{done === c ? `${c} (confirmed)` : `Confirm ${c}`}</button>))}
                </div></td>
              </tr>);
          })}</tbody>
        </table>
        <div className="note" style={{ margin: "8px 0 0" }}>Check each line with your CHA. The tariff can split one product by how it is processed (basmati: parboiled in 1006 30 1x, other in 1006 30 9x), so two lines can need two codes.</div>
      </div>
    </Panel>
  );

  return (
    <div className="grid">
      {notice}
      {perLine}
      <Panel>
        <Heading title="HS code" sub={s.confirmed_hs ? (unconfirmed.size ? "Confirmed for some lines; see the table above" : "Confirmed by you") : "Not confirmed yet"}
          right={s.confirmed_hs ? <span key={s.confirmed_hs} className="pop-in"><Badge tone="ok">{s.confirmed_hs} confirmed</Badge></span> : <Badge tone="warning">not confirmed</Badge>} />
        <div className="panel-body stack">
          {s.hs_recommendation?.question && !s.confirmed_hs && <div className="warnbox" style={{ margin: 0 }}>{s.hs_recommendation.question}</div>}
          {s.hs_recommendation?.memory_removed && !s.confirmed_hs && <div className="warnbox" style={{ margin: 0 }}>{s.hs_recommendation.memory_removed.label}</div>}
          {s.hs_recommendation?.narrow && !s.confirmed_hs && (
            <div className="stack">
              <b>{s.hs_recommendation.narrow.question}</b>
              <div className="form-row">{s.hs_recommendation.narrow.options.filter((o) => cands.some((c) => c.hs_code === o.hs_code)).map((o) => (
                <button key={o.hs_code} className={`btn sm${pick === o.hs_code ? " primary" : ""}`} aria-pressed={pick === o.hs_code} onClick={() => setPick(o.hs_code)}><b className="mono">{o.hs_code}</b> · {o.label}</button>))}
              </div>
              <div className="faint">Wording is from the official tariff. Choosing one selects it below; you still confirm it yourself.</div>
            </div>
          )}
          {s.hs_recommendation?.no_match && <div className="warnbox" style={{ margin: 0 }}>No confident match was found for this description. Enter the 8-digit code below if you know it.</div>}
          {cands.length > 0 ? (
            <div style={{ overflowX: "auto" }}>
              <table className="t">
                <caption className="sr">Candidate HS codes compared</caption>
                <thead><tr><th>Choose</th><th>HS code</th><th>Description</th><th className="num">Text match</th><th>Why it matches</th><th>Official source</th></tr></thead>
                <tbody>{cands.map((c) => (
                  <tr key={c.hs_code}>
                    <td><input type="radio" name="hs" aria-label={`Choose ${c.hs_code}`} checked={pick === c.hs_code} onChange={() => setPick(c.hs_code)} /></td>
                    <td className="mono"><b>{c.hs_code}</b></td>
                    <td>{c.description}{c.memory && <div><Badge tone="ok">Used before</Badge> <span className="faint">{c.memory.label}</span></div>}</td>
                    <td className="num">{Math.round(c.confidence * 100)}% <div className="faint">{c.confidence_label}</div></td>
                    <td><ul style={{ margin: 0, paddingLeft: 16 }}>{c.reasons.map((r) => <li key={r}>{r}</li>)}</ul></td>
                    <td>{c.source}{!c.policy_verified && <div className="faint">export policy not checked against the source</div>}</td>
                  </tr>))}</tbody>
              </table>
            </div>
          ) : <div className="empty" style={{ padding: 12 }}>{s.documents.length ? "No suggestions to compare." : "No suggestions yet. Add the product in step 1, or enter a code below."}</div>}
          {cands.length > 0 && <div className="note" style={{ margin: 0 }}>The match is a text match against the tariff descriptions, not a legal ruling. Check the code with your CHA or the tariff before confirming.</div>}
          {err && <div className="error" role="alert" style={{ margin: 0 }}>{err}</div>}
          {cands.length > 0 && (
            <div className="form-row">
              <button className="btn success" disabled={!pick || pick === s.confirmed_hs || busy} onClick={() => confirm(pick)}>{busy ? <Spinner /> : null}Confirm {pick || "selected code"}</button>
            </div>
          )}
        </div>
      </Panel>
      <Panel>
        <Heading title="Enter a code yourself" sub="Eight digits, for when none of the suggestions fits" />
        <div className="panel-body stack">
          <div className="form-row">
            <label className="muted" htmlFor="manual-hs">8-digit HS code</label>
            <input id="manual-hs" className="inp mono" inputMode="numeric" maxLength={8} value={manual} onChange={(e) => setManual(e.target.value.replace(/\D/g, ""))} />
            <button className="btn" disabled={manual.length !== 8 || busy} onClick={() => confirm(manual)}>Confirm {manual || "code"}</button>
          </div>
          {docCodes.length > 0 && <div className="note" style={{ margin: 0 }}>Codes printed on your uploaded documents: {docCodes.map((c) => <span key={c} className="mono" style={{ marginRight: 10 }}>{c}{omittedCodes.has(c) && <span className="warn-text"> (no longer valid)</span>}</span>)}</div>}
          <div className="note" style={{ margin: 0 }}>A code you enter is recorded as entered by you. <a href="#/hs">Search the HS code finder</a> to look one up.</div>
        </div>
      </Panel>
    </div>
  );
}
