import { useRef, useState } from "react";
import { Circle, Lasso, MapPin, MousePointer2, Pentagon, Square, Upload, X } from "lucide-react";
import type { Geometry } from "../lib/api";
import { useStore, type Tool } from "../lib/store";

const TOOLS: { id: Tool; icon: any; label: string; key: string; hint: string }[] = [
  { id: "inspect", icon: MousePointer2, label: "Inspect", key: "V", hint: "Click anywhere for a quick report" },
  { id: "point", icon: MapPin, label: "Point", key: "P", hint: "Drop a point; uses the radius below" },
  { id: "polygon", icon: Pentagon, label: "Polygon", key: "G", hint: "Click vertices; double-click to finish" },
  { id: "rectangle", icon: Square, label: "Rectangle", key: "R", hint: "Click two corners" },
  { id: "circle", icon: Circle, label: "Circle", key: "C", hint: "Click centre, then the edge" },
  { id: "freehand", icon: Lasso, label: "Freehand", key: "F", hint: "Click, sketch around, click to close" },
];

export default function ToolDock() {
  const { tool, bufferM, aoi, set, analyze } = useStore();
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState("");
  const radius = tool === "inspect" || tool === "point";
  const hint = TOOLS.find((item) => item.id === tool)?.hint;
  async function read(file: File) {
    try {
      if (file.size > 4_000_000) throw new Error("Choose an AOI file under 4 MB.");
      const contents = await file.text();
      const geom = file.name.toLowerCase().endsWith(".kml") ? kmlGeometry(contents) : geoJsonGeometry(JSON.parse(contents));
      setError("");
      set({ tool: "inspect" });
      analyze({ geometry: geom, label: file.name.replace(/\.[^.]+$/, ""), bufferM });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to open AOI file.");
    }
  }
  return (
    <div className="map-tools">
    <div className="dock" role="group" aria-label="Area selection tools">
      {error && <div className="upload-error glass" role="alert">{error}
        <button className="icon-btn" onClick={() => setError("")} aria-label="Dismiss upload error"><X size={14} /></button>
      </div>}
      {TOOLS.map(({ id, icon: Icon, label, key }) => (
        <button key={id} className={`dock-btn ${tool === id ? "on" : ""}`} onClick={() => set({ tool: id })} aria-label={label}
          aria-pressed={tool === id} title={`${label} (${key})`}>
          <Icon size={18} strokeWidth={1.8} />
          <span className="tool-label">{label}</span>
        </button>
      ))}
      {radius && <label className="dock-radius">
        <span>Radius</span>
        <input type="range" min={50} max={1000} step={25} value={bufferM}
          onChange={(e) => set({ bufferM: +e.target.value })} aria-label="Radius" />
        <output>{bufferM} m</output>
      </label>}
      <input type="file" accept=".geojson,.json,.kml" ref={input} hidden aria-label="AOI geometry file"
        onChange={(event) => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = "";
          if (file) void read(file);
        }} />
      <button className="btn ghost upload-button" onClick={() => input.current?.click()} aria-label="Upload AOI" title="Upload a GeoJSON or KML boundary">
        <Upload size={16} /><span>Upload AOI</span>
      </button>
      <button className="icon-btn clear-area" disabled={!aoi} onClick={() => set({ aoi: null, tool: "inspect" })} aria-label="Clear" title="Clear area">
        <X size={18} strokeWidth={1.8} />
      </button>
    </div>
    {tool !== "inspect" && <div className="drawing-guide" role="status">{hint}<button className="text-button" onClick={() => set({ tool: "inspect" })}>Cancel drawing</button></div>}
    </div>
  );
}

function geoJsonGeometry(value: any): Geometry {
  if (value?.type === "Feature") return geoJsonGeometry(value.geometry);
  if (value?.type === "FeatureCollection" && Array.isArray(value.features)) {
    const parts = value.features.map(geoJsonGeometry) as Geometry[];
    if (parts.length === 1) return parts[0];
    if (parts.length && parts.every((g) => g.type !== "Point"))
      return { type: "MultiPolygon", coordinates: parts.flatMap((p) => p.type === "Polygon" ? [p.coordinates] : p.coordinates) };
  }
  if (["Point", "Polygon", "MultiPolygon"].includes(value?.type) && Array.isArray(value.coordinates))
    return { type: value.type, coordinates: value.coordinates };
  throw new Error("Choose a point, polygon or set of polygons in WGS84.");
}

function kmlGeometry(text: string): Geometry {
  const xml = new DOMParser().parseFromString(text, "application/xml");
  if (xml.querySelector("parsererror") || xml.doctype) throw new Error("This KML file is invalid.");
  const coords = (node: Element) => (node.getElementsByTagNameNS("*", "coordinates")[0]?.textContent || "").trim()
    .split(/\s+/).filter(Boolean).map((vertex) => vertex.split(",").slice(0, 2).map(Number));
  const polys = Array.from(xml.getElementsByTagNameNS("*", "Polygon")).map((poly) => {
    const boundaries = ["outerBoundaryIs", "innerBoundaryIs"].flatMap(name =>
      Array.from(poly.getElementsByTagNameNS("*", name)).map(coords));
    if (!boundaries[0]?.length) throw new Error("The KML polygon has no coordinates.");
    return boundaries;
  });
  if (polys.length) return polys.length === 1
    ? { type: "Polygon", coordinates: polys[0] } : { type: "MultiPolygon", coordinates: polys };
  const points = xml.getElementsByTagNameNS("*", "Point");
  if (points.length === 1 && coords(points[0]).length === 1)
    return { type: "Point", coordinates: coords(points[0])[0] };
  throw new Error("Choose a KML with an area or one point.");
}
