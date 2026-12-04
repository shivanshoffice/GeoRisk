"""Demo satellite request contract against populated Bengaluru data."""
import asyncio
from datetime import date, timedelta
from uuid import uuid4

import httpx
import pytest

from app.core import DB, Cache, settings
from app.main import app

pytestmark = pytest.mark.anyio
POINT = {"type": "Point", "coordinates": [77.5725, 12.9772]}


@pytest.fixture(scope="module")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="module")
async def client():
    await DB.open()
    await Cache.open()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1") as c:
        yield c
    await Cache.close()
    await DB.close()


def request_payload(**changes):
    return {"geometry": POINT, "buffer_m": 250, "mode": "latest", "request_key": str(uuid4())} | changes


async def test_latest_request_is_recorded_once_and_never_dispatched(client):
    body = request_payload()
    first = await client.post("/satellite-requests", json=body)
    assert first.status_code == 200, first.text
    data = first.json()
    assert data["mode"] == "latest" and data["status"] == "recorded"
    assert data["id"] and data["requested_at"]
    assert "target_url" not in data
    again = await client.post("/satellite-requests", json=body)
    assert again.status_code == 200 and again.json()["id"] == data["id"]
    row = await DB.pool.fetchrow("SELECT target_url, status, count(*) OVER () AS n FROM satellite_requests WHERE request_key = $1", body["request_key"])
    assert row["target_url"] == settings.tara_base_url and row["status"] == "recorded"
    assert row["n"] == 1


async def test_archive_request_keeps_requested_range_and_resolutions(client):
    start = date.today() - timedelta(days=15)
    end = date.today() - timedelta(days=5)
    body = request_payload(mode="archive", start_date=start.isoformat(), end_date=end.isoformat())
    r = await client.post("/satellite-requests", json=body)
    assert r.status_code == 200, r.text
    row = await DB.pool.fetchrow("SELECT start_date, end_date, resolution_tiers FROM satellite_requests WHERE request_key = $1", body["request_key"])
    assert row["start_date"] == start and row["end_date"] == end
    assert row["resolution_tiers"] == ["mid", "high"]


async def test_request_can_select_high_resolution_only(client):
    body = request_payload(resolution_tiers=["high"])
    r = await client.post("/satellite-requests", json=body)
    assert r.status_code == 200, r.text
    assert await DB.pool.fetchval("SELECT resolution_tiers FROM satellite_requests WHERE request_key=$1", body["request_key"]) == ["high"]


@pytest.mark.parametrize("changes", [
    {"mode": "archive", "start_date": "2026-05-12", "end_date": "2026-05-11"},
    {"mode": "archive", "start_date": "2026-01-01", "end_date": "2027-01-01"},
    {"mode": "archive", "start_date": "2024-01-01", "end_date": "2025-01-03"},
    {"mode": "archive", "start_date": "2026-01-01"},
    {"start_date": "2026-01-01"},
    {"resolution_tiers": []},
])
async def test_invalid_request_dates_write_nothing(client, changes):
    body = request_payload(**changes)
    r = await client.post("/satellite-requests", json=body)
    assert r.status_code == 422
    assert await DB.pool.fetchval("SELECT count(*) FROM satellite_requests WHERE request_key = $1", body["request_key"]) == 0


@pytest.mark.parametrize("geometry", [
    {"type": "Point", "coordinates": [77.31, 12.71]},
    {"type": "Polygon", "coordinates": [[[77.4, 12.75], [77.85, 12.75], [77.85, 13.2], [77.4, 13.2], [77.4, 12.75]]]},
])
async def test_invalid_aoi_is_not_recorded(client, geometry):
    body = request_payload(geometry=geometry)
    assert (await client.post("/satellite-requests", json=body)).status_code == 422
    assert await DB.pool.fetchval("SELECT count(*) FROM satellite_requests WHERE request_key = $1", body["request_key"]) == 0


async def test_parallel_conflicting_payloads_do_not_reuse_one_request(client, monkeypatch):
    from app.routes import satellite

    arrived = 0
    both_ready = asyncio.Event()

    async def pause_after_lookup(geometry, buffer_m):
        nonlocal arrived
        arrived += 1
        if arrived == 2:
            both_ready.set()
        await asyncio.wait_for(both_ready.wait(), timeout=5)
        return {}, False

    monkeypatch.setattr(satellite, "analyze", pause_after_lookup)
    first = request_payload()
    second = first | {"buffer_m": 300}
    responses = await asyncio.gather(
        client.post("/satellite-requests", json=first),
        client.post("/satellite-requests", json=second),
    )
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert await DB.pool.fetchval("SELECT count(*) FROM satellite_requests WHERE request_key=$1", first["request_key"]) == 1


async def test_global_request_limit_blocks_new_rows(client, monkeypatch):
    from app.routes import satellite
    monkeypatch.setattr(satellite, "MAX_TOTAL_REQUESTS", await DB.pool.fetchval("SELECT count(*) FROM satellite_requests"))
    body = request_payload()
    r = await client.post("/satellite-requests", json=body)
    assert r.status_code == 429
    assert await DB.pool.fetchval("SELECT count(*) FROM satellite_requests WHERE request_key=$1", body["request_key"]) == 0
