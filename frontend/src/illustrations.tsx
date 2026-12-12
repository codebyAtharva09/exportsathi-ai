import { useId } from "react";
import type { ReactNode } from "react";

/* Isometric line art in a true 30 degree projection with flat shading:
   top face light, left face mid, right face dark, thin navy outlines.
   x runs down-right, y runs down-left, z runs up. Inline SVG only. */

const K = 0.866; // cos 30
const OUT = "#142B3B";
type Pal = { t: string; l: string; r: string };
const PAL: Record<string, Pal> = {
  navy: { t: "#4d7396", l: "#2c4f72", r: "#142B3B" },
  blue: { t: "#6FA9C9", l: "#2F7FAE", r: "#1B618C" },
  cyan: { t: "#d3e8f5", l: "#7FB8DD", r: "#5b9bc5" },
  amber: { t: "#F0A37D", l: "#D46A3A", r: "#A8481D" },
  white: { t: "#ffffff", l: "#e6edf3", r: "#c3d0db" },
  grey: { t: "#f1f5f8", l: "#dbe4eb", r: "#c2cfda" },
  steel: { t: "#cdd8e1", l: "#a3b3c1", r: "#7f93a5" },
  water: { t: "#e3f0f8", l: "#c8dfee", r: "#b3d1e6" },
  paper: { t: "#ffffff", l: "#eef2f6", r: "#cdd8e1" },
};

type P = [number, number];
const f = (n: number) => Math.round(n * 100) / 100;
const pts = (a: P[]) => a.map(([x, y]) => `${f(x)},${f(y)}`).join(" ");
/** screen point of local world coordinates (x, y, z) from an anchor */
const at = (a: P, x: number, y: number, z = 0): P => [a[0] + K * (x - y), a[1] + 0.5 * (x + y) - z];

type BoxProps = { p: P; w: number; d: number; h: number; c: Pal; rib?: "l" | "r"; door?: "l" | "r"; sw?: number; ribs?: number };

/** Box anchored at its back-bottom corner. w along x, d along y, h up. */
function Box({ p, w, d, h, c, rib, door, sw = 1, ribs = 6 }: BoxProps) {
  const A = p, B = at(p, w, 0), C = at(p, w, d), D = at(p, 0, d);
  const up = (q: P): P => [q[0], q[1] - h];
  const top = [up(A), up(B), up(C), up(D)];
  const left = [D, C, up(C), up(D)];
  const right = [B, C, up(C), up(B)];
  const marks: ReactNode[] = [];
  const along = (from: P, to: P, n: number, opacity: number, key: string) => {
    for (let i = 1; i <= n; i++) {
      const t = i / (n + 1), x = from[0] + (to[0] - from[0]) * t, y = from[1] + (to[1] - from[1]) * t;
      marks.push(<line key={key + i} x1={f(x)} y1={f(y - 0.8)} x2={f(x)} y2={f(y - h + 0.8)} stroke={OUT} strokeOpacity={opacity} strokeWidth=".7" />);
    }
  };
  if (rib === "l") along(D, C, ribs, 0.3, "rl");
  if (rib === "r") along(B, C, ribs, 0.3, "rr");
  if (door === "r") along(B, C, 1, 0.55, "dr");
  if (door === "l") along(D, C, 1, 0.55, "dl");
  const s = { stroke: OUT, strokeWidth: sw, strokeLinejoin: "round" as const };
  return (
    <g>
      <polygon points={pts(left as P[])} fill={c.l} {...s} />
      <polygon points={pts(right as P[])} fill={c.r} {...s} />
      <polygon points={pts(top as P[])} fill={c.t} {...s} />
      {marks}
    </g>
  );
}

/** ground pad: a thin slab whose top face is at the anchor */
const Pad = ({ p, w, d, c = PAL.grey, h = 3 }: { p: P; w: number; d: number; c?: Pal; h?: number }) => <Box p={[p[0], p[1] + h]} w={w} d={d} h={h} c={c} sw={0.8} />;

const CL = 34, CW = 14, CH = 13;
/** shipping container, long side along x or y */
function Container({ p, o = "x", c, sw = 1 }: { p: P; o?: "x" | "y"; c: Pal; sw?: number }) {
  return o === "x" ? <Box p={p} w={CL} d={CW} h={CH} c={c} rib="l" door="r" sw={sw} /> : <Box p={p} w={CW} d={CL} h={CH} c={c} rib="r" door="l" sw={sw} />;
}

const tx = (p: P, m: "xz" | "yz" | "xy") =>
  m === "xz" ? `matrix(${K} .5 0 -1 ${f(p[0])} ${f(p[1])})` : m === "yz" ? `matrix(${-K} .5 0 -1 ${f(p[0])} ${f(p[1])})` : `matrix(${K} .5 ${-K} .5 ${f(p[0])} ${f(p[1])})`;

function Wheel({ p, r = 3.4 }: { p: P; r?: number }) {
  return (
    <g transform={tx(p, "yz")}>
      <circle cx="0" cy={r} r={r} fill={OUT} stroke={OUT} strokeWidth="1" vectorEffect="non-scaling-stroke" />
      <circle cx="0" cy={r} r={r * 0.38} fill="#cfe0ec" />
    </g>
  );
}

/** an upright sheet in the x-z plane, with a thin edge for thickness */
function Sheet({ p, wd = 24, ht = 30 }: { p: P; wd?: number; ht?: number }) {
  const ln = { stroke: OUT, strokeWidth: 1, vectorEffect: "non-scaling-stroke" as const };
  return (
    <g>
      <g transform={tx([p[0] + 2.2, p[1] - 1.1], "xz")}><rect width={wd} height={ht} fill="#9db0c1" {...ln} /></g>
      <g transform={tx(p, "xz")}>
        <rect width={wd} height={ht} fill="#fff" {...ln} />
        <rect y={ht - 6.5} width={wd} height="6.5" fill="#2F7FAE" />
        <rect width={wd} height={ht} fill="none" {...ln} />
        <path d={`M4 ${ht - 11}h${wd - 8}M4 ${ht - 15.5}h${wd - 8}M4 ${ht - 20}h${wd - 14}`} stroke="#8da0b1" strokeWidth="1.3" fill="none" vectorEffect="non-scaling-stroke" />
        <circle cx={wd - 7} cy="7.5" r="5.2" fill="#1F6B4E" stroke="#fff" strokeWidth="1" vectorEffect="non-scaling-stroke" />
        <path d={`m${wd - 9.6} 7.6 1.9 -1.9 3.3 3.7`} fill="none" stroke="#fff" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      </g>
    </g>
  );
}

/* ------------------------------------------------------------------ */

export function PortScene({ className, title }: { className?: string; title?: string }) {
  const Q: P = [205, 22]; // quay pad
  const SP = at(Q, 80, 0); // stack pad
  const ship = at(Q, 0, 60); // water pad
  const R: P = [450, 16]; // truck road

  // stack on the stack pad
  const cols: [number, number, number, string][] = [
    [0, 0, 3, "navy"], [1, 0, 2, "blue"], [0, 1, 2, "cyan"], [1, 1, 3, "navy"],
  ];
  const tier = ["navy", "blue", "amber"]; // bottom to top accents
  const stackBoxes: { gx: number; gy: number; gz: number; col: string }[] = [];
  cols.forEach(([gx, gy, n, base]) => {
    for (let z = 0; z < n; z++) {
      const col = z === 0 ? base : z === 1 ? (gx + gy === 1 ? "cyan" : "blue") : tier[(gx + gy + z) % 3];
      stackBoxes.push({ gx, gy, gz: z, col: gx === 1 && gy === 0 && z === 1 ? "amber" : col });
    }
  });
  stackBoxes.sort((a, b) => a.gx + a.gy - (b.gx + b.gy) || a.gz - b.gz);
  const sOrg = at(SP, 1.5, 4);

  // ship
  const H = at(ship, 12, 12); // hull anchor on the water pad
  const hullH = 12;
  const deck = (x: number, y: number, z = 0) => at([H[0], H[1] - hullH], x, y, z);

  // truck
  const T = at(R, 2, 8);
  const trailerTop = 4;

  return (
    <svg className={`iso ${className ?? ""}`} viewBox="100 -10 400 156" role={title ? "img" : undefined} aria-hidden={title ? undefined : true} preserveAspectRatio="xMidYMid meet">
      {title ? <title>{title}</title> : null}

      {/* quay pad */}
      <Pad p={Q} w={80} d={60} c={PAL.grey} />

      {/* stack pad and containers */}
      <Pad p={SP} w={70} d={50} c={PAL.grey} />
      {/* ship on water */}
      <Pad p={ship} w={118} d={52} c={PAL.water} />
      <g stroke="#7FB8DD" strokeWidth="1" strokeLinecap="round" fill="none">
        <path d={`M${f(at(ship, 100, 8)[0])} ${f(at(ship, 100, 8)[1])}l9 5M${f(at(ship, 4, 44)[0])} ${f(at(ship, 4, 44)[1])}l10 5.6M${f(at(ship, 70, 46)[0])} ${f(at(ship, 70, 46)[1])}l8 4.6`} />
      </g>
      {/* crane */}
      <g>
        {[[28, 24], [46, 24], [28, 48], [46, 48]].map(([x, y]) => <Box key={`${x}${y}`} p={at(Q, x, y)} w={3} d={3} h={44} c={PAL.steel} sw={0.9} />)}
        <Box p={at(Q, 28, 24, 44)} w={21} d={3} h={3} c={PAL.steel} sw={0.9} />
        <Box p={at(Q, 28, 48, 44)} w={21} d={3} h={3} c={PAL.steel} sw={0.9} />
        <Box p={at(Q, 28, 24, 44)} w={3} d={27} h={3} c={PAL.steel} sw={0.9} />
        <Box p={at(Q, 46, 24, 44)} w={3} d={27} h={3} c={PAL.steel} sw={0.9} />
        <Box p={at(Q, 31, 26, 47)} w={14} d={14} h={9} c={PAL.white} sw={0.9} />
        {/* mast and stays */}
        <Box p={at(Q, 37, 40, 47)} w={3} d={3} h={20} c={PAL.steel} sw={0.9} />
        <g stroke={OUT} strokeWidth=".9" fill="none">
          <path d={`M${at(Q, 38.5, 41.5, 67).map(f).join(" ")} L${at(Q, 38.5, 104, 48).map(f).join(" ")}`} />
          <path d={`M${at(Q, 38.5, 41.5, 67).map(f).join(" ")} L${at(Q, 38.5, 22, 48).map(f).join(" ")}`} />
        </g>
      </g>
      {stackBoxes.map((b) => (
        <Container key={`${b.gx}${b.gy}${b.gz}`} p={at(sOrg, b.gx * CL, b.gy * CW, b.gz * CH)} c={PAL[b.col]} />
      ))}
      <g className="iso-float">
        <Sheet p={at(sOrg, 30, 34, 3 * CH + 9)} />
      </g>

      <Box p={H} w={92} d={30} h={hullH} c={{ t: "#b9c7d3", l: "#2c4f72", r: "#142B3B" }} />
      {/* waterline stripe on hull */}
      <polygon points={pts([at(H, 0, 30, 3.2), at(H, 92, 30, 3.2), at(H, 92, 30, 0), at(H, 0, 30, 0)])} fill="#2F7FAE" opacity=".9" />
      {/* deck containers: two rows of two, plus second tier */}
      <Container p={deck(2, 1)} c={PAL.amber} />
      <Container p={deck(2, 15)} c={PAL.cyan} />
      <Container p={deck(36, 1)} c={PAL.blue} />
      <Container p={deck(36, 15)} c={PAL.navy} />
      {/* bridge */}
      <Box p={deck(72, 3)} w={16} d={24} h={18} c={PAL.white} />
      <Box p={deck(74, 6, 18)} w={10} d={14} h={6} c={PAL.white} />
      <polygon points={pts([at(deck(72, 3), 16, 3, 12), at(deck(72, 3), 16, 21, 12), at(deck(72, 3), 16, 21, 8), at(deck(72, 3), 16, 3, 8)])} fill="#7FB8DD" stroke={OUT} strokeWidth=".7" />

      <g>
        {/* boom over the water */}
        <Box p={at(Q, 36, 20, 47)} w={5} d={86} h={3.5} c={PAL.steel} sw={0.9} />
        <g className="iso-trolley">
          <Box p={at(Q, 35, 58, 50.5)} w={7} d={7} h={4} c={PAL.navy} sw={0.9} />
          <g stroke={OUT} strokeWidth=".7"><path d={`M${at(Q, 36, 59, 50).map(f).join(" ")}L${at(Q, 36, 59, 36).map(f).join(" ")}M${at(Q, 40, 63, 50).map(f).join(" ")}L${at(Q, 40, 63, 36).map(f).join(" ")}`} /></g>
          <Container p={at(Q, 21, 55, 24)} c={PAL.amber} sw={0.9} />
        </g>
      </g>

      {/* truck road and truck (long axis y) */}
      <Pad p={R} w={20} d={96} c={PAL.steel} h={2} />
      <path d={`M${at(R, 10, 6).map(f).join(" ")}L${at(R, 10, 90).map(f).join(" ")}`} stroke="#f1f5f8" strokeWidth="1" strokeDasharray="5 4" />
      <g className="iso-truck">
        <Box p={at(T, 1, 0, trailerTop - 1)} w={12} d={50} h={2} c={PAL.steel} sw={0.9} />
        <Container p={at(T, 0, 2, trailerTop + 1)} o="y" c={PAL.blue} />
        <Box p={at(T, 0, 38, trailerTop + 1)} w={14} d={14} h={10} c={PAL.white} sw={1} />
        <polygon points={pts([at(T, 0, 52, trailerTop + 9), at(T, 14, 52, trailerTop + 9), at(T, 14, 52, trailerTop + 5), at(T, 0, 52, trailerTop + 5)])} fill="#7FB8DD" stroke={OUT} strokeWidth=".7" />
        <Wheel p={at(T, 14, 8, 0)} />
        <Wheel p={at(T, 14, 18, 0)} />
        <Wheel p={at(T, 14, 44, 0)} />
      </g>
    </svg>
  );
}

export function ContainerIcon({ size = 56, className }: { size?: number; className?: string }) {
  const O: P = [27, 19];
  return (
    <svg className={`iso ${className ?? ""}`} width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <Pad p={O} w={40} d={28} c={PAL.grey} h={3} />
      <Box p={at(O, 5, 7)} w={30} d={14} h={14} c={PAL.blue} rib="l" door="r" sw={1.2} ribs={5} />
    </svg>
  );
}

export function DocStackIcon({ size = 56, className }: { size?: number; className?: string }) {
  const O: P = [33, 18];
  const top = at(O, 0, 0, 2 * 5.5 + 2.6);
  return (
    <svg className={`iso ${className ?? ""}`} width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <Pad p={at(O, -2, -2, -4)} w={32} d={38} c={PAL.grey} h={2} />
      {[0, 1, 2].map((i) => <Box key={i} p={at(O, 0, 0, i * 5.5)} w={28} d={34} h={2.6} c={PAL.paper} sw={1} />)}
      <g transform={tx(top, "xy")}>
        <path d="M5 7h18M5 13h18M5 19h11" stroke="#8da0b1" strokeWidth="1.6" fill="none" strokeLinecap="round" />
        <circle cx="19" cy="26" r="5.5" fill="#1F6B4E" stroke="#fff" strokeWidth="1" />
        <path d="m16.4 26 1.8 1.8 3.4-3.6" fill="none" stroke="#fff" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
      </g>
    </svg>
  );
}

export function BrandMark({ size = 24 }: { size?: number }) {
  const O: P = [13, 8];
  return (
    <svg className="mark" width={size} height={size} viewBox="0 0 26 26" aria-hidden="true">
      <Box p={O} w={16} d={9} h={9} c={PAL.blue} rib="l" door="r" sw={1.1} ribs={3} />
    </svg>
  );
}

export type SealState = "not_approved" | "approved" | "superseded";
/* the crack runs top to bottom through the middle; each half is clipped to one side of it */
const CRACK = "62,-12 54,18 68,36 52,58 67,76 55,98 62,132";
const ROSETTE = Array.from({ length: 56 }, (_, i) => { const r = i % 2 ? 55 : 59, a = (i / 56) * 2 * Math.PI; return `${f(60 + r * Math.cos(a))},${f(60 + r * Math.sin(a))}`; }).join(" ");

/** The data seal. A picture of the approval state the server reports; the words beside it carry the meaning. */
export function Seal({ state, size = 160 }: { state: SealState; size?: number }) {
  const id = useId().replace(/[^a-zA-Z0-9]/g, "");
  const open = state === "not_approved", small = size < 60;
  const face = (
    <>
      {open ? <circle cx="60" cy="60" r="56" fill="var(--paper)" stroke="var(--ink)" strokeWidth={small ? 9 : 3} strokeDasharray={small ? undefined : "7 6"} /> : <polygon points={ROSETTE} fill="var(--ink)" />}
      {!(open && small) && <circle cx="60" cy="60" r="50" fill="none" stroke={open ? "var(--ink)" : "var(--paper)"} strokeWidth="1.5" />}
      {!small && <text fill={open ? "var(--muted)" : "var(--paper)"} fontSize="10" letterSpacing="1.2"><textPath href={`#${id}r`} startOffset="0">{open ? "AWAITING APPROVAL · LOGISEAL · " : "SHIPMENT DATA · LOGISEAL · DATA · "}</textPath></text>}
      <circle cx="60" cy="60" r={small ? 42 : 35} fill={open ? "none" : "var(--paper)"} stroke="var(--ink)" strokeWidth={open && !small ? 1.5 : 0} />
      {state === "approved" && <path d={small ? "M38 61 54 78 84 43" : "M46 54 56 64 75 43"} fill="none" stroke="var(--ink)" strokeWidth={small ? 13 : 7} />}
      {state === "superseded" && <path d={small ? "M42 42 78 78M78 42 42 78" : "M48 39 72 63M72 39 48 63"} fill="none" stroke="var(--ink)" strokeWidth={small ? 13 : 7} />}
      {!small && <text x="60" y={open ? 64 : 81} textAnchor="middle" fontSize={open ? 13 : 12.5} fill={open ? "var(--muted)" : "var(--ink)"}>{open ? "NOT SEALED" : state === "approved" ? "SEALED" : "BROKEN"}</text>}
    </>
  );
  return (
    <svg className={`seal ${state}`} width={size} height={size} viewBox="0 0 120 120" aria-hidden="true">
      <defs>
        <path id={`${id}r`} d="M60 18a42 42 0 1 1-.01 0" />
        <clipPath id={`${id}a`}><polygon points={`-30,-12 ${CRACK} -30,132`} /></clipPath>
        <clipPath id={`${id}b`}><polygon points={`150,-12 ${CRACK} 150,132`} /></clipPath>
      </defs>
      {state === "superseded" ? <><g className="h1"><g clipPath={`url(#${id}a)`}>{face}</g></g><g className="h2"><g clipPath={`url(#${id}b)`}>{face}</g></g></> : face}
    </svg>
  );
}
