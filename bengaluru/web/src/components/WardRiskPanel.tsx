import { ArrowLeft, ChevronDown } from "lucide-react";
import { useEffect, useRef } from "react";
import type { ParamResult, SourceEvidence } from "../lib/api";
import { gradeOf, riskColor } from "../lib/theme";
import type { WardRiskWorkspace } from "../lib/wardRisk";
import OwnerWeights from "./OwnerWeights";
import { DerivedMethod, Grade, ProvBadge } from "./ui";

function Source({ source }: { source: SourceEvidence }) {
  return <div className="ward-source">
    {source.url ? <a href={source.url} target="_blank" rel="noreferrer">{source.source}</a> : source.source}
    <small>{source.as_of ? "As of " + source.as_of : "Source date unavailable"}
      {source.loaded_at && " · Loaded " + source.loaded_at.slice(0, 10)}</small>
  </div>;
}

function Parameter({ parameter }: { parameter: ParamResult }) {
  return <details className="parameter-detail ward-parameter">
    <summary>
      <span>{parameter.label}{parameter.provenance === "synthetic" && parameter.value != null && <small>Synthetic</small>}</span>
      <span>{parameter.display} · <strong>{parameter.score == null ? "No score" : parameter.score.toFixed(1) + " / 100"}</strong></span>
      <ChevronDown size={13} />
    </summary>
    <div>
      {parameter.provenance === "derived" && parameter.derivation ?
        <DerivedMethod method={parameter.derivation} /> : <ProvBadge p={parameter.provenance} />}
      <p>{parameter.hint}{parameter.aggregation && <> Value uses the {parameter.aggregation}.</>}</p>
      {parameter.sources?.map((source) => <Source key={source.label} source={source} />)}
    </div>
  </details>;
}

export default function WardRiskPanel({ wards }: { wards: WardRiskWorkspace }) {
  const { index, evidence, groups, weights, rankings, selection } = wards;
  const selected = rankings.find((ward) => ward.id === selection?.id);
  const top = rankings.filter((ward) => ward.rank !== null).slice(0, 5);
  const scroll = useRef<HTMLDivElement>(null);
  useEffect(() => { if (scroll.current) scroll.current.scrollTop = 0; }, [selection]);

  return <section className="report open" aria-label="Ward risk rankings">
    <div className="assessment-scroll ward-scroll" ref={scroll}>
      {selection && <button className="btn ghost sm" onClick={wards.clearSelection}><ArrowLeft size={14} />Back to rankings</button>}
      {selection ? <>
        <section className="assessment-section">
          <div className="section-heading"><h3>Why this score</h3>
            <strong>{selected?.score == null ? "No score" : selected.score.toFixed(1) + " / 100"}</strong></div>
          <p className="ward-name">{selected?.name ?? evidence.data?.name}
            {selected?.rank != null && <span> · Rank {selected.rank}</span>}</p>
          {evidence.isPending && <p role="status" className="muted">Loading ward evidence…</p>}
          {evidence.isError && <p role="alert" className="error">Ward evidence could not load. <button className="text-button" onClick={() => void evidence.refetch()}>Retry</button></p>}
          {evidence.data && <p className="muted small">{evidence.data.cells.toLocaleString("en-IN")} grid cells assigned to this ward. Available category scores are combined using your owner weights.</p>}
        </section>
        {evidence.data?.categories.map((category) => <section className="assessment-section ward-parameters" key={category.key}>
          <div className="section-heading"><h3>{category.label}</h3><span>{category.score == null ? "No score" : category.score.toFixed(1)} · Weight {weights?.[category.key] ?? 0}</span></div>
          {category.params.map((parameter) => <Parameter key={parameter.key} parameter={parameter} />)}
        </section>)}
      </> : <>
        {index.isPending && <p role="status" className="muted">Loading ward rankings…</p>}
        {index.isError && <p role="alert" className="error">Ward rankings could not load. <button className="text-button" onClick={() => void index.refetch()}>Retry</button></p>}
        {groups && weights && <>
          <section className="assessment-section">
            <h3>Owner weights</h3>
            <OwnerWeights groups={Object.fromEntries(Object.entries(groups).map(([key, group]) => [key, group.label]))}
              weights={weights} onChange={wards.setWeight} onReset={wards.resetWeights} />
          </section>
          <section className="assessment-section">
            <h3>Top 5 ward risks</h3>
            <p className="muted small">Select a ward on the map or in the list to see the evidence behind its score.</p>
            <div className="corridor-ranks">
              {top.map((ward) => <button key={ward.id} onClick={() => wards.choose(ward.id, true)}>
                <span>{ward.rank}. {ward.name}</span><strong style={{ borderColor: riskColor(ward.score) }}>{ward.score?.toFixed(1)} <Grade g={gradeOf(ward.score)} /></strong>
              </button>)}
            </div>
            {!top.length && <p className="muted">No wards have scored data for these weights.</p>}
          </section>
        </>}
      </>}
    </div>
  </section>;
}
