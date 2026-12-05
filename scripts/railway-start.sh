#!/usr/bin/env bash
set -euo pipefail

: "${DATABASE_URL:?Set DATABASE_URL to the populated Bengaluru PostGIS database.}"
: "${API_KEY:?Set a private API_KEY for the ingestion endpoints.}"
if [[ "$API_KEY" == "change-me" ]]; then
    echo "Replace the default ingestion API key before starting the public Atlas." >&2
    exit 1
fi
if [[ ! "$PORT" =~ ^[1-9][0-9]{3,4}$ ]] || (( PORT < 1024 || PORT > 65535 )); then
    echo "PORT must be between 1024 and 65535." >&2
    exit 1
fi

if [[ -n "${DATABASE_CA_CERT:-}" ]]; then
    export PGSSLROOTCERT=/tmp/georisk-db-ca.pem
    (umask 077; printf '%s\n' "$DATABASE_CA_CERT" > "$PGSSLROOTCERT")
fi

envsubst '${PORT} ${ATLAS_TILE_CACHE_SIZE} ${ATLAS_API_UPSTREAM} ${ATLAS_CORRIDOR_UPSTREAM}' \
    < /opt/georisk/site.conf.template > /tmp/georisk-site.conf

children=()
stop_children() {
    kill "${children[@]}" 2>/dev/null || true
    wait "${children[@]}" 2>/dev/null || true
}
trap stop_children EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

redis-server --bind 127.0.0.1 --maxmemory 32mb --maxmemory-policy allkeys-lru --save "" --appendonly no &
children+=("$!")
(
    cd /opt/georisk/bengaluru
    exec python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --no-access-log
) &
children+=("$!")
(
    cd /opt/georisk/corridor
    exec python app.py --host 127.0.0.1 --port 8765
) &
children+=("$!")
nginx -c /opt/georisk/railway-nginx.conf -g 'daemon off;' &
children+=("$!")

wait -n "${children[@]}" || exit "$?"
echo "An Atlas service exited." >&2
exit 1
