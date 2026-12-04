import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { BookmarkPlus, History, X } from "lucide-react";
import { api, type Report, type SnapshotDetail, type SnapshotSummary } from "../lib/api";
import type { Aoi } from "../lib/store";
import { DerivedMethod, ProvDot } from "./ui";

const stamp = (value: string) => new Date(value).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });

export default function ReportArchive({ aoi, report, disabled }: { aoi: Aoi; report: Report; disabled: boolean }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<SnapshotSummary[]>([]);
  const [selected, setSelected] = useState<SnapshotDetail | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 6000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  async function save() {
    setPending(true); setError("");
    try {
      await api.saveSnapshot(aoi.geometry, aoi.bufferM, report.data_version, report.score_adjustment?.weights);
      setNotice("Report snapshot saved in this browser's archive.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not save report.");
    } finally { setPending(false); }
  }

  async function showList() {
    setOpen(true); setSelected(null); setError(""); setPending(true);
    try { setItems(await api.listSnapshots()); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Could not load saved reports."); }
    finally { setPending(false); }
  }

  async function openItem(id: string) {
    setPending(true); setError("");
    try { setSelected(await api.getSnapshot(id)); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Could not open saved report."); }
    finally { setPending(false); }
  }

  return <>
    <button className="btn ghost sm" onClick={save} disabled={disabled || pending}><BookmarkPlus size={14} />Save report snapshot</button>
    <button className="btn ghost sm" onClick={showList}><History size={14} />Saved reports</button>
    {error && !open && <span className="archive-error" role="alert">{error}</span>}
    {notice && createPortal(<div className="eo-toast glass" role="status">{notice}</div>, document.body)}
    {open && createPortal(<div className="eo-modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setOpen(false); }}>
      <div className="eo-modal glass archive-modal" role="dialog" aria-modal="true" aria-label={selected ? "Saved report" : "Saved reports"}>
        <div className="eo-modal-head"><div><div className="eyebrow">Report archive</div><h2>{selected ? "Saved report" : "Saved reports"}</h2></div>
          <button className="icon-btn" aria-label="Close archive" onClick={() => setOpen(false)}><X size={18} /></button></div>
        {selected ? <div className="archive-detail">
          <p className="muted">Saved {stamp(selected.created_at)} · Data version {selected.report.data_version}</p>
          <p className="muted">Report generated {stamp(selected.report.generated_at)} · {selected.report.aoi.area_km2.toFixed(2)} km² · {selected.report.aoi.wards.join(", ") || "Bengaluru area"}</p>
          <div className="archive-score">{selected.report.overall.score ?? "—"}<small>Overall risk · Grade {selected.report.overall.grade ?? "—"}</small></div>
          {selected.report.score_adjustment && <p>Custom parameter weights · Default score {selected.report.score_adjustment.default_score ?? "—"}</p>}
          {selected.report.categories.map((category) => <details className="archive-category" key={category.key}>
            <summary className="archive-row"><span>{category.label}</span><b>{category.score ?? "—"}</b></summary>
            {category.params.map((parameter) => <div className="archive-param" key={parameter.key}>
              <span><ProvDot p={parameter.provenance} size={7} />{parameter.label}</span><b>{parameter.display}</b>
              <small>{parameter.weight != null && <>Weight {parameter.weight} · </>}{parameter.provenance === "derived" && parameter.derivation ?
                <DerivedMethod method={parameter.derivation} /> : parameter.provenance}</small>
            </div>)}
          </details>)}
          <button className="btn ghost sm" onClick={() => setSelected(null)}>Back to saved reports</button>
        </div> : <div className="archive-list">
          {pending ? <p className="muted">Loading saved reports…</p> : items.length === 0 ? <p className="muted">No report snapshots saved in this browser.</p> : items.map((item) =>
            <button key={item.id} onClick={() => openItem(item.id)} aria-label={`Open saved report ${stamp(item.created_at)}`}>
              <span>{stamp(item.created_at)}<small>{item.wards.slice(0, 2).join(", ") || `${item.area_km2.toFixed(2)} km²`} · data v{item.data_version}</small></span>
              <b>{item.overall_score ?? "—"}</b>
            </button>)}
        </div>}
        {error && <div className="error" role="alert">{error}</div>}
        <p className="muted small">Saved report data only. Satellite imagery is not stored.</p>
      </div>
    </div>, document.body)}
  </>;
}
