from fastapi import APIRouter, HTTPException, Path, Request, Response

from common.catalog import PARAM, SCORE_KEYS, risk_sql

from ..core import DB, Cache
from .catalogue import LAYERS

router = APIRouter(tags=["Tiles"])
MVT = "application/vnd.mapbox-vector-tile"
GRID_KEYS = set(PARAM) | set(SCORE_KEYS)
LOD_MAX_Z = 12  # at or below this zoom, serve the coarser (parent-cell) grid


def _grid_sql(key: str, z: int) -> str:
    """Layer `grid`: feature id = H3 index as int64 (for hover state), `v` = value, `r` = risk 0–100."""
    p = PARAM.get(key)
    r = "v" if p is None else (risk_sql(p, "v") if p.weight > 0 else "NULL::float8")
    dp = 1 if p is None else min(p.dp, 2)
    table = "grid_lod" if z <= LOD_MAX_Z else "grid"
    return f"""WITH env AS (SELECT ST_TileEnvelope($1, $2, $3) AS e),
      q AS (SELECT fid, v, round({r})::int AS r, geom FROM (
              SELECT ('x' || lpad(g.h3, 16, '0'))::bit(64)::bigint AS fid, round(g.{key}::numeric, {dp})::float8 AS v,
                     ST_AsMVTGeom(ST_Transform(g.geom, 3857), env.e, 4096, 16, true) AS geom
              FROM {table} g, env WHERE g.geom && ST_Transform(env.e, 4326)) s)
      SELECT ST_AsMVT(q, 'grid', 4096, 'geom', 'fid') FROM q"""


FEATURE_SQL = """WITH env AS (SELECT ST_TileEnvelope($1, $2, $3) AS e)
SELECT ST_AsMVT(q, 'features', 4096, 'geom') FROM (
  SELECT id, name, source_type AS src, (props->>'h')::real AS h, props->>'enc' AS enc, props->>'class' AS cls,
         (props->>'buffer_m')::int AS buffer_m, props->>'now' AS now, (props->>'severity')::int AS severity,
         ST_AsMVTGeom(ST_Transform(geom, 3857), env.e, 4096, 32, true) AS geom
  FROM features f, env WHERE f.kind = $4 AND f.geom && ST_Transform(env.e, 4326)
    AND ($5 = false OR f.props ? 'enc')) q"""

WARD_SQL = """WITH env AS (SELECT ST_TileEnvelope($1, $2, $3) AS e)
SELECT ST_AsMVT(q, 'features', 4096, 'geom') FROM (
  SELECT w.id, w.name, round(s.risk_overall::numeric, 1)::float8 AS r,
         ST_AsMVTGeom(ST_Transform(w.geom, 3857), env.e, 4096, 32, true) AS geom
  FROM wards w LEFT JOIN ward_stats s USING (id), env WHERE w.geom && ST_Transform(env.e, 4326)) q"""


async def _tile(request: Request, cache_key: str, sql: str, *args) -> Response:
    version = await Cache.version()
    etag = f'W/"{version}"'
    versioned = request.query_params.get("v") == version  # URL pinned to this data version -> safe to cache long
    headers = {"Cache-Control": "public, max-age=86400, immutable" if versioned else "public, max-age=300", "ETag": etag}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)

    async def produce():
        return await DB.pool.fetchval(sql, *args) or b""

    data, cached = await Cache.get_or_set(cache_key, produce)
    headers["X-Cache"] = "HIT" if cached else "MISS"
    return Response(content=data, media_type=MVT, headers=headers)


def _check(z, x, y):
    if not (0 <= x < 2**z and 0 <= y < 2**z):
        raise HTTPException(404, "Tile out of range")


@router.get("/tiles/grid/{key}/{z}/{x}/{y}.pbf", response_class=Response, summary="Hexagon grid tile for one parameter",
            responses={200: {"content": {MVT: {}}, "description": "Mapbox Vector Tile, layer `grid` with `h3`, `v` (value), `r` (risk 0–100)."}})
async def grid_tile(request: Request, key: str, z: int = Path(ge=0, le=20), x: int = Path(ge=0), y: int = Path(ge=0)):
    """Values for one parameter (or a `risk_*` score) on the H3 grid. Zoom ≤ 12 serves coarser
    parent cells for speed. Cached in Redis and by ETag (the data version)."""
    if key not in GRID_KEYS:
        raise HTTPException(404, f"Unknown parameter '{key}'")
    _check(z, x, y)
    return await _tile(request, f"tile:g:{key}:{z}:{x}:{y}", _grid_sql(key, z), z, x, y)


@router.get("/tiles/features/{kind}/{z}/{x}/{y}.pbf", response_class=Response, summary="Vector overlay tile",
            responses={200: {"content": {MVT: {}}, "description": "Mapbox Vector Tile, layer `features`."}})
async def feature_tile(request: Request, kind: str, z: int = Path(ge=0, le=20), x: int = Path(ge=0), y: int = Path(ge=0)):
    """Lakes, buffers, drains, lost lakes, hotspots, buildings (height `h`, encroachment `enc`),
    roads, facilities or wards (`r` = overall ward risk). See `GET /v1/layers`."""
    if kind not in LAYERS:
        raise HTTPException(404, f"Unknown layer '{kind}'")
    _check(z, x, y)
    if z < LAYERS[kind][2]:
        return Response(status_code=204)
    if kind == "wards":
        return await _tile(request, f"tile:w:{z}:{x}:{y}", WARD_SQL, z, x, y)
    enc = kind == "encroachment"  # buildings inside lake/drain buffers, visible from zoom 11
    return await _tile(request, f"tile:f:{kind}:{z}:{x}:{y}", FEATURE_SQL, z, x, y, "building" if enc else kind, enc)
