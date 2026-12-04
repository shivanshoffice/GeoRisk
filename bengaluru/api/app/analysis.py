"""Area-of-interest analysis: aggregate grid cells + feature counts, then score."""
import asyncio
import time
from datetime import datetime, timezone

import orjson
from fastapi import HTTPException

from common.catalog import CATEGORIES, DATASETS, DERIVATIONS, PARAM, PARAMS, grade, provenance, risk

from .core import DB, Cache, digest, settings

_REQUESTED = """requested AS (
  SELECT CASE WHEN GeometryType(g) = 'POINT' THEN ST_Buffer(g::geography, $2)::geometry
              ELSE ST_CollectionExtract(ST_MakeValid(g, 'method=structure keepcollapsed=false'), 3) END AS g
  FROM (SELECT ST_SetSRID(ST_GeomFromGeoJSON($1), 4326) AS g) s)"""

AREA_SQL = f"WITH {_REQUESTED} SELECT ST_Area(g::geography) / 1e6 AS area_km2 FROM requested"

_AOI = f"""{_REQUESTED}, aoi AS MATERIALIZED (
  SELECT ST_CollectionExtract(ST_Intersection(requested.g, city_extent.geom), 3) AS g
  FROM requested CROSS JOIN city_extent)"""

OBSERVATIONS_SQL = f"""WITH {_AOI}
SELECT s.n
FROM aoi, jsonb_array_elements($3::jsonb) WITH ORDINALITY AS s(entry, n)
WHERE ST_Covers(aoi.g, ST_SetSRID(ST_MakePoint((s.entry->>'longitude')::float8,
                                             (s.entry->>'latitude')::float8), 4326))
ORDER BY s.n"""

_AGG = {
    "mean": "sum({c} * w) / NULLIF(sum(w) FILTER (WHERE {c} IS NOT NULL), 0)",
    "min": "min({c})",
    "max": "max({c})",
}
CELLS_SQL = f"""WITH {_AOI},
parts AS MATERIALIZED (SELECT ST_Subdivide(g, 128) AS geom FROM aoi),
weights AS (
  SELECT grid.h3, sum(ST_Area(ST_Intersection(grid.geom, parts.geom)::geography)) AS w
  FROM parts JOIN grid ON ST_Intersects(grid.geom, parts.geom) AND NOT ST_Touches(grid.geom, parts.geom)
  GROUP BY grid.h3),
c AS (SELECT grid.*, weights.w FROM grid JOIN weights USING (h3) WHERE weights.w > 0)
SELECT (SELECT ST_Area(g::geography) / 1e6 FROM requested) AS area_km2,
       (SELECT ST_Area(g::geography) / 1e6 FROM aoi) AS covered_km2,
       (SELECT ARRAY[ST_X(ST_Centroid(g)), ST_Y(ST_Centroid(g))] FROM aoi) AS centroid,
       count(*) AS cells, max(risk_overall) AS peak,
       {", ".join(f"({_AGG[p.agg].format(c=p.key)})::float8 AS {p.key}" for p in PARAMS)}
FROM c"""

FEATURES_SQL = f"""WITH {_AOI}, ctr AS (SELECT ST_Centroid(g) AS c FROM aoi),
parts AS MATERIALIZED (SELECT ST_Subdivide(g, 128) AS geom FROM aoi),
building_counts AS (
  SELECT count(DISTINCT f.id) AS buildings,
         count(DISTINCT f.id) FILTER (WHERE f.props ? 'enc') AS encroaching
  FROM parts JOIN features f ON f.kind = 'building' AND ST_Intersects(f.geom, parts.geom)
)
SELECT
  (SELECT buildings FROM building_counts) AS buildings,
  (SELECT encroaching FROM building_counts) AS encroaching,
  (SELECT coalesce(json_agg(json_build_object('name', name, 'area_ha', round((ST_Area(geom::geography) / 1e4)::numeric, 1))
          ORDER BY ST_Area(geom) DESC), '[]') FROM features f, aoi WHERE f.kind = 'lake' AND ST_Intersects(f.geom, aoi.g)) AS lakes,
  (SELECT coalesce(json_agg(json_build_object('name', name, 'now', props->>'now')), '[]')
     FROM features f, aoi WHERE f.kind = 'lost_lake' AND ST_Intersects(f.geom, aoi.g)) AS lost_lakes,
  (SELECT coalesce(sum(ST_Length(ST_Intersection(f.geom, aoi.g)::geography)), 0) / 1000
     FROM features f, aoi WHERE f.kind = 'drain' AND ST_Intersects(f.geom, aoi.g)) AS drains_km,
  (SELECT count(*) FROM features f, aoi WHERE f.kind = 'hotspot' AND ST_Intersects(f.geom, aoi.g)) AS hotspots,
  (SELECT coalesce(json_agg(DISTINCT w.name), '[]') FROM wards w, aoi WHERE ST_Intersects(w.geom, aoi.g)) AS wards,
  (SELECT json_build_object('name', name, 'distance_m', round(ST_Distance(geom::geography, ctr.c::geography)))
     FROM features, ctr WHERE kind = 'hospital' ORDER BY geom <-> ctr.c LIMIT 1) AS hospital,
  (SELECT json_build_object('name', name, 'distance_m', round(ST_Distance(geom::geography, ctr.c::geography)))
     FROM features, ctr WHERE kind = 'fire_station' ORDER BY geom <-> ctr.c LIMIT 1) AS fire"""


async def dataset_status() -> dict:
    async def load():
        rows = await DB.pool.fetch("SELECT key, provenance, updated_at FROM datasets WHERE status = 'ok'")
        return orjson.dumps({r["key"]: {"provenance": r["provenance"], "loaded_at": r["updated_at"]} for r in rows})

    raw, _ = await Cache.get_or_set("datasets:evidence", load, ttl=600)
    return orjson.loads(raw)


async def status_map() -> dict[str, str]:
    return {key: item["provenance"] for key, item in (await dataset_status()).items()}


ROMAN = {2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI"}


def fmt(v: float | None, p) -> str:
    if v is None:
        return "—"
    if p.key == "seismic_zone":
        return f"Zone {ROMAN.get(round(v), round(v))}"
    if p.unit == "m" and p.key.endswith("_dist"):
        return f"{v / 1000:.1f} km" if v >= 1000 else f"{v:.0f} m"
    s = f"{v:,.{p.dp}f}"
    return f"{s} {p.unit}".strip() if p.unit not in ("%", "°", "/100") else f"{s}{p.unit}"


def _sentence(pr) -> str:
    return f"{pr['label']} {pr['display']} ({pr['level'].lower()} risk, {pr['aggregation']})"


async def analyze(geometry: dict, buffer_m: int, observations: list[dict] | None = None) -> tuple[dict, bool]:
    geojson = orjson.dumps(geometry).decode()
    is_point = geometry["type"] == "Point"
    key = "aoi:" + digest({"g": geometry, "b": buffer_m if is_point else None, "report_schema": 6})

    async def produce():
        async def q(sql):
            async with DB.pool.acquire() as conn:
                return await conn.fetchrow(sql, geojson, buffer_m)

        try:
            requested = await q(AREA_SQL)
            if requested["area_km2"] > settings.max_aoi_km2:
                raise HTTPException(422, f"Area is {requested['area_km2']:.1f} km²; the limit is {settings.max_aoi_km2:g} km².")
            cells, feats = await asyncio.gather(q(CELLS_SQL), q(FEATURES_SQL))
        except HTTPException:
            raise
        except Exception as e:
            if isinstance(e, TimeoutError):
                raise HTTPException(503, "The area query timed out. Please retry.") from e
            raise HTTPException(422, f"Could not analyse geometry: {e}") from e
        if not cells["cells"] or not cells["covered_km2"]:
            raise HTTPException(422, "Draw or upload an area inside the Greater Bengaluru boundary shown on the map.")
        args = cells, feats, geometry["type"], buffer_m if is_point else None, key
        baseline = await build(*args)
        if not observations:
            return orjson.dumps(baseline)
        async with DB.pool.acquire() as conn:
            indices = await conn.fetch(OBSERVATIONS_SQL, geojson, buffer_m, observations)
        matches = [observations[row["n"] - 1] for row in indices]
        overrides = {
            indicator: [observation for observation in matches if observation["indicator"] == indicator]
            for indicator in {observation["indicator"] for observation in matches}
        }
        scenario = await build(*args, overrides=overrides) if overrides else baseline.copy()
        scenario["scenario"] = dict(uploaded=len(observations), matched=len(matches), affected=len(overrides),
                                    synthetic=sum(row["provenance"] == "synthetic" for row in matches),
                                    baseline_score=baseline["overall"]["score"],
                                    baseline_categories={c["key"]: c["score"] for c in baseline["categories"]},
                                    baseline_parameters={p["key"]: p["score"] for c in baseline["categories"] for p in c["params"]})
        return orjson.dumps(scenario)

    if observations:
        return orjson.loads(await produce()), False
    raw, cached = await Cache.get_or_set(key, produce)
    return orjson.loads(raw), cached


def category_evidence(cells, datasets, *, overrides=None, ward=False):
    status = {key: item["provenance"] for key, item in datasets.items()}
    counts = {"real": 0, "derived": 0, "synthetic": 0}
    cats, scored = [], []
    for ck, (clabel, cweight) in CATEGORIES.items():
        params, num, den = [], 0.0, 0.0
        for p in (p for p in PARAMS if p.cat == ck):
            v = cells[p.key]
            prov = provenance(p, status)
            sources = [dict(label=DATASETS[d].label,
                            source=DATASETS[d].source if status.get(d) in {"real", "derived"} else
                                   "Synthetic placeholder" if status.get(d) == "synthetic" else "Source unavailable",
                            url=DATASETS[d].url if status.get(d) in {"real", "derived"} else "",
                            loaded_at=datasets.get(d, {}).get("loaded_at"), note=DATASETS[d].note,
                            as_of=DATASETS[d].as_of if status.get(d) in {"real", "derived"} else None) for d in p.deps]
            aggregation = {"mean": "area-weighted mean", "min": "lowest intersecting cell",
                           "max": "highest intersecting cell"}[p.agg]
            if ward:
                aggregation = "mean of cells assigned to the ward"
            samples = overrides.get(p.key) if overrides else None
            if samples:
                values = [row["value"] for row in samples]
                v = min(values) if p.agg == "min" else sum(values) / len(values)
                aggregation = "lowest uploaded value" if p.agg == "min" else "mean of uploaded values"
                prov = "synthetic" if any(row["provenance"] == "synthetic" for row in samples) else "real"
                refs = list(dict.fromkeys((row["source"], row["date"], row["provenance"]) for row in samples))
                sources = [dict(label=f"CSV observation {index}", source=name, url="", loaded_at=None, as_of=stamp,
                                note=f"{kind.capitalize()} CSV observation dated {stamp}")
                           for index, (name, stamp, kind) in enumerate(refs[:8], 1)]
                if len(refs) > 8:
                    sources.append(dict(label="Additional CSV sources", source=f"{len(refs) - 8} additional source or date entries",
                                        url="", loaded_at=None, note="All matching rows contributed to the scenario."))
            s = risk(v, p) if prov != "synthetic" or samples else None
            g, lvl = grade(s)
            counts[prov] += 1
            pr = dict(key=p.key, label=p.label, unit=p.unit, value=None if v is None else round(v, 4),
                      display=fmt(v, p), score=s, default_weight=p.weight, good=p.good, bad=p.bad,
                      scoring_value=v if s is not None else None,
                      grade=g, level=lvl, provenance=prov, hint=p.hint, sources=sources,
                      derivation=DERIVATIONS.get(p.key) if prov == "derived" else None,
                      aggregation=aggregation, session_input=bool(samples))
            params.append(pr)
            if s is not None:
                num, den = num + s * p.weight, den + p.weight
                scored.append((s * p.weight, pr))
        cs = round(num / den, 1) if den else None
        cats.append(dict(key=ck, label=clabel, weight=cweight, score=cs, grade=grade(cs)[0], level=grade(cs)[1], params=params))

    return cats, counts, scored


async def build(cells, feats, gtype, buffer_m, key, *, overrides=None) -> dict:
    datasets = await dataset_status()
    status = {name: item["provenance"] for name, item in datasets.items()}
    cats, counts, scored = category_evidence(cells, datasets, overrides=overrides)
    present = [(c["score"], c["weight"]) for c in cats if c["score"] is not None]
    overall = round(sum(s * w for s, w in present) / sum(w for _, w in present), 1) if present else None

    highlights = [dict(key=pr["key"], text=_sentence(pr), score=pr["score"], provenance=pr["provenance"],
                       derivation=pr["derivation"], session_input=pr["session_input"])
                  for _, pr in sorted(scored, key=lambda x: -x[0]) if pr["score"] >= 60][:4]
    if feats["encroaching"] and provenance(PARAM["encroach_share"], status) != "synthetic":
        highlights.insert(0, dict(key="encroach_share", provenance=provenance(PARAM["encroach_share"], status),
                                  derivation="Intersected mapped building footprints with lake or drain buffers in the assessed area.",
                                  text=f"{feats['encroaching']:,} of {feats['buildings']:,} buildings sit inside lake or drain buffers"))
    for ll in feats["lost_lakes"][:2]:
        highlights.insert(0, dict(key="former_water", provenance="derived",
                                  derivation="Intersected the assessed area with approximate mapped former lake outlines.",
                                  text=f"Overlaps the approximate outline of {ll['name']} (now {ll['now']})"))

    return dict(
        id=key.split(":")[1],
        aoi=dict(type=gtype, area_km2=round(cells["area_km2"], 3), centroid=tuple(round(x, 6) for x in cells["centroid"]),
                 covered_km2=round(cells["covered_km2"], 3),
                 coverage_pct=round(min(1, cells["covered_km2"] / cells["area_km2"]) * 100, 1),
                 cells=cells["cells"], buffer_m=buffer_m, wards=feats["wards"]),
        overall=dict(score=overall, grade=grade(overall)[0], level=grade(overall)[1],
                     peak=None if cells["peak"] is None else round(cells["peak"], 1)),
        categories=cats,
        highlights=highlights[:6],
        features=dict(buildings=feats["buildings"], encroaching_buildings=feats["encroaching"], lakes=feats["lakes"][:10],
                      lost_lakes=feats["lost_lakes"], drains_km=round(feats["drains_km"], 2), hotspots=feats["hotspots"],
                      nearest_hospital=feats["hospital"], nearest_fire_station=feats["fire"]),
        provenance=counts,
        data_version=await Cache.version(),
        model_version="bengaluru-1",
        data_updated_at=max((item["loaded_at"] for item in datasets.values() if item["loaded_at"]), default=None),
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


def timed(report: dict, cached: bool, t0: float) -> dict:
    report["cached"], report["took_ms"] = cached, round((time.perf_counter() - t0) * 1000, 1)
    return report
