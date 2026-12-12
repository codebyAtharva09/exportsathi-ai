import { useEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { api, inr } from "../api";
import type { ReqMap, ReqNode, Shipment, WhatIf as WhatIfT } from "../api";
import ComplianceGraph from "./ComplianceGraph";
import { Badge, Cites, Heading, Panel, Spinner } from "../ui";

const COL_TITLES = ["HS line", "Chapter and market", "Policies, registrations, scheme", "Documents and market rules"];
const NW = 168, NH = 46, GAPX = 40, GAPY = 10, TOP = 28, PAD = 6;
const typeWord = (t: string) => { const w = t.replace(/_/g, " "); return t === "hs_line" ? "HS line" : w.charAt(0).toUpperCase() + w.slice(1); };
const factual = (t: string) => t === "hs_line" || t === "chapter" || t === "market";
const wrap = (t: string, n: number): string[] => { const out: string[] = []; let cur = ""; for (const w of t.split(" ")) { if ((cur + " " + w).trim().length > n && cur) { out.push(cur); cur = w; } else cur = (cur + " " + w).trim(); } if (cur) out.push(cur); return out.length > 2 ? [out[0], out[1].slice(0, n - 1) + "…"] : out; };

export default function WhatIf({ s }: { s: Shipment }) {
  const [w, setW] = useState<WhatIfT | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { setW(null); setErr(""); api.whatIf(s.id).then(setW).catch((e) => setErr(e.message)); }, [s.id, s.updated_at]);

  if (err) return <div className="error">{err}</div>;
  if (!w) return <div className="empty"><Spinner dark /></div>;
  const omittedHs = s.discrepancies.some((d) => d.code === "hs_line_omitted" && d.status === "open");
  const cat = s.analysis?.incentives?.exporter_category ?? "";
  return (
    <div className="grid">
      {w.note && <div className="note" style={{ margin: 0 }}>{w.note}</div>}
      <Panel>
        <Heading title="Market comparison" sub={`The same goods to every destination in the rule base${w.hs_codes.length ? ` (HS ${w.hs_codes.join(", ")})` : ""}`} />
        {w.markets.length === 0 ? <div className="empty">No markets to compare.</div> : (
          <table className="t">
            <thead><tr><th>Destination</th><th>Trade agreement</th><th>Origin certificate</th><th>Actions before shipping</th></tr></thead>
            <tbody>{w.markets.map((m) => (
              <tr key={m.destination}>
                <td><b>{m.destination}</b>{m.current && <> <Badge tone="blue">this shipment</Badge></>}</td>
                <td>{m.fta ?? <span className="faint">none</span>}</td>
                <td>{m.origin_certificate ?? <span className="faint">not required</span>}</td>
                <td>{m.actions.length ? <ul style={{ margin: 0, paddingLeft: 16 }}>{m.actions.map((a) => <li key={a}>{a}</li>)}</ul> : <span className="faint">no actions listed</span>}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </Panel>
      <Panel>
        <Heading title="RoDTEP by exporter category" sub="Estimate for this shipment under each category. Blank means the rate is not verified, so no amount is shown." />
        {w.categories.length > 0 && w.categories.every((c) => c.total_inr == null) && omittedHs && (
          <div className="warnbox" style={{ margin: 12 }}>No amounts: the HS code on these documents is no longer in the tariff. Confirm a current code first.</div>
        )}
        {w.categories.length === 0 ? <div className="empty">No category figures available for this shipment.</div> : (
          <table className="t">
            <thead><tr><th>Category</th><th>RoDTEP rate (per line)</th><th className="num">RoDTEP amount</th></tr></thead>
            <tbody>{w.categories.map((c) => (
              <tr key={c.category}>
                <td><b>{c.category}</b> <span className="muted">{c.label}</span>{cat === c.category && <> <Badge tone="blue">declared</Badge></>}</td>
                <td>{c.rates.length ? c.rates.map((r) => `${r}%`).join(" / ") : <span className="faint">no verified rate</span>}</td>
                <td className="num">{c.total_inr != null ? inr(c.total_inr) : <span className="faint">not calculated</span>}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </Panel>
      <RequirementMap s={s} w={w} category={cat} />
    </div>
  );
}

function RequirementMap({ s, w, category }: { s: Shipment; w: WhatIfT; category: string }) {
  const hsList = useMemo(() => (w.hs_codes.length ? w.hs_codes : s.confirmed_hs ? [s.confirmed_hs] : []), [w, s.confirmed_hs]);
  const [hs, setHs] = useState(hsList[0] ?? "");
  const [dest, setDest] = useState(w.markets.find((m) => m.current)?.destination ?? s.destination_country ?? w.markets[0]?.destination ?? "");
  const [map, setMap] = useState<ReqMap | null>(null);
  const [err, setErr] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  const [view, setView] = useState<"graph" | "list">("graph");
  const refs = useRef<Record<string, SVGGElement | null>>({});

  useEffect(() => {
    if (!hs || !dest) return;
    setMap(null); setErr(""); setSel(null);
    api.reqMap(hs, dest, category || undefined).then(setMap).catch((e) => setErr(e.message));
  }, [hs, dest, category]);

  const layout = useMemo(() => {
    if (!map) return null;
    const cols: ReqNode[][] = [[], [], [], []];
    map.nodes.forEach((n) => cols[Math.max(0, Math.min(3, n.col))].push(n));
    const pos: Record<string, { x: number; y: number }> = {};
    const rows = Math.max(1, ...cols.map((c) => c.length));
    const H = rows * (NH + GAPY) + TOP + PAD;
    cols.forEach((c, ci) => {
      const off = ((rows - c.length) * (NH + GAPY)) / 2; // centre shorter columns
      c.forEach((n, i) => { pos[n.id] = { x: PAD + ci * (NW + GAPX), y: TOP + off + i * (NH + GAPY) }; });
    });
    return { cols, pos, W: PAD * 2 + 4 * NW + 3 * GAPX, H };
  }, [map]);

  // Nodes on the path of the selected node: everything upstream and downstream.
  const path = useMemo(() => {
    if (!map || !sel) return { nodes: new Set<string>(), edges: new Set<number>() };
    const nodes = new Set<string>([sel]), edges = new Set<number>();
    const walk = (dir: "up" | "down") => {
      const q = [sel];
      while (q.length) {
        const cur = q.pop()!;
        map.edges.forEach((e, i) => {
          const hit = dir === "down" ? e.from === cur : e.to === cur;
          if (!hit) return;
          edges.add(i);
          const nxt = dir === "down" ? e.to : e.from;
          if (!nodes.has(nxt)) { nodes.add(nxt); q.push(nxt); }
        });
      }
    };
    walk("up"); walk("down");
    return { nodes, edges };
  }, [map, sel]);

  const focusNode = (id?: string) => { if (id) refs.current[id]?.focus(); };
  const onKey = (e: KeyboardEvent, n: ReqNode) => {
    if (!layout || !map) return;
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSel(sel === n.id ? null : n.id); return; }
    if (e.key === "Escape") { setSel(null); return; }
    const col = layout.cols[Math.max(0, Math.min(3, n.col))], i = col.findIndex((x) => x.id === n.id);
    if (e.key === "ArrowDown") { e.preventDefault(); focusNode(col[i + 1]?.id); }
    else if (e.key === "ArrowUp") { e.preventDefault(); focusNode(col[i - 1]?.id); }
    else if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      e.preventDefault();
      const right = e.key === "ArrowRight";
      const linked = map.edges.map((x) => (right ? (x.from === n.id ? x.to : null) : (x.to === n.id ? x.from : null))).filter(Boolean) as string[];
      focusNode(linked[0]);
    }
  };

  const selNode = map?.nodes.find((n) => n.id === sel);
  const selEdges = map && sel ? map.edges.filter((e) => e.from === sel || e.to === sel) : [];
  const label = (id: string) => map?.nodes.find((n) => n.id === id)?.label ?? id;
  const clip = (t: string, n: number) => (t.length > n ? t.slice(0, n - 1) + "…" : t);

  return (
    <Panel>
      <Heading title="Requirement map" sub="What applies to this HS code in this market, and where each requirement comes from. Select a node to follow its path."
        right={<>
          <span className="cg-toggle" role="group" aria-label="View">{(["graph", "list"] as const).map((v) => <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)}>{v === "graph" ? "Graph" : "List"}</button>)}</span>
          {hsList.length > 1 && <select className="inp" aria-label="HS code" value={hs} onChange={(e) => setHs(e.target.value)}>{hsList.map((h) => <option key={h}>{h}</option>)}</select>}
          <select className="inp" aria-label="Destination" value={dest} onChange={(e) => setDest(e.target.value)}>{w.markets.map((m) => <option key={m.destination}>{m.destination}</option>)}</select>
        </>} />
      <div className="panel-body">
        {!hs ? <div className="empty">No HS code on this shipment yet. Confirm one in the Readiness tab or upload documents that carry one.</div>
          : err ? <div className="error">{err}</div>
          : !map || !layout ? <div className="empty"><Spinner dark /></div>
          : map.nodes.length === 0 ? <div className="empty">No requirements found for {hs} to {dest}.</div> : (
            view === "graph" ? <ComplianceGraph map={map} product={s.golden_record?.items?.[0]?.description} /> :
            <div className={`rmap ${sel ? "has-sel" : ""}`}>
              <div className="rmap-scroll">
                <svg width={layout.W} height={layout.H} role="group" aria-label={`Requirement map for HS ${map.hs_code} to ${map.destination}. Use arrow keys to move between nodes, Enter to select.`}>
                  {COL_TITLES.map((t, i) => <text key={t} className="col-title" x={PAD + i * (NW + GAPX)} y={16}>{t}</text>)}
                  {map.edges.map((e, i) => {
                    const a = layout.pos[e.from], b = layout.pos[e.to];
                    if (!a || !b) return null;
                    const x1 = a.x + NW, y1 = a.y + NH / 2, x2 = b.x, y2 = b.y + NH / 2, mx = (x1 + x2) / 2;
                    return <path key={i} className={`edge ${path.edges.has(i) ? "hl" : ""}`} d={`M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`}><title>{e.why}</title></path>;
                  })}
                  {map.nodes.map((n) => {
                    const p = layout.pos[n.id];
                    const cls = ["node", n.verified || factual(n.type) ? "" : "unv", sel === n.id ? "sel" : path.nodes.has(n.id) ? "hl" : ""].join(" ");
                    return (
                      <g key={n.id} ref={(el) => { refs.current[n.id] = el; }} className={cls} tabIndex={0} role="button" aria-pressed={sel === n.id}
                        aria-label={`${typeWord(n.type)}: ${n.label}${factual(n.type) ? "" : n.verified ? ", verified" : ", unverified"}`}
                        onClick={() => setSel(sel === n.id ? null : n.id)} onKeyDown={(e) => onKey(e, n)} transform={`translate(${p.x},${p.y})`}>
                        <title>{n.label}</title>
                        <rect width={NW} height={NH} />
                        <text className="ty" x={6} y={13}>{clip(`${typeWord(n.type)}${n.verified || factual(n.type) ? "" : ", unverified"}`, 28)}</text>
                        {wrap(n.label, 27).map((ln, li) => <text key={li} x={6} y={27 + li * 12}>{ln}</text>)}
                      </g>
                    );
                  })}
                </svg>
              </div>
              <aside className="panel" aria-live="polite">
                <div className="side-detail">
                  {!selNode ? <div className="muted">Select a node to see why it applies, whether it is verified and which official document it comes from.</div> : (
                    <>
                      <div className="faint">{typeWord(selNode.type)}</div>
                      <h3>{selNode.label}</h3>
                      {!factual(selNode.type) && <div style={{ margin: "4px 0 8px" }}><Badge tone={selNode.verified ? "ok" : "warning"}>{selNode.verified ? "verified" : "unverified"}</Badge></div>}
                      {selNode.detail && <p style={{ margin: "0 0 8px" }}>{selNode.detail}</p>}
                      {selEdges.length > 0 && <>
                        <b>Why it is linked</b>
                        <ul style={{ margin: "2px 0 8px", paddingLeft: 16 }}>{selEdges.map((e, i) => <li key={i}>{e.from === sel ? `to ${label(e.to)}` : `from ${label(e.from)}`}: {e.why}</li>)}</ul>
                      </>}
                      {selNode.source && <div className="faint">Source: {selNode.source}</div>}
                      {selNode.citations.length > 0 ? <Cites cites={selNode.citations} /> : <div className="faint">No official citation attached.</div>}
                    </>
                  )}
                </div>
              </aside>
            </div>
          )}
      </div>
    </Panel>
  );
}
