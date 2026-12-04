import { useQuery } from "@tanstack/react-query";
import { Cloud, CloudLightning, CloudRain, Wind } from "lucide-react";
import { api, type Report } from "../lib/api";

export default function WeatherOutlook({ report }: { report: Report }) {
  const [lon, lat] = report.aoi.centroid;
  const weather = useQuery({ queryKey: ["weather", lon.toFixed(3), lat.toFixed(3)], queryFn: () => api.weather(lon, lat), staleTime: 15 * 60_000, retry: false });
  return <section className="weather-outlook s">
    <div className="eyebrow">Weather outlook</div>
    {weather.isLoading ? <p className="muted">Loading forecast…</p> : weather.isError ? <p className="muted">Forecast unavailable</p> : weather.data && <>
      <div className="weather-facts">
        <div className="fact"><CloudRain size={15} /><div><small>Rain · next 24 h</small><b>{weather.data.rain_next_24h_mm.toFixed(1)} mm</b></div></div>
        <div className="fact"><Wind size={15} /><div><small>Peak gust · next 72 h</small><b>{weather.data.peak_gust_next_72h_kmh.toFixed(0)} km/h</b></div></div>
        <div className="fact"><CloudLightning size={15} /><div><small>Thunderstorm · next 72 h</small><b>{weather.data.thunderstorm_next_72h ? "Signal present" : "No signal"}</b></div></div>
        <div className="fact"><Cloud size={15} /><div><small>Cloud cover · next 24 h</small><b>{weather.data.cloud_cover_next_24h_pct.toFixed(0)}% forecast</b></div></div>
      </div>
      {weather.data.cloud_cover_next_24h_pct >= 70 && <p className="weather-warning">High forecast cloud cover; optical imagery may be obscured.</p>}
      <p className="muted small">Open-Meteo forecast · fetched {new Date(weather.data.fetched_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}. Forecast indicator, not official alert.</p>
    </>}
  </section>;
}
