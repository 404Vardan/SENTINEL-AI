#!/bin/sh
# Starts the engine on localhost and the web tier on $PORT (Cloud Run). The token is per-container and server-side.
set -e
export SENTINEL_API_TOKEN="${SENTINEL_API_TOKEN:-$(python -c 'import secrets; print(secrets.token_hex(24))')}"
cd /app/engine && uvicorn sentinel.api:app --host 127.0.0.1 --port 8000 &
i=0
until python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health')" 2>/dev/null; do
  i=$((i + 1)); [ "$i" -gt 120 ] && echo "engine did not start" >&2 && exit 1; sleep 0.5
done
cd /app/web
export SENTINEL_API_URL=http://127.0.0.1:8000 HOSTNAME=0.0.0.0 PORT="${PORT:-8080}"
exec node server.js
