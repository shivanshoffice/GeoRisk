import { useEffect, useRef, useState } from "react";
import { MapPin, Mountain, Route, Satellite, Upload } from "lucide-react";
import { CORRIDOR_ENDPOINT, type Corridor, type Evidence, type Segment } from "../lib/corridor";
import { CORRIDOR_COLORS, corridorColor } from "../map/corridorLayers";
import RainfallWatch from "./RainfallWatch";
import { ReportVersionDetails } from "./ReportVersions";
import OwnerWeights from "./OwnerWeights";
import { useStore } from "../lib/store";
import { DerivedMethod } from "./ui";
import { ScenarioComparison, SessionInput } from "./SessionObservations";

export function CorridorTools({ corridor }: { corridor: Corridor }) {
  const file = useRef<HTMLInputElement>(null);
  const drawing = corridor.draft !== null;
  return <div className="map-tools">
    <div className="dock corridor-dock" aria-label="Corridor tools">
      <button className="dock-btn" aria-pressed={drawing} onClick={() => corridor.setDraft(drawing ? null : [])}><Route size={15} />Draw road</button>
      <button className="btn primary upload-button" disabled={drawing || corridor.loading} onClick={() => file.current?.click()}><Upload size={15} />Upload KML or GeoJSON</button>
      <button className="dock-btn" disabled={!corridor.sampleReady} onClick={corridor.openSample}>Load sample</button>
      <button className="dock-btn" disabled={!corridor.meta} onClick={corridor.openReference}><MapPin size={15} />Reference pin</button>
      <input ref={file} type="file" aria-label="Corridor geometry file" accept=".kml,.geojson,.json" hidden onChange={(event) => {
        const upload = event.target.files?.[0];
        event.target.value = "";
        if (upload) void corridor.importFile(upload);
      }} />
    </div>
    {drawing && <div className="drawing-guide" role="status">
      Click the map to add road vertices.
      <button className="text-button" disabled={(corridor.draft?.length ?? 0) < 2} onClick={corridor.finish}>Finish road</button>
      <button className="text-button" onClick={() => corridor.setDraft(null)}>Cancel</button>
    </div>}
  </div>;
}

export function CorridorBasemap() {
  const { corridorBasemap, set } = useStore();
  return <div className="seg small corridor-basemap" role="group" aria-label="Sinthan Pass basemap">
        <button aria-pressed={corridorBasemap === "terrain"} className={corridorBasemap === "terrain" ? "on" : ""}
          onClick={() => set({ corridorBasemap: "terrain" })}><Mountain size={14} />Terrain</button>
        <button aria-pressed={corridorBasemap === "satellite"} className={corridorBasemap === "satellite" ? "on" : ""}
          onClick={() => set({ corridorBasemap: "satellite" })}><Satellite size={14} />Satellite</button>
      </div>;
}

export function CorridorLegend() {
  return <div className="legend corridor-legend" aria-label="Segment risk legend">
    <div className="legend-title">Segment risk</div>
    <div className="corridor-ramp" aria-hidden="true">{CORRIDOR_COLORS.map((color) => <span key={color} style={{ background: color }} />)}</div>
    <div className="legend-scale"><span>Very low</span><span>Very high</span></div>
    <div className="corridor-legend-notes"><span>Gray · No score</span><span>Violet · Reference pin</span><span className="watch-legend">Dashed blue · Watch</span></div>
  </div>;
}

function chainage(value: number) {
  const metres = Math.round(value);
  return Math.floor(metres / 1000) + "+" + String(metres % 1000).padStart(3, "0");
}

function segmentTitle(item: Segment) {
  return item.start_m == null || item.end_m == null ? "Selected location or area" :
    item.id + " · CH " + chainage(item.start_m) + "–" + chainage(item.end_m);
}

function SourceDetails({ evidence }: { evidence: Evidence }) {
  const provenance = { real: "Published", derived: "Derived", synthetic: "Synthetic", unavailable: "No data" }[evidence.provenance];
  return <div className="corridor-source">
    <p>{(evidence.provenance !== "derived" || !evidence.derivation) && <span className={"prov-badge " + evidence.provenance}>{provenance}</span>} {evidence.source ?? "Source unavailable"}</p>
    <p>{evidence.as_of ? "As of " + evidence.as_of : "Source date unavailable"}</p>
    <p>{evidence.method}</p>
    {evidence.source_url && <a className="text-button" href={evidence.source_url} target="_blank" rel="noreferrer">Open source</a>}
  </div>;
}

export function CorridorInspector({ corridor, showData }: { corridor: Corridor; showData: boolean }) {
  const [section, setSection] = useState<"segments" | "weights" | "watch" | "api">("segments");
  const { result, selected, current, weights } = corridor;
  const evidenceRef = useRef<HTMLElement>(null);
  useEffect(() => setSection("segments"), [corridor.geometry, corridor.selection]);
  useEffect(() => {
    if (section !== "segments" || !corridor.selection || showData) return;
    const frame = requestAnimationFrame(() => evidenceRef.current?.scrollIntoView({ block: "nearest" }));
    return () => cancelAnimationFrame(frame);
  }, [section, corridor.selection, showData]);
  const top = result?.top_ids.flatMap((id) => result.items.filter((item) => item.id === id)) ?? [];
  return <section className="report open corridor-report" aria-label="Corridor assessment">
    {corridor.loading && <div className="progress" />}
    <div className="report-head">
      <div><h2>{showData ? "Sinthan Pass data catalogue" : result?.name ?? "Sinthan Pass approach"}</h2>
        <p className="sub">{showData ? "Frozen sources for the NH-244 corridor" : result?.length_m != null ?
          (result.length_m / 1000).toFixed(2) + " km · " + result.items.length + " segments" : "NH-244 · Anantnag, Jammu & Kashmir"}</p></div>
    </div>
    {!showData && result && <ReportVersionDetails data={result.data_version} model={result.model_version}
      updated={result.data_updated_at} generated={result.generated_at} />}
    {!showData && result?.scenario && <ScenarioComparison scenario={result.scenario}
      value={result.items.find((item) => item.id === result.top_ids[0])?.score} />}
    {!showData && <div className="report-tabs" role="group" aria-label="Corridor report sections">
      {([["segments", "Segments"], ["weights", "Owner weights"], ["watch", "Rainfall watch"], ["api", "API"]] as const).map(([key, label]) =>
        <button key={key} aria-pressed={section === key} onClick={() => setSection(key)}>{label}</button>)}
    </div>}
    <div className="assessment-scroll corridor-scroll">
      {corridor.error && <div className="error" role="alert">{corridor.error} <button className="text-button" onClick={corridor.retry}>Dismiss or retry</button></div>}
      {showData && corridor.meta?.sources.map((source) => <details className="parameter-detail" key={source.label}>
        <summary><span>{source.label}{source.provenance === "derived" && <DerivedMethod method={source.derivation} />}</span></summary>
        <SourceDetails evidence={source} />
      </details>)}
      {!showData && section === "segments" && <>
        <div className="corridor-settings">
          <label>Buffer per side<select value={corridor.buffer} onChange={(event) => corridor.setBuffer(+event.target.value)}>
            {[100, 250, 500, 1000].map((value) => <option key={value} value={value}>{value} m</option>)}
          </select></label>
          <label>Segment length<select value={corridor.segmentLength} onChange={(event) => corridor.setSegmentLength(+event.target.value)}>
            <option value={500}>500 m</option><option value={1000}>1 km</option>
          </select></label>
        </div>
        {!result && !corridor.error && <p className="muted" role="status">Loading the Sinthan Pass assessment…</p>}
      </>}
      {!showData && section === "weights" && corridor.meta && weights && <section className="assessment-section">
        <h3>Owner weights</h3>
        <OwnerWeights groups={corridor.meta.groups} weights={weights} onChange={corridor.setWeight} onReset={() => corridor.setWeights(undefined)} />
        {corridor.loading && <p className="muted small" role="status">Updating segment rankings…</p>}
      </section>}
      {!showData && (section === "segments" || section === "weights") && result?.length_m != null && <section className="assessment-section">
          <div className="section-heading"><h3>Top 5 riskiest segments</h3></div>
          <div className="corridor-ranks">{top.map((item) => <button key={item.id} type="button" aria-pressed={selected?.id === item.id}
            onClick={() => corridor.select(item.id)}>
            <span><b>{item.rank}. {segmentTitle(item)}</b><small>{item.driver ?? "No dominant driver"} {item.watch && <span className="watch-tag">Watch</span>}</small></span>
            <strong style={{ borderColor: corridorColor(item.score) }}>{item.score?.toFixed(1)}</strong>
          </button>)}</div>
          {top.length === 0 && <p className="muted">No segments have enough evidence for a score.</p>}
        </section>}
      {!showData && section === "segments" && selected && <section className="assessment-section corridor-evidence" ref={evidenceRef}>
          <div className="section-heading"><h3>Why this score</h3><strong style={{ borderColor: corridorColor(selected.score) }}>
            {selected.score == null ? "No score" : selected.score.toFixed(1) + " / 100"}
          </strong></div>
          <p className="muted corridor-selected">{segmentTitle(selected)} · {selected.band} · {selected.coverage_pct}% in data pack {selected.watch && <span className="watch-tag">On watch list</span>}</p>
          {result?.scenario && selected.baseline_score != null && <p className="muted corridor-selected">Selected segment before upload {selected.baseline_score.toFixed(1)}</p>}
          {selected.parameters.map((parameter) => <details className={"parameter-detail" + (parameter.provenance === "synthetic" ? " corridor-synthetic" : "")} key={parameter.id}>
            <summary><span>{parameter.label}</span><span>{parameter.display}</span><strong>{parameter.score?.toFixed(0) ?? "—"}</strong>
              {parameter.session_input && <SessionInput synthetic={parameter.provenance === "synthetic"} />}
              {parameter.provenance === "derived" && <DerivedMethod method={parameter.derivation} />}</summary>
            <SourceDetails evidence={parameter} />
            {parameter.contribution != null && <p className="corridor-contribution">Weighted contribution {parameter.contribution.toFixed(1)}</p>}
            {parameter.provenance === "synthetic" && <p className="corridor-contribution">{parameter.session_input ? "Used in this session scenario." : "Excluded from composite scoring."}</p>}
            {parameter.id === "flood" && selected.modelled_river_flood && <div className="corridor-source">
              <p>{selected.modelled_river_flood.mapped_cells ?
                "JRC 100-year model · " + selected.modelled_river_flood.mapped_cells + " mapped cells" :
                "JRC 100-year model · no mapped depth class in this footprint."}</p>
              {selected.modelled_river_flood.as_of && <p>As of {selected.modelled_river_flood.as_of}</p>}
              {selected.modelled_river_flood.source_url && <a className="text-button" href={selected.modelled_river_flood.source_url} target="_blank" rel="noreferrer">Open flood model source</a>}
            </div>}
          </details>)}
        </section>}
      {!showData && section === "watch" && <RainfallWatch corridor={corridor} segmentTitle={segmentTitle} onSelect={(id) => { corridor.select(id); setSection("segments"); }} />}
      {!showData && section === "api" && current && <section className="assessment-section corridor-api">
        <h3>POST {CORRIDOR_ENDPOINT}</h3><pre>{JSON.stringify(current.input, null, 2)}</pre>
        <h3>JSON response</h3><pre>{JSON.stringify(current.result, null, 2)}</pre>
      </section>}
    </div>
    {!showData && <div className="report-foot" aria-label="Corridor exports">
      {(["csv", "geojson", "pdf"] as const).map((format) => <button key={format} className="btn ghost sm" disabled={!corridor.canExport}
        onClick={() => void corridor.download(format)}>{format === "geojson" ? "GeoJSON" : format.toUpperCase()}</button>)}
    </div>}
  </section>;
}
