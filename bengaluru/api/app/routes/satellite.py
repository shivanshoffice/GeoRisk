"""Record demo EO requests. No provider request or satellite tasking occurs here."""
from uuid import uuid4

from fastapi import APIRouter, HTTPException

from ..analysis import analyze
from ..core import DB, settings
from ..schemas import SatelliteRequestIn, SatelliteRequestOut

router = APIRouter(tags=["Satellite requests"])
MAX_TOTAL_REQUESTS = 5000


def same_request(row, body: SatelliteRequestIn, geometry: dict) -> bool:
    return (row["geometry"] == geometry and row["buffer_m"] == body.buffer_m and
            row["mode"] == body.mode and row["start_date"] == body.start_date and
            row["end_date"] == body.end_date and row["resolution_tiers"] == body.resolution_tiers)


@router.post("/satellite-requests", response_model=SatelliteRequestOut, summary="Record a demo satellite data request")
async def request_satellite(body: SatelliteRequestIn):
    """Save AOI and request intent only. Tara is a configurable future target; no outbound call or email occurs."""
    geometry = body.geometry.model_dump()
    await analyze(geometry, body.buffer_m)
    async with DB.pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(710001)")
            existing = await conn.fetchrow(
                "SELECT id, requested_at, mode, status, geometry, buffer_m, start_date, end_date, resolution_tiers FROM satellite_requests WHERE request_key=$1",
                body.request_key,
            )
            if existing:
                if not same_request(existing, body, geometry):
                    raise HTTPException(409, "Idempotency key already used for another request")
                return dict(existing)
            count = await conn.fetchval("SELECT count(*) FROM satellite_requests")
            if count >= MAX_TOTAL_REQUESTS:
                raise HTTPException(429, "Satellite request intake is full")
            await conn.execute(
                """INSERT INTO satellite_requests
                   (id, request_key, geometry, buffer_m, mode, start_date, end_date, resolutions_m, resolution_tiers, target_url)
                   VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)""",
                uuid4(), body.request_key, geometry, body.buffer_m, body.mode,
                body.start_date, body.end_date,
                sorted({resolution for tier in body.resolution_tiers for resolution in ({"mid": (10, 20), "high": (1, 5)}[tier])}),
                body.resolution_tiers, settings.tara_base_url,
            )
            return dict(await conn.fetchrow(
                "SELECT id, requested_at, mode, status FROM satellite_requests WHERE request_key=$1", body.request_key
            ))
