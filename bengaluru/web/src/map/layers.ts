import type { Map as MLMap, MapSourceDataEvent, StyleSpecification, VectorTileSource } from "maplibre-gl";
import { API, tileUrl, type Geometry, type Layer, type Param } from "../lib/api";
import { AOI_COLORS, colorExpr } from "../lib/theme";

const OFM = "https://tiles.openfreemap.org/styles/liberty";
const SATELLITE = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
const GLYPHS = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf";

/** The street basemap sits underneath the independently loaded local risk and feature layers. */
export async function loadStyle(): Promise<StyleSpecification> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 5000);
  try {
    const response = await fetch(OFM, { signal: controller.signal });
    if (!response.ok) throw new Error("Street basemap unavailable.");
    const style: StyleSpecification = await response.json();
    for (const layer of style.layers) {
      if (layer.id.startsWith("building")) layer.layout = { ...layer.layout, visibility: "none" };
    }
    return style;
  } catch {
    return { version: 8, glyphs: GLYPHS, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#e9ede7" } }] };
  } finally {
    clearTimeout(timeout);
  }
}

// --------------------------------------------------------------- images ---
export function addImages(map: MLMap) {
  const c = document.createElement("canvas");
  c.width = c.height = 16;
  const g = c.getContext("2d")!;
  g.strokeStyle = "rgba(245,165,36,0.95)";
  g.lineWidth = 2.2;
  for (const o of [-16, 0, 16]) { g.beginPath(); g.moveTo(o, 16); g.lineTo(o + 16, 0); g.stroke(); }
  map.addImage("hatch", g.getImageData(0, 0, 16, 16), { pixelRatio: 2 });
}

// ----------------------------------------------------------------- grid ---
let slot: "a" | "b" = "a";
const OPACITY = 0.40;
export const activeGridLayer = () => `grid-${slot}`;

export function addGrid(map: MLMap, before?: string) {
  for (const s of ["a", "b"] as const) {
    map.addSource(`grid-${s}`, { type: "vector", tiles: [tileUrl("grid/risk_overall")], minzoom: 9, maxzoom: 15, promoteId: undefined });
    map.addLayer({ id: `grid-${s}`, type: "fill", source: `grid-${s}`, "source-layer": "grid",
      paint: { "fill-color": "rgba(0,0,0,0)", "fill-opacity": 0, "fill-opacity-transition": { duration: 450, delay: 0 }, "fill-antialias": false } }, before);
    map.addLayer({ id: `grid-${s}-hatch`, type: "fill", source: `grid-${s}`, "source-layer": "grid", layout: { visibility: "none" },
      paint: { "fill-pattern": "hatch", "fill-opacity": ["interpolate", ["linear"], ["zoom"], 10, 0.1, 14, 0.18] } }, before);
    map.addLayer({ id: `grid-${s}-hover`, type: "line", source: `grid-${s}`, "source-layer": "grid",
      paint: { "line-color": "#1f6677", "line-width": 1.6, "line-opacity": ["case", ["boolean", ["feature-state", "hover"], false], 0.95, 0] } }, before);
  }
}

/** Cross-fade to a new parameter: load it into the hidden slot, then swap opacities once tiles arrive. */
export function showParam(map: MLMap, p: Param | undefined, key: string) {
  const next = slot === "a" ? "b" : "a";
  const prev = slot;
  const id = `grid-${next}`;
  const source = map.getSource(id) as VectorTileSource;
  map.setPaintProperty(id, "fill-color", colorExpr(p));
  map.setLayoutProperty(`${id}-hatch`, "visibility", p?.provenance === "synthetic" ? "visible" : "none");
  slot = next;
  const finish = () => {
    window.clearTimeout(fallback);
    map.off("sourcedata", onSource);
    if (slot !== next || map.getSource(id) !== source) return;
    map.setPaintProperty(id, "fill-opacity", gridOpacity(map));
    map.setPaintProperty(`grid-${prev}`, "fill-opacity", 0);
    map.setLayoutProperty(`grid-${prev}-hatch`, "visibility", "none");
  };
  const onSource = (event: MapSourceDataEvent) => {
    if (event.sourceId === id && event.isSourceLoaded) finish();
  };
  const fallback = window.setTimeout(finish, 700);
  map.on("sourcedata", onSource);
  source.setTiles([tileUrl(`grid/${key}`)]);
}

export const gridOpacity = (map: MLMap) => (map.getZoom() >= 15 ? 0.28 : map.getZoom() >= 14 ? 0.35 : OPACITY);

// ------------------------------------------------------------- overlays ---
const SYN = ["==", ["get", "src"], "synthetic"];
type Spec = Record<string, any>;

function overlaySpecs(kind: string): Spec[] {
  switch (kind) {
    case "wards": return [
      { type: "line", paint: { "line-color": "#5e7b72", "line-opacity": ["interpolate", ["linear"], ["zoom"], 10, 0.27, 14, 0.52], "line-width": 0.85 } },
    ];
    case "lake": return [
      { type: "fill", paint: { "fill-color": "#619fbe", "fill-opacity": 0.45 } },
      { type: "fill", filter: SYN, paint: { "fill-pattern": "hatch", "fill-opacity": 0.35 } },
      { type: "line", paint: { "line-color": "#5797b5", "line-width": 1 } },
    ];
    case "lake_buffer": return [
      { type: "fill", paint: { "fill-color": "#22d3ee", "fill-opacity": 0.14 } },
      { type: "line", paint: { "line-color": "#137e9b", "line-width": 1, "line-dasharray": [2, 2], "line-opacity": 0.8 } },
    ];
    case "drain_buffer": return [
      { type: "fill", paint: { "fill-color": "#38bdf8", "fill-opacity": 0.1 } },
    ];
    case "drain": return [
      { type: "line", layout: { "line-cap": "round", "line-join": "round" }, paint: {
        "line-color": "#5199b0", "line-opacity": 0.73,
        "line-width": ["match", ["get", "cls"], "primary", 2.1, "secondary", 1.3, 0.8] } },
    ];
    case "lost_lake": return [
      { type: "fill", paint: { "fill-color": "#a78bfa", "fill-opacity": 0.16 } },
      { type: "line", paint: { "line-color": "#8065b0", "line-width": 1.4, "line-dasharray": [1, 1.6] } },
    ];
    case "road": return [{ type: "line", paint: { "line-color": "#94a3b8", "line-opacity": 0.35, "line-width": ["match", ["get", "cls"], ["motorway", "trunk"], 1.8, 1] } }];
    case "building": return [
      { type: "fill", id: "flat", paint: { "fill-color": bldColor, "fill-opacity": 0.85, "fill-outline-color": "rgba(255,255,255,0.15)" } },
      { type: "fill-extrusion", id: "3d", layout: { visibility: "none" }, paint: {
        "fill-extrusion-color": bldColor, "fill-extrusion-height": ["coalesce", ["get", "h"], 6], "fill-extrusion-opacity": 0.9,
        "fill-extrusion-vertical-gradient": true } },
    ];
    case "encroachment": return [
      { type: "fill", maxzoom: 14, paint: { "fill-color": ["match", ["get", "enc"], "lake", "#ff3d6e", "#ff9f43"], "fill-opacity": 0.95 } },
      { type: "line", maxzoom: 14, paint: { "line-color": ["match", ["get", "enc"], "lake", "#ff3d6e", "#ff9f43"], "line-width": 2.5, "line-blur": 2, "line-opacity": 0.7 } },
    ];
    case "hotspot": return [  // static glow: no per-frame repaint, so panning stays smooth
      { type: "circle", paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 9, 15, 20], "circle-color": "#38bdf8", "circle-opacity": 0.22, "circle-blur": 0.8 } },
      { type: "circle", paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 3.5, 15, 6], "circle-color": "#38bdf8", "circle-stroke-color": "#e0f2fe", "circle-stroke-width": 1.5 } },
    ];
    case "hospital": return [{ type: "circle", paint: { "circle-radius": 4.5, "circle-color": "#34d399", "circle-stroke-color": "#052e24", "circle-stroke-width": 1.5 } }];
    case "fire_station": return [{ type: "circle", paint: { "circle-radius": 4.5, "circle-color": "#fb7185", "circle-stroke-color": "#3b0711", "circle-stroke-width": 1.5 } }];
    default: return [];
  }
}
const bldColor = ["match", ["get", "enc"], "lake", "#ff3d6e", "drain", "#ff9f43", "#5b6475"];

export const OVERLAY_ORDER = ["wards", "road", "drain_buffer", "lake_buffer", "lake", "lost_lake", "drain", "building", "encroachment", "hospital", "fire_station", "hotspot"];

export function addOverlays(map: MLMap, layers: Layer[], visible: Record<string, boolean>, before?: string) {
  const byKind = Object.fromEntries(layers.map((l) => [l.kind, l]));
  for (const kind of OVERLAY_ORDER) {
    const meta = byKind[kind];
    if (!meta || !meta.count) continue;
    const attribution = ["road", "drain", "lake", "hospital", "fire_station"].includes(kind)
      ? '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>' : undefined;
    map.addSource(`ov-${kind}`, { type: "vector", tiles: [tileUrl(`features/${kind}`)], minzoom: meta.minzoom, maxzoom: 16, attribution });
    overlaySpecs(kind).forEach((s, i) => {
      const { id, ...spec } = s;
      const vis = visible[kind] ? "visible" : "none";
      const pointish = ["symbol", "circle"].includes(spec.type) && kind !== "wards" && kind !== "lost_lake";
      map.addLayer({ ...spec, id: `ov-${kind}-${id ?? i}`, source: `ov-${kind}`, "source-layer": "features",
        minzoom: spec.minzoom ?? meta.minzoom, layout: { ...(spec.layout ?? {}), visibility: spec.layout?.visibility === "none" && vis === "visible" ? "none" : vis } } as any,
        pointish ? undefined : before);
    });
  }
}

/** One label per ward / lost lake (GeoJSON points), named ov-<kind>-lbl so overlay toggles cover them. */
export async function addLabels(map: MLMap, visible: Record<string, boolean>, signal: AbortSignal) {
  const data = await (await fetch(`${API}/labels`, { signal })).json();
  if (signal.aborted) return;
  map.addSource("labels", { type: "geojson", data });
  const halo = { "text-halo-color": "#edf5f6", "text-halo-width": 1.2 };
  map.addLayer({ id: "ov-wards-lbl", type: "symbol", source: "labels", minzoom: 13, filter: ["==", ["get", "kind"], "wards"],
    layout: { visibility: visible.wards ? "visible" : "none", "text-field": ["get", "name"], "text-size": 11, "text-font": ["Noto Sans Regular"], "text-letter-spacing": 0.04 },
    paint: { "text-color": "#38596e", ...halo } });
  map.addLayer({ id: "ov-lost_lake-lbl", type: "symbol", source: "labels", minzoom: 12, filter: ["==", ["get", "kind"], "lost_lake"],
    layout: { visibility: visible.lost_lake ? "visible" : "none", "text-field": ["concat", "Former ", ["get", "name"]], "text-size": 11.5, "text-font": ["Noto Sans Italic"], "text-max-width": 9 },
    paint: { "text-color": "#654687", ...halo } });
}

export function setOverlay(map: MLMap, kind: string, on: boolean, threeD: boolean) {
  for (const l of map.getStyle().layers) {
    if (!l.id.startsWith(`ov-${kind}-`)) continue;
    let vis = on;
    if (kind === "building") vis = on && (l.id.endsWith("-3d") ? threeD : !threeD);
    map.setLayoutProperty(l.id, "visibility", vis ? "visible" : "none");
  }
}

export function addSatellite(map: MLMap, before?: string) {
  map.addSource("satellite", { type: "raster", tiles: [SATELLITE], tileSize: 256, maxzoom: 19,
    attribution: "Imagery © Esri, Maxar, Earthstar Geographics" });
  map.addLayer({ id: "satellite", type: "raster", source: "satellite", layout: { visibility: "none" }, paint: { "raster-brightness-max": 0.75, "raster-saturation": -0.2 } }, before);
}

// ------------------------------------------------------------ city + AOI ---
const WORLD = [[-180, -85], [180, -85], [180, 85], [-180, 85], [-180, -85]];

function rings(g: Geometry): number[][][] {
  if (g.type === "Polygon") return [g.coordinates[0]];
  if (g.type === "MultiPolygon") return g.coordinates.map((p: any) => p[0]);
  return [];
}
export const maskOf = (g: Geometry) => ({ type: "Feature" as const, properties: {}, geometry: { type: "Polygon" as const, coordinates: [WORLD, ...rings(g)] } });

export function addCity(map: MLMap, boundary: Geometry, before?: string) {
  map.addSource("city", { type: "geojson", data: { type: "Feature", properties: {}, geometry: boundary as any } });
  map.addSource("city-mask", { type: "geojson", data: maskOf(boundary) as any });
  map.addLayer({ id: "city-mask", type: "fill", source: "city-mask", paint: { "fill-color": "#edf1ea", "fill-opacity": 0.19 } }, before);
  map.addLayer({ id: "city-line", type: "line", source: "city", paint: { "line-color": "#3b7873", "line-width": 1.3, "line-opacity": 0.8 } }, before);
}

export function addAoi(map: MLMap) {
  const empty = { type: "FeatureCollection", features: [] } as any;
  map.addSource("aoi", { type: "geojson", data: empty });
  map.addSource("aoi-mask", { type: "geojson", data: empty });
  map.addLayer({ id: "aoi-mask", type: "fill", source: "aoi-mask",
    paint: { "fill-color": AOI_COLORS.casing, "fill-opacity": 0.23, "fill-opacity-transition": { duration: 400 } } });
  map.addLayer({ id: "aoi-fill", type: "fill", source: "aoi", paint: { "fill-color": AOI_COLORS.fill, "fill-opacity": 0.14 } });
  // The dark casing and white halo keep the red line distinct on pale streets and dark imagery.
  map.addLayer({ id: "aoi-casing", type: "line", source: "aoi", layout: { "line-join": "round" },
    paint: { "line-color": AOI_COLORS.casing, "line-width": 11 } });
  map.addLayer({ id: "aoi-halo", type: "line", source: "aoi", layout: { "line-join": "round" },
    paint: { "line-color": AOI_COLORS.halo, "line-width": 8 } });
  map.addLayer({ id: "aoi-line", type: "line", source: "aoi", layout: { "line-join": "round" },
    paint: { "line-color": AOI_COLORS.boundary, "line-width": 4 } });
}

/** A Point becomes a geodesic-ish circle so the buffer is visible. */
export function aoiShape(g: Geometry, bufferM: number): Geometry {
  if (g.type !== "Point") return g;
  const [lon, lat] = g.coordinates as number[];
  const dLat = bufferM / 110574, dLon = bufferM / (111320 * Math.cos((lat * Math.PI) / 180));
  const ring = Array.from({ length: 73 }, (_, i) => {
    const a = (i / 72) * Math.PI * 2;
    return [lon + dLon * Math.cos(a), lat + dLat * Math.sin(a)];
  });
  return { type: "Polygon", coordinates: [ring] };
}

export function bboxOf(g: Geometry): [number, number, number, number] {
  const pts: number[][] = rings(g).flat();
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}
