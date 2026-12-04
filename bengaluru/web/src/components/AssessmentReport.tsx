import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { Printer, X } from "lucide-react";
import type { Report } from "../lib/api";
import type { CorridorResult, CorridorRequest } from "../lib/corridor";
import type { Aoi } from "../lib/store";
import ReportVersions, { reportTime } from "./ReportVersions";
import { ScenarioComparison } from "./SessionObservations";

export type ReportSelection =
  | { kind: "city"; aoi: Aoi; analysis: Report }
  | { kind: "sinthan"; analysis: CorridorResult; input: CorridorRequest; groups: Record<string, string> };

export interface ReportDraft {
  selection: ReportSelection;
  createdAt: string;
  mapImage?: string;
  preparing: boolean;
  autoPrint: boolean;
}

export default function AssessmentReport({ draft, onClose }: { draft: ReportDraft; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const printable = useRef<HTMLDivElement>(null);
  const autoPrinted = useRef(false);

  useEffect(() => {
    if (dialog.current && !dialog.current.open) dialog.current.showModal();
  }, []);

  async function print() {
    const img = printable.current?.querySelector("img");
    if (img) await img.decode().catch(() => undefined);
    if (!dialog.current?.open) return;
    const title = document.title;
    const name = draft.selection.kind === "city" ? draft.selection.aoi.label : draft.selection.analysis.name;
    document.title = name + " - GeoRisk Atlas";
    try { window.print(); } finally { document.title = title; }
  }

  useEffect(() => {
    if (!draft.preparing && draft.autoPrint && !autoPrinted.current) {
      autoPrinted.current = true;
      void print();
    }
  }, [draft.preparing, draft.autoPrint]);

  return createPortal(<>
    <dialog ref={dialog} role="dialog" className="atlas-report-dialog" aria-label="Assessment report preview" onClose={onClose}>
      <header className="atlas-report-toolbar">
        <h2>Assessment report</h2>
        <button className="btn primary sm" disabled={draft.preparing} onClick={() => void print()}>
          <Printer size={15} />Print or save PDF
        </button>
        <button className="icon-btn" aria-label="Close report preview" autoFocus onClick={() => dialog.current?.close()}><X size={20} /></button>
      </header>
      <div className="atlas-report-preview">
        {draft.preparing && <p className="atlas-report-status" role="status">Preparing map snapshot…</p>}
        <ReportDocument draft={draft} />
      </div>
    </dialog>
    <div ref={printable} className="atlas-print"><ReportDocument draft={draft} /></div>
  </>, document.body);
}

function ReportDocument({ draft }: { draft: ReportDraft }) {
  const { selection, mapImage, createdAt } = draft;
  const analysis = selection.analysis;
  const title = selection.kind === "city" ? selection.aoi.label : selection.analysis.name;
  const region = selection.kind === "city" ? "Greater Bengaluru" : "Sinthan Pass · NH-244";
  const kind = selection.kind === "city" ? "Area screening report" :
    selection.analysis.length_m != null ? "Corridor screening report" : "Location or area screening report";
  return <article className="atlas-document">
    <header className="atlas-document-head">
      <p className="atlas-document-brand">GeoRisk Atlas · {region}</p>
      <h1>{title}</h1>
      <p>{kind} · Created {reportTime(createdAt)}</p>
      <ReportVersions data={selection.kind === "city" ? "v" + analysis.data_version : analysis.data_version}
        model={analysis.model_version} updated={analysis.data_updated_at} generated={analysis.generated_at} />
    </header>
    {mapImage && <figure className="atlas-document-map">
      <img src={mapImage} alt="Atlas map view captured when the report was generated" />
      <figcaption>{selection.kind === "city" ?
        (analysis.scenario ? "Baseline map at report generation" : "Map view at report generation") + " · © OpenStreetMap contributors · Esri where satellite imagery is shown." :
        "Map view at report generation · © OpenStreetMap contributors · Copernicus DEM · Esri where satellite imagery is shown."}</figcaption>
    </figure>}
    {analysis.scenario && <ScenarioComparison scenario={analysis.scenario} value={selection.kind === "city" ? selection.analysis.overall.score :
      selection.analysis.items.find((item) => item.id === selection.analysis.top_ids[0])?.score} />}
    {selection.kind === "city" ? <CityAnalysis analysis={selection.analysis} /> : <CorridorAnalysis selection={selection} />}
    <footer>GeoRisk Atlas screening assessment · Scores support prioritisation and field review.</footer>
  </article>;
}

const scoreText = (score: number | null | undefined) => score == null ? "Unavailable" : score.toFixed(1);
const percent = (value: number | undefined) => value == null ? "Unavailable" : value + "%";

function CityAnalysis({ analysis: r }: { analysis: Report }) {
  const f = r.features;
  return <>
    <section>
      <h2>Area summary</h2>
      <dl className="atlas-document-metrics">
        <div><dt>Overall screening score</dt><dd>{scoreText(r.overall.score)}{r.overall.score != null ? " / 100" : ""}</dd></div>
        <div><dt>Risk level</dt><dd>{r.overall.level ?? "Unavailable"}{r.overall.grade ? " · Grade " + r.overall.grade : ""}</dd></div>
        <div><dt>Selected area</dt><dd>{r.aoi.area_km2.toFixed(3)} km²</dd></div>
        <div><dt>Area inside city boundary</dt><dd>{percent(r.aoi.coverage_pct)}</dd></div>
        <div><dt>Grid cells</dt><dd>{r.aoi.cells.toLocaleString("en-IN")}</dd></div>
        {r.aoi.buffer_m != null && <div><dt>Point buffer</dt><dd>{r.aoi.buffer_m} m</dd></div>}
      </dl>
      {r.aoi.wards.length > 0 && <p><b>Wards</b> {r.aoi.wards.join(", ")}</p>}
      {r.aoi.coverage_pct != null && r.aoi.coverage_pct < 100 && <p>The scores reflect the portion inside Greater Bengaluru.</p>}
    </section>
    <section>
      <h2>Key findings</h2>
      {r.highlights.length ? <ul>{r.highlights.map((item, index) => <li key={index}>{item.text} <small>({item.provenance}{item.provenance === "derived" && item.derivation ? " · " + item.derivation : ""})</small></li>)}</ul> :
        <p>The assessment returned no highlighted findings.</p>}
    </section>
    <section>
      <h2>Area features</h2>
      <dl className="atlas-document-metrics">
        <div><dt>Mapped buildings</dt><dd>{f.buildings.toLocaleString("en-IN")}</dd></div>
        <div><dt>Buildings in lake or drain buffers</dt><dd>{f.encroaching_buildings.toLocaleString("en-IN")}</dd></div>
        <div><dt>Mapped drains</dt><dd>{f.drains_km.toFixed(1)} km</dd></div>
        <div><dt>Nearest hospital</dt><dd>{facility(f.nearest_hospital)}</dd></div>
        <div><dt>Nearest fire station</dt><dd>{facility(f.nearest_fire_station)}</dd></div>
      </dl>
    </section>
    <section>
      <h2>Category scores</h2>
      {r.score_adjustment && <p>Custom parameter weights. Default assessment score {scoreText(r.score_adjustment.default_score)} / 100.</p>}
      <p>Multiply each indicator score by its weight, add the products, and divide by the sum of weights in its category. Apply the same calculation to the category scores and model weights below. Missing scores are skipped.</p>
      <table><thead><tr><th scope="col">Risk category</th><th scope="col">Score / 100</th><th scope="col">Weight</th><th scope="col">Level</th></tr></thead>
        <tbody>{r.categories.map((category) => <tr key={category.key}><td>{category.label}</td><td>{scoreText(category.score)}</td>
          <td>{Math.round(category.weight * 100)}%</td><td>{category.level ?? "Unavailable"}</td></tr>)}</tbody></table>
    </section>
    <section>
      <h2>Indicator evidence</h2>
      {r.categories.map((category) => <section key={category.key}>
        <h3>{category.label}</h3>
        <table className="atlas-evidence atlas-city-evidence"><thead><tr><th scope="col">Indicator</th><th scope="col">Value</th><th scope="col">Score / 100</th><th scope="col">Evidence and source</th></tr></thead>
          <tbody>{category.params.map((p) => <tr key={p.key}>
            <td>{p.label}</td><td>{p.provenance === "synthetic" && !p.session_input ? "Unverified" : p.display}</td>
            <td>{scoreText(p.score)}{p.score != null && p.default_weight != null && <small className="atlas-source-note">Weight {p.weight ?? p.default_weight}</small>}</td><td>{p.session_input && <small>Session CSV · </small>}<EvidenceLabel provenance={p.provenance} method={p.derivation} />
              {p.score != null && p.good != null && p.bad != null && <small className="atlas-source-note">0 points at {p.good} · 100 points at {p.bad}{p.unit && ` (${p.unit})`}. Values between these thresholds score linearly.</small>}
              {p.sources?.map((source) => <div key={source.label}>
                {source.url ? <a href={source.url}>{source.source}</a> : source.source}
                {source.as_of && <small> · As of {source.as_of}</small>}
                {source.loaded_at && <small> · Loaded {reportTime(source.loaded_at)}</small>}
                {source.note && <small className="atlas-source-note">{source.note}</small>}
              </div>)}</td>
          </tr>)}</tbody></table>
      </section>)}
    </section>
  </>;
}

function facility(value: Report["features"]["nearest_hospital"]) {
  return value ? (value.name ? value.name + " · " : "") + Math.round(value.distance_m) + " m" : "Unavailable";
}

function CorridorAnalysis({ selection }: { selection: Extract<ReportSelection, { kind: "sinthan" }> }) {
  const { analysis: r, input, groups } = selection;
  const ranked = [...r.items].sort((a, b) => (a.rank ?? Infinity) - (b.rank ?? Infinity));
  const lead = ranked[0];
  const corridor = r.length_m != null;
  const columns = lead?.parameters ?? [];
  const watch = r.items.filter((item) => item.watch).length;
  return <>
    <section>
      <h2>{corridor ? "Corridor summary" : "Assessment summary"}</h2>
      <dl className="atlas-document-metrics">
        <div><dt>{corridor ? "Highest segment score" : "Screening score"}</dt>
          <dd>{scoreText(lead?.score)}{lead?.score != null ? " / 100 · " + lead.band : ""}</dd></div>
        <div><dt>Main risk driver</dt><dd>{lead?.driver ?? "Unavailable"}</dd></div>
        {corridor ? <>
          <div><dt>Length</dt><dd>{(r.length_m! / 1000).toFixed(2)} km</dd></div>
          <div><dt>Buffer per side</dt><dd>{input.buffer_m} m</dd></div>
          <div><dt>Segment length</dt><dd>{input.segment_m} m</dd></div>
          <div><dt>Segments scored</dt><dd>{r.items.filter((item) => item.score != null).length} of {r.items.length}</dd></div>
        </> : <>
          <div><dt>Footprint</dt><dd>{lead?.area_km2?.toFixed(3) ?? "Unavailable"} km²</dd></div>
          <div><dt>Inside data pack</dt><dd>{percent(lead?.coverage_pct)}</dd></div>
        </>}
      </dl>
      <p><b>Owner weights</b> {Object.entries(input.weights).map(([key, value]) => (groups[key] ?? key) + " " + value).join(" · ")}</p>
    </section>
    {r.rainfall_mode !== "off" && <section>
      <h2>Rainfall watch</h2>
      {r.weather ? <>
        <p>{r.weather.rain_next_24h_mm.toFixed(1)} mm over 24 h · {r.weather.mode} · {r.weather.source}</p>
        <p>{watch} {watch === 1 ? "segment" : "segments"} on watch · Threshold {r.rain_threshold_mm} mm and landslide class 4 or 5.</p>
        <p>{r.weather.valid_from ? "Forecast window " + reportTime(r.weather.valid_from) + " to " + reportTime(r.weather.valid_to) :
          "Forecast fetched " + reportTime(r.weather.fetched_at)}</p>
      </> : <p>Forecast unavailable. Watch status unknown.</p>}
    </section>}
    {corridor && <section>
      <h2>Segment ranking</h2>
      <table aria-label="All corridor segments ranked by risk"><thead><tr>
        <th scope="col">Rank</th><th scope="col">Segment</th><th scope="col">Chainage</th><th scope="col">Score / 100</th><th scope="col">Main driver</th>
        <th scope="col">Coverage</th>{r.rainfall_mode !== "off" && <th scope="col">Watch</th>}
      </tr></thead><tbody>{ranked.map((item) => <tr key={item.id}>
        <td>{item.rank ?? "—"}</td><td>{item.id}</td><td>{chainage(item.start_m)} – {chainage(item.end_m)}</td>
        <td>{scoreText(item.score)}</td><td>{item.driver ?? "Unavailable"}</td><td>{percent(item.coverage_pct)}</td>
        {r.rainfall_mode !== "off" && <td>{item.watch ? "On watch" : r.weather ? "—" : "Unknown"}</td>}
      </tr>)}</tbody></table>
    </section>}
    {corridor && <section>
      <h2>Indicator values and scores by segment</h2>
      <p>Each entry shows the source value and its indicator score out of 100.</p>
      <table className="atlas-segment-matrix" aria-label="Indicators for every segment"><thead><tr>
        <th scope="col">Segment</th>{columns.map((p) => <th key={p.id} scope="col">{shortLabel[p.id] ?? p.label}</th>)}
      </tr></thead><tbody>{r.items.map((item) => <tr key={item.id}>
        <th scope="row">{item.id}</th>{columns.map((column) => {
          const p = item.parameters.find((candidate) => candidate.id === column.id);
          return <td key={column.id}>{p?.display ?? "Unavailable"}
              {p?.session_input && <small className="atlas-source-note">Session CSV · {p.provenance === "synthetic" ? "Synthetic" : "Observed"}</small>}
              {p?.score != null && <small className={"atlas-source-note " + p.provenance}>{scoreText(p.score)} / 100</small>}
          </td>;
        })}
      </tr>)}</tbody></table>
    </section>}
    <section>
      <h2>{corridor ? "Indicator sources" : "Indicator evidence"}</h2>
      <table className="atlas-evidence">
        <thead><tr><th scope="col">Indicator</th>{!corridor && <><th scope="col">Value</th><th scope="col">Score / 100</th></>}
          <th scope="col">Source and date</th><th scope="col">Method</th></tr></thead>
        <tbody>{columns.map((p) => {
          const sources = [...new Map(r.items.flatMap((item) => item.parameters.filter((parameter) => parameter.id === p.id))
            .map((parameter) => [[parameter.source, parameter.as_of, parameter.provenance].join("|"), parameter])).values()];
          const derived = sources.find((source) => source.provenance === "derived" && source.derivation);
          return <tr key={p.id}><td>{p.label}</td>{!corridor && <><td>{p.display}</td><td>{scoreText(p.score)}</td></>}
            <td>{sources.map((source, index) => <div key={index}>
              {(source.provenance !== "derived" || !source.derivation) && <EvidenceLabel provenance={source.provenance} />}
              {source.source_url ? <a href={source.source_url}>{source.source ?? source.label}</a> : source.source ?? "Source unavailable"}
              {source.as_of && <small className="atlas-source-note">As of {source.as_of}</small>}
            </div>)}</td><td>{derived && <div className="atlas-derived-method"><EvidenceLabel provenance="derived" method={derived.derivation} /></div>}{p.method}</td></tr>;
        })}</tbody>
      </table>
    </section>
  </>;
}

function EvidenceLabel({ provenance, method }: { provenance: string; method?: string | null }) {
  return <><span className={"atlas-evidence-label " + provenance}>{provenance}</span>{provenance === "derived" && method && <span>{method}</span>}</>;
}

const shortLabel: Record<string, string> = {
  slope: "Slope", landslide: "Landslide", cracks: "Cracks", drainage: "Drainage", groundwater: "Groundwater", flood: "Flood proxy", seismic: "Seismic",
};

function chainage(m?: number) {
  if (m == null) return "—";
  const metres = Math.round(m);
  return Math.floor(metres / 1000) + "+" + String(metres % 1000).padStart(3, "0");
}
