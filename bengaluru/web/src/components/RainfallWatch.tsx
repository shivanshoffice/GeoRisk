import type { Corridor, RainfallMode } from "../lib/corridor";
import { reportTime } from "./ReportVersions";

export default function RainfallWatch({ corridor, segmentTitle, onSelect }: {
  corridor: Corridor; onSelect: (id: string) => void; segmentTitle: (item: NonNullable<Corridor["selected"]>) => string;
}) {
  const { result, rainfall, setRainfall, selected } = corridor;
  const matchesMode = result?.rainfall_mode === rainfall;
  const forecast = matchesMode ? result?.weather : null;
  const flagged = matchesMode ? result?.items.filter((item) => item.watch) ?? [] : [];
  const threshold = result?.rain_threshold_mm ?? 50;

  return <section className="assessment-section rainfall-watch" aria-label="Rainfall watch">
    <div className="section-heading"><h3>Rainfall watch</h3></div>
    <label className="rainfall-mode">Forecast source
      <select value={rainfall} onChange={(event) => setRainfall(event.target.value as RainfallMode)}>
        <option value="off">Off</option>
        <option value="live" disabled={!corridor.meta?.live_weather}>Live Open-Meteo</option>
        <option value="archive">Archived forecast replay</option>
      </select>
    </label>
    <p className="muted">A regional forecast of {threshold} mm or more over 24 hours flags segments with landslide susceptibility class 4 or 5. This screening watch leaves risk scores unchanged.</p>
    {result && result.length_m == null ? <p className="muted">Assess a road to see watched segments.</p> :
      rainfall === "off" ? <p className="muted">Choose a forecast source to check the corridor.</p> :
      !matchesMode && corridor.loading ? <p role="status">Checking forecast…</p> :
      !forecast ? <p className="error" role="status">Forecast unavailable. Watch status is unknown.</p> : <>
        <p className="watch-reading"><strong>{forecast.rain_next_24h_mm.toFixed(1)} mm</strong> / 24 h · {forecast.mode}</p>
        <p className="muted">{forecast.source} · {forecast.valid_from ?
          reportTime(forecast.valid_from) + " to " + reportTime(forecast.valid_to) : "Fetched " + reportTime(forecast.fetched_at)}</p>
        <h4>Watch list · {flagged.length} {flagged.length === 1 ? "segment" : "segments"}</h4>
        {flagged.length ? <div className="corridor-ranks watch-ranks">{flagged.map((item) => <button key={item.id} type="button"
          aria-pressed={selected?.id === item.id} onClick={() => onSelect(item.id)}>
          <b>{segmentTitle(item)}</b><span className="watch-tag">Watch</span>
        </button>)}</div> : <p className="muted">{forecast.rain_next_24h_mm < threshold ?
          "Forecast rainfall is below the threshold." : "No segments meet the landslide criterion."}</p>}
      </>}
  </section>;
}
