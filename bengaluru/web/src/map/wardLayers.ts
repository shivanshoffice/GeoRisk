import type { ExpressionSpecification, Map } from "maplibre-gl";
import type { Param } from "../lib/api";
import { AOI_COLORS, riskColor } from "../lib/theme";
import type { WardRiskWorkspace } from "../lib/wardRisk";
import { activeGridLayer } from "./layers";

export const WARD_RISK = "ward-risk";
const OUTLINE = "ward-risk-outline";
const NO_SCORE = "#9caab4";

export function addWardLayers(map: Map) {
  if (!map.getSource("ov-wards")) return;
  map.addLayer({
    id: WARD_RISK, type: "fill", source: "ov-wards", "source-layer": "features",
    layout: { visibility: "none" }, paint: { "fill-color": NO_SCORE, "fill-opacity": 0.53, "fill-color-transition": { duration: 0 } },
  }, "ov-wards-0");
  map.addLayer({
    id: OUTLINE, type: "line", source: "ov-wards", "source-layer": "features",
    layout: { visibility: "none", "line-join": "round" },
    paint: { "line-color": AOI_COLORS.halo, "line-width": 0.8 },
  }, "ov-wards-0");
}

export function updateWardLayers(map: Map, wards?: WardRiskWorkspace, param?: Param) {
  if (!map.getLayer(WARD_RISK)) return;
  for (const layer of map.getStyle().layers) {
    if (layer.id === WARD_RISK || layer.id === OUTLINE) {
      map.setLayoutProperty(layer.id, "visibility", wards?.index.isSuccess ? "visible" : "none");
    } else if (layer.id.startsWith("aoi-") || layer.id.startsWith("grid-")) {
      const hatch = layer.id.endsWith("-hatch");
      const visible = !wards && (!hatch || (layer.id === activeGridLayer() + "-hatch" && param?.provenance === "synthetic"));
      map.setLayoutProperty(layer.id, "visibility", visible ? "visible" : "none");
    }
  }
  if (!wards) return;

  const colors = wards.rankings.flatMap(({ id, score }) => score === null ? [] : [id, riskColor(score)]);
  const selected: ExpressionSpecification = ["==", ["get", "id"], wards.selection?.id ?? -1];
  map.setPaintProperty(WARD_RISK, "fill-color", colors.length ? ["match", ["get", "id"], ...colors, NO_SCORE] : NO_SCORE);
  map.setPaintProperty(OUTLINE, "line-color", ["case", selected, AOI_COLORS.boundary, AOI_COLORS.halo]);
  map.setPaintProperty(OUTLINE, "line-width", ["case", selected, 3, 0.8]);
}
