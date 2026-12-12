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
import XportPro from "./pages/XportPro";
import NewShipment from "./pages/NewShipment";

/** Tiny hash router: #/ , #/shipments , #/shipments/12 , #/repository , #/hs */
function useRoute() {
  const [hash, setHash] = useState(window.location.hash || "#/");
  useEffect(() => {
    const on = () => setHash(window.location.hash || "#/");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash.replace(/^#/, "").split("?")[0] || "/";
}
export const go = (path: string) => { window.location.hash = path; };

const NAV = [
  { group: "Workspace" },
  { path: "/", label: "Dashboard", icon: "home" },
  { path: "/new", label: "New shipment request", icon: "plus" },
  { path: "/shipments", label: "Shipments", icon: "ship" },
  { group: "Intelligence" },
  { path: "/repository", label: "Document Repository", icon: "search" },
  { path: "/hs", label: "HS Code & Compliance", icon: "tag" },
  { path: "/sources", label: "Official Sources", icon: "shield" },
  { group: "Integrations" },
  { path: "/xportpro", label: "XportPRO Connector", icon: "link" },
] as const;

export default function App() {
  const route = useRoute();
  const [health, setHealth] = useState<Health | null>(null);
  useEffect(() => { api.health().then(setHealth).catch(() => setHealth(null)); }, []);

  const m = route.match(/^\/shipments\/(\d+)/);
  let page = <Dashboard />, crumb = "Dashboard";
  if (m) { page = <Workspace id={Number(m[1])} />; crumb = "Shipments / Workspace"; }
  else if (route.startsWith("/shipments")) { page = <Shipments />; crumb = "Shipments"; }
  else if (route.startsWith("/new")) { page = <NewShipment />; crumb = "New shipment request"; }
  else if (route.startsWith("/repository")) { page = <Repository />; crumb = "Document Repository"; }
  else if (route.startsWith("/hs")) { page = <HsFinder />; crumb = "HS Code & Compliance"; }
  else if (route.startsWith("/sources")) { page = <Sources />; crumb = "Official Sources"; }
  else if (route.startsWith("/xportpro")) { page = <XportPro />; crumb = "XportPRO Connector"; }

  // Embedded inside XportPRO: no sidebar or top bar, just the assistant.
  if (window.location.hash.includes("embed=1")) return <main className="content embed">{page}</main>;

  const active = (p: string) => (p === "/" ? route === "/" : route.startsWith(p));
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="name">ExportSathi <span>| Export Docs</span></div>
        </div>
        <nav className="nav">
          {NAV.map((n, i) => "group" in n
            ? <div className="group" key={i}>{n.group}</div>
            : <a key={n.path} href={`#${n.path}`} className={active(n.path) ? "active" : ""}><Icon name={n.icon} />{n.label}</a>)}
        </nav>
        <div className="foot">
          <img src="/logithon_white.png" alt="LogiTHON 3.0" />
          Team Regnum Carya, PS 02<br />
          {health ? <>Language model: {health.llm === "none" || health.llm.startsWith("off") ? "off (rules and OCR only)" : health.llm}</> : "Server offline"}
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <span className="crumbs">ExportSathi / <b>{crumb}</b></span>
          <div className="right">
            {health && <span>Rules v{health.rule_version}</span>}
            <span className={`conn ${health ? "" : "off"}`}>{health ? "Connected" : "Server offline"}</span>
            <img className="logo" src="/softlink_navy.png" alt="Softlink Global" />
          </div>
        </header>
        <main className="content">{page}</main>
      </div>
    </div>
  );
}
