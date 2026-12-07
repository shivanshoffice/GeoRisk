# GeoRisk Atlas hardware sizing and k6 results

## Single-machine sizing

| Workload | CPU | RAM | Persistent SSD | GPU |
| --- | ---: | ---: | ---: | --- |
| Current Bengaluru and Sinthan dataset, ordinary interactive use | 4 modern x86-64 vCPUs | 8 GB | 50 GB | None |
| Frequent data reloads, larger datasets, or heavy batch work on the same host | 8 modern x86-64 vCPUs | 16 GB | 100 GB or more, based on the datasets | None for serving |

These are starting configurations for the [local Docker Compose stack](DEPLOYMENT.md). The second tier is a planning estimate. Verify the expected traffic and import workloads on the chosen server. Use an SSD for the PostgreSQL volume and keep recovery backups off the machine.

## Fresh Compose load

The test started `bengaluru/docker-compose.yml` with new `pgdata` and `etldata` volumes, network data access enabled, and CPU-only ETL. Compose built the web, FastAPI, Sinthan, and ETL images, then started the stack with PostGIS and Redis. The online ETL was stopped after about seven minutes when the rainfall source was still pending. The built-in offline retry completed in 1 minute 46 seconds and preserved the successful real-source imports. Bengaluru health showed `db`, `redis`, and `ready` as true. On the first boot, the API restarted once after PostgreSQL reported a duplicate type during startup. Compose recovered automatically, and all four k6 stages ran without another API restart.

The initialized database used PostgreSQL 16.4 and PostGIS 3.4.3. It contained 369 wards, 47,113 grid cells, and 1,420,193 features. The ETL retained eight real-source datasets, produced four derived datasets, and used six flagged fallback datasets. PostgreSQL reported about 696 MiB for the database and indexes, plus separate write-ahead logs. The ETL volume used about 272 MiB.

The 50 GB starting volume reserves room for Linux, Docker images and builds, the PostgreSQL volume and write-ahead logs, cached ETL inputs, nginx's tile cache (configured up to about 2 GB), and free space for growth and temporary work. Increase the disk if you keep backups locally, run frequent imports, or add regions.

## k6 load test

After ETL finished, the five serving containers shared four logical CPUs of an AMD Ryzen 9 7940HS inside Docker Desktop's Linux VM, which had 7.4 GiB of RAM available in total. The stack used the standard Compose settings of four Bengaluru API workers and a pool limit of 16 per worker. Grafana k6 v2.4.0 ran on two different logical CPUs in the same VM and reached Atlas through the nginx web service on the Compose network.

One iteration sent one request. The mix was 45% map tiles, 25% buffered points, 15% polygons, 10% dashboards, and 5% Sinthan NH-244 sample assessments. Point buffers ranged from 150 to 500 m. Polygons ranged from about 0.1 to 1.2 km². The test varied Bengaluru geometries and reused a finite tile set and the same Sinthan geometry.

| Target req/s | Duration | Completed | HTTP errors | Dropped | Tile p95 | Point p95 | Polygon p95 | Dashboard p95 | Sinthan p95 | Result |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 5 | 30 s | 151 | 0.00% | 0 | 49.2 | 30.8 | 27.6 | 21.5 | 12.0 | Pass |
| 60 | 45 s | 2,700 | 0.00% | 0 | 0.71 | 27.8 | 25.6 | 2.52 | 12.9 | Pass |
| 120 | 45 s | 5,401 | 0.00% | 0 | 0.57 | 32.0 | 30.3 | 2.37 | 11.7 | Pass |
| 240 | 45 s | 10,801 | 0.00% | 0 | 1.41 | 483.3 | 448.3 | 7.16 | 19.0 | Pass |

Latencies are in milliseconds. Passing required under 1% HTTP errors, over 99% successful checks, zero dropped iterations, and p95 below 750 ms for tiles, 1,500 ms for dashboards, 2,000 ms for point reports, and 3,000 ms for polygons and Sinthan. These are initial test thresholds. [k6 thresholds](https://grafana.com/docs/k6/latest/using-k6/thresholds/).

| Target req/s | Peak sampled CPU across five serving containers | Peak sampled RAM across five serving containers | nginx tile cache hit rate |
| ---: | ---: | ---: | ---: |
| 5 | 0.83 cores | 1.23 GiB | 5.55% |
| 60 | 1.07 cores | 1.35 GiB | 96.79% |
| 120 | 1.46 cores | 1.46 GiB | 100.00% |
| 240 | 3.83 cores | 2.06 GiB | 100.00% |

CPU is expressed in logical core equivalents, where 1.0 represents one core fully busy over a sample. RAM is the peak combined Docker usage at a single sample. Docker's Linux usage excludes inactive file cache, so host sizing also needs space for the OS and cache. [Docker stats reference](https://docs.docker.com/reference/cli/docker/container/stats/).

240 requests/s was the highest passing stage. It ran for 45 seconds and completed 10,801 requests with 0.00% HTTP errors and 0 dropped iterations. Point and polygon p95 were 483.3 and 448.3 ms. The serving containers peaked at 3.83 logical cores and 2.06 GiB combined during that stage. nginx served 100.00% of tiles from the edge cache at that rate, and the point and polygon result caches each had a 0.00% hit rate in that stage. At 120 requests/s, point and polygon p95 were about 32 and 30 ms. At 240 requests/s, the CPU peak reached 3.83 of the four available cores and spatial report latency rose sharply. Treat 240 requests/s as a short stress result and use the lower rates when planning sustained headroom.

These short stages measure read-heavy interactive traffic. A moving map may send multiple requests per person. Validate public HTTPS, concurrent imports, larger AOIs, batch asset ranking, uncommon corridor alignments, and substantial write traffic separately if those make up a meaningful share of your usage.

## Reproduce on the target environment

After deploying and checking readiness, install k6 on a separate load generator. Start at 5 requests/s and work toward your expected peak. Repeat the intended sustained rate for at least 30 minutes, sampling container and host CPU, memory, swap, and disk latency. Track the web, API, corridor, Redis and PostGIS containers with `docker stats` while the test runs. [Install k6](https://grafana.com/docs/k6/latest/set-up/install-k6/) · [k6 arrival-rate execution](https://grafana.com/docs/k6/latest/using-k6/scenarios/executors/constant-arrival-rate/).

From the repository root on the load generator:

```bash
mkdir -p output/k6-atlas
set -o pipefail
for rate in 5 60 120 240; do
  k6 run -e BASE_URL=https://atlas-staging.example.com \
    -e RATE="$rate" -e RUN_SEED="$rate" -e DURATION=2m \
    scripts/k6-atlas.js | tee "output/k6-atlas/${rate}-k6.txt" || break
done
```

Use a staging URL that reaches the same web service as the users. If iterations are dropped, check load-generator CPU and VU capacity as well as server latency. The script accepts `PRE_VUS` and `MAX_VUS` overrides. [k6 dropped iterations](https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/dropped-iterations/).