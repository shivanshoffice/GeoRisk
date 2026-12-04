import { useEffect, useState } from "react";
import { Box, Check, ChevronDown, Map, Satellite } from "lucide-react";
import type { Layer, Param } from "../lib/api";
import { useStore } from "../lib/store";
import { ProvDot } from "./ui";

const GROUPS = [
  ["score", "Composite risk"], ["flood", "Flood & water"], ["ground", "Ground & geology"],
  ["legal", "Encroachment & legal"], ["climate", "Urban & climate"], ["access", "Access & response"],
];
const OVERLAYS: Record<string, string> = {
  wards: "#6f8496", road: "#7f92a4", lake: "#4298c9", drain: "#3889a8", lost_lake: "#9078bc",
  lake_buffer: "#5bb8cb", drain_buffer: "#549eb2", building: "#708090", encroachment: "#be5670",
  hotspot: "#4c9cb8", hospital: "#2a9678", fire_station: "#c66267",
};

export default function LayerPanel({ params, layers, onAreaMode }: { params: Param[]; layers: Layer[]; onAreaMode?: () => void }) {
  const { active, overlays, basemap, threeD, set, toggleOverlay } = useStore();
  const current = params.find((item) => item.key === active)?.category ?? "score";
  const [group, setGroup] = useState(current);
  useEffect(() => setGroup(current), [current]);
  const surfaces = params.filter((item) => item.category === group)
    .sort((a, b) => Number(b.key === "risk_overall") - Number(a.key === "risk_overall"));
  const ordered = Object.keys(OVERLAYS).flatMap((kind) => layers.filter((item) => item.kind === kind && item.count > 0));

  return (
    <div className="layer-workspace">
      <div className="layer-controls">
        <section>
          <div className="section-heading"><h3>Risk surface</h3></div>
          {onAreaMode ? <div className="ward-layer-note">
            <p>Weighted ward risk</p>
            <button className="text-button" onClick={onAreaMode}>Choose an area risk surface</button>
          </div> : <>
          <label className="layer-select">
            <select value={group} onChange={(event) => setGroup(event.target.value)} aria-label="Risk indicator group">
              {GROUPS.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select><ChevronDown size={15} />
          </label>
          <div className="surface-choices" aria-label="Risk surfaces">
            {surfaces.map((p) => (
              <button key={p.key} onClick={() => set({ active: p.key })} aria-pressed={active === p.key}
                aria-label={p.label.replace(/ score$/, "")} title={p.derivation ?? p.hint}>
                <ProvDot p={p.provenance} size={8} /><span>{p.label.replace(/ score$/, "")}</span>
                {active === p.key && <Check size={16} />}
              </button>
            ))}
          </div>
          </>}
        </section>
        <section>
          <div className="section-heading"><h3>Map overlays</h3><span>{ordered.filter((item) => overlays[item.kind]).length} visible</span></div>
          <div className="overlay-choices">
            {ordered.map((item) => (
              <label key={item.kind}>
                <input type="checkbox" checked={!!overlays[item.kind]} onChange={() => toggleOverlay(item.kind)} />
                <i style={{ background: OVERLAYS[item.kind] }} />
                <span>{item.label}</span>
                {item.provenance === "synthetic" && <span className="overlay-synthetic">Synthetic</span>}
                <small>{item.count.toLocaleString("en-IN")}</small>
              </label>
            ))}
          </div>
        </section>
      </div>
      <div className="basemap-controls">
        <div className="seg small" role="group" aria-label="Basemap">
          <button aria-pressed={basemap === "streets"} className={basemap === "streets" ? "on" : ""} onClick={() => set({ basemap: "streets" })}><Map size={15} />Street</button>
          <button aria-pressed={basemap === "satellite"} className={basemap === "satellite" ? "on" : ""} onClick={() => set({ basemap: "satellite" })}><Satellite size={15} />Satellite</button>
        </div>
        <button className={`toggle ${threeD ? "on" : ""}`} aria-pressed={threeD} onClick={() => set({ threeD: !threeD })}><Box size={15} />3D</button>
      </div>
    </div>
  );
}
