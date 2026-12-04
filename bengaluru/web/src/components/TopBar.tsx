import { ChartNoAxesCombined, Database, ExternalLink, Layers3, ListOrdered, Map } from "lucide-react";
import type { Region } from "../lib/corridor";
import { useStore } from "../lib/store";

const NAV = [
  { id: "map", name: "Assessment map", label: "Map", icon: Map },
  { id: "dashboard", name: "City dashboard", label: "Dashboard", icon: ChartNoAxesCombined },
  { id: "data", name: "Data catalogue", label: "Catalogue", icon: Database },
  { id: "batch", name: "Batch assets", label: "Batch assets", icon: ListOrdered },
] as const;

const REGIONS = [
  { id: "bengaluru", name: "Greater Bengaluru" },
  { id: "sinthan", name: "Sinthan Pass" },
] as const;

export default function TopBar({ region, selectRegion, onOpenData }: {
  region: Region;
  selectRegion: (region: Region) => void;
  onOpenData: () => void;
}) {
  const { view, set } = useStore();
  return (
    <header className="workspace-top">
      <button className="workspace-brand" onClick={() => set({ view: "map" })} aria-label="GeoRisk Atlas home">
        <span className="workspace-mark"><Layers3 size={19} strokeWidth={1.8} /></span>
        <span>GeoRisk <b>Atlas</b></span>
      </button>
      <nav className="workspace-nav" aria-label="Workspace navigation">
        {NAV.filter(({ id }) => id !== "dashboard" || region === "bengaluru").map(({ id, name, label, icon: Icon }) => (
          <button key={id} onClick={() => { set({ view: id }); if (id === "data") onOpenData(); }}
            aria-current={view === id ? "page" : undefined} aria-label={name} title={name}>
            <Icon size={16} /><span>{label}</span>
          </button>
        ))}
      </nav>
      <div className="workspace-context">
        <div className="seg region-switch" role="group" aria-label="Assessment region">
          {REGIONS.map(({ id, name }) => <button key={id} type="button" aria-pressed={region === id}
            className={region === id ? "on" : ""} onClick={() => selectRegion(id)}>{name}</button>)}
        </div>
        {region === "bengaluru" && <a className="nav-api icon-btn" href="/api/docs" target="_blank"
          rel="noreferrer" aria-label="API documentation" title="API documentation"><ExternalLink size={16} /></a>}
      </div>
    </header>
  );
}
