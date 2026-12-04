"""Saved report snapshots remain separated by browser-held tokens."""
import secrets
from uuid import uuid4

import httpx
import pytest

from app.core import DB, Cache
from app.main import app
from common.catalog import PARAMS

pytestmark = pytest.mark.anyio
POINT = {"type": "Point", "coordinates": [77.5725, 12.9772]}


async def snapshot_payload(client, geometry=POINT):
    version = (await client.get("/health")).json()["data_version"]
    return {"geometry": geometry, "buffer_m": 250, "expected_data_version": version}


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


async def test_saved_report_reopens_with_original_provenance_and_version(client):
    token = secrets.token_hex(32)
    headers = {"X-Archive-Token": token}
    save = await client.post("/report-snapshots", json=await snapshot_payload(client), headers=headers)
    assert save.status_code == 200, save.text
    item = save.json()
    assert item["id"] and item["created_at"] and item["data_version"]
    listing = await client.get("/report-snapshots", headers=headers)
    assert listing.status_code == 200
    assert any(x["id"] == item["id"] for x in listing.json())
    opened = await client.get(f"/report-snapshots/{item['id']}", headers=headers)
    assert opened.status_code == 200
    report = opened.json()["report"]
    assert opened.json()["geometry"] == POINT and opened.json()["buffer_m"] == 250
    assert report["data_version"] == item["data_version"]
    assert sum(report["provenance"].values()) == len(PARAMS)
    assert report["aoi"]["cells"] > 0
    row = await DB.pool.fetchrow("SELECT owner_hash, report FROM report_snapshots WHERE id=$1", item["id"])
    assert row["owner_hash"] != token and len(row["owner_hash"]) == 64
    assert row["report"]["data_version"] == item["data_version"]


async def test_other_browser_cannot_list_or_open_snapshot(client):
    owner = {"X-Archive-Token": secrets.token_hex(32)}
    visitor = {"X-Archive-Token": secrets.token_hex(32)}
    save = await client.post("/report-snapshots", json=await snapshot_payload(client), headers=owner)
    assert save.status_code == 200
    snap_id = save.json()["id"]
    assert all(x["id"] != snap_id for x in (await client.get("/report-snapshots", headers=visitor)).json())
    assert (await client.get(f"/report-snapshots/{snap_id}", headers=visitor)).status_code == 404
    assert (await client.get(f"/report-snapshots/{uuid4()}", headers=owner)).status_code == 404


async def test_invalid_aoi_and_token_are_not_saved(client):
    token = secrets.token_hex(32)
    headers = {"X-Archive-Token": token}
    before = await DB.pool.fetchval("SELECT count(*) FROM report_snapshots")
    bad = await client.post("/report-snapshots", json=await snapshot_payload(client, {"type": "Point", "coordinates": [77.31, 12.71]}), headers=headers)
    assert bad.status_code == 422
    assert (await client.post("/report-snapshots", json=await snapshot_payload(client), headers={"X-Archive-Token": "weak"})).status_code == 422
    assert await DB.pool.fetchval("SELECT count(*) FROM report_snapshots") == before


async def test_stale_displayed_report_is_not_saved(client):
    before = await DB.pool.fetchval("SELECT count(*) FROM report_snapshots")
    body = await snapshot_payload(client)
    body["expected_data_version"] = "stale-version"
    r = await client.post("/report-snapshots", json=body, headers={"X-Archive-Token": secrets.token_hex(32)})
    assert r.status_code == 409
    assert await DB.pool.fetchval("SELECT count(*) FROM report_snapshots") == before


async def test_global_archive_limit_blocks_new_rows(client, monkeypatch):
    from app.routes import archive
    monkeypatch.setattr(archive, "MAX_TOTAL_SNAPSHOTS", await DB.pool.fetchval("SELECT count(*) FROM report_snapshots"))
    r = await client.post("/report-snapshots", json=await snapshot_payload(client), headers={"X-Archive-Token": secrets.token_hex(32)})
    assert r.status_code == 429
