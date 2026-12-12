import { useEffect, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";

export const Icon = ({ name, size = 18 }: { name: string; size?: number }) => {
  const p: Record<string, ReactNode> = {
    home: <path d="M3 11 12 4l9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1v-9Z" />,
    ship: <><path d="M3 17l2 3h14l2-3H3Z" /><path d="M5 17V10h14v7M9 10V6h6v4" /></>,
    search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>,
    tag: <><path d="M3 12V4h8l10 10-8 8L3 12Z" /><circle cx="7.5" cy="7.5" r="1.5" /></>,
    upload: <><path d="M12 16V4m-5 5 5-5 5 5" /><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" /></>,
    doc: <><path d="M6 3h8l4 4v14H6V3Z" /><path d="M14 3v4h4M9 12h6M9 16h6" /></>,
    check: <path d="m5 12 4 4L19 6" />,
    x: <path d="m6 6 12 12M18 6 6 18" />,
    alert: <><path d="M12 3 2 20h20L12 3Z" /><path d="M12 10v4M12 17h.01" /></>,
    shield: <path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6l-8-3Z" />,
    rupee: <path d="M7 5h10M7 9h10M7 5c5 0 6 2 6 4s-2 4-6 4l7 6" />,
    download: <><path d="M12 4v12m-5-5 5 5 5-5" /><path d="M4 20h16" /></>,
    grid: <><rect x="4" y="4" width="6" height="6" rx="1" /><rect x="14" y="4" width="6" height="6" rx="1" /><rect x="4" y="14" width="6" height="6" rx="1" /><rect x="14" y="14" width="6" height="6" rx="1" /></>,
    clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
    plus: <path d="M12 5v14M5 12h14" />,
    play: <path d="m8 5 11 7-11 7V5Z" />,
    trash: <><path d="M4 7h16M10 11v6M14 11v6" /><path d="M6 7l1 13h10l1-13M9 7V4h6v3" /></>,
    link: <><path d="M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1" /><path d="M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1" /></>,
    wand: <><path d="m4 20 11-11M14 4l1 2 2 1-2 1-1 2-1-2-2-1 2-1 1-2ZM19 11l.7 1.3L21 13l-1.3.7L19 15l-.7-1.3L17 13l1.3-.7L19 11Z" /></>,
    layers: <><path d="m12 3 9 5-9 5-9-5 9-5Z" /><path d="m3 13 9 5 9-5" /></>,
  };
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      {p[name]}
    </svg>
  );
};

export const Badge = ({ children, tone = "neutral" }: { children: ReactNode; tone?: string }) => <span className={`badge badge-${tone}`}>{children}</span>;

export const Panel = ({ children, className = "", style }: { children: ReactNode; className?: string; style?: CSSProperties }) => <section className={`panel ${className}`} style={style}>{children}</section>;

export const Heading = ({ title, sub, right }: { title: string; sub?: ReactNode; right?: ReactNode }) => (
  <div className="panel-heading">
    <div><h2>{title}</h2>{sub && <p>{sub}</p>}</div>
    {right && <div className="right">{right}</div>}
  </div>
);

export const Kpi = ({ label, value, hint, icon }: { label: string; value: ReactNode; hint?: string; icon: string }) => (
  <Panel className="kpi">
    <span className="ico"><Icon name={icon} size={20} /></span>
    <span className="label">{label}</span>
    <span className="value">{value}</span>
    {hint && <span className="hint">{hint}</span>}
  </Panel>
);

const reducedMotion = () => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** Smoothly counts from the previous value to the new one. Shows the first value immediately. */
export function useCountUp(target: number, ms = 600) {
  const [shown, setShown] = useState(target);
  const cur = useRef(target);
  useEffect(() => {
    const from = cur.current;
    if (from === target) return;
    if (reducedMotion()) { cur.current = target; setShown(target); return; }
    let raf = 0;
    const t0 = performance.now();
    const tick = (now: number) => {
      const p = Math.min(1, (now - t0) / ms), e = 1 - Math.pow(1 - p, 3);
      cur.current = from + (target - from) * e;
      setShown(cur.current);
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target, ms]);
  return shown;
}

/** Light shimmer placeholder. Appears only if loading lasts longer than ~300 ms; the label stays for screen readers. */
export const Skeleton = ({ label, rows = 4 }: { label: string; rows?: number }) => (
  <div className="skel" role="status">
    <span className="sr">{label}</span>
    {Array.from({ length: rows }, (_, i) => <div key={i} className="skel-row" aria-hidden="true" style={{ width: `${100 - (i % 3) * 12}%` }} />)}
  </div>
);

/** Readiness in a table cell: the number, and a bar for reading down the column. */
export const Ready = ({ value }: { value: number }) => (
  <span className="ready">{Math.round(value)}<i aria-hidden="true" style={{ "--v": `${Math.max(0, Math.min(100, value))}%`, "--c": value >= 80 ? "var(--green)" : value >= 50 ? "#C48A1C" : "var(--red)" } as CSSProperties} /></span>
);

/** Circular readiness gauge (0–100). */
export function Gauge({ value, size = 84 }: { value: number; size?: number }) {
  const r = size / 2 - 7, c = 2 * Math.PI * r, v = Math.max(0, Math.min(100, value));
  const shown = useCountUp(v);
  const color = v >= 80 ? "var(--green)" : v >= 50 ? "var(--amber)" : "var(--red)";
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`Readiness ${v}`}>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--line)" strokeWidth="8" />
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth="8" strokeLinecap="round"
        strokeDasharray={`${c} ${c}`} strokeDashoffset={c * (1 - v / 100)} transform={`rotate(-90 ${size / 2} ${size / 2})`} className="gauge-ring" />
      <text x="50%" y="52%" textAnchor="middle" dominantBaseline="middle" fontSize={size / 2.9} fontWeight="600" fontFamily="var(--display)" fill="var(--navy)">{Math.round(shown)}</text>
    </svg>
  );
}

export const statusTone = (s: string) => (s === "verified" ? "verified" : s === "review" ? "review" : "draft");
export const Spinner = ({ dark }: { dark?: boolean }) => <span className={`spin ${dark ? "dark" : ""}`} />;

/** Page-level citations to official sources, shown as reference links. Each opens the stored PDF at the cited page. */
const CITE_STATUS: Record<string, string> = {
  verified_on_page: "verified", verified_absent: "checked", not_found_on_page: "not found on page", source_unavailable: "source unavailable",
};
export const Cites = ({ cites }: { cites?: { doc_id: string; title: string; page: number; verification: string; url: string }[] }) =>
  cites && cites.length ? (
    <div className="cites">
      {cites.map((c, i) => {
        const absent = c.verification === "verified_absent";
        const short = c.title.length > 60 ? c.title.slice(0, 58) + "…" : c.title;
        return (
          <a key={i} className={`cite cite-${absent ? "verified_on_page" : c.verification}`} href={`/api/sources/${c.doc_id}/file${absent ? "" : `#page=${c.page}`}`} target="_blank" rel="noreferrer"
            title={`${c.title}${absent ? "" : `, page ${c.page}`}\nOriginal: ${c.url}\n${absent ? "Checked: the tariff line does not appear anywhere in this document" : c.verification === "verified_on_page" ? "The cited text was found on this page of the official PDF" : "The cited text could not be confirmed"}`}>
            {absent ? `Not listed in: ${short}` : `${short}, p. ${c.page}`}<span className="st">{CITE_STATUS[c.verification] ?? c.verification}</span>
          </a>
        );
      })}
    </div>
  ) : null;
