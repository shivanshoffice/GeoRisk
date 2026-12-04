"""Weather outlook aggregates provider forecast without changing risk scores."""
from datetime import datetime, timedelta

import httpx
import pytest

from app.core import DB, Cache
from app.main import app

pytestmark = pytest.mark.anyio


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


def provider_payload():
    times = [(datetime(2026, 10, 29) + timedelta(hours=i)).isoformat(timespec="minutes") for i in range(72)]
    rain = [0.0] * 72
    rain[0], rain[23], rain[24] = 1.2, 2.3, 10.0
    gusts = [12.0] * 72
    gusts[71] = 65.0
    codes = [3] * 72
    codes[48] = 95
    clouds = [80] * 24 + [10] * 48
    return {"latitude": 12.97, "longitude": 77.59, "timezone": "Asia/Kolkata", "hourly": {
        "time": times, "precipitation": rain, "wind_gusts_10m": gusts, "weather_code": codes, "cloud_cover": clouds,
    }}


async def test_weather_uses_24h_rain_and_72h_storm_signal(client, monkeypatch):
    from app.routes import weather

    async def fixed(lon, lat):
        return provider_payload()

    monkeypatch.setattr(weather, "fetch_forecast", fixed)
    r = await client.get("/weather?lon=77.61234&lat=12.97123")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["rain_next_24h_mm"] == 3.5
    assert body["peak_gust_next_72h_kmh"] == 65.0
    assert body["thunderstorm_next_72h"] is True
    assert body["cloud_cover_next_24h_pct"] == 80
    assert body["source"] == "Open-Meteo" and body["fetched_at"]


async def test_sinthan_forecast_uses_selected_region(client, monkeypatch):
    from app.routes import weather

    async def fixed(lon, lat):
        assert (lon, lat) == (75.4978, 33.5826)
        return provider_payload()

    monkeypatch.setattr(weather, "fetch_forecast", fixed)
    assert (await client.get("/weather?region=sinthan&lon=75.4978&lat=33.5826")).status_code == 200
    assert (await client.get("/weather?lon=75.4978&lat=33.5826")).status_code == 422
    assert (await client.get("/weather?region=sinthan&lon=77.6&lat=12.97")).status_code == 422


async def test_weather_no_storm_and_bad_payload(client, monkeypatch):
    from app.routes import weather

    async def calm(lon, lat):
        payload = provider_payload()
        payload["hourly"]["weather_code"] = [3] * 72
        return payload

    monkeypatch.setattr(weather, "fetch_forecast", calm)
    r = await client.get("/weather?lon=77.61334&lat=12.97223")
    assert r.status_code == 200 and r.json()["thunderstorm_next_72h"] is False

    async def malformed(lon, lat):
        return {"hourly": {"time": [], "precipitation": []}}

    monkeypatch.setattr(weather, "fetch_forecast", malformed)
    assert (await client.get("/weather?lon=77.61434&lat=12.97323")).status_code == 503


async def test_weather_timeout_and_invalid_coordinates(client, monkeypatch):
    from app.routes import weather

    async def timeout(lon, lat):
        raise httpx.TimeoutException("provider slow")

    monkeypatch.setattr(weather, "fetch_forecast", timeout)
    assert (await client.get("/weather?lon=77.61534&lat=12.97423")).status_code == 503
    assert (await client.get("/weather?lon=0&lat=0")).status_code == 422
