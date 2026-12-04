import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { Geometry } from "./api";

export type Tool = "inspect" | "point" | "polygon" | "rectangle" | "circle" | "freehand";
export interface Aoi { geometry: Geometry; label: string; bufferM: number }

interface State {
  view: "map" | "dashboard" | "data" | "batch";
  tool: Tool;
  bufferM: number;
  aoi: Aoi | null;
  active: string; // parameter shown as the hex layer
  overlays: Record<string, boolean>;
  basemap: "streets" | "satellite";
  corridorBasemap: "terrain" | "satellite";
  threeD: boolean;
  set: (p: Partial<State>) => void;
  toggleOverlay: (k: string) => void;
  analyze: (aoi: Aoi) => void;
}

const preferences = {
  active: "risk_overall",
  overlays: { lake: true, lost_lake: true, drain: true, encroachment: false, hotspot: false, wards: true, building: false, road: true } as Record<string, boolean>,
  basemap: "streets" as State["basemap"],
  corridorBasemap: "terrain" as State["corridorBasemap"],
  threeD: false,
  bufferM: 250,
};

export const useStore = create<State>()(
  persist(
    (set) => ({
      view: "map",
      tool: "inspect",
      aoi: null,
      ...preferences,
      set: (p) => set(p),
      toggleOverlay: (k) => set((s) => ({ overlays: { ...s.overlays, [k]: !s.overlays[k] } })),
      analyze: (aoi) => set({ aoi, view: "map", tool: "inspect" }),
    }),
    {
      name: "georisk-atlas-bengaluru-ui",
      version: 1,
      migrate: (saved) => {
        const old = saved as Partial<typeof preferences> | undefined;
        return { ...preferences, ...old, basemap: old?.basemap === "satellite" ? "satellite" : "streets" };
      },
      partialize: (s) => ({ active: s.active, overlays: s.overlays, basemap: s.basemap, corridorBasemap: s.corridorBasemap, threeD: s.threeD, bufferM: s.bufferM }),
    },
  ),
);
