import { useEffect, useRef, useState, type FormEvent } from "react";
import { Upload } from "lucide-react";
import { rankAssets, type BatchRow, type Region } from "../lib/corridor";

export default function BatchAssets({ region, buffer, weights, hidden, onOpen }: {
  hidden: boolean;
  region: Region;
  buffer: number;
  weights?: Record<string, number>;
  onOpen: (name: string, longitude: number, latitude: number) => void;
}) {
  const [file, setFile] = useState<File>();
  const [rows, setRows] = useState<BatchRow[]>();
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef<AbortController>();
  useEffect(() => () => pending.current?.abort(), []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file || working) return;
    setError("");
    setRows(undefined);
    if (file.size > 500_000) {
      setError("Choose a CSV under 500 KB.");
      return;
    }
    const controller = new AbortController();
    pending.current = controller;
    setWorking(true);
    try {
      setRows(await rankAssets(region, await file.text(), buffer, weights, controller.signal));
    } catch (failure) {
      if (!controller.signal.aborted) setError((failure as Error).message);
    } finally {
      if (!controller.signal.aborted) setWorking(false);
    }
  }

  return <main className="dash batch-page" aria-label="Batch asset ranking" hidden={hidden}>
    <header className="workspace-heading"><h1>Batch asset ranking</h1>
      <p>{region === "bengaluru" ? "Greater Bengaluru" : "Sinthan Pass"} · {buffer} m point buffer</p></header>
    <form className="card batch-form" onSubmit={submit}>
      <label>Asset CSV<input type="file" required accept=".csv,text/csv" disabled={working}
        onChange={(event) => { setFile(event.target.files?.[0]); setRows(undefined); setError(""); }} /></label>
      <p className="muted">Use the columns <code>id,longitude,latitude</code> in WGS84. Upload up to 100 assets at a time.</p>
      <button className="btn primary" type="submit" disabled={!file || working}><Upload size={15} />{working ? "Ranking assets…" : "Rank assets"}</button>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
    {rows && <section className="card batch-results">
      <h2>Ranked assets</h2>
      <p className="muted" role="status">{rows.filter((row) => row.rank != null).length} of {rows.length} assets scored</p>
      <div className="batch-table-scroll">
        <table className="tbl"><thead><tr><th>Rank</th><th>Asset</th><th>Risk score</th><th>Main driver or status</th><th>Coverage</th><th>Assessment</th></tr></thead>
          <tbody>{rows.map((row, index) => <tr key={index}>
            <td>{row.rank ?? "—"}</td><td>{row.id || "Missing ID"}</td><td>{row.score?.toFixed(1) ?? "—"}</td>
            <td>{row.error ?? row.driver ?? (row.score == null ? "No covered evidence" : "—")}</td>
            <td>{row.coverage_pct == null ? "—" : row.coverage_pct + "%"}</td>
            <td>{row.score != null && row.longitude != null && row.latitude != null &&
              <button type="button" className="btn ghost sm" onClick={() => onOpen(row.id, row.longitude!, row.latitude!)}>Open on map</button>}</td>
          </tr>)}</tbody>
        </table>
      </div>
    </section>}
  </main>;
}
