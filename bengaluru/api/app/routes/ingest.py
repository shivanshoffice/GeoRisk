import secrets

import orjson
from fastapi import APIRouter, HTTPException, Security
from fastapi.security import APIKeyHeader

from common.catalog import CATEGORIES, DATASETS, PARAM, score_update_sql

from ..core import DB, Cache, settings
from ..schemas import FeaturesIn, GridIn, IngestOut

_key = APIKeyHeader(name="X-API-Key", auto_error=False, description="Set API_KEY in .env")


def require_key(key: str | None = Security(_key)):
    if not key or not secrets.compare_digest(key, settings.api_key):
        raise HTTPException(401, "Missing or invalid X-API-Key")


router = APIRouter(prefix="/ingest", tags=["Ingest"], dependencies=[Security(require_key)])


async def _bump(conn) -> str:
    v = await conn.fetchval("UPDATE meta SET value = (value::int + 1)::text WHERE key = 'data_version' RETURNING value")
    Cache.bump_local()
    return v


@router.post("/features", response_model=IngestOut, summary="Push vector features (GeoJSON) into the database")
async def ingest_features(body: FeaturesIn):
    """Inserts a FeatureCollection as features of `kind` (e.g. `lake`, `drain`, `hotspot`, `building`).
    Geometries are made valid server-side. Afterwards run `docker compose run --rm etl rules`
    to recompute buffers, distances and scores that depend on them."""
    feats = body.features.get("features")
    if body.features.get("type") != "FeatureCollection" or not isinstance(feats, list) or not feats:
        raise HTTPException(422, "features must be a non-empty GeoJSON FeatureCollection")
    async with DB.pool.acquire() as conn, conn.transaction():
        if body.replace:
            await conn.execute("DELETE FROM features WHERE kind = $1", body.kind)
        n = await conn.fetchval("""
          WITH ins AS (
            INSERT INTO features (kind, name, props, source_type, geom)
            SELECT $1, f->'properties'->>'name', COALESCE(f->'properties', '{}')::jsonb, $2,
                   ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(f->>'geometry'), 4326))
            FROM json_array_elements($3::json) f RETURNING 1)
          SELECT count(*) FROM ins""", body.kind, body.source_type, orjson.dumps(feats).decode())
        v = await _bump(conn)
    return IngestOut(updated=n, data_version=v, message=f"{n} '{body.kind}' features stored. Re-run ETL rules for derived layers.")


@router.post("/grid", response_model=IngestOut, summary="Push values for one parameter by H3 cell")
async def ingest_grid(body: GridIn):
    """Overwrites one parameter for the given H3 (res 10) cells, recomputes composite scores,
    refreshes tiles and ward statistics, and records the provenance you declare (so the UI
    stops flagging it as synthetic when `source_type` is `real`)."""
    p = PARAM.get(body.param)
    if not p:
        raise HTTPException(422, f"Unknown parameter '{body.param}'")
    dataset = body.dataset or (p.deps[0] if p.deps else None)
    if dataset and dataset not in DATASETS:
        raise HTTPException(422, f"Unknown dataset '{dataset}'")
    async with DB.pool.acquire() as conn, conn.transaction():
        await conn.execute("SET LOCAL statement_timeout = 0")
        n = await conn.fetchval(f"""
          WITH u AS (UPDATE grid g SET {p.key} = v.value FROM unnest($1::text[], $2::float8[]) AS v(h3, value)
                     WHERE g.h3 = v.h3 RETURNING 1) SELECT count(*) FROM u""",
                                [v.h3 for v in body.values], [v.value for v in body.values])
        if dataset:
            await conn.execute("""
              INSERT INTO datasets (key, status, provenance, rows, message, backend)
              VALUES ($1, 'ok', $2, $3, 'Pushed via API', 'api')
              ON CONFLICT (key) DO UPDATE SET status = 'ok', provenance = $2, rows = $3,
                message = 'Pushed via API', backend = 'api', updated_at = now()""", dataset, body.source_type, n)
        status = {r["key"]: r["provenance"] for r in await conn.fetch(
            "SELECT key, provenance FROM datasets WHERE status = 'ok'")}
        await conn.execute(score_update_sql(status=status))
        await conn.execute("REFRESH MATERIALIZED VIEW grid_lod; REFRESH MATERIALIZED VIEW ward_stats;")
        v = await _bump(conn)
    return IngestOut(updated=n, data_version=v, message=f"Updated {n} cells of {p.key}; {len(CATEGORIES)} category scores refreshed.")
