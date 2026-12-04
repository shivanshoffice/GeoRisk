import type { ScenarioSummary, SessionObservation } from "./observations";

export const API = "/api/v1";

export type Prov = "real" | "derived" | "synthetic";
export type Geometry = { type: "Point" | "Polygon" | "MultiPolygon"; coordinates: any };

export interface Param {
  key: string; label: string; unit: string; category: string; category_label: string; hint: string;
  weight: number; good: number | null; bad: number | null; ramp: string; provenance: Prov;
  derivation?: string | null; sources: string[]; domain: [number | null, number | null];
}
export interface Layer { kind: string; label: string; geometry: string; count: number; provenance: Prov | null; minzoom: number }
export interface Meta { name: string; bbox: number[]; center: [number, number]; boundary: Geometry; wards: number; cells: number; buildings: number; data_version: string }
export interface SourceEvidence { label: string; source: string; url: string; loaded_at: string | null; as_of?: string | null; note: string }
export interface ParamResult { key: string; label: string; unit: string; value: number | null; display: string; score: number | null; grade: string | null; level: string | null; provenance: Prov; hint: string; sources?: SourceEvidence[]; aggregation?: string; derivation?: string | null; session_input?: boolean; default_weight?: number; weight?: number; good?: number | null; bad?: number | null; scoring_value?: number | null }
export interface Category { key: string; label: string; weight: number; score: number | null; grade: string | null; level: string | null; params: ParamResult[] }
export interface Report {
  id: string;
  aoi: { type: string; area_km2: number; covered_km2?: number; coverage_pct?: number; centroid: [number, number]; cells: number; buffer_m: number | null; wards: string[] };
  overall: { score: number | null; grade: string | null; level: string | null; peak: number | null };
  categories: Category[];
  highlights: { key: string; text: string; score: number | null; provenance: Prov; derivation?: string | null; session_input?: boolean }[];
  features: {
    buildings: number; encroaching_buildings: number; lakes: { name: string; area_ha: number }[];
    lost_lakes: { name: string; now: string }[]; drains_km: number; hotspots: number;
    nearest_hospital: { name: string | null; distance_m: number } | null;
    nearest_fire_station: { name: string | null; distance_m: number } | null;
  };
  score_adjustment?: { weights: Record<string, number>; default_score: number | null };
  scenario?: (ScenarioSummary & { baseline_categories?: Record<string, number | null>; baseline_parameters?: Record<string, number | null> }) | null;
  provenance: Record<Prov, number>; data_version: string; model_version?: string | null; data_updated_at?: string | null; generated_at: string; cached: boolean; took_ms: number;
}
export interface Dataset { key: string; label: string; source: string; url: string; status: string; provenance: Prov | null; rows: number; seconds: number | null; message: string | null; backend: string | null; note: string; derivation?: string | null; updated_at: string | null }
export interface WardHit { id: number; name: string; center: [number, number]; bbox: [number, number, number, number] }
export interface Overview {
  kpis: Record<string, number>; provenance: Record<Prov, number>;
  categories: { key: string; label: string; weight: number; mean: number; grade: string; histogram: number[] }[];
  top_wards: Record<string, any>[];
}
export interface WardRisk {
  id: number; name: string; scores: Record<string, number | null>;
}
export interface WardRiskIndex {
  groups: Record<string, { label: string; weight: number }>;
  wards: WardRisk[];
}
export interface WardRiskEvidence {
  id: number; name: string; cells: number;
  bounds: [number, number, number, number];
  categories: Category[];
}
export interface ParamStats {
  key: string; n: number; min: number; max: number; mean: number; quantiles: Record<string, number>;
  histogram: { lo: number; hi: number; counts: number[] };
  worst: { id: number; name: string; v: number }[]; best: { id: number; name: string; v: number }[];
}
export interface Health { status: string; db: boolean; redis: boolean; ready: boolean; data_version: string }
export interface SatelliteRequestResult { id: string; requested_at: string; mode: "latest" | "archive"; status: "recorded" }
export interface SnapshotSummary { id: string; created_at: string; data_version: string; area_km2: number; wards: string[]; overall_score: number | null }
export interface SnapshotDetail { id: string; created_at: string; geometry: Geometry | null; buffer_m: number | null; report: Report }
export interface WeatherOutlook { fetched_at: string; rain_next_24h_mm: number; peak_gust_next_72h_kmh: number; thunderstorm_next_72h: boolean; cloud_cover_next_24h_pct: number; source: "Open-Meteo" }

async function parse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({}))).detail;
    throw new Error(typeof detail === "string" ? detail : response.statusText || `HTTP ${response.status}`);
  }
  return response.json();
}

function archiveToken(): string {
  const key = "georisk-archive-token";
  let token = localStorage.getItem(key);
  if (!token || !/^[0-9a-f]{64}$/.test(token)) {
    token = Array.from(crypto.getRandomValues(new Uint8Array(32)), (byte) => byte.toString(16).padStart(2, "0")).join("");
    localStorage.setItem(key, token);
  }
  return token;
}

const archiveHeaders = () => ({ "X-Archive-Token": archiveToken() });

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  const r = await fetch(API + path, { signal });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText);
  return r.json();
}

export const api = {
  health: () => get<Health>("/health"),
  meta: () => get<Meta>("/meta"),
  params: () => get<Param[]>("/parameters"),
  layers: () => get<Layer[]>("/layers"),
  datasets: () => get<Dataset[]>("/datasets"),
  overview: () => get<Overview>("/stats/overview"),
  paramStats: (k: string) => get<ParamStats>(`/stats/param/${k}`),
  wards: () => get<Record<string, any>[]>("/stats/wards"),
  wardRisk: (signal: AbortSignal) => get<WardRiskIndex>("/stats/ward-risk", signal),
  wardRiskEvidence: (id: number, signal: AbortSignal) => get<WardRiskEvidence>(`/stats/ward-risk/${id}`, signal),
  cache: () => get<Record<string, any>>("/stats/cache"),
  searchWards: (q: string, signal?: AbortSignal) => get<WardHit[]>(`/wards/search?q=${encodeURIComponent(q)}`, signal),
  ward: (id: number) => get<{ geometry: Geometry; properties: { name: string } }>(`/wards/${id}`),
  analyze: async (geometry: Geometry, buffer_m: number, signal?: AbortSignal, observations?: SessionObservation[]): Promise<Report> => {
    const r = await fetch(API + (observations ? "/analyze/scenario" : "/analyze"), {
      method: "POST", headers: { "Content-Type": "application/json" }, signal,
      body: JSON.stringify({ geometry, buffer_m, observations }),
    });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText);
    return r.json();
  },
  requestSatellite: (geometry: Geometry, buffer_m: number, mode: "latest" | "archive", start_date?: string, end_date?: string, resolution_tiers: ("mid" | "high")[] = ["mid", "high"], request_key: string = crypto.randomUUID()) =>
    fetch(API + "/satellite-requests", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ geometry, buffer_m, mode, start_date, end_date, resolution_tiers, request_key }),
    }).then((r) => parse<SatelliteRequestResult>(r)),
  saveSnapshot: (geometry: Geometry, buffer_m: number, expected_data_version: string, parameter_weights?: Record<string, number>) =>
    fetch(API + "/report-snapshots", {
      method: "POST", headers: { "Content-Type": "application/json", ...archiveHeaders() },
      body: JSON.stringify({ geometry, buffer_m, expected_data_version, parameter_weights }),
    }).then((r) => parse<SnapshotSummary>(r)),
  listSnapshots: () => fetch(API + "/report-snapshots", { headers: archiveHeaders() }).then((r) => parse<SnapshotSummary[]>(r)),
  getSnapshot: (id: string) => fetch(API + `/report-snapshots/${id}`, { headers: archiveHeaders() }).then((r) => parse<SnapshotDetail>(r)),
  weather: (lon: number, lat: number) => get<WeatherOutlook>(`/weather?lon=${encodeURIComponent(lon)}&lat=${encodeURIComponent(lat)}`),
};

// Tiles carry the data version so nginx and the browser can cache them long-term yet refresh on new data.
let dataVersion = "0";
export const setDataVersion = (v: string) => { dataVersion = v; };
export const tileUrl = (path: string) => `${location.origin}${API}/tiles/${path}/{z}/{x}/{y}.pbf?v=${dataVersion}`;
