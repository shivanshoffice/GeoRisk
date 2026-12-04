import { useState } from "react";
import { riskColor } from "../lib/theme";

/** Vertical bar histogram. `color(i)` colours each bin; optional vertical markers (e.g. quantiles). */
export function Histogram({ counts, color, height = 90, markers = [], labels }: {
  counts: number[]; color: (i: number) => string; height?: number;
  markers?: { at: number; label: string }[]; labels?: [string, string];
}) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(...counts, 1), n = counts.length, W = 300, gap = n > 16 ? 1 : 2, bw = W / n - gap;
  const total = counts.reduce((a, b) => a + b, 0) || 1;
  return (
    <div className="hist">
      <svg viewBox={`0 0 ${W} ${height + 4}`} preserveAspectRatio="none" style={{ height }}>
        {counts.map((c, i) => {
          const h = Math.max((c / max) * height, c > 0 ? 1.5 : 0);
          return <rect key={i} x={i * (bw + gap)} y={height - h} width={bw} height={h} rx={1.5} fill={color(i)}
            opacity={hover == null || hover === i ? 1 : 0.45} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} />;
        })}
        {markers.map((m) => <line key={m.label} x1={m.at * W} x2={m.at * W} y1={0} y2={height} stroke="#fff" strokeOpacity=".55" strokeDasharray="2 3" />)}
      </svg>
      <div className="hist-foot">
        <span>{labels?.[0]}</span>
        {hover != null ? <b>{((counts[hover] / total) * 100).toFixed(1)}% of cells</b> : <span>{markers.map((m) => m.label).join(" · ")}</span>}
        <span>{labels?.[1]}</span>
      </div>
    </div>
  );
}

export const riskBin = (n: number) => (i: number) => riskColor(((i + 0.5) / n) * 100);

export function Donut({ parts, size = 120, label, sub }: { parts: { value: number; color: string }[]; size?: number; label: string; sub?: string }) {
  const total = parts.reduce((a, p) => a + p.value, 0) || 1, r = size / 2 - 10, c = 2 * Math.PI * r;
  let off = 0;
  return (
    <div className="donut" style={{ width: size, height: size }}>
      <svg viewBox={`0 0 ${size} ${size}`}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgba(255,255,255,.06)" strokeWidth="12" />
        {parts.map((p, i) => {
          const len = (p.value / total) * c, el = (
            <circle key={i} cx={size / 2} cy={size / 2} r={r} fill="none" stroke={p.color} strokeWidth="12"
              strokeDasharray={`${Math.max(len - 2, 0)} ${c}`} strokeDashoffset={-off} transform={`rotate(-90 ${size / 2} ${size / 2})`} />);
          off += len;
          return el;
        })}
      </svg>
      <div className="donut-label"><b>{label}</b>{sub && <small>{sub}</small>}</div>
    </div>
  );
}

export function BarList({ rows, fmt, color, onClick }: {
  rows: { id: number; name: string; v: number }[]; fmt: (v: number) => string; color: (v: number) => string; onClick?: (id: number) => void;
}) {
  const max = Math.max(...rows.map((r) => Math.abs(r.v)), 1e-9);
  return (
    <div className="barlist">
      {rows.map((r) => (
        <button key={r.id} className="bl-row" onClick={() => onClick?.(r.id)}>
          <span className="bl-name">{r.name}</span>
          <span className="bl-bar"><i style={{ width: `${(Math.abs(r.v) / max) * 100}%`, background: color(r.v) }} /></span>
          <span className="bl-val">{fmt(r.v)}</span>
        </button>
      ))}
    </div>
  );
}
