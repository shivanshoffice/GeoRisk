# Deploy GeoRisk Atlas with Docker Compose

Use the same stack as the local Atlas from [`bengaluru/docker-compose.yml`](bengaluru/docker-compose.yml). One machine runs the web interface, Bengaluru API, Sinthan Pass service, Redis, and PostGIS. The first run initializes PostGIS and the ETL container loads Bengaluru data from the bundled inputs and reachable public sources. Sinthan Pass uses the data shipped in the repository.

## 1. Prepare the machine

Install Git and Docker with Compose. Use Docker Desktop with Linux containers on Windows or Docker Engine with the Compose plugin on an Ubuntu server. The PostGIS image and the full stack were tested on x86-64. Start with **4 vCPUs, 8 GB RAM, and 50 GB SSD** for the current dataset. On Docker Desktop, budget those resources for Docker's Linux environment. See the [hardware sizing and k6 results](HARDWARE.md). [Docker Desktop on Windows](https://docs.docker.com/desktop/setup/install/windows-install/) · [Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/).

```bash
git clone https://github.com/shivanshoffice/GeoRisk.git
cd GeoRisk/bengaluru
docker version
docker compose version
```

If you received a branch name with the handoff, add `--branch <branch-name>` after `git clone`. If GitHub prompts for credentials, use the account that has access to the repository. Run the remaining Docker commands from `GeoRisk/bengaluru`.

## 2. Configure the local stack

Copy the template once. On Linux or macOS:

```bash
umask 077
if [ ! -f .env ]; then
  cp .env.example .env
fi
chmod 600 .env
```

On Windows PowerShell:

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
```

Edit `bengaluru/.env` before the first start. Generate a different random hex value for each of `POSTGRES_PASSWORD` and `API_KEY`. A hex database password can go directly in the connection URL Compose builds. Keep the file private. The API key is used by ingestion clients via `X-API-Key`.

| Setting | Value for the standard setup |
| --- | --- |
| `WEB_PORT` | `8380`, the Atlas browser interface |
| `API_PORT` | `8381`, direct Bengaluru API and Swagger |
| `GEO_OFFLINE` | `0`, try reachable public data sources and use flagged fallbacks where needed |
| `USE_GPU` | `0` for CPU-only ETL, or keep the template's automatic setting |
| `WEB_CONCURRENCY` and `POOL_MAX` | Keep the template defaults of `4` and `16` for the setup tested here |

For a demo on a network that blocks source downloads, set `GEO_OFFLINE=1` before the first start. Docker still needs access to its build dependencies and base images on a clean host. ETL uses bundled inputs and flagged fallback data in this mode. [Bengaluru dataset provenance](bengaluru/README.md#data-and-modelling).

## 3. Build, start, and load data

```bash
docker compose config --quiet
docker compose up -d --build
docker compose logs -f etl
```

The site can start while the data is still loading. The size of downloaded inputs and the availability of public sources determine how long a first run takes. Wait for ETL to finish. Pressing Ctrl+C while following logs closes the log viewer and leaves the containers running. [Docker Compose startup reference](https://docs.docker.com/reference/cli/docker/compose/up/).

```bash
docker compose ps -a
docker compose run --rm etl status
```

Look for `etl` to exit with code 0 and `rules` to show `ok` in the dataset status. The status also marks which layers are real, derived, or synthetic.

## 4. Verify both regions

Open [Atlas](http://127.0.0.1:8380) and check the [health response](http://127.0.0.1:8380/api/v1/health). `db`, `redis`, and `ready` should all be `true`. Run a point and drawn-area assessment in **Greater Bengaluru**. Then switch to [Sinthan Pass](http://127.0.0.1:8380/?region=sinthan) and verify the sample NH-244 corridor shows ranked segments. [Swagger](http://127.0.0.1:8381/api/docs) is available on the API port.

If the website opens with `ready: false`, check ETL and API logs.

```bash
docker compose logs --tail=100 etl api db
```

An upstream download can delay the initial load. If the ETL logs have stopped progressing and you want to finish using local inputs, stop the running ETL job, then run the built-in offline retry. It retains successfully loaded real-source layers and uses bundled inputs or flagged fallback data for the remainder.

```bash
docker compose stop etl
docker compose run --rm --no-deps etl bootstrap --retry --offline
```

After the retry finishes, check the dataset status and health endpoint again. With `GEO_OFFLINE=0` and source access restored, you can retry unavailable sources later:

```bash
docker compose run --rm etl bootstrap --retry
```

## 5. Open it from another machine

The Compose file binds the web and API ports to loopback. On a remote Linux server, you can reach the app privately through SSH. Run this on your own computer and open [Atlas](http://127.0.0.1:8380).

```bash
ssh -N -L 8380:127.0.0.1:8380 user@server
```

For an HTTPS deployment, point your domain at the server and configure a host reverse proxy to forward it to `127.0.0.1:8380`. The web service routes both regions and the API. For example, use the following in a host-installed Caddy instance and allow the proxy's HTTP and HTTPS traffic. [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https).

```caddyfile
atlas.example.com {
    reverse_proxy 127.0.0.1:8380
}
```

Repeat the health and assessment checks at the HTTPS address. Browser basemaps and live weather use their respective external providers.

## 6. Stop or update

```bash
docker compose down
```

This stops the stack and keeps the named volumes. `pgdata` holds the database and saved records. `etldata` holds data used by the loader. Keep backups of any records you need to retain. The `--volumes` flag deletes both volumes. To restart or rebuild after an update, run `docker compose up -d --build` again. ETL detects an initialized database and skips its first-run load.