import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { Feature, LineString, MultiPolygon, Point, Polygon, Position } from "geojson";
import type { ScenarioSummary, SessionObservation, SessionUpload } from "./observations";

export type Region = "bengaluru" | "sinthan";
export type RainfallMode = "off" | "live" | "archive";
export type CorridorGeometry = LineString | Point | Polygon | MultiPolygon;
export type Bounds = [number, number, number, number];

export interface Evidence {
  label: string;
  source: string | null;
  source_url?: string;
  as_of: string | null;
  provenance: "real" | "derived" | "synthetic" | "unavailable";
  method: string;
  derivation?: string | null;
}

interface Parameter extends Evidence {
  id: string;
  display: string;
  score: number | null;
  contribution: number | null;
  session_input?: boolean;
}

export interface Segment {
  id: string;
  geometry: CorridorGeometry;
  footprint: Polygon | MultiPolygon;
  area_km2?: number;
  start_m?: number;
  end_m?: number;
  rank?: number;
  baseline_score?: number | null;
  score: number | null;
  band: string;
  watch: boolean;
  driver: string | null;
  coverage_pct: number;
  parameters: Parameter[];
  modelled_river_flood?: Evidence & { mapped_cells: number; depth_class: string | null };
}

interface CorridorMeta {
  bounds: Bounds;
  reference: Position;
  data_version: string;
  live_weather: boolean;
  weights: Record<string, number>;
  groups: Record<string, string>;
  sources: Evidence[];
}

interface Asset {
  geometry: CorridorGeometry;
  name: string;
}

export interface CorridorRequest extends Asset {
  buffer_m: number;
  segment_m: number;
  rainfall_watch: RainfallMode;
  observations?: SessionObservation[];
  weights: Record<string, number>;
}

export interface CorridorResult {
  name: string;
  length_m: number | null;
  items: Segment[];
  top_ids: string[];
  data_version: string;
  model_version: string;
  data_updated_at: string | null;
  generated_at: string;
  rainfall_mode: RainfallMode;
  rain_threshold_mm: number;
  scenario?: ScenarioSummary | null;
  weather: {
    rain_next_24h_mm: number;
    mode: string;
    source: string;
    fetched_at?: string;
    valid_from?: string;
    valid_to?: string;
  } | null;
}

export interface BatchRow {
  id: string;
  rank: number | null;
  score: number | null;
  driver?: string | null;
  coverage_pct?: number;
  longitude?: number;
  latitude?: number;
  error?: string | null;
}

const ROOT = "/corridor";
export const CORRIDOR_ENDPOINT = ROOT + "/api/assess";

async function request(path: string, body?: unknown, signal?: AbortSignal) {
  const response = await fetch(path, {
    signal,
    ...(body === undefined ? {} : {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  });
  if (!response.ok) {
    const failure = await response.json().catch(() => ({}));
    throw new Error(failure.error || "The corridor service did not complete the request.");
  }
  return response;
}

async function json<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  return (await request(path, body, signal)).json();
}

export async function rankAssets(region: Region, contents: string, buffer_m: number, weights: Record<string, number> | undefined, signal: AbortSignal) {
  const batch = await json<{ assets: BatchRow[] }>(ROOT + "/api/batch", { region, contents, buffer_m, weights }, signal);
  return batch.assets;
}

export function useCorridor(enabled: boolean, upload?: SessionUpload) {
  const meta = useQuery({
    queryKey: ["corridor-meta"],
    queryFn: ({ signal }) => json<CorridorMeta>(ROOT + "/api/meta", undefined, signal),
    enabled, staleTime: Infinity, retry: false,
  });
  const sample = useQuery({
    queryKey: ["corridor-sample"],
    queryFn: ({ signal }) => json<Feature<LineString>>(ROOT + "/data/sample-corridor.geojson", undefined, signal),
    enabled, staleTime: Infinity, retry: false,
  });
  const [customAsset, setAsset] = useState<Asset>();
  const [buffer, setBuffer] = useState(250);
  const [segmentLength, setSegmentLength] = useState(500);
  const [rainfall, setRainfall] = useState<RainfallMode>("off");
  const [customWeights, setWeights] = useState<Record<string, number>>();
  const [assessmentWeights, setAssessmentWeights] = useState<Record<string, number>>();
  const [selection, setSelection] = useState<{ id: string }>();
  useEffect(() => {
    const timer = window.setTimeout(() => setAssessmentWeights(customWeights), 160);
    return () => window.clearTimeout(timer);
  }, [customWeights]);
  const [draft, setDraft] = useState<Position[] | null>(null);
  const [actionError, setActionError] = useState("");
  const [importing, setImporting] = useState(false);
  const weights = customWeights ?? meta.data?.weights;
  const geometry = customAsset?.geometry ?? sample.data?.geometry;
  const appliedWeights = assessmentWeights ?? meta.data?.weights;
  const input: CorridorRequest | undefined = geometry && appliedWeights && {
    geometry, name: customAsset?.name ?? "Sinthan Pass approach",
    buffer_m: buffer, segment_m: segmentLength, weights: appliedWeights, rainfall_watch: geometry.type === "LineString" ? rainfall : "off", observations: upload?.observations,
  };
  const assessment = useQuery({
    queryKey: ["corridor-assess", geometry, input?.name, buffer, segmentLength, appliedWeights, input?.rainfall_watch, upload?.id],
    queryFn: async ({ signal }) => ({ input: input!, result: await json<CorridorResult>(CORRIDOR_ENDPOINT, input, signal) }),
    enabled: enabled && !!input && !importing,
    placeholderData: (previous) => !upload && !previous?.result.scenario ? previous : undefined,
    gcTime: upload ? 0 : 5 * 60_000,
    staleTime: input?.rainfall_watch === "live" ? 15 * 60_000 : Infinity,
    refetchInterval: enabled && input?.rainfall_watch === "live" ? 15 * 60_000 : false,
    retry: false,
  });
  const current = assessment.data;
  const result = current?.result;
  const selected = result?.items.find((item) => item.id === (selection?.id ?? result.top_ids[0])) ?? result?.items[0];
  const loading = customWeights !== assessmentWeights || meta.isFetching || (!customAsset && sample.isFetching) || assessment.isFetching || importing;

  function openAsset(asset?: Asset) {
    setActionError("");
    setAsset(asset);
    setSelection(undefined);
    setDraft(null);
  }

  async function importFile(file: File) {
    setActionError("");
    setImporting(true);
    try {
      if (file.size > 3_000_000) throw new Error("Choose a KML or GeoJSON file under 3 MB.");
      const data = await json<{ geometry: CorridorGeometry }>(ROOT + "/api/import", {
        filename: file.name, contents: await file.text(),
      });
      openAsset({ name: file.name.replace(/\.[^.]+$/, ""), geometry: data.geometry });
    } catch (error) {
      setActionError((error as Error).message);
    } finally {
      setImporting(false);
    }
  }

  async function download(format: "csv" | "geojson" | "pdf") {
    if (!current || loading || assessment.isPlaceholderData || assessment.isError) return;
    try {
      const endpoint = format === "pdf" ? "/api/report.pdf" : "/api/export." + format;
      const response = await request(ROOT + endpoint, current.input);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = "sinthan-assessment." + format;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 2000);
    } catch (error) {
      setActionError((error as Error).message);
    }
  }

  return {
    meta: meta.data, sampleReady: !!sample.data, geometry, result, current, selected, selection, draft, setDraft, select: (id: string) => setSelection({ id }),
    buffer, setBuffer, segmentLength, setSegmentLength, loading, weights, setWeights, rainfall, setRainfall,
    error: actionError || assessment.error?.message || meta.error?.message || (!customAsset && sample.error?.message) || "",
    canExport: !!current && !loading && !assessment.isPlaceholderData && !assessment.isError,
    setWeight: (key: string, value: number) => {
      if (!weights) return;
      const next = { ...weights, [key]: value };
      if (Object.values(next).some(Boolean)) setWeights(next);
    },
    finish: () => {
      if (!draft || new Set(draft.map((point) => point.join(","))).size < 2) return;
      openAsset({ name: "Drawn road corridor", geometry: { type: "LineString", coordinates: draft } });
    },
    addVertex: (point: Position) => setDraft((points) => points && [...points, point]),
    openSample: () => openAsset(),
    openPoint: (name: string, longitude: number, latitude: number) =>
      openAsset({ name, geometry: { type: "Point", coordinates: [longitude, latitude] } }),
    openReference: () => {
      if (meta.data) openAsset({ name: "Legacy portal reference pin", geometry: { type: "Point", coordinates: meta.data.reference } });
    },
    retry: () => {
      setActionError("");
      if (meta.isError) void meta.refetch();
      else if (!customAsset && sample.isError) void sample.refetch();
      else if (assessment.isError) void assessment.refetch();
    },
    importFile, download,
  };
}

export type Corridor = ReturnType<typeof useCorridor>;
