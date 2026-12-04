import type { Param, Prov } from "./api";

export const AOI_COLORS = { boundary: "#c8102e", fill: "#ff9dad", halo: "#ffffff", casing: "#20252b" } as const;

export const PROV: Record<Prov, { color: string; label: string; text: string }> = {
  real: { color: "#66bda7", label: "Real", text: "Measured or published source data" },
  derived: { color: "#90a6de", label: "Derived", text: "Calculated or modelled using source data" },
  synthetic: { color: "#dba65b", label: "Synthetic", text: "Illustrative values excluded from assessment scores" },
};

export const RAMPS: Record<string, string[]> = {
  risk: ["#2d9e91", "#8aaa60", "#d9ba5a", "#df9755", "#db755e", "#b95179"],
  water: ["#0d2033", "#0f3d63", "#1565a8", "#2b8be6", "#5fb6ff", "#bfe6ff"],
  heat: ["#2b1055", "#7a1b6d", "#c62f5d", "#f2643a", "#ffb03b", "#ffe66d"],
  terrain: ["#123323", "#2e6b3b", "#7a8f3a", "#b39a5b", "#d9c9a8", "#f4efe6"],
  green: ["#1c211a", "#1f3d22", "#25602e", "#2f8a3c", "#55b85c", "#a6eba5"],
  neutral: ["#1a1838", "#2b2a5e", "#4b4a9c", "#7a74d1", "#b3a9f2", "#efe9ff"],
};

export const GRADE_COLOR: Record<string, string> = { A: "#187360", B: "#526b2a", C: "#805a13", D: "#9e4a1b", E: "#a63358" };

export function riskColor(score: number | null | undefined) {
  if (score == null) return "#3a3f47";
  const r = RAMPS.risk;
  return r[Math.min(r.length - 1, Math.floor((score / 100) * (r.length - 0.0001)))];
}

/** True when the parameter is coloured by its risk score rather than its raw value. */
export const byRisk = (p?: Param) => !p || p.ramp === "risk" || p.category === "score";

/** MapLibre colour expression for a parameter's hex layer. */
export function colorExpr(p: Param | undefined): any {
  const ramp = RAMPS[p?.ramp ?? "risk"] ?? RAMPS.risk;
  if (byRisk(p)) {
    return ["case", ["==", ["get", "r"], null], "rgba(0,0,0,0)",
      ["interpolate", ["linear"], ["get", "r"], ...ramp.flatMap((c, i) => [(i / (ramp.length - 1)) * 100, c])]];
  }
  const [lo, hi] = domain(p!);
  return ["case", ["==", ["get", "v"], null], "rgba(0,0,0,0)",
    ["interpolate", ["linear"], ["get", "v"], ...ramp.flatMap((c, i) => [lo + ((hi - lo) * i) / (ramp.length - 1), c])]];
}

export function domain(p: Param): [number, number] {
  let [lo, hi] = p.domain.map((x) => x ?? 0) as [number, number];
  if (hi - lo < 1e-6) hi = lo + 1;
  return [lo, hi];
}

export function fmtNum(v: number | null | undefined, dp = 0) {
  if (v == null || Number.isNaN(v)) return "—";
  if (Math.abs(v) >= 1e6) return (v / 1e6).toFixed(1) + "M";
  if (Math.abs(v) >= 1e4) return (v / 1e3).toFixed(0) + "k";
  return v.toLocaleString("en-IN", { maximumFractionDigits: dp, minimumFractionDigits: dp });
}

export function fmtValue(v: number | null | undefined, p?: Param) {
  if (v == null) return "—";
  if (!p) return fmtNum(v, 1);
  if (p.key === "seismic_zone") return `Zone ${["", "", "II", "III", "IV", "V", "VI"][Math.round(v)] ?? v}`;
  if (p.key.endsWith("_dist")) return v >= 1000 ? `${(v / 1000).toFixed(1)} km` : `${v.toFixed(0)} m`;
  const dp = Math.abs(v) < 10 ? 1 : 0;
  const unit = p.unit && !["/100"].includes(p.unit) ? (["%", "°"].includes(p.unit) ? p.unit : ` ${p.unit}`) : "";
  return fmtNum(v, dp) + unit;
}

export const gradeOf = (s: number | null | undefined) =>
  s == null ? null : s < 20 ? "A" : s < 40 ? "B" : s < 60 ? "C" : s < 80 ? "D" : "E";
export const levelOf = (s: number | null | undefined) =>
  s == null ? "—" : ["Very low", "Low", "Moderate", "High", "Very high"]["ABCDE".indexOf(gradeOf(s)!)];
