"""Settings, database pool and cache shared by all routes."""
import asyncio
import hashlib
import logging
import time

import asyncpg
import orjson
from pydantic_settings import BaseSettings, SettingsConfigDict
from redis.asyncio import Redis
from common.schema import engagement_schema_sql

log = logging.getLogger("api")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql://geo:geo@db:5432/georisk"
    redis_url: str = "redis://redis:6379/0"
    api_key: str = "change-me"
    cache_ttl: int = 86_400
    pool_min: int = 2
    pool_max: int = 16
    max_aoi_km2: float = 1600.0
    statement_timeout_ms: int = 30_000
    tara_base_url: str = "https://tara.skyserve.ai"


settings = Settings()


class DB:
    pool: asyncpg.Pool | None = None

    @classmethod
    async def open(cls):
        async def init(conn):
            for t in ("json", "jsonb"):
                await conn.set_type_codec(t, encoder=lambda v: orjson.dumps(v).decode(), decoder=orjson.loads, schema="pg_catalog")

        cls.pool = await asyncpg.create_pool(
            settings.database_url, min_size=settings.pool_min, max_size=settings.pool_max, init=init,
            command_timeout=settings.statement_timeout_ms / 1000,
            server_settings={"statement_timeout": str(settings.statement_timeout_ms), "jit": "off"},
        )
        async with cls.pool.acquire() as conn:
            await conn.execute(engagement_schema_sql())

    @classmethod
    async def close(cls):
        if cls.pool:
            await cls.pool.close()


class Cache:
    """Redis cache keyed by data version, with per-process single-flight to stop stampedes.

    Every key is prefixed with the data version, so a reload or ingest invalidates
    everything at once without scanning keys. If Redis is down the API still works.
    """

    redis: Redis | None = None
    _locks: dict[str, asyncio.Lock] = {}
    _version: tuple[float, str] = (0.0, "0")

    @classmethod
    async def open(cls):
        try:
            cls.redis = Redis.from_url(settings.redis_url, socket_timeout=1, socket_connect_timeout=1)
            await cls.redis.ping()
        except Exception as e:
            log.warning("Redis unavailable, caching disabled: %s", e)
            cls.redis = None

    @classmethod
    async def close(cls):
        if cls.redis:
            await cls.redis.aclose()

    @classmethod
    async def version(cls) -> str:
        ts, v = cls._version
        if time.monotonic() - ts > 3:
            try:
                v = await DB.pool.fetchval("SELECT value FROM meta WHERE key = 'data_version'") or "0"
            except asyncpg.UndefinedTableError:
                v = "0"
            cls._version = (time.monotonic(), v)
        return v

    @classmethod
    def bump_local(cls):
        cls._version = (0.0, cls._version[1])

    @classmethod
    async def _incr(cls, name):
        if cls.redis:
            try:
                await cls.redis.incr(f"stats:{name}")
            except Exception:
                pass

    @classmethod
    async def get_or_set(cls, key: str, producer, ttl: int | None = None) -> tuple[bytes, bool]:
        """Returns (value_bytes, was_cached). producer() must return bytes."""
        full = f"v{await cls.version()}:{key}"
        if cls.redis:
            try:
                if (hit := await cls.redis.get(full)) is not None:
                    await cls._incr("hits")
                    return hit, True
            except Exception:
                pass
        lock = cls._locks.setdefault(full, asyncio.Lock())
        async with lock:
            if cls.redis:  # another coroutine may have filled it while we waited
                try:
                    if (hit := await cls.redis.get(full)) is not None:
                        await cls._incr("hits")
                        return hit, True
                except Exception:
                    pass
            value = await producer()
            await cls._incr("misses")
            if cls.redis:
                try:
                    await cls.redis.set(full, value, ex=ttl or settings.cache_ttl)
                except Exception:
                    pass
        cls._locks.pop(full, None)
        return value, False

    @classmethod
    async def stats(cls) -> dict:
        if not cls.redis:
            return {"enabled": False}
        hits, misses = (int(x or 0) for x in await cls.redis.mget("stats:hits", "stats:misses"))
        info = await cls.redis.info("memory")
        return {
            "enabled": True, "hits": hits, "misses": misses,
            "hit_rate": round(hits / (hits + misses), 3) if hits + misses else None,
            "keys": await cls.redis.dbsize(), "memory_mb": round(info.get("used_memory", 0) / 1e6, 1),
        }


def digest(obj) -> str:
    return hashlib.sha1(orjson.dumps(obj, option=orjson.OPT_SORT_KEYS)).hexdigest()[:16]
