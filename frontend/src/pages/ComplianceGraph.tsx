import { useMemo, useRef, useState } from "react";
import type { ReqMap, ReqNode } from "../api";
import "../graph.css";

type Status = "ok" | "action" | "unv" | "bad";
const GROUPS: { key: string; title: string; types: string[] }[] = [
  { key: "policy", title: "Export policy", types: ["policy"] },
  { key: "registration", title: "Registrations", types: ["registration"] },
  { key: "document", title: "Documents to prepare", types: ["document"] },
  { key: "market", title: "Destination rules", types: ["market_rule"] },
  { key: "incentive", title: "Incentives", types: ["scheme"] },
];
// Same rule as the requirements list: an unchecked rule says "Not verified"; documents are things still to prepare.
const ACTION = new Set(["document"]);
const clip = (t: string, n: number) => (t.length > n ? t.slice(0, n - 1).trimEnd() + "…" : t);
const curve = (x1: number, y1: number, x2: number, y2: number) => { const m = (x1 + x2) / 2; return `M${x1},${y1} C${m},${y1} ${m},${y2} ${x2},${y2}`; };

function status(n: ReqNode): Status {
  const cited = n.citations.some((c) => (c.verification as string) === "verified_on_page");
  if (n.verified || cited) return "ok";
  return ACTION.has(n.type) ? "action" : "unv";
}
const STATUS_TXT: Record<Status, string> = { ok: "Verified on official page", action: "Action needed", unv: "Not verified", bad: "Removed or omitted" };

export default function ComplianceGraph({ map, product, omitted }: { map: ReqMap; product?: string; omitted?: boolean }) {
  const [tip, setTip] = useState<{ x: number; y: number; n: ReqNode | null; title: string; body: string; src: string; st: Status } | null>(null);
  const wrap = useRef<HTMLDivElement>(null);

  const g = useMemo(() => {
    const reqs = map.nodes.filter((n) => !["hs_line", "chapter"].includes(n.type));
    const hsNode = map.nodes.find((n) => n.type === "hs_line");
    // Red only when the code shown here is itself out of the tariff, not when the documents carried an older code.
    const bad = !!omitted || /tariff status:\s*omitted/i.test(hsNode?.detail ?? "");
    const groups = GROUPS.map((gr) => ({ ...gr, items: reqs.filter((n) => gr.types.includes(n.type)) })).filter((gr) => gr.items.length);
    const total = reqs.length;
    const sub = total > 22 ? 2 : 1;
    const RW = 250, RH = 40, RG = 8, GAP = 44, GW = 176, GH = 46, HW = 232, HH = 92, PW = 160, PH = 64, TOP = 40, BG = 22;
    const xP = 0, xH = PW + GAP, xG = xH + HW + GAP, xR = xG + GW + GAP;
    let y = TOP;
    const blocks = groups.map((gr) => {
      const rows = Math.ceil(gr.items.length / sub), h = rows * RH + (rows - 1) * RG;
      const b = { gr, y, h, nodes: gr.items.map((n, i) => ({ n, x: xR + Math.floor(i / rows) * (RW + 14), y: y + (i % rows) * (RH + RG) })) };
      y += h + BG;
      return b;
    });
    const H = Math.max(y - BG + 16, TOP + HH + 16);
    const W = xR + sub * RW + (sub - 1) * 14;
    const cy = TOP + (H - TOP - 16) / 2;
    return { blocks, W, H, cy, RW, RH, GW, GH, HW, HH, PW, PH, xP, xH, xG, xR, bad, hsNode, sub };
  }, [map, omitted]);

  const hs = g.hsNode;
  const hsSt: Status = g.bad ? "bad" : hs ? status(hs) : "unv";
  const show = (e: React.MouseEvent, n: ReqNode | null, title: string, body: string, src: string, st: Status) => {
    const r = wrap.current?.getBoundingClientRect();
    if (!r) return;
    setTip({ x: Math.min(e.clientX - r.left + 14, r.width - 300), y: e.clientY - r.top + 16, n, title, body, src, st });
  };
  const open = (n: ReqNode) => { const c = n.citations[0]; if (c) window.open(`/api/sources/${c.doc_id}/file${(c.verification as string) === "verified_absent" ? "" : `#page=${c.page}`}`, "_blank", "noopener"); };
  const desc = hs?.detail.replace(/\. Tariff status:.*$/, "") ?? "";

  const hsY = g.cy - g.HH / 2, pY = g.cy - g.PH / 2;
  return (
    <div className="cg" ref={wrap} onMouseLeave={() => setTip(null)}>
      <div className="cg-legend" aria-hidden="true">
        {(["ok", "action", "unv", "bad"] as Status[]).map((s) => <span key={s}><i className={`cg-dot ${s}`} />{STATUS_TXT[s]}</span>)}
        <span className="cg-hint">Click a node to open its official source</span>
      </div>
      <svg viewBox={`0 0 ${g.W} ${g.H}`} role="img" aria-label={`Export compliance graph for HS ${map.hs_code} to ${map.destination}`}>
        {["Product", "HS code", "Rule groups", "Requirements"].map((t, i) => <text key={t} className="cg-col" x={[g.xP, g.xH, g.xG, g.xR][i]} y={16}>{t}</text>)}
        {/* connectors */}
        <path className="cg-edge" pathLength={1} d={curve(g.xP + g.PW, g.cy, g.xH, g.cy)} />
        {g.blocks.map((b) => {
          const gy = b.y + b.h / 2;
          return (
            <g key={b.gr.key}>
              <path className="cg-edge" pathLength={1} d={curve(g.xH + g.HW, g.cy, g.xG, gy)} />
              {b.nodes.map(({ n, x, y }) => <path key={n.id} className={`cg-edge ${status(n)}`} pathLength={1} d={curve(g.xG + g.GW, gy, x, y + g.RH / 2)} />)}
            </g>
          );
        })}
        {/* product */}
        <g transform={`translate(${g.xP},${pY})`}>
          <rect className="cg-box prod" width={g.PW} height={g.PH} rx={10} />
          <text className="cg-k" x={12} y={20}>PRODUCT</text>
          <text className="cg-t" x={12} y={40}>{clip(product || "Goods", 20)}</text>
          <text className="cg-s" x={12} y={55}>to {clip(map.destination ?? "", 20)}</text>
        </g>
        {/* HS */}
        <g transform={`translate(${g.xH},${hsY})`} className={`cg-node ${hsSt} ${hs?.citations.length ? "link" : ""}`} tabIndex={0} role="button" aria-label={`HS code ${map.hs_code}: ${desc}`}
          onClick={() => hs && open(hs)} onKeyDown={(e) => e.key === "Enter" && hs && open(hs)}
          onMouseMove={(e) => show(e, hs ?? null, `HS ${map.hs_code}`, hs?.detail ?? "", hs?.source ?? "", hsSt)} onMouseLeave={() => setTip(null)}>
          <rect className="cg-box" width={g.HW} height={g.HH} rx={12} />
          <text className="cg-k" x={14} y={20}>HS CODE, 8 DIGIT</text>
          <text className="cg-hs" x={14} y={46}>{map.hs_code}</text>
          <text className="cg-s" x={14} y={66}>{clip(desc, 36)}</text>
          <text className="cg-s" x={14} y={80}>{desc.length > 36 ? clip(desc.slice(36).trim(), 36) : ""}</text>
          {hsSt === "ok" && <Check x={g.HW - 20} y={18} />}
          {hsSt === "bad" && <text className="cg-flag bad" x={g.HW - 12} y={20} textAnchor="end">omitted</text>}
        </g>
        {g.blocks.map((b) => {
          const gy = b.y + b.h / 2 - g.GH / 2;
          return (
            <g key={b.gr.key}>
              <g transform={`translate(${g.xG},${gy})`}>
                <rect className="cg-box grp" width={g.GW} height={g.GH} rx={23} />
                <text className="cg-gt" x={g.GW / 2} y={g.GH / 2 - 2} textAnchor="middle">{b.gr.title}</text>
                <text className="cg-s" x={g.GW / 2} y={g.GH / 2 + 12} textAnchor="middle">{b.gr.items.length} {b.gr.items.length === 1 ? "item" : "items"}</text>
              </g>
              {b.nodes.map(({ n, x, y }) => {
                const st = status(n), c = n.citations[0];
                return (
                  <g key={n.id} transform={`translate(${x},${y})`} className={`cg-node ${st} ${c ? "link" : ""}`} tabIndex={0} role={c ? "link" : "img"} aria-label={`${n.label}. ${STATUS_TXT[st]}`}
                    onClick={() => open(n)} onKeyDown={(e) => e.key === "Enter" && open(n)}
                    onMouseMove={(e) => show(e, n, n.label, n.detail, n.source ?? "", st)} onMouseLeave={() => setTip(null)}>
                    <rect className="cg-box" width={g.RW} height={g.RH} rx={8} />
                    <text className="cg-t" x={12} y={17}>{clip(n.label, 35)}</text>
                    <text className="cg-s" x={12} y={31}>{st === "unv" ? "not verified" : st === "action" ? "action needed" : "verified on official page"}</text>
                    {st === "ok" && <Check x={g.RW - 18} y={RHc(g.RH)} />}
                    {c && <text className="cg-open" x={g.RW - 10} y={31} textAnchor="end">p.{c.page} ↗</text>}
                  </g>
                );
              })}
            </g>
          );
        })}
      </svg>
      {tip && (
        <div className="cg-tip" style={{ left: tip.x, top: tip.y }} role="tooltip">
          <b>{tip.title}</b>
          <span className={`cg-chip ${tip.st}`}>{STATUS_TXT[tip.st]}</span>
          {tip.body && <p>{tip.body}</p>}
          {tip.n?.citations[0]
            ? <small>Source: {tip.n.citations[0].title}, page {tip.n.citations[0].page}</small>
            : tip.src && <small>Source: {tip.src}</small>}
        </div>
      )}
    </div>
  );
}
const RHc = (h: number) => h / 2 - 15;
const Check = ({ x, y }: { x: number; y: number }) => (
  <g transform={`translate(${x},${y})`} className="cg-check"><circle cx={6} cy={6} r={7} /><path d="M3 6.2 L5.3 8.5 L9.2 3.8" /></g>
);
