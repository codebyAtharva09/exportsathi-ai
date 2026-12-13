import { BrandMark } from "./illustrations";
import { useEffect, useState } from "react";
import { api } from "./api";
import type { Health } from "./api";
import { Icon } from "./ui";
import Dashboard from "./pages/Dashboard";
import Shipments from "./pages/Shipments";
import Workspace from "./pages/Workspace";
import Repository from "./pages/Repository";
import HsFinder from "./pages/HsFinder";
import Sources from "./pages/Sources";
import Radar from "./pages/Radar";
import Passport from "./pages/Passport";
import Masters from "./pages/Masters";
import HowWeCheck from "./pages/HowWeCheck";
import Quality from "./pages/Quality";
import { XportJob, XportRegister } from "./pages/Xport";
import Welcome from "./pages/Welcome";
import NewShipment from "./pages/NewShipment";

/** Tiny hash router: #/ , #/shipments , #/shipments/12 , #/repository , #/hs */
function useRoute() {
  const [hash, setHash] = useState(window.location.hash || "#/welcome");
  useEffect(() => {
    const on = () => setHash(window.location.hash || "#/welcome");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash.replace(/^#/, "").split("?")[0] || "/";
}
export const go = (path: string) => { window.location.hash = path; };

/* Embedded view: ?embed=1, or embed=1 in the hash. The hash changes with every page, so keep the flag in the address itself. */
const EMBED = /[?&]embed=1(&|$)/.test(window.location.search) || window.location.hash.includes("embed=1");
if (EMBED && !/[?&]embed=1(&|$)/.test(window.location.search)) window.history.replaceState(null, "", `?embed=1${window.location.hash}`);

const NAV = [
  { path: "/", label: "Overview", icon: "home" },
  { path: "/shipments", label: "Shipments", icon: "ship" },
  { path: "/xport", label: "XportPRO replica", icon: "layers" },
  { path: "/hs", label: "HS code finder", icon: "tag" },
  { path: "/radar", label: "Regulatory updates", icon: "clock" },
  { path: "/passport", label: "Registrations", icon: "check" },
  { path: "/repository", label: "Documents", icon: "search" },
  { path: "/masters", label: "Masters", icon: "doc" },
  { path: "/sources", label: "Official sources", icon: "shield" },
  { path: "/how", label: "How we check", icon: "grid" },
] as const;

export default function App() {
  const route = useRoute();
  const [health, setHealth] = useState<Health | null>(null);
  const [menu, setMenu] = useState(false);
  useEffect(() => setMenu(false), [route]);
  useEffect(() => { api.health().then(setHealth).catch(() => setHealth(null)); }, []);

  const m = route.match(/^\/shipments\/(\d+)/);
  const job = route.match(/^\/xport\/(\d+)/);
  let page = <Dashboard />, crumb = "Overview";
  if (route !== "/") { page = <div className="page-head"><div><h1>Page not found</h1><p>There is no page at this address. <a href="#/">Go to the overview</a></p></div></div>; crumb = "Not found"; }
  if (m) { page = <Workspace key={m[1]} id={Number(m[1])} />; crumb = "Shipments / Shipment"; }
  else if (route.startsWith("/shipments")) { page = <Shipments />; crumb = "Shipments"; }
  else if (job) { page = <XportJob key={job[1]} id={Number(job[1])} />; crumb = "XportPRO replica / Job"; }
  else if (route.startsWith("/xport")) { page = <XportRegister />; crumb = "XportPRO replica"; }
  else if (route.startsWith("/new")) { page = <NewShipment />; crumb = "New shipment"; }
  else if (route.startsWith("/repository")) { page = <Repository />; crumb = "Documents"; }
  else if (route.startsWith("/hs")) { page = <HsFinder />; crumb = "HS code finder"; }
  else if (route.startsWith("/sources")) { page = <Sources />; crumb = "Official sources"; }
  else if (route.startsWith("/radar")) { page = <Radar />; crumb = "Regulatory updates"; }
  else if (route.startsWith("/passport")) { page = <Passport />; crumb = "Registrations"; }
  else if (route.startsWith("/quality")) { page = <Quality />; crumb = "Accuracy"; }
  else if (route.startsWith("/how")) { page = <HowWeCheck />; crumb = "How we check"; }
  else if (route.startsWith("/masters")) { page = <Masters />; crumb = "Masters"; }

  // The public entry page has its own header and footer, outside the workspace shell.
  if (route.startsWith("/welcome")) return <Welcome />;

  // Embedded in another page: no sidebar or top bar.
  if (EMBED) return <main className="content embed">{page}</main>;

  const active = (p: string) => (p === "/" ? route === "/" : route.startsWith(p) || (p === "/sources" && route.startsWith("/quality")));
  return (
    <div className="shell">
      <aside className={`sidebar ${menu ? "open" : ""}`}>
        <div className="brand">
          <a className="name" href="#/" aria-label="LogiSEAL, go to the overview"><BrandMark size={34} />LogiSEAL<small>No seal, no sail.</small></a>
          <button className="menu-btn" aria-expanded={menu} aria-controls="main-nav" onClick={() => setMenu(!menu)}>{menu ? "Close menu" : "Menu"}</button>
        </div>
        <nav className="nav" id="main-nav" aria-label="Main">
          {NAV.map((n) => <a key={n.path} href={`#${n.path}`} className={active(n.path) ? "active" : ""} aria-current={active(n.path) ? "page" : undefined}><Icon name={n.icon} />{n.label}</a>)}
        </nav>
        <div className="foot">
          <img src="/logithon_navy.png" alt="LogiTHON 3.0" />
          Team Regnum Carya, PS 02{!health && <><br />Server offline</>}
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <span className="crumbs"><span className="crumb-root">LogiSEAL</span><span className="sep">/</span><b>{crumb}</b></span>
          <div className="right">
            {health && <span className="hide-sm">Rules v{health.rule_version}</span>}
            <span className={`conn ${health ? "" : "off"}`}>{health ? "Connected" : "Server offline"}</span>
          </div>
        </header>
        <main className="content">{page}</main>
      </div>
    </div>
  );
}
