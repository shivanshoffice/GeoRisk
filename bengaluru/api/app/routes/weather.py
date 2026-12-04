"""Small live forecast summary for an AOI centroid; never part of risk scoring."""
from datetime import datetime, timezone
import math
from typing import Literal

import httpx
import orjson
from fastapi import APIRouter, HTTPException, Query

from ..core import Cache
from ..schemas import WeatherOut

router = APIRouter(tags=["Weather"])
REGIONS = {"bengaluru": (77.3, 12.7, 77.9, 13.3), "sinthan": (75.38, 33.50, 75.63, 33.67)}
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


async def fetch_forecast(lon: float, lat: float) -> dict:
    async with httpx.AsyncClient(timeout=6) as client:
        response = await client.get(FORECAST_URL, params={
            "longitude": lon, "latitude": lat,
            "hourly": "precipitation,wind_gusts_10m,weather_code,cloud_cover",
            "timezone": "Asia/Kolkata", "forecast_hours": 72,
            "wind_speed_unit": "kmh", "precipitation_unit": "mm",
        })
        response.raise_for_status()
        return response.json()


def summarize_forecast(payload: dict) -> dict:
    hourly = payload["hourly"]
    rain = hourly["precipitation"]
    gusts = hourly["wind_gusts_10m"]
    codes = hourly["weather_code"]
    clouds = hourly["cloud_cover"]
    times = hourly["time"]
    if any(len(values) < 72 for values in (times, rain, gusts, codes, clouds)):
        raise ValueError("Forecast has fewer than 72 hourly values")
    if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in (*rain[:72], *gusts[:72])):
        raise ValueError("Forecast contains invalid numeric values")
    if any(not isinstance(v, int) for v in codes[:72]):
        raise ValueError("Forecast contains invalid weather codes")
    if any(not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 <= v <= 100 for v in clouds[:24]):
        raise ValueError("Forecast contains invalid cloud cover")
    return {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "rain_next_24h_mm": round(sum(rain[:24]), 1),
        "peak_gust_next_72h_kmh": round(max(gusts[:72]), 1),
        "thunderstorm_next_72h": any(code in (95, 96, 99) for code in codes[:72]),
        "cloud_cover_next_24h_pct": round(sum(clouds[:24]) / 24),
        "source": "Open-Meteo",
    }


@router.get("/weather", response_model=WeatherOut, summary="Forecast outlook for a supported Atlas region")
async def weather(
    lon: float = Query(ge=-180, le=180),
    lat: float = Query(ge=-90, le=90),
    region: Literal['bengaluru', 'sinthan'] = 'bengaluru',
):
    """Forecast indicators, not official alerts. 503 means upstream data is unavailable."""
    west, south, east, north = REGIONS[region]
    if not (west <= lon <= east and south <= lat <= north):
        raise HTTPException(422, "Forecast coordinates are outside the selected Atlas region.")
    key = f"weather:v3:{region}:{lon:.3f}:{lat:.3f}"

    async def produce():
        try:
            return orjson.dumps(summarize_forecast(await fetch_forecast(lon, lat)))
        except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError) as exc:
            raise HTTPException(503, "Forecast unavailable") from exc

    raw, _ = await Cache.get_or_set(key, produce, ttl=900)
    return orjson.loads(raw)
