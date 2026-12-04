"""Integration tests against a populated database (run after the ETL)."""
import asyncio
import os

import httpx
import pytest

from app.core import DB, Cache, settings
from app.main import app
from common.catalog import PARAMS

pytestmark = pytest.mark.anyio
BASE = "http://test/api/v1"
POINT = {"lon": 77.5725, "lat": 12.9772, "buffer_m": 250}  # Majestic (former Dharmambudhi tank)


@pytest.fixture(scope="module")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="module")
async def client():
    await DB.open()
    await Cache.open()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE, timeout=60) as c:
        yield c
    await Cache.close()
    await DB.close()


async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200 and r.json()["ready"] is True


async def test_parameters_catalogue(client):
    ps = (await client.get("/parameters")).json()
    assert len(ps) == len(PARAMS) + 6
    assert {p["provenance"] for p in ps} <= {"real", "derived", "synthetic"}
    assert all(p["domain"][0] is not None for p in ps if p["provenance"] != "synthetic")


async def test_analyze_point_and_cache(client):
    a = await client.get("/analyze/point", params=POINT | {"buffer_m": 251})
    b = await client.get("/analyze/point", params=POINT | {"buffer_m": 251})
    assert a.status_code == b.status_code == 200
    assert b.headers["x-cache"] == "HIT"
    r = a.json()
    assert len(r["categories"]) == 5 and 0 <= r["overall"]["score"] <= 100
    assert sum(r["provenance"].values()) == len(PARAMS)
    assert r["aoi"]["coverage_pct"] == 100
    assert all(p["score"] is None for c in r["categories"] for p in c["params"] if p["provenance"] == "synthetic")
    assert any("Dharmambudhi" in ll["name"] for ll in r["features"]["lost_lakes"])
    assert r["aoi"]["buffer_m"] == 251 and r["aoi"]["cells"] > 5


async def test_analyze_polygon(client):
    poly = {"type": "Polygon", "coordinates": [[[77.615, 12.925], [77.64, 12.925], [77.64, 12.945], [77.615, 12.945], [77.615, 12.925]]]}
    r = await client.post("/analyze", json={"geometry": poly})
    assert r.status_code == 200
    body = r.json()
    assert 5 < body["aoi"]["area_km2"] < 7 and body["aoi"]["wards"]


@pytest.mark.parametrize("payload, code", [
    ({"geometry": {"type": "Point", "coordinates": [77.31, 12.71]}}, 422),  # outside Greater Bengaluru
    ({"geometry": {"type": "Polygon", "coordinates": [[[77.4, 12.75], [77.85, 12.75], [77.85, 13.2], [77.4, 13.2], [77.4, 12.75]]]}}, 422),
    ({"geometry": {"type": "LineString", "coordinates": [[77.5, 12.9], [77.6, 12.95]]}}, 422),  # wrong type
    ({"geometry": {"type": "Point", "coordinates": [77.59, 12.97]}, "buffer_m": 5}, 422),  # buffer too small
])
async def test_analyze_rejects(client, payload, code):
    assert (await client.post("/analyze", json=payload)).status_code == code


async def test_tiles_and_etag(client):
    r = await client.get("/tiles/grid/flood_sus/12/2930/1899.pbf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/vnd.mapbox-vector-tile" and len(r.content) > 1000
    r2 = await client.get("/tiles/grid/flood_sus/12/2930/1899.pbf", headers={"If-None-Match": r.headers["etag"]})
    assert r2.status_code == 304
    assert (await client.get("/tiles/grid/nope/12/2930/1899.pbf")).status_code == 404
    assert (await client.get("/tiles/features/building/10/732/474.pbf")).status_code == 204  # below min zoom
    assert (await client.get("/tiles/features/lake/12/2930/1899.pbf")).status_code == 200


async def test_dashboard_endpoints(client):
    for path in ("/stats/overview", "/stats/param/subsidence", "/stats/param/risk_flood", "/stats/wards",
                 "/stats/cache", "/datasets", "/layers", "/meta", "/labels", "/wards/search?q=bell"):
        assert (await client.get(path)).status_code == 200, path
    wards = (await client.get("/stats/wards")).json()
    assert len(wards) == 369


async def test_ingest_requires_key(client):
    r = await client.post("/ingest/grid", json={"param": "subsidence", "values": []})
    assert r.status_code == 401


async def test_ingest_grid_roundtrip(client):
    rows = await DB.pool.fetch("SELECT h3, subsidence FROM grid ORDER BY h3 LIMIT 3")
    prov = await DB.pool.fetchval("SELECT provenance FROM datasets WHERE key = 'insar'")
    before = (await client.get("/health")).json()["data_version"]
    body = {"param": "subsidence", "source_type": prov, "values": [{"h3": r["h3"], "value": r["subsidence"]} for r in rows]}
    r = await client.post("/ingest/grid", json=body, headers={"X-API-Key": settings.api_key})
    assert r.status_code == 200 and r.json()["updated"] == 3
    assert int(r.json()["data_version"]) > int(before)


async def test_concurrent_identical_requests(client):
    """50 simultaneous identical reports: all succeed and agree (single-flight + cache)."""
    q = {"lon": 77.6245, "lat": 12.9352, "buffer_m": 333}
    rs = await asyncio.gather(*(client.get("/analyze/point", params=q) for _ in range(50)))
    assert all(r.status_code == 200 for r in rs)
    assert len({r.json()["overall"]["score"] for r in rs}) == 1
