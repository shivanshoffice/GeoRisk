"""Concurrent load test: random point reports (mostly cache misses), tiles and dashboard calls.

    python3 scripts/loadtest.py --base http://localhost:8000 --concurrency 64 --requests 800
"""
import argparse
import asyncio
import random
import statistics
import time
from collections import Counter

import httpx

W, S, E, N = 77.50, 12.88, 77.72, 13.06  # well inside BBMP


def pick(rng: random.Random):
    r = rng.random()
    if r < 0.6:  # fresh location -> real computation
        return "report", f"/api/v1/analyze/point?lon={rng.uniform(W, E):.5f}&lat={rng.uniform(S, N):.5f}&buffer_m={rng.choice([150, 250, 500])}"
    if r < 0.9:
        z = rng.choice([12, 13, 14])
        x0, y0 = {12: (2928, 1897), 13: (5858, 3796), 14: (11718, 7594)}[z]
        key = rng.choice(["risk_overall", "flood_sus", "subsidence", "lst", "lake_buffer_pct"])
        return "tile", f"/api/v1/tiles/grid/{key}/{z}/{x0 + rng.randrange(6)}/{y0 + rng.randrange(6)}.pbf"
    return "stats", rng.choice(["/api/v1/stats/overview", "/api/v1/parameters", "/api/v1/stats/wards"])


async def main(base: str, concurrency: int, total: int):
    rng = random.Random(7)
    jobs = [pick(rng) for _ in range(total)]
    lat: dict[str, list[float]] = {"report": [], "tile": [], "stats": []}
    codes, cache = Counter(), Counter()
    sem = asyncio.Semaphore(concurrency)
    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(base_url=base, timeout=60, limits=limits) as c:
        async def one(kind, url):
            async with sem:
                t = time.perf_counter()
                r = await c.get(url)
                lat[kind].append((time.perf_counter() - t) * 1000)
                codes[r.status_code] += 1
                cache[r.headers.get("x-cache", "-")] += 1

        t0 = time.perf_counter()
        await asyncio.gather(*(one(k, u) for k, u in jobs))
        wall = time.perf_counter() - t0

    print(f"{total} requests, concurrency {concurrency}: {wall:.1f}s  ->  {total / wall:.0f} req/s")
    print("status codes:", dict(codes), "| cache:", dict(cache))
    for kind, xs in lat.items():
        if xs:
            xs.sort()
            q = lambda p: xs[min(len(xs) - 1, int(p * len(xs)))]
            print(f"  {kind:<7} n={len(xs):<4} p50={q(.5):6.0f}ms  p95={q(.95):6.0f}ms  p99={q(.99):6.0f}ms  mean={statistics.mean(xs):6.0f}ms")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--base", default="http://localhost:8000")
    a.add_argument("--concurrency", type=int, default=64)
    a.add_argument("--requests", type=int, default=800)
    args = a.parse_args()
    asyncio.run(main(args.base, args.concurrency, args.requests))
