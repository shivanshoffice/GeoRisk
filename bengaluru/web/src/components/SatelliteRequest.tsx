import { useEffect, useRef, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { Satellite, X } from "lucide-react";
import { api } from "../lib/api";
import type { Aoi } from "../lib/store";

export default function SatelliteRequest({ aoi, centroid, disabled }: { aoi: Aoi; centroid: [number, number]; disabled: boolean }) {
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<"latest" | "archive">("latest");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [mid, setMid] = useState(true);
  const [high, setHigh] = useState(true);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const requestKey = useRef<string | null>(null);
  const [lon, lat] = centroid;
  const weather = useQuery({ queryKey: ["weather", lon.toFixed(3), lat.toFixed(3)], queryFn: () => api.weather(lon, lat), enabled: open, staleTime: 15 * 60_000, retry: false });

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 6000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape" && !pending) setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, pending]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (!mid && !high) { setError("Select at least one resolution."); return; }
    if (mode === "archive") {
      if (!start || !end) { setError("Start date and end date are required."); return; }
      if (start > end) { setError("Start date must be on or before end date."); return; }
      if (end > new Date().toISOString().slice(0, 10)) { setError("End date cannot be in the future."); return; }
      const days = (Date.parse(end) - Date.parse(start)) / 86_400_000;
      if (days > 365) { setError("Date range cannot exceed one year."); return; }
    }
    setPending(true);
    try {
      requestKey.current ??= crypto.randomUUID();
      const result = await api.requestSatellite(aoi.geometry, aoi.bufferM, mode, mode === "archive" ? start : undefined, mode === "archive" ? end : undefined, [...(mid ? ["mid" as const] : []), ...(high ? ["high" as const] : [])], requestKey.current);
      const date = new Date(result.requested_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
      setNotice(mode === "latest"
        ? `Request recorded on ${date}. Next-pass imagery pending provider integration.`
        : "Archive request recorded. Data availability will be confirmed later.");
      setOpen(false);
      requestKey.current = null;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Request failed. Try again.");
    } finally {
      setPending(false);
    }
  }

  return <>
    <section className="eo-request s">
      <div><div className="eyebrow">Earth observation</div><p>Request latest or archival satellite coverage for this area.</p></div>
      <button className="btn eo-primary" disabled={disabled} onClick={() => { setError(""); requestKey.current = null; setOpen(true); }}>
        <Satellite size={15} />Request satellite data
      </button>
    </section>
    {notice && createPortal(<div className="eo-toast glass" role="status">{notice}</div>, document.body)}
    {open && createPortal(<div className="eo-modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !pending) setOpen(false); }}>
      <form className="eo-modal glass" role="dialog" aria-modal="true" aria-label="Request satellite data" onSubmit={submit}>
        <div className="eo-modal-head"><div><div className="eyebrow">Earth observation</div><h2>Request satellite data</h2></div>
          <button type="button" className="icon-btn" aria-label="Close request" onClick={() => setOpen(false)} disabled={pending}><X size={18} /></button></div>
        <p className="muted">AOI: {aoi.label}. Request will be recorded; data availability will be confirmed later.</p>
        <div className="eo-choice">
          <label><input type="radio" name="request-mode" checked={mode === "latest"} disabled={pending} onChange={() => { requestKey.current = null; setMode("latest"); }} />Latest pass</label>
          <label><input type="radio" name="request-mode" checked={mode === "archive"} disabled={pending} onChange={() => { requestKey.current = null; setMode("archive"); }} />Archive</label>
        </div>
        <div className="eo-resolutions">
          <div className="eyebrow">Resolution</div>
          <label><input type="checkbox" checked={mid} disabled={pending} onChange={(event) => { requestKey.current = null; setMid(event.target.checked); }} />Mid res (10–20 m)</label>
          <label><input type="checkbox" checked={high} disabled={pending} onChange={(event) => { requestKey.current = null; setHigh(event.target.checked); }} />High res (1–5 m)</label>
          <p className="muted">Coverage and resolution depend on available imagery.</p>
        </div>
        {mode === "archive" && <div className="eo-dates">
          <label>Start date<input type="date" value={start} max={new Date().toISOString().slice(0, 10)} disabled={pending} onChange={(event) => { requestKey.current = null; setStart(event.target.value); }} /></label>
          <label>End date<input type="date" value={end} max={new Date().toISOString().slice(0, 10)} disabled={pending} onChange={(event) => { requestKey.current = null; setEnd(event.target.value); }} /></label>
          <p className="muted">Select an inclusive date range. Available imagery will be assessed after request.</p>
        </div>}
        {mode === "latest" && weather.data && weather.data.cloud_cover_next_24h_pct >= 70 && <div className="eo-cloud-warning" role="note">
          {weather.data.cloud_cover_next_24h_pct.toFixed(0)}% forecast cloud cover over next 24 h; optical imagery may be obscured. This is a weather forecast, not cloud cover measured in an image.
        </div>}
        {error && <div className="error" role="alert">{error}</div>}
        <div className="eo-actions"><button type="button" className="btn ghost" onClick={() => setOpen(false)} disabled={pending}>Cancel</button>
          <button type="submit" className="btn eo-primary" disabled={pending}>{pending ? "Recording…" : "Submit request"}</button></div>
      </form>
    </div>, document.body)}
  </>;
}
