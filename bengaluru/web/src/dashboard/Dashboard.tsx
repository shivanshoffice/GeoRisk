import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowDownWideNarrow, ExternalLink, Search } from "lucide-react";
import { api, type Param } from "../lib/api";
import { useStore } from "../lib/store";
import { byRisk, domain, fmtNum, fmtValue, gradeOf, RAMPS, riskColor } from "../lib/theme";
import { Grade, ProvBadge, Skeleton } from "../components/ui";
import { BarList, Donut, Histogram, riskBin } from "./charts";

const CAT_COLS = [
  { key: "risk_overall", label: "Overall" }, { key: "risk_flood", label: "Flood" }, { key: "risk_ground", label: "Ground" },
  { key: "risk_legal", label: "Legal" }, { key: "risk_climate", label: "Urban" }, { key: "risk_access", label: "Access" },
];

export default function Dashboard({ params }: { params: Param[] }) {
  const ov = useQuery({ queryKey: ["overview"], queryFn: api.overview, staleTime: 60_000 });
  const ds = useQuery({ queryKey: ["datasets"], queryFn: api.datasets, staleTime: 10_000 });
  const cache = useQuery({ queryKey: ["cache"], queryFn: api.cache, refetchInterval: 10_000 });
  const set = useStore((state) => state.set);
  const k = ov.data?.kpis;
  const documentedHotspots = ds.data?.some((item) => item.key === "hotspots" && item.status === "ok" && item.provenance !== "synthetic");

  return (
    <main className="dash">
      <header className="dash-hero s" style={{ "--i": 0 } as any}>
        <div>
          <h1>City risk dashboard</h1>
          <p className="muted">{k ? `${k.wards} wards · ${fmtNum(k.area_km2)} km² · ${k.cells.toLocaleString("en-IN")} hexagon cells of ~75 m` : "Loading…"}</p>
        </div>
      </header>

      <section className="kpis s" style={{ "--i": 1 } as any}>
        {!k ? Array.from({ length: 10 }, (_, i) => <div key={i} className="kpi"><Skeleton h={40} /></div>) : <>
          <Kpi label="Population" value={fmtNum(k.population)} sub="residents (exposure)" />
          <Kpi label="Buildings" value={fmtNum(k.buildings)} sub="footprints mapped" />
          <Kpi label="Buildings in mapped buffers" value={fmtNum(k.encroaching)} sub={`${((k.encroaching / Math.max(k.buildings, 1)) * 100).toFixed(1)}% of mapped footprints`} tone="danger" />
          <Kpi label="Lakes" value={String(k.lakes)} sub={`${k.lake_km2.toFixed(1)} km² of water`} />
          <Kpi label="Lost lakes" value={String(k.lost_lakes)} sub="documented, now built over" tone="violet" />
          <Kpi label="Drains" value={`${fmtNum(k.drains_km)} km`} sub="stormwater network" />
          <Kpi label="Waterlogging spots" value={documentedHotspots ? String(k.hotspots) : "—"} sub={documentedHotspots ? "documented hotspots" : "No verified inventory loaded"} />
          <Kpi label="High flood risk" value={k.high_flood_pct == null ? "—" : `${k.high_flood_pct.toFixed(1)}%`} sub="of scored cells ≥ 60" />
          <Kpi label="On former water" value={`${k.former_water_pct.toFixed(1)}%`} sub="of cells >10% ex-waterbody" />
          <Kpi label="Mean overall risk" value={k.mean_overall?.toFixed(0) ?? "—"} sub={`grade ${gradeOf(k.mean_overall) ?? "—"}`} color={riskColor(k.mean_overall)} />
        </>}
      </section>

      <section className="s" style={{ "--i": 2 } as any}>
        <h3 className="sec-title">How risk is distributed across the city</h3>
        <div className="dist-grid">
          {[...(ov.data?.categories ?? [])].sort((a, b) => +(b.key === "overall") - +(a.key === "overall")).map((c) => (
            <div key={c.key} className={`card dist ${c.key === "overall" ? "wide" : ""}`}>
              <div className="dist-head"><span>{c.label}</span><Grade g={c.grade} /></div>
              <div className="dist-num" style={{ color: riskColor(c.mean) }}>{c.mean.toFixed(0)}<small>mean</small></div>
              <Histogram counts={c.histogram} color={riskBin(10)} height={c.key === "overall" ? 110 : 70} labels={["0", "100"]} />
              {c.key !== "overall" && <div className="muted small">weight {(c.weight * 100).toFixed(0)}% of overall</div>}
            </div>
          ))}
        </div>
      </section>

      <WardTable />
      <Explorer params={params} />

      <section className="grid2 s" style={{ "--i": 6 } as any}>
        <div className="card">
          <h3 className="sec-title">Data sources</h3>
          <p className="muted">Review publishers, load dates and provenance for the datasets used in the city workspace.</p>
          <button className="btn ghost" onClick={() => set({ view: "data" })}>Open data catalogue</button>
        </div>
        <div className="card perf">
          <h3 className="sec-title">Performance</h3>
          {cache.data?.enabled ? <>
            <Donut size={120} label={cache.data.hit_rate != null ? `${Math.round(cache.data.hit_rate * 100)}%` : "–"} sub="cache hits"
              parts={[{ value: cache.data.hits, color: "#2dd4bf" }, { value: cache.data.misses, color: "#3a3f47" }]} />
            <div className="perf-stats">
              <div><small>Hits</small><b>{fmtNum(cache.data.hits)}</b></div>
              <div><small>Misses</small><b>{fmtNum(cache.data.misses)}</b></div>
              <div><small>Cached keys</small><b>{fmtNum(cache.data.keys)}</b></div>
              <div><small>Redis memory</small><b>{cache.data.memory_mb} MB</b></div>
            </div>
          </> : <p className="muted">Redis cache disabled.</p>}
          <p className="muted small">Tiles and reports are cached per data version; an ETL run or ingest invalidates them instantly.</p>
          <a className="btn sm" href="/api/docs" target="_blank" rel="noreferrer">Open API docs <ExternalLink size={13} /></a>
        </div>
      </section>
    </main>
  );
}

function Kpi({ label, value, sub, tone, color }: { label: string; value: string; sub: string; tone?: string; color?: string }) {
  return <div className={`kpi ${tone ?? ""}`}><small>{label}</small><b style={{ color }}>{value}</b><span>{sub}</span></div>;
}

function WardTable() {
  const { data, isLoading } = useQuery({ queryKey: ["wardstats"], queryFn: api.wards, staleTime: 60_000 });
  const analyze = useStore((s) => s.analyze);
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("risk_overall");
  const [all, setAll] = useState(false);
  const rows = useMemo(() => {
    const f = (data ?? []).filter((w) => !q || w.name.toLowerCase().includes(q.toLowerCase()) || String(w.id) === q);
    return [...f].sort((a, b) => (b[sort] ?? -1e9) - (a[sort] ?? -1e9));
  }, [data, q, sort]);
  const open = async (id: number, name: string) => {
    const f = await api.ward(id);
    analyze({ geometry: f.geometry, label: `Ward · ${name}`, bufferM: 250 });
  };
  const extra = [
    { key: "flood_sus", label: "Flood idx", fmt: (v: number) => v?.toFixed(0) },
    { key: "encroach_share", label: "Encroach %", fmt: (v: number) => v?.toFixed(1) },
    { key: "former_water", label: "Ex-water %", fmt: (v: number) => v?.toFixed(1) },
    { key: "subsidence", label: "Sinking", fmt: (v: number) => v?.toFixed(1) },
    { key: "lst", label: "Heat °C", fmt: (v: number) => v?.toFixed(1) },
  ];
  return (
    <section className="card s" style={{ "--i": 3 } as any}>
      <div className="row-between">
        <h3 className="sec-title">Ward league table <span className="muted small">click a ward to analyse it on the map</span></h3>
        <label className="mini-search"><Search size={14} /><input placeholder="Filter wards" value={q} onChange={(e) => setQ(e.target.value)} /></label>
      </div>
      <div className="table-wrap">
        <table className="tbl wards">
          <thead><tr>
            <th>#</th><th>Ward</th>
            {[...CAT_COLS, ...extra].map((c) => (
              <th key={c.key} className={`num sortable ${sort === c.key ? "on" : ""}`} onClick={() => setSort(c.key)}>
                {c.label}{sort === c.key && <ArrowDownWideNarrow size={12} />}
              </th>
            ))}
          </tr></thead>
          <tbody>
            {isLoading && <tr><td colSpan={13}><Skeleton h={120} /></td></tr>}
            {rows.slice(0, all ? rows.length : 15).map((w, i) => (
              <tr key={w.id} className="click" onClick={() => open(w.id, w.name)}>
                <td className="muted mono">{i + 1}</td>
                <td><b>{w.name}</b><div className="muted small">#{w.id} · {w.area_km2} km²</div></td>
                {CAT_COLS.map((c) => (
                  <td key={c.key} className="num heat"><span style={{ background: riskColor(w[c.key]) + "26", color: riskColor(w[c.key]) }}>{w[c.key] == null ? "–" : Math.round(w[c.key])}</span></td>
                ))}
                {extra.map((c) => <td key={c.key} className="num mono">{w[c.key] == null ? "–" : c.fmt(w[c.key])}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > 15 && <button className="btn ghost sm center" onClick={() => setAll(!all)}>{all ? "Show top 15" : `Show all ${rows.length}`}</button>}
    </section>
  );
}

function Explorer({ params }: { params: Param[] }) {
  const [key, setKey] = useState("flood_sus");
  const p = params.find((x) => x.key === key);
  const { data } = useQuery({ queryKey: ["pstats", key], queryFn: () => api.paramStats(key), staleTime: 60_000 });
  const analyze = useStore((s) => s.analyze);
  const groups = useMemo(() => Object.entries(params.reduce((a, x) => ({ ...a, [x.category_label]: [...(a[x.category_label] ?? []), x] }), {} as Record<string, Param[]>)), [params]);
  if (!p) return null;
  const ramp = RAMPS[p.ramp] ?? RAMPS.risk;
  const risky = byRisk(p) && p.category !== "score" && p.good != null;
  const colorFor = (v: number) => {
    if (p.category === "score") return riskColor(v);
    if (risky) return riskColor(Math.min(100, Math.max(0, ((v - p.good!) / (p.bad! - p.good!)) * 100)));
    const [lo, hi] = domain(p); const t = Math.min(1, Math.max(0, (v - lo) / (hi - lo)));
    return ramp[Math.round(t * (ramp.length - 1))];
  };
  const h = data?.histogram;
  const binVal = (i: number) => (h ? h.lo + ((h.hi - h.lo) * (i + 0.5)) / h.counts.length : 0);
  const at = (v: number) => (h ? (v - h.lo) / (h.hi - h.lo || 1) : 0);
  const fmt = (v: number) => (p.category === "score" ? v.toFixed(0) : fmtValue(v, p));
  const openWard = async (id: number) => {
    const w = [...(data?.worst ?? []), ...(data?.best ?? [])].find((x) => x.id === id);
    const f = await api.ward(id);
    analyze({ geometry: f.geometry, label: `Ward · ${w?.name ?? id}`, bufferM: 250 });
  };
  return (
    <section className="card s" style={{ "--i": 4 } as any}>
      <div className="row-between">
        <h3 className="sec-title">Parameter explorer</h3>
        <select className="select" value={key} onChange={(e) => setKey(e.target.value)}>
          {groups.map(([g, ps]) => <optgroup key={g} label={g}>{ps.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}</optgroup>)}
        </select>
      </div>
      <div className="explorer">
        <div>
          <div className="ex-head"><h4>{p.label}</h4><ProvBadge p={p.provenance} /></div>
          <p className="muted">{p.hint}</p>
          <p className="muted small">Source: {p.sources.join(" · ")}</p>
          {data && h ? <>
            <Histogram counts={h.counts} color={(i) => colorFor(binVal(i))} height={130}
              markers={[{ at: at(data.quantiles.p5), label: "p5" }, { at: at(data.quantiles.p50), label: "median" }, { at: at(data.quantiles.p95), label: "p95" }]}
              labels={[fmt(h.lo), fmt(h.hi)]} />
            <div className="ex-stats">
              {[["Min", data.min], ["p5", data.quantiles.p5], ["Median", data.quantiles.p50], ["Mean", data.mean], ["p95", data.quantiles.p95], ["Max", data.max]].map(([l, v]) => (
                <div key={l as string}><small>{l}</small><b>{fmt(v as number)}</b></div>
              ))}
            </div>
            {p.good != null && p.weight > 0 && <p className="muted small">Scoring: {fmt(p.good)} → risk 0, {fmt(p.bad!)} → risk 100 · weight {p.weight} in {p.category_label}</p>}
          </> : <Skeleton h={160} />}
        </div>
        <div className="ex-wards">
          <div className="eyebrow">{risky || p.category === "score" ? "Highest risk wards" : "Highest wards"}</div>
          {data && <BarList rows={data.worst} fmt={fmt} color={colorFor} onClick={openWard} />}
          <div className="eyebrow" style={{ marginTop: 14 }}>{risky || p.category === "score" ? "Lowest risk wards" : "Lowest wards"}</div>
          {data && <BarList rows={data.best} fmt={fmt} color={colorFor} onClick={openWard} />}
        </div>
      </div>
    </section>
  );
}
