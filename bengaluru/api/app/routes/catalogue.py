import asyncpg
import orjson
from fastapi import APIRouter, HTTPException, Query, Response

from common.catalog import CATEGORIES, CITY, DATASETS, DERIVATIONS, PARAMS, provenance

from ..analysis import status_map
from ..core import DB, Cache
from ..schemas import DatasetOut, Health, LayerOut, ParamOut, WardHit

router = APIRouter(tags=["Catalogue"])

LAYERS = {  # kind: (label, geometry, minzoom)
    "lake": ("Lakes", "polygon", 9),
    "lake_buffer": ("Lake buffers (30 m)", "polygon", 11),
    "drain": ("Stormwater drains", "line", 9),
    "drain_buffer": ("Drain buffers (15–50 m)", "polygon", 11),
    "lost_lake": ("Lost lakes", "polygon", 9),
    "hotspot": ("Waterlogging spots", "point", 9),
    "building": ("Buildings", "polygon", 14),
    "encroachment": ("Encroaching buildings", "polygon", 11),
    "road": ("Main roads", "line", 9),
    "hospital": ("Hospitals", "point", 10),
    "fire_station": ("Fire stations", "point", 10),
    "wards": ("Wards", "polygon", 0),
}


def json(data, status=200) -> Response:
    return Response(data if isinstance(data, bytes) else orjson.dumps(data), status, media_type="application/json")


@router.get("/health", response_model=Health, summary="Service health")
async def health():
    db_ok, ready = True, False
    try:
        ready = bool(await DB.pool.fetchval("SELECT EXISTS (SELECT 1 FROM datasets WHERE key = 'rules' AND status = 'ok')"))
    except asyncpg.UndefinedTableError:
        pass  # schema not created yet: ETL still starting
    except Exception:
        db_ok = False
    redis_ok = False
    if Cache.redis:
        try:
            redis_ok = await Cache.redis.ping()
        except Exception:
            pass
    return Health(status="ok" if db_ok else "degraded", db=db_ok, redis=redis_ok, ready=ready, data_version=await Cache.version())


@router.get("/meta", summary="City, boundary and headline counts")
async def meta():
    """City extent, a simplified boundary (GeoJSON) and counts, for initialising the map."""

    async def load():
        row = await DB.pool.fetchrow("""
          SELECT ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, 0.00012), 6)::json AS boundary,
                 (SELECT count(*) FROM wards) AS wards, (SELECT count(*) FROM grid) AS cells,
                 (SELECT count(*) FROM features WHERE kind = 'building') AS buildings
          FROM city_extent""")
        return orjson.dumps({**CITY, **dict(row), "data_version": await Cache.version()})

    raw, _ = await Cache.get_or_set("meta", load)
    return json(raw)


@router.get("/parameters", response_model=list[ParamOut], summary="Parameter catalogue with live provenance")
async def parameters():
    """Every parameter with its unit, thresholds, colour ramp, provenance (real / derived / synthetic)
    and city-wide 2–98th percentile domain for legends. Includes the composite score layers."""

    async def load():
        status = await status_map()
        keys = [p.key for p in PARAMS] + [f"risk_{c}" for c in CATEGORIES] + ["risk_overall"]
        sel = ", ".join(f"percentile_cont(ARRAY[0.02, 0.98]) WITHIN GROUP (ORDER BY {k}) AS {k}" for k in keys)
        dom = await DB.pool.fetchrow(f"SELECT {sel} FROM grid")
        out = [dict(key=p.key, label=p.label, unit=p.unit, category=p.cat, category_label=CATEGORIES[p.cat][0],
                    hint=p.hint, weight=p.weight, good=p.good, bad=p.bad, ramp=p.ramp,
                    provenance=provenance(p, status), sources=[DATASETS[d].label for d in p.deps] or ["IS 1893 (Part 1):2016"],
                    domain=tuple(dom[p.key] or (None, None)),
                    derivation=DERIVATIONS.get(p.key) if provenance(p, status) == "derived" else None) for p in PARAMS]
        for c, (label, _) in [*CATEGORIES.items(), ("overall", ("Overall risk", 1))]:
            k = f"risk_{c}"
            out.append(dict(key=k, label=f"{label} score" if c != "overall" else label, unit="/100",
                            category="score", category_label="Composite scores",
                            hint=f"Weighted risk score for {label.lower()} using available real or derived parameters.",
                            weight=0, good=0, bad=100, ramp="risk", provenance="derived",
                            sources=["Composite of the parameters above"], domain=(0, 100),
                            derivation=("Combined the available category scores using their category weights." if c == "overall"
                                        else "Combined the available indicator scores using their weights within this category.")))
        return orjson.dumps(out)

    raw, _ = await Cache.get_or_set("parameters:derivation", load)
    return json(raw)


@router.get("/datasets", response_model=list[DatasetOut], summary="ETL status and provenance of every source")
async def datasets():
    rows = {r["key"]: r for r in await DB.pool.fetch("SELECT * FROM datasets")}
    out = []
    for k, d in DATASETS.items():
        r = rows.get(k)
        out.append(dict(key=k, label=d.label, source=d.source, url=d.url, note=d.note,
                        derivation=d.derivation if r and r["provenance"] == "derived" else None,
                        status=r["status"] if r else "pending", provenance=r["provenance"] if r else None,
                        rows=r["rows"] or 0 if r else 0, seconds=r["seconds"] if r else None,
                        message=r["message"] if r else None, backend=r["backend"] if r else None,
                        updated_at=r["updated_at"] if r else None))
    return out


@router.get("/layers", response_model=list[LayerOut], summary="Vector overlay catalogue")
async def layers():
    """Feature layers available as vector tiles, with counts and majority provenance."""

    async def load():
        rows = {r["kind"]: r for r in await DB.pool.fetch(
            "SELECT kind, count(*) AS n, mode() WITHIN GROUP (ORDER BY source_type) AS prov FROM features GROUP BY kind")}
        status = await status_map()
        out = []
        enc = await DB.pool.fetchval("SELECT count(*) FROM features WHERE kind = 'building' AND props ? 'enc'")
        bld = rows.get("building")
        rows["encroachment"] = {"n": enc, "prov": bld["prov"] if bld else None} if enc else None
        for kind, (label, geom, minzoom) in LAYERS.items():
            r = rows.get(kind)
            n = r["n"] if r else (await DB.pool.fetchval("SELECT count(*) FROM wards") if kind == "wards" else 0)
            prov = r["prov"] if r else (status.get("boundary") if kind == "wards" else None)
            out.append(dict(kind=kind, label=label, geometry=geom, count=n, provenance=prov, minzoom=minzoom))
        return orjson.dumps(out)

    raw, _ = await Cache.get_or_set("layers", load)
    return json(raw)


@router.get("/labels", summary="Label points for wards and lost lakes (GeoJSON)")
async def labels():
    """One point per ward and per lost lake, so map labels don't repeat at tile seams."""

    async def load():
        fc = await DB.pool.fetchval("""
          SELECT json_build_object('type', 'FeatureCollection', 'features', coalesce(json_agg(f), '[]')) FROM (
            SELECT json_build_object('type', 'Feature', 'geometry', ST_AsGeoJSON(ST_PointOnSurface(geom), 5)::json,
                   'properties', json_build_object('kind', 'wards', 'name', name, 'id', id)) AS f FROM wards
            UNION ALL
            SELECT json_build_object('type', 'Feature', 'geometry', ST_AsGeoJSON(ST_PointOnSurface(geom), 5)::json,
                   'properties', json_build_object('kind', 'lost_lake', 'name', name, 'now', props->>'now'))
            FROM features WHERE kind = 'lost_lake') s""")
        return orjson.dumps(fc)

    raw, _ = await Cache.get_or_set("labels", load)
    return json(raw)


@router.get("/wards/search", response_model=list[WardHit], summary="Find wards by name or number")
async def ward_search(q: str = Query(min_length=1, max_length=60, examples=["Bellandur"])):
    rows = await DB.pool.fetch("""
      SELECT id, name, ST_X(ST_PointOnSurface(geom)) AS x, ST_Y(ST_PointOnSurface(geom)) AS y,
             ST_XMin(geom) AS x0, ST_YMin(geom) AS y0, ST_XMax(geom) AS x1, ST_YMax(geom) AS y1
      FROM wards WHERE name ILIKE '%' || $1 || '%' OR id::text = $1
      ORDER BY (name ILIKE $1 || '%') DESC, name LIMIT 8""", q.strip())
    return [WardHit(id=r["id"], name=r["name"], center=(r["x"], r["y"]), bbox=(r["x0"], r["y0"], r["x1"], r["y1"])) for r in rows]


@router.get("/wards/{ward_id}", summary="Ward outline (GeoJSON Feature) with its scores")
async def ward(ward_id: int):
    r = await DB.pool.fetchrow("""
      SELECT w.id, w.name, ST_AsGeoJSON(ST_SimplifyPreserveTopology(w.geom, 0.00003), 6)::json AS geometry,
             s.risk_overall, s.risk_flood, s.risk_ground, s.risk_legal, s.risk_climate, s.risk_access, s.area_km2
      FROM wards w LEFT JOIN ward_stats s USING (id) WHERE w.id = $1""", ward_id)
    if not r:
        raise HTTPException(404, "Ward not found")
    d = dict(r)
    return {"type": "Feature", "id": d.pop("id"), "geometry": d.pop("geometry"), "properties": d}
