import time

import orjson
from fastapi import APIRouter, Query, Response

from ..analysis import analyze, timed
from ..schemas import AnalyzeIn, Report, ScenarioAnalyzeIn

router = APIRouter(tags=["Analysis"])

ERRORS = {422: {"description": "Invalid geometry, outside Bengaluru, or area too large."}}


def _respond(report: dict, cached: bool, t0: float) -> Response:
    body = timed(report, cached, t0)
    return Response(orjson.dumps(body), media_type="application/json", headers={
        "X-Cache": "HIT" if cached else "MISS", "Cache-Control": "private, max-age=300"})


@router.post("/analyze", response_model=Report, responses=ERRORS, summary="Risk report for a point or polygon")
async def analyze_aoi(body: AnalyzeIn):
    """Aggregates every parameter over the area (area-weighted), scores it 0–100, rolls up five
    category scores and an overall score, and summarises buildings, lakes, lost lakes and
    encroachment inside it. Each parameter carries its provenance: **real**, **derived** or
    **synthetic**. Results are cached per geometry and data version (see `X-Cache`)."""
    t0 = time.perf_counter()
    report, cached = await analyze(body.geometry.model_dump(), body.buffer_m)
    return _respond(report, cached, t0)


@router.post("/analyze/scenario", response_model=Report, responses=ERRORS, summary="Assess a temporary CSV scenario")
async def analyze_scenario(body: ScenarioAnalyzeIn) -> Response:
    t0 = time.perf_counter()
    observations = [row.model_dump(mode="json") for row in body.observations]
    report, _ = await analyze(body.geometry.model_dump(), body.buffer_m, observations)
    return Response(orjson.dumps(timed(report, False, t0)), media_type="application/json", headers={"Cache-Control": "no-store"})


@router.get("/analyze/point", response_model=Report, responses=ERRORS, summary="Quick report for a clicked location")
async def analyze_point(
    lon: float = Query(ge=77.3, le=77.9, examples=[77.6646]),
    lat: float = Query(ge=12.7, le=13.3, examples=[12.9352]),
    buffer_m: int = Query(250, ge=25, le=2000),
):
    """Same as `POST /analyze` with a Point; coordinates are rounded to ~1 m so nearby clicks share cache."""
    t0 = time.perf_counter()
    geom = {"type": "Point", "coordinates": [round(lon, 5), round(lat, 5)]}
    report, cached = await analyze(geom, buffer_m)
    return _respond(report, cached, t0)
