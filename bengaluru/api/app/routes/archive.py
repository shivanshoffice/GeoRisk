"""Browser-scoped saved report snapshots, separate from satellite imagery."""
import hashlib
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, HTTPException

from common.catalog import DERIVATIONS

from ..analysis import analyze
from ..core import DB
from ..scoring import apply_parameter_weights
from ..schemas import SnapshotIn, SnapshotDetail, SnapshotSummary

router = APIRouter(tags=["Report archive"])
MAX_TOTAL_SNAPSHOTS = 10000
ArchiveToken = Annotated[str, Header(pattern=r"^[0-9a-f]{64}$", description="Random browser-owned 32-byte token, encoded as lowercase hex.")]


def owner_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def summary(row) -> dict:
    report = row["report"]
    return {
        "id": row["id"], "created_at": row["created_at"], "data_version": row["data_version"],
        "area_km2": report["aoi"]["area_km2"], "wards": report["aoi"]["wards"],
        "overall_score": report["overall"]["score"],
    }


@router.post("/report-snapshots", response_model=SnapshotSummary, summary="Save current AOI report for later comparison")
async def save_snapshot(body: SnapshotIn, x_archive_token: ArchiveToken):
    """Recompute server-side report, then store it. No satellite image is saved."""
    report, _ = await analyze(body.geometry.model_dump(), body.buffer_m)
    if report["data_version"] != body.expected_data_version:
        raise HTTPException(409, "Report data changed. Refresh the area report before saving.")
    report = apply_parameter_weights(report, body.parameter_weights)
    owner = owner_hash(x_archive_token)
    async with DB.pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(710002)")
            await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", owner)
            total = await conn.fetchval("SELECT count(*) FROM report_snapshots")
            if total >= MAX_TOTAL_SNAPSHOTS:
                raise HTTPException(429, "Report archive is full")
            count = await conn.fetchval("SELECT count(*) FROM report_snapshots WHERE owner_hash=$1", owner)
            if count >= 100:
                raise HTTPException(409, "Saved report limit reached for this browser")
            row = await conn.fetchrow(
                """INSERT INTO report_snapshots (id, owner_hash, report, geometry, buffer_m, data_version)
                   VALUES ($1,$2,$3,$4,$5,$6) RETURNING id, created_at, report, data_version""",
                uuid4(), owner, report, body.geometry.model_dump(), body.buffer_m, report["data_version"],
            )
    return summary(row)


@router.get("/report-snapshots", response_model=list[SnapshotSummary], summary="List reports saved by this browser")
async def list_snapshots(x_archive_token: ArchiveToken):
    rows = await DB.pool.fetch(
        "SELECT id, created_at, report, data_version FROM report_snapshots WHERE owner_hash=$1 ORDER BY created_at DESC LIMIT 100",
        owner_hash(x_archive_token),
    )
    return [summary(row) for row in rows]


@router.get("/report-snapshots/{snapshot_id}", response_model=SnapshotDetail, summary="Open a saved report")
async def get_snapshot(snapshot_id: UUID, x_archive_token: ArchiveToken):
    row = await DB.pool.fetchrow(
        "SELECT id, created_at, geometry, buffer_m, report FROM report_snapshots WHERE id=$1 AND owner_hash=$2",
        snapshot_id, owner_hash(x_archive_token),
    )
    if row is None:
        raise HTTPException(404, "Saved report not found")
    snapshot = dict(row)
    report = snapshot["report"]
    if report.get("model_version") == "bengaluru-1":
        for category in report["categories"]:
            for item in category["params"]:
                if item["provenance"] == "derived" and "derivation" not in item:
                    item["derivation"] = DERIVATIONS.get(item["key"])
    return snapshot
