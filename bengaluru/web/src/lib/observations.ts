import type { Region } from "./corridor";

export interface SessionObservation {
  indicator: "lst" | "subsidence" | "cracks";
  longitude: number;
  latitude: number;
  value: number;
  source: string;
  date: string;
  provenance: "observed" | "synthetic";
}

export interface SessionUpload {
  id: string;
  name: string;
  observations: SessionObservation[];
}

export interface ScenarioSummary {
  uploaded: number;
  matched: number;
  affected: number;
  baseline_score: number | null;
  synthetic: number;
}

export async function importObservations(region: Region, file: File, signal: AbortSignal): Promise<SessionUpload> {
  if (file.size > 100_000) throw new Error("Choose a CSV under 100 KB.");
  const response = await fetch("/corridor/api/observations/import", {
    method: "POST", headers: { "Content-Type": "application/json" }, signal,
    body: JSON.stringify({ region, contents: await file.text() }),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error ?? "Could not read the observations.");
  return { id: crypto.randomUUID(), name: file.name, observations: data.observations };
}
