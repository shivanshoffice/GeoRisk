import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Prov } from "../lib/api";
import { GRADE_COLOR, PROV, riskColor } from "../lib/theme";

export function ProvDot({ p, size = 8 }: { p: Prov | null | undefined; size?: number }) {
  if (!p) return null;
  return <span className={`prov-dot ${p}`} aria-hidden="true" style={{ width: size, height: size, background: PROV[p].color }} title={`${PROV[p].label}: ${PROV[p].text}`} />;
}

export function ProvBadge({ p, compact }: { p: Prov | null | undefined; compact?: boolean }) {
  if (!p) return null;
  return (
    <span className={`prov-badge ${p}`} title={PROV[p].text}>
      <span className="prov-dot" style={{ background: PROV[p].color }} />
      {compact ? PROV[p].label[0] : PROV[p].label}
    </span>
  );
}

export function DerivedMethod({ method }: { method?: string | null }) {
  return method ? <span className="derivation-line"><ProvBadge p="derived" /><span>{method}</span></span> : null;
}

export function Grade({ g }: { g: string | null | undefined }) {
  if (!g) return <span className="grade none">–</span>;
  return <span className="grade" style={{ color: GRADE_COLOR[g], borderColor: GRADE_COLOR[g] + "55", background: GRADE_COLOR[g] + "14" }}>{g}</span>;
}

export function RiskBar({ score, thin }: { score: number | null | undefined; thin?: boolean }) {
  return (
    <div className={`riskbar ${thin ? "thin" : ""}`}>
      <div style={{ width: `${Math.max(score ?? 0, 2)}%`, background: riskColor(score), opacity: score == null ? 0.25 : 1 }} />
    </div>
  );
}

export function useCountUp(target: number | null | undefined, ms = 700) {
  const [v, setV] = useState(0);
  const from = useRef(0);
  useEffect(() => {
    if (target == null) return;
    const start = performance.now(), a = from.current;
    let raf = 0;
    const tick = (t: number) => {
      const k = Math.min(1, (t - start) / ms), e = 1 - Math.pow(1 - k, 3);
      setV(a + (target - a) * e);
      if (k < 1) raf = requestAnimationFrame(tick);
      else from.current = target;
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target, ms]);
  return v;
}

export function ScoreRing({ score, grade, size = 132 }: { score: number | null; grade: string | null; size?: number }) {
  const v = useCountUp(score);
  const r = size / 2 - 9, c = 2 * Math.PI * r, color = riskColor(score);
  return (
    <div className="ring" style={{ width: size, height: size }}>
      <svg viewBox={`0 0 ${size} ${size}`} width={size} height={size}>
        <defs>
          <filter id="ringglow"><feGaussianBlur stdDeviation="4" /></filter>
        </defs>
        <circle cx={size / 2} cy={size / 2} r={r} stroke="rgba(255,255,255,0.07)" strokeWidth="8" fill="none" />
        <circle cx={size / 2} cy={size / 2} r={r} stroke={color} strokeWidth="8" fill="none" strokeLinecap="round" opacity="0.5"
          filter="url(#ringglow)" strokeDasharray={`${(c * v) / 100} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
        <circle cx={size / 2} cy={size / 2} r={r} stroke={color} strokeWidth="8" fill="none" strokeLinecap="round"
          strokeDasharray={`${(c * v) / 100} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      </svg>
      <div className="ring-label">
        <div className="ring-num">{score == null ? "–" : Math.round(v)}</div>
        <div className="ring-grade" style={{ color: grade ? GRADE_COLOR[grade] : undefined }}>Grade {grade ?? "–"}</div>
      </div>
    </div>
  );
}

export function Tip({ text, children }: { text: string; children: ReactNode }) {
  return <span className="tip" data-tip={text}>{children}</span>;
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="kbd">{children}</kbd>;
}

export function Skeleton({ h = 14, w = "100%" }: { h?: number; w?: number | string }) {
  return <div className="skeleton" style={{ height: h, width: w }} />;
}
