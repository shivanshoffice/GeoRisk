import { useMemo, useState } from "react";
import {
  AlertTriangle, Building2, ChevronDown, Copy, Download, Droplets, Eye, Flame, Hospital, Landmark, MapPinned, Printer, Waves, X, Zap,
} from "lucide-react";
import type { Category, Report as R } from "../lib/api";
import type { useCityAssessment } from "../lib/cityAssessment";
import { categoryTerms } from "../lib/areaScoring";
import AreaScoring, { ParameterCalculation, formatOperand, WeightCalculation } from "./AreaScoring";
import { useStore } from "../lib/store";
import type { Aoi } from "../lib/store";
import { GRADE_COLOR, riskColor } from "../lib/theme";
import { DerivedMethod, Grade, ProvBadge, ProvDot, RiskBar, Skeleton } from "./ui";
import SatelliteRequest from "./SatelliteRequest";
import ReportArchive from "./ReportArchive";
import WeatherOutlook from "./WeatherOutlook";
import { ReportVersionDetails } from "./ReportVersions";
import { ScenarioComparison, SessionInput } from "./SessionObservations";

export default function Report({ assessment: q, onPrint }: {
  assessment: ReturnType<typeof useCityAssessment>;
  onPrint?: () => void;
}) {
  const { aoi, set } = useStore();
  const [section, setSection] = useState<ReportSection>("summary");
  const r = q.data;
  if (!aoi) return <div className="empty-assessment">
    <span><MapPinned size={25} /></span><h3>Select an area</h3>
    <p>Click the map, draw an outline, or upload a GeoJSON or KML file to start an assessment.</p>
    <button className="btn ghost" onClick={() => set({ tool: "polygon" })}>Draw a polygon</button>
  </div>;
  return (
    <section className="report open" aria-label="Area assessment report">
      {q.isFetching && <div className="progress" />}
      <div className="report-head">
        <div>
          <h2>{aoi.label}</h2>
          {r && !q.isPlaceholderData && <p className="sub">
            {r.aoi.cells.toLocaleString("en-IN")} grid cells · {r.aoi.area_km2 < 1 ? `${(r.aoi.area_km2 * 100).toFixed(1)} ha` : `${r.aoi.area_km2.toFixed(2)} km²`}
            {r.aoi.buffer_m ? ` · ${r.aoi.buffer_m} m radius` : ""}
            {r.aoi.wards.length > 0 && <> · {r.aoi.wards.slice(0, 2).join(", ")}{r.aoi.wards.length > 2 ? ` +${r.aoi.wards.length - 2}` : ""}</>}
          </p>}
        </div>
        <button className="icon-btn" onClick={() => set({ aoi: null })} aria-label="Clear area selection" title="Clear area selection"><X size={18} /></button>
      </div>

      {r && !q.isPlaceholderData && <ReportVersionDetails data={"v" + r.data_version} model={r.model_version}
        updated={r.data_updated_at} generated={r.generated_at} />}
      {r?.scenario && !q.isPlaceholderData && <ScenarioComparison scenario={r.scenario} value={r.overall.score} />}
      <div className="report-body" key={r?.id}>
        {q.isError && <div className="error" role="alert"><AlertTriangle size={16} />{(q.error as Error).message}
          <button className="text-button" onClick={() => void q.refetch()}>Retry</button></div>}
        {r && !q.isPlaceholderData && r.aoi.coverage_pct != null && r.aoi.coverage_pct < 100 &&
          <div className="error"><AlertTriangle size={16} />{r.aoi.coverage_pct}% of this AOI is inside Greater Bengaluru. The report uses that portion.</div>}
        {(!r && q.isLoading || q.isPlaceholderData) && <Loading />}
        {r && aoi && !q.isPlaceholderData && <Body r={r} aoi={aoi} actionsDisabled={q.isFetching} onPrint={onPrint}
          setParameterWeight={q.setParameterWeight} resetParameterWeights={q.resetParameterWeights} section={section} onSection={setSection} />}
      </div>
    </section>
  );
}

function Loading() {
  return (
    <div className="stack">
      <div className="hero"><div className="ring skeleton-ring" /><div className="stack" style={{ flex: 1 }}>{[70, 90, 60, 80, 50].map((w, i) => <Skeleton key={i} w={`${w}%`} />)}</div></div>
      {[0, 1, 2].map((i) => <Skeleton key={i} h={52} />)}
    </div>
  );
}

type ReportSection = "summary" | "scoring" | "evidence" | "tools";

function Body({ r, aoi, actionsDisabled, onPrint, setParameterWeight, resetParameterWeights, section, onSection }: {
  r: R; aoi: Aoi; actionsDisabled: boolean; onPrint?: () => void;
  setParameterWeight: (key: string, value: number) => void;
  resetParameterWeights: () => void;
  section: ReportSection;
  onSection: (section: ReportSection) => void;
}) {
  const { set, active } = useStore();
  const worst = useMemo(() => [...r.categories].sort((a, b) => (b.score ?? 0) - (a.score ?? 0))[0]?.key, [r]);
  const [open, setOpen] = useState<Record<string, boolean>>({ [worst]: true });
  const [notice, setNotice] = useState("");

  return (
    <div className="assessment-body">
      <div className="report-tabs" role="group" aria-label="Report sections">
        {([["summary", "Summary"], ["scoring", "Scoring"], ["evidence", "Evidence"], ["tools", "Report tools"]] as const).map(([key, label]) => (
          <button key={key} aria-pressed={section === key} onClick={() => onSection(key)}>{label}</button>
        ))}
      </div>
      <div className="assessment-scroll" key={section}>
      {section === "summary" && <>
      <section className="hero">
        <div className="score-readout">
          <strong>{r.overall.score ?? "—"}</strong>
          {r.overall.score != null && <span>/ 100</span>}
        </div>
        <div className="hero-side">
          <div className="score-label">Overall risk</div>
          <div className="level" style={{ color: r.overall.grade ? GRADE_COLOR[r.overall.grade] : undefined }}>{r.overall.level ?? "Unavailable"} {r.overall.grade && <Grade g={r.overall.grade} />}</div>
          {r.overall.peak != null && <div className="peak">{r.scenario || r.score_adjustment ? "Highest baseline grid cell" : "Highest grid cell"} <b>{Math.round(r.overall.peak)}</b></div>}
        </div>
      </section>
      <section className="assessment-section">
        <div className="section-heading"><h3>Risk by category</h3><button className="text-button" onClick={() => onSection("scoring")}>Adjust weights</button></div>
        {r.score_adjustment && <p className="muted small">Custom parameter weights · Default score {r.score_adjustment.default_score ?? "—"}</p>}
          <div className="catbars">
            {r.categories.map((c) => (
              <button key={c.key} className="catbar" onClick={() => { setOpen({ [c.key]: true }); onSection("evidence"); }}>
                <span>{c.label}</span><RiskBar score={c.score} thin /><b style={{ color: riskColor(c.score) }}>{c.score == null ? "–" : Math.round(c.score)}</b>
              </button>
            ))}
          </div>
      </section>

      {r.highlights.length > 0 && (
        <section className="assessment-section">
          <h3>Key findings</h3>
          <ul className="findings">
            {r.highlights.map((h, i) => (
              <li key={i}><button onClick={() => set({ active: h.key })}>
                <span className="fdot" style={{ background: riskColor(h.score ?? 80) }} />
                <span className="ftext">{h.text}{h.session_input && <SessionInput synthetic={h.provenance === "synthetic"} />}{h.provenance === "derived" && <DerivedMethod method={h.derivation} />}</span>
                <ProvDot p={h.provenance} size={7} />
              </button></li>
            ))}
          </ul>
        </section>
      )}

      <section className="assessment-section">
        <h3>Area features</h3>
        <div className="facts">
          <Fact icon={Building2} label="Buildings" value={r.features.buildings.toLocaleString("en-IN")} />
          <Fact icon={AlertTriangle} label="In lake/drain buffers" value={r.features.encroaching_buildings.toLocaleString("en-IN")}
            tone={r.features.encroaching_buildings > 0 ? "danger" : undefined} onClick={() => set({ active: "encroach_share" })} />
          <Fact icon={Waves} label="Lakes" value={r.features.lakes.length ? r.features.lakes.map((l) => l.name).slice(0, 2).join(", ") : "None"} />
          <Fact icon={Landmark} label="Lost lakes" value={r.features.lost_lakes.length ? r.features.lost_lakes.map((l) => l.name).join(", ") : "None"}
            tone={r.features.lost_lakes.length ? "violet" : undefined} onClick={() => set({ active: "former_water" })} />
          <Fact icon={Droplets} label="Drains" value={`${r.features.drains_km.toFixed(1)} km`} />
          <Fact icon={Zap} label="Waterlogging spots" value={r.categories.some((c) => c.params.some((p) => p.key === "waterlog_dist" && p.provenance !== "synthetic")) ? String(r.features.hotspots) : "Unavailable"} />
          <Fact icon={Hospital} label="Nearest hospital" value={dist(r.features.nearest_hospital?.distance_m)} />
          <Fact icon={Flame} label="Nearest fire station" value={dist(r.features.nearest_fire_station?.distance_m)} />
        </div>
      </section>
      </>}

      {section === "scoring" && <AreaScoring report={r} onWeight={setParameterWeight} onReset={resetParameterWeights} />}

      {section === "evidence" && <section className="assessment-section">
        <h3>Parameter evidence</h3>
        {r.provenance.synthetic > 0 && <p className="evidence-note">{r.scenario?.synthetic ? "This session scenario includes uploaded synthetic values." : "The baseline score uses published, derived and observed indicators."}</p>}
        {r.categories.map((c) => (
          <Cat key={c.key} c={c} open={!!open[c.key]} toggle={() => setOpen((o) => ({ ...o, [c.key]: !o[c.key] }))}
            active={active} show={(k) => set({ active: k })} />
        ))}
      </section>}

      {section === "tools" && <section className="assessment-section">
        <h3>Saved assessments</h3>
        <div className="report-actions">
        <ReportArchive aoi={aoi} report={r} disabled={actionsDisabled || !!r.scenario} />
        <button className="btn ghost sm" onClick={async () => {
          try { await navigator.clipboard.writeText(summary(r)); setNotice("Summary copied."); }
          catch { setNotice("Clipboard access is unavailable."); }
        }}><Copy size={14} />Copy summary</button>
        </div>
        {r.scenario && <p className="muted">Session scenario results can be exported as PDF or JSON.</p>}
        {!!notice && <p className="muted" role="status">{notice}</p>}
        <SatelliteRequest aoi={aoi} centroid={r.aoi.centroid} disabled={actionsDisabled} />
        <WeatherOutlook report={r} />
      </section>}
      </div>
      <footer className="report-foot">
        <button className="btn primary sm" disabled={actionsDisabled || !onPrint} onClick={onPrint}><Printer size={15} />Print or save PDF</button>
        <button className="btn ghost sm" disabled={actionsDisabled} onClick={() => download(r)}><Download size={15} />JSON</button>
      </footer>
    </div>
  );
}

function Cat({ c, open, toggle, active, show }: { c: Category; open: boolean; toggle: () => void; active: string; show: (k: string) => void }) {
  return (
    <div className={`cat ${open ? "open" : ""}`}>
      <button className="cat-head" onClick={toggle} aria-expanded={open}>
        <Grade g={c.grade} />
        <span className="cat-name">{c.label}</span>
        <span className="cat-score" style={{ color: riskColor(c.score) }}>{c.score == null ? "–" : Math.round(c.score)}</span>
        <ChevronDown size={16} className="chev" />
      </button>
      {open && <div className="cat-body"><div>
        <div className="score-category-method"><WeightCalculation terms={categoryTerms(c)} score={c.score} /></div>
        {c.params.map((p) => (
          <details key={p.key} className="parameter-detail">
            <summary><ProvDot p={p.provenance} size={7} /><span><span>{p.label}</span>{p.session_input && <SessionInput synthetic={p.provenance === "synthetic"} />}{p.provenance === "derived" && <DerivedMethod method={p.derivation} />}</span>
              <strong>{p.provenance === "synthetic" && !p.session_input ? "Unverified" : p.display}</strong><ChevronDown size={13} /></summary>
            <div>
              <div className="parameter-meta">{(p.provenance !== "derived" || !p.derivation) && <ProvBadge p={p.provenance} />}<span>{p.score == null ? "No score" : `Score ${p.score}/100`}</span>{p.weight != null && <span>Weight {formatOperand(p.weight)}</span>}</div>
              <p>{p.hint}{p.aggregation ? ` · ${p.aggregation}` : ""}</p>
              <ParameterCalculation parameter={p} />
              {p.sources?.map((source) => (
                <p className="parameter-source" key={source.label}>
                  {source.url ? <a href={source.url} target="_blank" rel="noreferrer">{source.source}</a> : source.source}
                  {source.as_of ? ` · As of ${source.as_of}` : " · Source date unavailable"}
                  {source.loaded_at && ` · Loaded ${source.loaded_at.slice(0, 10)}`}
                </p>
              ))}
              <button className="btn ghost sm" aria-pressed={active === p.key} onClick={() => show(p.key)}><Eye size={14} />{active === p.key ? "Showing on map" : "Show on map"}</button>
            </div>
          </details>
        ))}
      </div></div>}
    </div>
  );
}

function Fact({ icon: Icon, label, value, tone, onClick }: { icon: any; label: string; value: string; tone?: string; onClick?: () => void }) {
  return (
    <div className={`fact ${tone ?? ""} ${onClick ? "click" : ""}`} onClick={onClick}>
      <Icon size={15} strokeWidth={1.8} />
      <div><small>{label}</small><b>{value}</b></div>
    </div>
  );
}

const dist = (m?: number) => (m == null ? "—" : m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${Math.round(m)} m`);

function summary(r: R) {
  const lines = [
    `GeoRisk Atlas · ${r.aoi.wards.join(", ") || "Area"} · ${r.aoi.area_km2.toFixed(2)} km²`,
    `Overall: ${r.overall.score ?? "–"} (${r.overall.grade}, ${r.overall.level})`,
    ...(r.score_adjustment ? [`Custom parameter weights. Default score ${r.score_adjustment.default_score ?? "–"}.`] : []),
    ...r.categories.map((c) => `- ${c.label}: ${c.score == null ? "–" : Math.round(c.score)} (${c.grade})`),
    ...r.highlights.map((h) => `• ${h.text}`),
  ];
  return lines.join("\n");
}

function download(r: R) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(r, null, 2)], { type: "application/json" }));
  a.download = `georisk-${r.id}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
