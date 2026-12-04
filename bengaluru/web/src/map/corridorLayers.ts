import type { Feature, FeatureCollection, Geometry } from "geojson";
import type { GeoJSONSource, Map, StyleSpecification } from "maplibre-gl";
import type { Bounds, Corridor } from "../lib/corridor";

export const CORRIDOR_COLORS = ["#55c6ae", "#9ac660", "#efc252", "#f89157", "#f06d79"];
export const CORRIDOR_NO_SCORE = "#9caab4";
const BASE = "sinthan-base";
const RESULTS = "sinthan-results";
const FOOTPRINT = "sinthan-footprint";
const DRAFT = "sinthan-draft";
export const SEGMENTS = "sinthan-segments";
export const ASSETS = "sinthan-assets";
export const REFERENCE = "sinthan-reference";
const EMPTY: FeatureCollection = { type: "FeatureCollection", features: [] };

export function blankStyle(): StyleSpecification {
  return { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#e9ede7" } }] };
}

export function corridorStyle([west, south, east, north]: Bounds): StyleSpecification {
  const style = blankStyle();
  style.sources = {
    terrain: {
      type: "image", url: "/corridor/data/terrain.png",
      coordinates: [[west, north], [east, north], [east, south], [west, south]],
    },
    [BASE]: {
      type: "geojson", data: "/corridor/data/base.json",
      attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors · Copernicus DEM',
    },
    [RESULTS]: { type: "geojson", data: EMPTY },
    [FOOTPRINT]: { type: "geojson", data: EMPTY },
    [DRAFT]: { type: "geojson", data: EMPTY },
  };
  style.layers.push(
    { id: "sinthan-terrain", type: "raster", source: "terrain", paint: { "raster-brightness-min": 0.37, "raster-brightness-max": 0.96, "raster-opacity": 0.96, "raster-saturation": -0.37, "raster-fade-duration": 0 } },
    { id: "sinthan-streams", type: "line", source: BASE, filter: ["==", ["get", "kind"], "stream"], paint: { "line-color": "#3b82a5", "line-width": 1.45, "line-opacity": 0.74 } },
    { id: "sinthan-roads", type: "line", source: BASE, filter: ["==", ["get", "kind"], "road"], paint: { "line-color": "#776b56", "line-width": 1.2, "line-opacity": 0.6 } },
    { id: "sinthan-buffer", type: "fill", source: FOOTPRINT, paint: { "fill-color": "#7fdacc", "fill-opacity": 0.18, "fill-outline-color": "#9adacf" } },
    { id: "sinthan-area", type: "fill", source: RESULTS, filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": ["get", "color"], "fill-opacity": 0.35 } },
    { id: "sinthan-segment-casing", type: "line", source: RESULTS, filter: ["==", ["geometry-type"], "LineString"], layout: { "line-join": "round" }, paint: { "line-color": "#171c23", "line-width": ["case", ["get", "selected"], 10, 7.5] } },
    { id: SEGMENTS, type: "line", source: RESULTS, filter: ["==", ["geometry-type"], "LineString"], layout: { "line-join": "round" }, paint: { "line-color": ["get", "color"], "line-width": ["case", ["get", "selected"], 7, 4.5] } },
    { id: "sinthan-watch", type: "line", source: RESULTS, filter: ["all", ["==", ["geometry-type"], "LineString"], ["==", ["get", "watch"], true]], paint: { "line-color": "#8ee9ff", "line-width": 2, "line-dasharray": [2, 2] } },
    { id: ASSETS, type: "circle", source: RESULTS, filter: ["==", ["geometry-type"], "Point"], paint: { "circle-color": ["get", "color"], "circle-radius": 7, "circle-stroke-color": "#16232d", "circle-stroke-width": 2 } },
    { id: REFERENCE, type: "circle", source: BASE, filter: ["==", ["get", "kind"], "reference"], paint: { "circle-color": "#c6b4ff", "circle-radius": 5.5, "circle-stroke-color": "#222230", "circle-stroke-width": 2 } },
    { id: "sinthan-draft-line", type: "line", source: DRAFT, filter: ["==", ["geometry-type"], "LineString"], paint: { "line-color": "#006d76", "line-width": 3, "line-dasharray": [2, 1] } },
    { id: "sinthan-draft-vertex", type: "circle", source: DRAFT, filter: ["==", ["geometry-type"], "Point"], paint: { "circle-color": "#006d76", "circle-radius": 4, "circle-stroke-color": "#fff", "circle-stroke-width": 1.5 } },
  );
  return style;
}

const feature = (geometry: Geometry, properties = {}): Feature => ({ type: "Feature", geometry, properties });

export function corridorColor(score: number | null) {
  return score == null ? CORRIDOR_NO_SCORE : CORRIDOR_COLORS[Math.min(4, Math.floor(score / 20))];
}

export function syncCorridor(map: Map, corridor: Corridor) {
  const set = (source: string, features: Feature[]) =>
    (map.getSource(source) as GeoJSONSource | undefined)?.setData({ type: "FeatureCollection", features });
  set(RESULTS, corridor.result?.items.map((item) => feature(item.geometry, {
    id: item.id, selected: item.id === corridor.selected?.id, color: corridorColor(item.score), watch: item.watch,
  })) ?? []);
  set(FOOTPRINT, corridor.selected ? [feature(corridor.selected.footprint)] : []);
  const draft = corridor.draft ?? [];
  set(DRAFT, [
    ...draft.map((coordinates) => feature({ type: "Point", coordinates })),
    ...(draft.length > 1 ? [feature({ type: "LineString", coordinates: draft })] : []),
  ]);
}

export function corridorBounds(corridor: Corridor): Bounds | undefined {
  if (!corridor.geometry) return corridor.meta?.bounds;
  const bounds: Bounds = [Infinity, Infinity, -Infinity, -Infinity];
  function visit(values: unknown) {
    if (!Array.isArray(values)) return;
    if (typeof values[0] === "number") {
      bounds[0] = Math.min(bounds[0], values[0]);
      bounds[1] = Math.min(bounds[1], values[1]);
      bounds[2] = Math.max(bounds[2], values[0]);
      bounds[3] = Math.max(bounds[3], values[1]);
    } else values.forEach(visit);
  }
  visit(corridor.geometry.coordinates);
  return bounds;
}
