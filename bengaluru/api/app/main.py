"""GeoRisk BLR API — FastAPI application."""
import logging
import time
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from .core import DB, Cache
from .routes import analysis, archive, catalogue, dashboard, ingest, satellite, tiles, weather

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

DESCRIPTION = """
AOI geohazard screening for **Greater Bengaluru**, covering 369 wards across all five city corporations.

Draw a point or polygon, get a report across **31 parameters** in five categories
(flood & water, ground & geology, encroachment & legal, urban & climate, access & response),
each scored 0–100 and rolled up into an overall grade (A = very low … E = very high).

### Provenance
Every parameter states where its value came from:

| Flag | Meaning |
|---|---|
| `real` | Measured / published open data, processed as-is |
| `derived` | Computed by this pipeline from real inputs (e.g. HAND from the DEM, legal buffers from OSM lakes) |
| `synthetic` | Placeholder: the real source was unavailable or has no open equivalent. **Not for decisions.** |

A derived value becomes synthetic automatically if any of its inputs fell back to synthetic.

### Performance
* Analysis results and vector tiles are cached in Redis, keyed by the data version, so an ETL
  reload or an ingest invalidates everything instantly. See the `X-Cache` header.
* Concurrent identical requests are coalesced (single-flight) so each is computed once.
* Tiles send an `ETag`; browsers revalidate with `If-None-Match` and get `304`.

* Tile URLs may carry `?v=<data_version>`; the server ignores it, but it lets nginx and browsers
  cache tiles for a day while still picking up new data immediately.

### Ingest
`/api/v1/ingest/*` needs the `X-API-Key` header (click **Authorize**).
"""

TAGS = [
    {"name": "Analysis", "description": "Risk reports for an area of interest."},
    {"name": "Tiles", "description": "Mapbox Vector Tiles for the hex grid and overlays."},
    {"name": "Catalogue", "description": "Parameters, datasets, layers, wards and health."},
    {"name": "Dashboard", "description": "City-wide statistics for the dashboard."},
    {"name": "Ingest", "description": "Push data straight into the database (API key required)."},
    {"name": "Satellite requests", "description": "Record demo requests without tasking or delivery."},
    {"name": "Report archive", "description": "Save and reopen AOI risk report snapshots; no satellite imagery."},
    {"name": "Weather", "description": "Live forecast indicators for a Bengaluru location; not official alerts."},
]


@asynccontextmanager
async def lifespan(_: FastAPI):
    await DB.open()
    await Cache.open()
    yield
    await Cache.close()
    await DB.close()


app = FastAPI(
    title="GeoRisk BLR API", version="1.0.0", description=DESCRIPTION, openapi_tags=TAGS,
    lifespan=lifespan,
    docs_url="/api/docs", redoc_url="/api/redoc", openapi_url="/api/openapi.json",
    swagger_ui_parameters={"defaultModelsExpandDepth": 0, "displayRequestDuration": True, "docExpansion": "list"},
)
app.add_middleware(GZipMiddleware, minimum_size=800)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"],
                   expose_headers=["X-Cache", "X-Response-Time"])


@app.middleware("http")
async def timing(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Response-Time"] = f"{(time.perf_counter() - t0) * 1000:.1f}ms"
    return response


@app.exception_handler(asyncpg.UndefinedTableError)
@app.exception_handler(asyncpg.UndefinedObjectError)
async def not_ready(_: Request, __: Exception):
    return JSONResponse({"detail": "Data is still loading. The ETL container populates the database on first start."}, 503)


for r in (analysis, tiles, catalogue, dashboard, ingest, satellite, archive, weather):
    app.include_router(r.router, prefix="/api/v1")


@app.get("/", include_in_schema=False)
async def root():
    return {"name": "GeoRisk BLR API", "docs": "/api/docs"}
