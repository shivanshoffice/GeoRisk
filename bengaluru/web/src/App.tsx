import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, setDataVersion } from "./lib/api";
import { useCityAssessment } from "./lib/cityAssessment";
import { useWardRisk } from "./lib/wardRisk";
import { useCorridor, type Region } from "./lib/corridor";
import type { SessionUpload } from "./lib/observations";
import { useStore, type Tool } from "./lib/store";
import MapView, { fitCoverage, mapInsets, mapRef, useMapViewpoint } from "./map/MapView";
import { corridorBounds } from "./map/corridorLayers";
import TopBar from "./components/TopBar";
import { CorridorBasemap, CorridorInspector, CorridorLegend, CorridorTools } from "./components/CorridorWorkspace";
import ToolDock from "./components/ToolDock";
import Search from "./components/Search";
import LayerPanel from "./components/LayerPanel";
import Report from "./components/Report";
import WardRiskPanel from "./components/WardRiskPanel";
import { HoverCard, Legend, WardLegend } from "./components/Legend";
import Dashboard from "./dashboard/Dashboard";
import DataCatalogue from "./components/DataCatalogue";
import BatchAssets from "./components/BatchAssets";
import SessionObservations from "./components/SessionObservations";
import AssessmentReport, { type ReportDraft, type ReportSelection } from "./components/AssessmentReport";
import { PROV } from "./lib/theme";
import { ChevronDown, ChevronUp, Crosshair, FileText, Info, Layers3, ListOrdered, MapPinned, PencilRuler, ScanLine, X } from "lucide-react";

type Panel = "closed" | "open" | "expanded";
type Tray = "tools" | "layers";
const openPanel = (current: Panel): Panel => current === "closed" ? "open" : current;

const KEYS: Record<string, Tool> = { v: "inspect", p: "point", g: "polygon", r: "rectangle", c: "circle", f: "freehand" };

export default function App() {
  const [region, setRegion] = useState<Region>(() =>
    new URLSearchParams(location.search).get("region") === "sinthan" || /^\/corridor\/?$/.test(location.pathname) ? "sinthan" : "bengaluru");
  const isCity = region === "bengaluru";
  const [uploads, setUploads] = useState<Partial<Record<Region, SessionUpload>>>({});
  const upload = uploads[region];
  const corridor = useCorridor(!isCity, uploads.sinthan);
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: isCity,
    refetchInterval: (q) => q.state.data?.ready ? 60_000 : 3000 });
  const [bootVersion, setBootVersion] = useState<string | null>(null);
  const ready = !!health.data?.ready;
  useEffect(() => {
    if (ready && bootVersion === null) { setDataVersion(health.data!.data_version); setBootVersion(health.data!.data_version); }
  }, [ready, bootVersion, health.data]);
  const on = bootVersion !== null;
  const meta = useQuery({ queryKey: ["meta", bootVersion], queryFn: api.meta, enabled: isCity && on, staleTime: Infinity });
  const params = useQuery({ queryKey: ["params", bootVersion], queryFn: api.params, enabled: isCity && on, staleTime: Infinity });
  const layers = useQuery({ queryKey: ["layers", bootVersion], queryFn: api.layers, enabled: isCity && on, staleTime: Infinity });
  const { view, active, aoi, set, bufferM, analyze, tool } = useStore();
  const [tray, setTray] = useState<Tray | null>(null);
  const [legendOpen, setLegendOpen] = useState(false);
  const [panel, setPanel] = useState<Panel>("closed");
  const inspectorOpen = panel !== "closed";
  const resultsButton = useRef<HTMLButtonElement>(null);
  const stale = isCity && on && health.data && health.data.data_version !== bootVersion;
  const cancelRoadDraw = corridor.setDraft;
  const cityReady = !!(meta.data && params.data && layers.data);
  const cityAssessment = useCityAssessment(aoi, isCity && cityReady, uploads.bengaluru);
  const [cityPanel, setCityPanel] = useState<"area" | "wards">("area");
  const wardMode = isCity && cityPanel === "wards" && tool === "inspect";
  const wardRisk = useWardRisk(wardMode && cityReady, bootVersion);
  const wardSelection = wardRisk.selection;
  const wardBounds = wardRisk.evidence.data?.bounds;
  const corridorSelection = corridor.selection;
  useEffect(() => {
    const map = mapRef.current;
    if (wardMode && wardSelection?.fit && wardBounds && map) fitCoverage(map, wardBounds, 350);
  }, [wardMode, wardSelection, wardBounds]);

  const drawing = isCity ? tool !== "inspect" : corridor.draft !== null;
  const corridorGeometry = corridor.geometry;
  const lastCorridorGeometry = useRef(corridorGeometry);

  useEffect(() => {
    if (!drawing) return;
    if (isCity) setCityPanel("area");
    setPanel("closed");
    setTray("tools");
  }, [drawing, isCity]);

  useEffect(() => {
    if (isCity || !corridorSelection) return;
    setPanel(openPanel);
    setTray(null);
    set({ view: "map" });
  }, [isCity, corridorSelection, set]);

  useEffect(() => {
    if (isCity || !corridorGeometry) return;
    if (lastCorridorGeometry.current && lastCorridorGeometry.current !== corridorGeometry) {
      setTray(null);
      setPanel(openPanel);
    }
    lastCorridorGeometry.current = corridorGeometry;
  }, [isCity, corridorGeometry]);
  const [reportDraft, setReportDraft] = useState<ReportDraft>();

  function openWard(id: number) {
    wardRisk.choose(id);
    setTray(null);
    setPanel(openPanel);
  }

  function showCityPanel(mode: "area" | "wards") {
    set({ tool: "inspect" });
    setCityPanel(mode);
    setTray(null);
    setPanel(openPanel);
  }

  function closeResults() {
    setPanel("closed");
    resultsButton.current?.focus();
  }

  function toggleResults() {
    if (inspectorOpen) {
      closeResults();
      return;
    }
    if (drawing) {
      if (isCity) set({ tool: "inspect" });
      else cancelRoadDraw(null);
    }
    setTray(null);
    setPanel("open");
  }

  function toggleTray(next: Tray) {
    if (tray === next && drawing && next === "tools") return;
    if (tray !== next && window.matchMedia("(max-width:820px)").matches) {
      setPanel("closed");
    }
    setTray(tray === next ? null : next);
  }

  function selectRegion(next: Region) {
    if (next === region) return;
    cancelRoadDraw(null);
    set({ view: "map", tool: "inspect" });
    setRegion(next);
    setPanel("closed");
    setTray(null);
    setLegendOpen(false);
    const url = new URL(location.href);
    url.pathname = "/";
    if (next === "sinthan") url.searchParams.set("region", next);
    else url.searchParams.delete("region");
    history.replaceState(null, "", url);
  }

  useEffect(() => {
    if (!aoi) return;
    if (!isCity) return;
    setCityPanel("area");
    setPanel(openPanel);
    setTray(null);
  }, [aoi, isCity]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, select, textarea") || e.metaKey || e.ctrlKey) return;
      if (document.querySelector('[role="dialog"]')) return;
      const k = e.key.toLowerCase();
      if (k === "escape" && (view === "map" || (!isCity && view === "data"))) {
        if (drawing) {
          if (isCity) set({ tool: "inspect" });
          else cancelRoadDraw(null);
        } else if (tray) setTray(null);
        else if (legendOpen) setLegendOpen(false);
        else if (inspectorOpen) {
          setPanel("closed");
          resultsButton.current?.focus();
        } else if (isCity) set({ aoi: null });
        return;
      }
      if (!isCity) return;
      if (k === "l" && view === "map") {
        setTray((current) => current === "layers" ? null : "layers");
      } else if (k === "/" && view === "map") {
        e.preventDefault();
        document.getElementById("workspace-search")?.focus();
      }
      else if (k === "d") set({ view: useStore.getState().view === "map" ? "dashboard" : "map" });
      else if (KEYS[k] && useStore.getState().view === "map") set({ tool: KEYS[k] });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [set, isCity, cancelRoadDraw, drawing, tray, legendOpen, inspectorOpen, view]);

  const p = params.data?.find((item) => item.key === active) ?? params.data?.find((item) => item.key === "risk_overall");
  const indicators = params.data?.filter((item) => item.category !== "score") ?? [];
  const sourced = indicators.filter((item) => item.provenance !== "synthetic").length;
  const fit = () => {
    const map = mapRef.current;
    if (!map) return;
    if (!isCity) {
      const bounds = corridorBounds(corridor);
      if (bounds) fitCoverage(map, bounds);
    } else if (meta.data) {
      const [west, south, east, north] = meta.data.bbox;
      map.fitBounds([[west, south], [east, north]], { padding: mapInsets(map), duration: 500 });
    }
  };

  const canGenerate = isCity ? !wardMode && !!aoi && !!cityAssessment.data && !cityAssessment.isPlaceholderData &&
    !cityAssessment.isFetching && !cityAssessment.isError && tool === "inspect" : corridor.canExport && !corridor.draft;

  function generateReport(autoPrint = false) {
    if (!canGenerate) return;
    const selection: ReportSelection | undefined = isCity ?
      aoi && cityAssessment.data ? { kind: "city", aoi, analysis: cityAssessment.data } : undefined :
      corridor.current && { kind: "sinthan", analysis: corridor.current.result,
        input: corridor.current.input, groups: corridor.meta?.groups ?? {} };
    if (!selection) return;
    const draft: ReportDraft = { selection, createdAt: new Date().toISOString(), preparing: true, autoPrint };
    setReportDraft(draft);
    void captureMap().then((mapImage) =>
      setReportDraft((current) => current === draft ? { ...draft, mapImage, preparing: false } : current));
  }

  return (
    <div className={"app view-" + view}>
      <TopBar region={region} selectRegion={selectRegion} onOpenData={() => { setTray(null); setPanel(openPanel); }} />
      <div className="workspace-main">
        {stale && (
          <div className="toast glass" role="status">New data loaded (v{health.data!.data_version}).
            <button className="btn sm" onClick={() => location.reload()}>Refresh</button></div>
        )}
        <main className="map-explorer" data-region={region} data-panel={panel}
          hidden={view === "batch" || (isCity && cityReady && view !== "map")}>
          <h1 className="explore-sr-only">{isCity ? "Risk assessment" : "Road corridor assessment"}</h1>
          <div className="explore-layout">
            {isCity && cityReady && <div className="explore-search"><Search /></div>}
            <section className="explore-map-stage" aria-label="Assessment map">
              <div className="map-shell">
                <MapView region={region} meta={cityReady ? meta.data : undefined} params={params.data} layers={layers.data} corridor={corridor}
                  wards={wardMode ? wardRisk : undefined} onWardClick={openWard} />
                {isCity && !cityReady ? <Preparing error={health.isError} /> : isCity && !wardMode && <HoverCard p={p} />}
              </div>
              <div className="explore-top">
                <div className="explore-actions" aria-label="Map tasks">
                  <button className="explore-chip" disabled={isCity && !cityReady} aria-expanded={drawing || tray === "tools"}
                    aria-controls="map-selection-tools" onClick={() => toggleTray("tools")}>
                    <PencilRuler size={16} />{isCity ? "Draw or import" : "Route tools"}{upload && <span className="explore-active-dot" aria-label="CSV active" />}
                  </button>
                  <button ref={resultsButton} className="explore-chip" aria-expanded={inspectorOpen} aria-controls="workspace-inspector"
                    onClick={toggleResults}>
                    <MapPinned size={16} />{isCity ? "Assessment" : "Segments"}
                  </button>
                  {isCity && <button className="explore-chip" disabled={!cityReady} aria-pressed={wardMode && inspectorOpen}
                    aria-controls="workspace-inspector" onClick={() => showCityPanel("wards")}><ListOrdered size={16} />Wards</button>}
                </div>
                <div id="map-selection-tools" className="workspace-tools explore-tools" hidden={!drawing && tray !== "tools"}>
                  {isCity ? cityReady && <ToolDock /> : <CorridorTools corridor={corridor} />}
                  <SessionObservations key={region} region={region} upload={upload}
                    onChange={(value) => setUploads((current) => ({ ...current, [region]: value }))} />
                </div>
              </div>

              {!inspectorOpen && tray !== "tools" && (aoi || !isCity) && <div className="explore-selection">
                <MapPinned size={14} />{isCity ? (wardMode ? wardRisk.evidence.data?.name ?? "Ward risk" : aoi?.label) :
                  corridor.result?.name ?? "NH-244 · Sinthan Pass"}
              </div>}

              <div className="explore-bottom">
                <div className="explore-bottom-actions">
                  {isCity && cityReady ? <button className="explore-chip" aria-expanded={tray === "layers"} aria-controls="workspace-layers"
                    aria-label="Toggle map layers" title="Map layers (L)" onClick={() => toggleTray("layers")}><Layers3 size={16} />Layers</button> :
                    !isCity && <CorridorBasemap />}
                  <button className="explore-chip explore-icon" disabled={isCity && !cityReady}
                    onClick={fit} aria-label={isCity ? "Fit Bengaluru coverage" : "Fit corridor"}
                    title={isCity ? "Fit Bengaluru coverage" : "Fit corridor"}><ScanLine size={17} /></button>
                </div>
                {isCity && cityReady && <aside id="workspace-layers" className="workspace-layers explore-popover" aria-labelledby="workspace-layers-title" hidden={tray !== "layers"}>
                  <div className="pane-heading"><Layers3 size={17} /><h2 id="workspace-layers-title">Map layers</h2></div>
                  <LayerPanel params={params.data!} layers={layers.data!} onAreaMode={wardMode ? () => showCityPanel("area") : undefined} />
                </aside>}
                <button type="button" className="explore-chip explore-icon explore-legend-toggle" disabled={isCity && !cityReady}
                  aria-label="Map legend" title="Map legend" aria-expanded={legendOpen} aria-controls="map-legend"
                  onClick={() => setLegendOpen((open) => !open)}><Info size={16} aria-hidden="true" /></button>
                <div id="map-legend" className="explore-popover explore-legend" hidden={!legendOpen}>
                  {isCity ? wardMode ? <WardLegend /> : <Legend p={p} /> : <CorridorLegend />}
                </div>
              </div>
            </section>

            <aside id="workspace-inspector" className="workspace-inspector explore-panel" aria-label="Assessment inspector" hidden={!inspectorOpen}>
              <div className="explore-panel-actions">
                <button className="btn primary sm" aria-label="Generate report" title="Generate report" disabled={!canGenerate}
                  onClick={() => generateReport()}><FileText size={15} />Generate report</button>
                <div className="explore-panel-size">
                  <button className="icon-btn explore-expand" aria-label={panel === "expanded" ? "Minimize details" : "Expand details"}
                    aria-expanded={panel === "expanded"} onClick={() => setPanel(panel === "expanded" ? "open" : "expanded")}>
                    {panel === "expanded" ? <ChevronDown size={18} /> : <ChevronUp size={18} />}
                  </button>
                  <button className="icon-btn" aria-label="Close details panel" onClick={closeResults}><X size={18} /></button>
                </div>
              </div>
              {isCity ? <>
                <div className="inspector-nav" role="group" aria-label="Bengaluru assessment mode">
                  <button aria-pressed={cityPanel === "area"} onClick={() => showCityPanel("area")}><MapPinned size={16} />Area assessment</button>
                  <button aria-pressed={cityPanel === "wards"} onClick={() => showCityPanel("wards")}><Layers3 size={16} />Ward rankings</button>
                </div>
                <div className="inspector-content">{!cityReady ? <p className="inspector-loading">Waiting for Bengaluru data.</p> :
                  wardMode ? <WardRiskPanel wards={wardRisk} /> : <Report assessment={cityAssessment} onPrint={canGenerate ? () => generateReport(true) : undefined} />}</div>
              </> : <>
                <div className="inspector-nav">
                  <button aria-pressed={view !== "data"} onClick={() => set({ view: "map" })}><MapPinned size={16} />Assessment</button>
                  <button aria-pressed={view === "data"} onClick={() => set({ view: "data" })}><Layers3 size={16} />Data catalogue</button>
                </div>
                <div className="inspector-content"><CorridorInspector corridor={corridor} showData={view === "data"} /></div>
              </>}
            </aside>
          </div>
          <footer className="workspace-status" aria-label="Map status">
            <MapReadout />
            {isCity && meta.data ? <div className="coverage-status"><span>{meta.data.wards.toLocaleString("en-IN")} wards</span><span>{meta.data.cells.toLocaleString("en-IN")} cells</span>
              <button className="status-link" onClick={() => set({ view: "data" })}>{sourced}/{indicators.length} indicators sourced</button>
              {bootVersion && <span>Data v{bootVersion}</span>}</div> :
              !isCity && <div className="coverage-status"><span>NH-244 · Anantnag, Jammu &amp; Kashmir</span><span>Frozen offline data</span></div>}
          </footer>
        </main>
        {isCity && view === "dashboard" && params.data && <Dashboard params={params.data} />}
        {isCity && view === "data" && cityReady && <DataCatalogue />}
        {reportDraft && <AssessmentReport draft={reportDraft} onClose={() => setReportDraft(undefined)} />}
        <BatchAssets hidden={view !== "batch"} key={region} region={region} buffer={isCity ? bufferM : corridor.buffer}
          weights={isCity ? undefined : corridor.weights} onOpen={(name, longitude, latitude) => {
            if (isCity) analyze({ label: name, geometry: { type: "Point", coordinates: [longitude, latitude] }, bufferM });
            else { corridor.openPoint(name, longitude, latitude); set({ view: "map" }); }
            setTray(null);
            setPanel(openPanel);
          }} />
      </div>
    </div>
  );
}

function captureMap(): Promise<string | undefined> {
  const map = mapRef.current;
  if (!map?.getContainer().hasAttribute("data-map-ready")) return Promise.resolve(undefined);
  return new Promise((resolve) => {
    const timeout = window.setTimeout(() => {
      map.off("render", capture);
      resolve(undefined);
    }, 400);
    function capture() {
      window.clearTimeout(timeout);
      try { resolve(map!.getCanvas().toDataURL("image/png")); }
      catch { resolve(undefined); }
    }
    map.once("render", capture);
    map.triggerRepaint();
  });
}

function MapReadout() {
  const camera = useMapViewpoint();
  if (!camera) return null;
  const cardinal = (value: number, positive: string, negative: string) =>
    Math.abs(value).toFixed(4) + "° " + (value >= 0 ? positive : negative);
  return <div className="map-readout" aria-label="Map centre and zoom">
    <Crosshair size={13} /><span>{cardinal(camera.lat, "N", "S")}</span><span>{cardinal(camera.lon, "E", "W")}</span>
    <span className="zoom-status">Z{camera.zoom.toFixed(1)}</span>
  </div>;
}

function Preparing({ error }: { error: boolean }) {
  const ds = useQuery({ queryKey: ["datasets-boot"], queryFn: api.datasets, refetchInterval: 2500, retry: true });
  const done = (ds.data ?? []).filter((d) => d.status === "ok").length;
  const total = ds.data?.length ?? 16;
  return (
    <div className="preparing atlas-preparing">
      <div className="prep-card glass">
        <h1>{error ? "Waiting for the Bengaluru API…" : "Preparing Bengaluru"}</h1>
        <div className="prep-bar"><i style={{ width: (done / total * 100) + "%" }} /></div>
        <ul className="prep-list">
          {(ds.data ?? []).map((d) => (
            <li key={d.key} className={d.status}>
              <span className="prep-dot" style={{ background: d.provenance ? PROV[d.provenance].color : undefined }} />
              {d.label}<small>{d.status === "ok" ? d.provenance : d.status}</small>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
