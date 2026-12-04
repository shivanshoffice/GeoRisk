import orjson
from fastapi import APIRouter, HTTPException

from common.catalog import CATEGORIES, PARAM, PARAMS, SCORE_KEYS, grade, provenance

from ..analysis import category_evidence, dataset_status, status_map
from ..core import DB, Cache
from .catalogue import json

router = APIRouter(prefix="/stats", tags=["Dashboard"])
HEADLINE = ["flood_sus", "encroach_share", "former_water", "subsidence", "lst", "pop_density"]


@router.get("/overview", summary="City-wide KPIs, score distributions and provenance")
async def overview():
    async def load():
        k = await DB.pool.fetchrow("""
          SELECT (SELECT sum(ST_Area(geom::geography)) / 1e6 FROM wards) AS area_km2,
                 (SELECT count(*) FROM wards) AS wards, count(*) AS cells,
                 sum(pop_density) * avg(ST_Area(geom::geography)) / 1e6 AS population,
                 avg(risk_overall)::float8 AS mean_overall,
                 (avg((risk_flood >= 60)::int) * 100)::float8 AS high_flood_pct,
                 (avg((risk_overall >= 60)::int) * 100)::float8 AS high_overall_pct,
                 (avg((former_water > 10)::int) * 100)::float8 AS former_water_pct,
                 (SELECT count(*) FROM features WHERE kind = 'building') AS buildings,
                 (SELECT count(*) FROM features WHERE kind = 'building' AND props ? 'enc') AS encroaching,
                 (SELECT count(*) FROM features WHERE kind = 'lake') AS lakes,
                 (SELECT coalesce(sum(ST_Area(geom::geography)), 0) / 1e6 FROM features WHERE kind = 'lake') AS lake_km2,
                 (SELECT count(*) FROM features WHERE kind = 'lost_lake') AS lost_lakes,
                 (SELECT count(*) FROM features WHERE kind = 'hotspot') AS hotspots,
                 (SELECT coalesce(sum(ST_Length(geom::geography)), 0) / 1000 FROM features WHERE kind = 'drain') AS drains_km
          FROM grid""")
        hist_sel = ", ".join(
            f"array(SELECT count(c.v) FROM generate_series(1, 10) b LEFT JOIN "
            f"(SELECT width_bucket(risk_{c}, 0, 100.0001, 10) AS v FROM grid) c ON c.v = b GROUP BY b ORDER BY b) AS h_{c}, "
            f"avg(risk_{c}) AS m_{c}" for c in [*CATEGORIES, "overall"])
        h = await DB.pool.fetchrow(f"SELECT {hist_sel} FROM grid")
        status = await status_map()
        prov = {"real": 0, "derived": 0, "synthetic": 0}
        for p in PARAMS:
            prov[provenance(p, status)] += 1
        cats = [dict(key=c, label=label, weight=w, mean=round(h[f"m_{c}"] or 0, 1), grade=grade(h[f"m_{c}"])[0],
                     histogram=list(h[f"h_{c}"])) for c, (label, w) in [*CATEGORIES.items(), ("overall", ("Overall", 1.0))]]
        top = await DB.pool.fetch(f"""SELECT id, name, round(risk_overall::numeric, 1)::float8 AS risk_overall,
          {", ".join(f"round(risk_{c}::numeric, 1)::float8 AS risk_{c}" for c in CATEGORIES)}
          FROM ward_stats ORDER BY risk_overall DESC NULLS LAST LIMIT 10""")
        return orjson.dumps(dict(kpis={kk: (round(v, 2) if isinstance(v, float) else v) for kk, v in dict(k).items()},
                                 provenance=prov, categories=cats, top_wards=[dict(r) for r in top]))

    raw, _ = await Cache.get_or_set("stats:overview", load)
    return json(raw)


@router.get("/param/{key}", summary="Distribution of one parameter, with highest and lowest wards")
async def param_stats(key: str):
    if key not in PARAM and key not in SCORE_KEYS:
        raise HTTPException(404, f"Unknown parameter '{key}'")

    async def load():
        s = await DB.pool.fetchrow(f"""
          SELECT min({key}) AS min, max({key}) AS max, avg({key}) AS mean, count({key}) AS n,
                 percentile_cont(ARRAY[0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99]) WITHIN GROUP (ORDER BY {key}) AS q
          FROM grid""")
        lo, hi = s["q"][0], s["q"][6]
        hist = await DB.pool.fetch(f"""
          SELECT b, count(v) AS n FROM generate_series(1, 24) b
          LEFT JOIN (SELECT width_bucket({key}, $1::float8, $2::float8 + 1e-9, 24) AS v FROM grid
                     WHERE {key} BETWEEN $1 AND $2) c ON c.v = b GROUP BY b ORDER BY b""", lo, hi)
        p = PARAM.get(key)
        worse_high = p is None or p.good is None or (p.bad or 0) > (p.good or 0)
        order = "DESC" if worse_high else "ASC"
        wards = await DB.pool.fetch(f"""(SELECT id, name, {key}::float8 AS v, 'worst' AS side FROM ward_stats
             WHERE {key} IS NOT NULL ORDER BY {key} {order} LIMIT 8)
          UNION ALL (SELECT id, name, {key}::float8, 'best' FROM ward_stats
             WHERE {key} IS NOT NULL ORDER BY {key} {"ASC" if order == "DESC" else "DESC"} LIMIT 8)""")
        return orjson.dumps(dict(
            key=key, n=s["n"], min=s["min"], max=s["max"], mean=s["mean"],
            quantiles=dict(zip(["p1", "p5", "p25", "p50", "p75", "p95", "p99"], s["q"])),
            histogram=dict(lo=lo, hi=hi, counts=[r["n"] for r in hist]),
            worst=[dict(r) for r in wards if r["side"] == "worst"],
            best=[dict(r) for r in wards if r["side"] == "best"]))

    raw, _ = await Cache.get_or_set(f"stats:param:{key}", load)
    return json(raw)


@router.get("/wards", summary="All wards with category scores and headline parameters")
async def wards():
    async def load():
        cols = ", ".join(f"round({c}::numeric, 2)::float8 AS {c}" for c in [*SCORE_KEYS, *HEADLINE])
        rows = await DB.pool.fetch(
            f"SELECT id, name, round(area_km2::numeric, 2)::float8 AS area_km2, {cols} FROM ward_stats ORDER BY risk_overall DESC NULLS LAST")
        return orjson.dumps([dict(r) for r in rows])

    raw, _ = await Cache.get_or_set("stats:wards", load)
    return json(raw)


@router.get("/ward-risk", summary="Ward category scores for interactive ranking")
async def ward_risk():
    async def load():
        datasets = await dataset_status()
        columns = ", ".join(p.key for p in PARAMS)
        rows = await DB.pool.fetch(f"SELECT id, name, {columns} FROM ward_stats ORDER BY id")
        wards = []
        for row in rows:
            categories, _, _ = category_evidence(row, datasets, ward=True)
            wards.append(dict(id=row["id"], name=row["name"],
                              scores={category["key"]: category["score"] for category in categories}))
        groups = {key: {"label": label, "weight": round(weight * 100)}
                  for key, (label, weight) in CATEGORIES.items()}
        return orjson.dumps(dict(groups=groups, wards=wards))

    raw, _ = await Cache.get_or_set("ward-risk:1", load)
    return json(raw)


@router.get("/ward-risk/{ward_id}", summary="Parameter evidence for a ranked ward")
async def ward_risk_evidence(ward_id: int):
    async def load():
        row = await DB.pool.fetchrow("""
            SELECT s.*, ARRAY[ST_XMin(w.geom), ST_YMin(w.geom), ST_XMax(w.geom), ST_YMax(w.geom)] AS bbox
            FROM ward_stats s JOIN wards w USING (id) WHERE s.id = $1
        """, ward_id)
        if row is None:
            raise HTTPException(404, "Ward not found")
        categories, _, _ = category_evidence(row, await dataset_status(), ward=True)
        return orjson.dumps(dict(id=row["id"], name=row["name"], cells=row["cells"],
                                 bounds=row["bbox"], categories=categories))

    raw, _ = await Cache.get_or_set(f"ward-risk:1:{ward_id}", load)
    return json(raw)


@router.get("/cache", summary="Cache hit rate and memory")
async def cache_stats():
    return await Cache.stats()
