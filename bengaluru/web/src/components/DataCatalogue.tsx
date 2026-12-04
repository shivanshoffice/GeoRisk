import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ExternalLink, Search } from "lucide-react";
import { api } from "../lib/api";
import { DerivedMethod, ProvBadge } from "./ui";

export default function DataCatalogue() {
  const { data, isPending, isError, refetch } = useQuery({ queryKey: ["datasets"], queryFn: api.datasets, staleTime: 30_000 });
  const [query, setQuery] = useState("");
  const [type, setType] = useState("all");
  const rows = (data ?? []).filter((item) =>
    (type === "all" || item.provenance === type || (type === "unavailable" && item.status !== "ok")) &&
    `${item.label} ${item.source}`.toLowerCase().includes(query.trim().toLowerCase()));

  return <main className="catalogue-page">
    <header className="workspace-heading"><h1>Data catalogue</h1><p>Review the sources, provenance and load dates behind Bengaluru assessments.</p></header>
    <section className="catalogue-card">
      <div className="catalogue-controls">
        <label className="catalogue-search"><Search size={17} /><input aria-label="Search datasets" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search datasets or publishers" /></label>
        <select aria-label="Filter by provenance" value={type} onChange={(event) => setType(event.target.value)}>
          <option value="all">All provenance</option><option value="real">Real</option><option value="derived">Derived</option>
          <option value="synthetic">Synthetic</option><option value="unavailable">Unavailable</option>
        </select>
        {!!data && <span className="muted">{rows.length} of {data.length} datasets</span>}
      </div>
      {isPending && <p className="catalogue-state" role="status">Loading the catalogue…</p>}
      {isError && <div className="catalogue-state" role="alert">The catalogue could not load. <button className="text-button" onClick={() => void refetch()}>Retry</button></div>}
      {data && (rows.length ? <div className="catalogue-table">
        <table className="tbl"><thead><tr><th>Dataset</th><th>Provenance</th><th>Loaded</th><th>Source notes</th></tr></thead>
          <tbody>{rows.map((item) => <tr key={item.key}>
            <td><strong>{item.label}</strong><span className="dataset-publisher">{item.provenance === "synthetic" ? "Synthetic fallback" : item.url
              ? <a href={item.url} target="_blank" rel="noreferrer">{item.source} <ExternalLink size={12} /></a>
              : item.source}</span></td>
            <td>{item.status !== "ok" ? <span className="muted">{item.status}</span> :
              item.provenance === "derived" && item.derivation ? <DerivedMethod method={item.derivation} /> : <ProvBadge p={item.provenance} />}</td>
            <td>{item.updated_at ? new Date(item.updated_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "—"}</td>
            <td className="muted">{item.provenance === "synthetic" ? (item.note || "Excluded from assessment scores.") : (item.message || item.note)}</td>
          </tr>)}</tbody>
        </table>
      </div> : <p className="catalogue-state">No datasets match your filters.</p>)}
    </section>
  </main>;
}
