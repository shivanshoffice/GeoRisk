import type { Param } from "../lib/api";
import { useHover } from "../map/MapView";
import { byRisk, domain, fmtValue, gradeOf, levelOf, RAMPS, riskColor } from "../lib/theme";
import { Grade, ProvBadge } from "./ui";

export function Legend({ p }: { p?: Param }) {
  if (!p) return null;
  const ramp = RAMPS[p.ramp] ?? RAMPS.risk;
  const risk = byRisk(p);
  const [lo, hi] = risk ? [0, 100] : domain(p);
  return (
    <div className="legend glass" key={p.key}>
      <div className="legend-top">
        <span className="legend-title">{p.label}</span>
        <ProvBadge p={p.provenance} />
      </div>
      {p.provenance === "derived" && p.derivation && <p className="legend-method">{p.derivation}</p>}
      <div className={`legend-bar ${p.provenance === "synthetic" ? "hatched" : ""}`} style={{ background: `linear-gradient(90deg, ${ramp.join(",")})` }} />
      <div className="legend-scale">
        <span>{risk ? "Very low" : fmtValue(lo, p)}</span>
        <span className="muted">{risk ? (p.category === "score" ? "risk score" : `risk from ${p.unit ? p.unit.replace("/100", "index") : "value"}`) : p.unit || "value"}</span>
        <span>{risk ? "Very high" : fmtValue(hi, p)}</span>
      </div>
      {p.provenance === "synthetic" && <p className="legend-syn"><i className="hatch-sw" />Hatched areas use synthetic data.</p>}
    </div>
  );
}

export function WardLegend() {
  return <div className="legend glass" aria-label="Ward risk legend">
    <div className="legend-title">Ward risk</div>
    <div className="legend-bar" style={{ background: `linear-gradient(90deg, ${RAMPS.risk.join(",")})` }} />
    <div className="legend-scale"><span>Very low</span><span>Very high</span></div>
    <p className="legend-method">Gray · No score</p>
  </div>;
}

const KIND_LABEL: Record<string, string> = {
  lake: "Lake", lake_buffer: "Lake buffer · 30 m no-build", drain_buffer: "Drain buffer", lost_lake: "Lost lake",
  hotspot: "Waterlogging spot", building: "Building", encroachment: "Encroaching building", hospital: "Hospital", fire_station: "Fire station",
};

export function HoverCard({ p }: { p?: Param }) {
  const h = useHover();
  if (!h) return null;
  const f = h.feature;
  const g = h.grid;
  const r = g?.r as number | undefined;
  return (
    <div className="hover glass" style={{ transform: `translate(${h.x + 16}px, ${h.y + 16}px)` }}>
      {f && (
        <div className="hv-feature">
          <div className="hv-kind">{KIND_LABEL[f.kind] ?? f.kind}{f.props.src === "synthetic" && <span className="syn-tag">synthetic</span>}</div>
          {f.props.name && <div className="hv-name">{f.kind === "lost_lake" ? `Former ${f.props.name}` : f.props.name}</div>}
          {f.kind === "lost_lake" && f.props.now && <div className="hv-sub">Now: {f.props.now}</div>}
          {(f.kind === "building" || f.kind === "encroachment") && <div className="hv-sub">
            {f.props.h ? `${(+f.props.h).toFixed(0)} m tall` : "Height unknown"}
            {f.props.enc && <b className="danger"> · inside {f.props.enc} buffer</b>}
          </div>}
          {f.kind === "hotspot" && <div className="hv-sub">Severity {f.props.severity}/3</div>}
          {f.props.buffer_m && <div className="hv-sub">{f.props.buffer_m} m from the water edge</div>}
        </div>
      )}
      {g && p && (
        <div className="hv-grid">
          <span className="hv-param">{p.label}</span>
          <span className="hv-val">{p.category === "score" ? Math.round(g.v ?? 0) : fmtValue(g.v, p)}</span>
          {r != null && <span className="hv-risk" style={{ color: riskColor(r) }}><Grade g={gradeOf(r)} /> {levelOf(r)}</span>}
        </div>
      )}
    </div>
  );
}
