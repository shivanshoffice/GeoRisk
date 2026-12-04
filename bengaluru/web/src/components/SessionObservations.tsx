import { useEffect, useRef, useState } from "react";
import { Upload, X } from "lucide-react";
import type { Region } from "../lib/corridor";
import { importObservations, type ScenarioSummary, type SessionUpload } from "../lib/observations";

const EXAMPLES = {
  bengaluru: [
    ["koramangala-heat.csv", "Synthetic heat"],
    ["koramangala-ground.csv", "Synthetic ground movement"],
  ],
  sinthan: [["sinthan-cracks.csv", "Synthetic road cracks"]],
};

export default function SessionObservations({ region, upload, onChange }: {
  region: Region;
  upload?: SessionUpload;
  onChange: (value?: SessionUpload) => void;
}) {
  const file = useRef<HTMLInputElement>(null);
  const pending = useRef<AbortController>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => () => pending.current?.abort(), []);

  async function load(csv: File) {
    const controller = new AbortController();
    pending.current?.abort();
    pending.current = controller;
    setBusy(true);
    setError("");
    try {
      const result = await importObservations(region, csv, controller.signal);
      if (!controller.signal.aborted) onChange(result);
    } catch (failure) {
      if (!controller.signal.aborted) setError((failure as Error).message);
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return <div className="session-observations">
    <input ref={file} type="file" accept=".csv,text/csv" hidden aria-label="Session data CSV" onChange={(event) => {
      const csv = event.target.files?.[0];
      event.target.value = "";
      if (csv) void load(csv);
    }} />
    <button className="btn ghost sm" disabled={busy} onClick={() => file.current?.click()}>
      <Upload size={14} />{busy ? "Reading CSV…" : "Upload data CSV"}
    </button>
    {upload && <>
      <span className="session-file" title={upload.name} role="status">{upload.name} · {upload.observations.length} rows · Session only</span>
      <button className="icon-btn" aria-label="Clear session data" title="Clear session data" onClick={() => {
        pending.current?.abort();
        setBusy(false);
        setError("");
        onChange(undefined);
      }}><X size={15} /></button>
    </>}
    <details className="session-examples">
      <summary>CSV examples</summary>
      <div className="session-help glass">
        <p>{region === "bengaluru" ? "Select Koramangala in search with a 250 m radius." : "Load the Sinthan Pass sample road."} Upload an example to compare with the baseline.</p>
        <ul>{EXAMPLES[region].map(([name, label]) => <li key={name}>
          <a className="text-button" href={"/corridor/data/observation-examples/" + name} download={name}>{label} CSV</a>
        </li>)}</ul>
        <p>Columns <code>indicator,longitude,latitude,value,source,date,provenance</code></p>
        <p>{region === "bengaluru" ? "Use lst for temperature in °C or subsidence for ground movement in mm/year." : "Use cracks for crack opening in mm."} Use WGS84 coordinates, dates in YYYY-MM-DD, and observed or synthetic provenance.</p>
      </div>
    </details>
    {error && <span className="session-error" role="alert">{error}</span>}
  </div>;
}

const score = (value?: number | null) => value == null ? "Unavailable" : value.toFixed(1);

export function ScenarioComparison({ scenario, value }: { scenario: ScenarioSummary; value?: number | null }) {
  const delta = value != null && scenario.baseline_score != null ? value - scenario.baseline_score : undefined;
  return <section className="session-comparison" aria-label="Session CSV scenario">
    <h3>Session CSV scenario</h3>
    <p>{scenario.matched} of {scenario.uploaded} rows matched the selection{scenario.synthetic ? " · " + scenario.synthetic + " synthetic" : ""}.</p>
    {scenario.matched > 0 ?
      <p>Score before upload <b>{score(scenario.baseline_score)}</b> · Scenario score <b>{score(value)}</b>
        {delta != null && <span>{" (" + (delta > 0 ? "+" : "") + delta.toFixed(1) + ")"}</span>}</p> :
      <p>Choose an area or corridor that contains the uploaded points.</p>}
  </section>;
}

export function SessionInput({ synthetic }: { synthetic: boolean }) {
  return <span className={"prov-badge session-input " + (synthetic ? "synthetic" : "real")}>
    Session CSV · {synthetic ? "Synthetic" : "Observed"}
  </span>;
}
