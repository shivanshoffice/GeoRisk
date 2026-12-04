import { useEffect, useRef } from "react";
import maplibregl, { type JumpToOptions, type Map as MLMap } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import {
  TerraDraw, TerraDrawCircleMode, TerraDrawFreehandMode, TerraDrawPointMode, TerraDrawPolygonMode, TerraDrawRectangleMode,
} from "terra-draw";
import { TerraDrawMapLibreGLAdapter } from "terra-draw-maplibre-gl-adapter";
import { create } from "zustand";
import type { Geometry, Layer, Meta, Param } from "../lib/api";
import type { Bounds, Corridor, Region } from "../lib/corridor";
import { useStore, type Tool } from "../lib/store";
import { AOI_COLORS } from "../lib/theme";
import type { WardRiskWorkspace } from "../lib/wardRisk";
import { WARD_RISK, addWardLayers, updateWardLayers } from "./wardLayers";
import { ASSETS, blankStyle, corridorBounds, corridorStyle, REFERENCE, SEGMENTS, syncCorridor } from "./corridorLayers";
import {
  activeGridLayer, addAoi, addCity, addGrid, addImages, addLabels, addOverlays, addSatellite, aoiShape, bboxOf,
  gridOpacity, loadStyle, maskOf, OVERLAY_ORDER, setOverlay, showParam,
} from "./layers";

export const useHover = create<{ x: number; y: number; grid?: Record<string, any>; feature?: { kind: string; props: Record<string, any> } } | null>(() => null);
export const useMapViewpoint = create<{ lat: number; lon: number; zoom: number } | null>(() => null);
export const mapRef: { current: MLMap | null } = { current: null };

const DRAW_STYLE = {
  fillColor: AOI_COLORS.fill,
  fillOpacity: 0.21,
  outlineColor: AOI_COLORS.boundary,
  outlineWidth: 4,
  closingPointColor: AOI_COLORS.halo,
  closingPointOutlineColor: AOI_COLORS.boundary,
  closingPointOutlineWidth: 2,
};
const TOOL_MODE: Record<Tool, string> = { inspect: "static", point: "point", polygon: "polygon", rectangle: "rectangle", circle: "circle", freehand: "freehand" };
const LABEL: Record<string, string> = { point: "Point", polygon: "Polygon", rectangle: "Rectangle", circle: "Circle", freehand: "Freehand area" };

interface Props {
  region: Region;
  meta?: Meta;
  params?: Param[];
  layers?: Layer[];
  corridor: Corridor;
  wards?: WardRiskWorkspace;
  onWardClick: (id: number) => void;
}

export function mapInsets(map: MLMap) {
  const { clientHeight, clientWidth } = map.getContainer();
  const side = Math.min(34, Math.round(clientWidth * 0.15));
  return { top: Math.min(92, Math.round(clientHeight * 0.28)), bottom: Math.min(65, Math.round(clientHeight * 0.2)), left: side, right: side };
}

export function fitCoverage(map: MLMap, bounds: Bounds, duration = 500) {
  map.resize();
  map.fitBounds([[bounds[0], bounds[1]], [bounds[2], bounds[3]]], {
    padding: mapInsets(map), maxZoom: 15, pitch: 0, bearing: 0, duration,
  });
}

export default function MapView({ region, meta, params, layers, corridor, wards, onWardClick }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const ready = useRef<Region | null>(null);
  const cameras = useRef<Partial<Record<Region, JumpToOptions>>>({});
  const drawnAt = useRef(0);
  const drawRef = useRef<TerraDraw | null>(null);
  const corridorRef = useRef(corridor);
  corridorRef.current = corridor;
  const wardRef = useRef({ wards, onWardClick });
  wardRef.current = { wards, onWardClick };
  const byKey = useRef<Record<string, Param>>({});
  byKey.current = Object.fromEntries((params ?? []).map((p) => [p.key, p]));
  const { active, overlays, basemap, corridorBasemap, threeD, aoi, tool } = useStore();

  useEffect(() => {
    if (!el.current) return;
    const map = new maplibregl.Map({
      container: el.current, style: blankStyle(), center: [77.6, 13], zoom: 10,
      minZoom: 6, maxZoom: 18, attributionControl: { compact: true }, fadeDuration: 180,
    });
    mapRef.current = map;
    const resize = new ResizeObserver(() => {
      if (el.current?.clientWidth && el.current.clientHeight) map.resize();
    });
    resize.observe(el.current);
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "bottom-right");
    map.addControl(new maplibregl.ScaleControl({ maxWidth: 90 }), "bottom-right");
    map.on("moveend", () => {
      const { lat, lng } = map.getCenter();
      useMapViewpoint.setState({ lat, lon: lng, zoom: map.getZoom() }, true);
    });
    map.on("zoomend", () => {
      if (ready.current === "bengaluru") map.setPaintProperty(activeGridLayer(), "fill-opacity", gridOpacity(map));
    });
    map.on("click", (event) => {
      if (ready.current === "sinthan") {
        const road = corridorRef.current;
        if (road.draft) {
          road.addVertex([+event.lngLat.lng.toFixed(6), +event.lngLat.lat.toFixed(6)]);
          return;
        }
        const { x, y } = event.point;
        const hit = map.queryRenderedFeatures([[x - 5, y - 5], [x + 5, y + 5]], { layers: [REFERENCE, ASSETS, SEGMENTS] })[0];
        if (hit?.layer.id === REFERENCE) road.openReference();
        else if (hit?.properties.id) road.select(String(hit.properties.id));
      } else if (ready.current === "bengaluru") {
        const st = useStore.getState();
        if (st.tool !== "inspect" || performance.now() - drawnAt.current < 400) return;
        if (wardRef.current.wards) {
          const ward = map.getLayer(WARD_RISK) && map.queryRenderedFeatures(event.point, { layers: [WARD_RISK] })[0];
          if (typeof ward?.properties.id === "number") wardRef.current.onWardClick(ward.properties.id);
          return;
        }
        const geometry: Geometry = { type: "Point", coordinates: [+event.lngLat.lng.toFixed(5), +event.lngLat.lat.toFixed(5)] };
        st.analyze({ geometry, label: "Point", bufferM: st.bufferM });
      }
    });

    let frame = 0;
    let lastHit: { source: string; id: string | number } | undefined;
    map.on("mousemove", (event) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        if (ready.current !== "bengaluru") return;
        if (wardRef.current.wards) {
          const hit = map.getLayer(WARD_RISK) && map.queryRenderedFeatures(event.point, { layers: [WARD_RISK] }).length;
          map.getCanvas().style.cursor = hit ? "pointer" : "";
          return;
        }
        const grid = activeGridLayer();
        const interactive = map.getStyle().layers.filter((l) => l.id.startsWith("ov-") &&
          !l.id.startsWith("ov-wards") && l.layout?.visibility !== "none" && l.type !== "line").map((l) => l.id);
        const hits = map.queryRenderedFeatures(event.point, { layers: [...interactive, grid] });
        const g = hits.find((hit) => hit.layer.id === grid);
        const f = hits.find((hit) => hit.layer.id !== grid);
        if (lastHit && map.getSource(lastHit.source)) map.setFeatureState({ ...lastHit, sourceLayer: "grid" }, { hover: false });
        lastHit = g?.id === undefined ? undefined : { source: g.source, id: g.id };
        if (lastHit) map.setFeatureState({ ...lastHit, sourceLayer: "grid" }, { hover: true });
        map.getCanvas().style.cursor = useStore.getState().tool === "inspect" ? (g || f ? "pointer" : "") : "crosshair";
        useHover.setState(g || f ? { x: event.point.x, y: event.point.y, grid: g?.properties,
          feature: f && { kind: f.layer.id.split("-").slice(1, -1).join("_"), props: f.properties },
        } : null, true);
      });
    });
    map.on("mouseout", () => useHover.setState(null, true));
    return () => {
      cancelAnimationFrame(frame);
      resize.disconnect();
      drawRef.current?.stop();
      drawRef.current = null;
      mapRef.current = null;
      ready.current = null;
      map.remove();
    };
  }, []);

  const city = region === "bengaluru" ? meta : undefined;
  const cityLayers = region === "bengaluru" ? layers : undefined;
  const frozen = region === "sinthan" ? corridor.meta : undefined;

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    let cancelled = false;
    const labels = new AbortController();
    const bounds: Bounds | undefined = city ? [city.bbox[0], city.bbox[1], city.bbox[2], city.bbox[3]] : frozen?.bounds;
    if (!bounds) {
      map.setStyle(blankStyle(), { diff: false });
      return;
    }

    function setupRegion() {
      if (!map || cancelled) return;
      ready.current = region;
      const state = useStore.getState();
      if (city && cityLayers) {
        addImages(map);
        const firstSymbol = map.getStyle().layers.find((layer) => layer.type === "symbol")?.id;
        addSatellite(map, firstSymbol);
        addGrid(map, firstSymbol);
        addCity(map, city.boundary, firstSymbol);
        addOverlays(map, cityLayers, state.overlays, firstSymbol);
        addLabels(map, state.overlays, labels.signal).catch(() => undefined);
        addAoi(map);
        addWardLayers(map);
        updateOverlays(map, state.overlays, state.threeD);
        map.setLayoutProperty("satellite", "visibility", state.basemap === "satellite" ? "visible" : "none");
        showParam(map, byKey.current[state.active], state.active);
        updateWardLayers(map, wardRef.current.wards, byKey.current[state.active]);
        if (state.aoi) syncAoi(map, state.aoi.geometry, state.aoi.bufferM, false);
        const draw = new TerraDraw({
          adapter: new TerraDrawMapLibreGLAdapter({ map }),
          modes: [
            new TerraDrawPointMode({ styles: { pointColor: AOI_COLORS.boundary, pointOutlineColor: AOI_COLORS.halo, pointWidth: 6, pointOutlineWidth: 2 } }),
            new TerraDrawPolygonMode({ styles: DRAW_STYLE }),
            new TerraDrawRectangleMode({ styles: DRAW_STYLE }),
            new TerraDrawCircleMode({ styles: DRAW_STYLE }),
            new TerraDrawFreehandMode({ styles: DRAW_STYLE }),
          ],
        });
        drawRef.current = draw;
        draw.start();
        draw.setMode(TOOL_MODE[state.tool]);
        draw.on("finish", (id, ctx) => {
          const feature = draw.getSnapshotFeature(id);
          setTimeout(() => { if (drawRef.current === draw) draw.clear(); }, 0);
          if (!feature) return;
          const current = useStore.getState();
          drawnAt.current = performance.now();
          current.analyze({ geometry: feature.geometry as Geometry, label: LABEL[ctx.mode] ?? "Area", bufferM: current.bufferM });
        });
      } else if (frozen) {
        addSatellite(map, "sinthan-streams");
        map.setLayoutProperty("satellite", "visibility", state.corridorBasemap === "satellite" ? "visible" : "none");
        syncCorridor(map, corridorRef.current);
      }
      const restored = cameras.current[region];
      const target = frozen ? corridorBounds(corridorRef.current) ?? bounds : bounds;
      map.setMaxBounds(null);
      map.setMinZoom(city ? 9 : 6);
      if (restored) map.jumpTo(restored);
      else if (target) {
        fitCoverage(map, target, 0);
        if (city && state.threeD) map.jumpTo({ pitch: 55, bearing: -18 });
      }
      if (city) map.setMaxBounds([[77.25, 12.65], [78, 13.35]]);
      map.getCanvas().style.cursor = (city ? state.tool !== "inspect" : corridorRef.current.draft !== null) ? "crosshair" : "";
      el.current?.setAttribute("data-map-ready", "true");
    }

    // Each region owns its style and local layers. The map and its controls persist.
    void (frozen ? Promise.resolve(corridorStyle(frozen.bounds)) : loadStyle()).then((style) => {
      if (cancelled) return;
      map.once("style.load", setupRegion);
      map.setStyle(style, { diff: false });
    });
    return () => {
      cancelled = true;
      labels.abort();
      if (ready.current === region) cameras.current[region] = {
        center: map.getCenter(), zoom: map.getZoom(), bearing: map.getBearing(), pitch: map.getPitch(),
      };
      ready.current = null;
      map.off("style.load", setupRegion);
      drawRef.current?.stop();
      drawRef.current = null;
      useHover.setState(null, true);
      el.current?.removeAttribute("data-map-ready");
    };
  }, [region, city, cityLayers, frozen]);

  useEffect(() => { if (ready.current === "bengaluru" && mapRef.current) showParam(mapRef.current, byKey.current[active], active); }, [active]);
  useEffect(() => { if (ready.current === "bengaluru" && mapRef.current) updateOverlays(mapRef.current, overlays, threeD); }, [overlays, threeD]);
  useEffect(() => {
    if (ready.current === "bengaluru") mapRef.current?.easeTo({ pitch: threeD ? 55 : 0, bearing: threeD ? -18 : 0, duration: 900 });
  }, [threeD]);
  useEffect(() => {
    const currentRegion = ready.current;
    if (!currentRegion) return;
    const selected = currentRegion === "bengaluru" ? basemap : corridorBasemap;
    mapRef.current?.setLayoutProperty("satellite", "visibility", selected === "satellite" ? "visible" : "none");
  }, [basemap, corridorBasemap]);

  const wardMode = !!wards;
  const rankings = wards?.rankings;
  const selectedWard = wards?.selection?.id;
  useEffect(() => {
    const map = mapRef.current;
    if (map && ready.current === "bengaluru") updateWardLayers(map, wardRef.current.wards, byKey.current[active]);
  }, [wardMode, rankings, selectedWard, active]);
  useEffect(() => { useHover.setState(null, true); }, [wardMode]);
  useEffect(() => {
    const map = mapRef.current;
    if (ready.current !== "bengaluru" || !map) return;
    if (!aoi) {
      clearAoi(map);
      return;
    }
    // The selection can open the inspector and change the map viewport.
    const frame = requestAnimationFrame(() => {
      if (ready.current !== "bengaluru") return;
      map.resize();
      syncAoi(map, aoi.geometry, aoi.bufferM, true);
    });
    return () => cancelAnimationFrame(frame);
  }, [aoi]);
  useEffect(() => {
    if (ready.current !== "bengaluru") return;
    drawRef.current?.setMode(TOOL_MODE[tool]);
    if (mapRef.current) mapRef.current.getCanvas().style.cursor = tool === "inspect" ? "" : "crosshair";
  }, [tool]);

  const driver = corridor.geometry;
  const drawing = corridor.draft !== null;
  useEffect(() => {
    if (ready.current === "sinthan" && mapRef.current) {
      syncCorridor(mapRef.current, corridorRef.current);
      mapRef.current.getCanvas().style.cursor = drawing ? "crosshair" : "";
    }
  }, [corridor.result, corridor.selected, corridor.draft, drawing]);
  useEffect(() => {
    const map = mapRef.current;
    if (ready.current !== "sinthan" || !map) return;
    const bounds = corridorBounds(corridorRef.current);
    if (bounds) fitCoverage(map, bounds);
  }, [driver]);

  return <div ref={el} className="map" />;
}

function updateOverlays(map: MLMap, overlays: Record<string, boolean>, threeD: boolean) {
  OVERLAY_ORDER.forEach((key) => {
    if (map.getStyle().layers.some((layer) => layer.id.startsWith("ov-" + key + "-"))) setOverlay(map, key, !!overlays[key], threeD);
  });
}

function syncAoi(map: MLMap, g: Geometry, bufferM: number, fly: boolean) {
  const shape = aoiShape(g, bufferM);
  (map.getSource("aoi") as maplibregl.GeoJSONSource).setData({ type: "Feature", properties: {}, geometry: shape as any });
  (map.getSource("aoi-mask") as maplibregl.GeoJSONSource).setData(maskOf(shape) as any);
  if (!fly) return;
  const [x0, y0, x1, y1] = bboxOf(shape);
  map.fitBounds([[x0, y0], [x1, y1]], { padding: mapInsets(map), maxZoom: 16, duration: 1000, essential: true });
}

function clearAoi(map: MLMap) {
  const empty = { type: "FeatureCollection", features: [] } as const;
  (map.getSource("aoi") as maplibregl.GeoJSONSource)?.setData({ ...empty, features: [] });
  (map.getSource("aoi-mask") as maplibregl.GeoJSONSource)?.setData({ ...empty, features: [] });
}
