#!/usr/bin/env bash
# SENTINEL AI one-command startup.
#   ./start.sh            Docker Compose if available, otherwise local (Python 3.11+ and Node 20+)
#   ./start.sh --local    force local mode
#   ./start.sh --docker   force Docker mode
# Web UI: http://localhost:3000   API: http://localhost:8000/docs
set -euo pipefail
cd "$(dirname "$0")"

[ -f .env ] && { set -a; . ./.env; set +a; }
mode="${1:-auto}"

have_compose() { docker compose version >/dev/null 2>&1 && docker info >/dev/null 2>&1; }

if [ "$mode" = "--docker" ] || { [ "$mode" = "auto" ] && have_compose; }; then
  echo "==> Starting with Docker Compose (http://localhost:3000)"
  exec docker compose up --build
fi

echo "==> Docker not available: starting locally"
command -v python3 >/dev/null || { echo "python3 (3.11+) is required"; exit 1; }
command -v npm >/dev/null || { echo "Node.js 20+ and npm are required"; exit 1; }

if [ ! -d .venv ]; then python3 -m venv .venv; fi
. .venv/bin/activate
pip install -q -e "engine[dev]"

( cd web && { [ -d node_modules ] || npm ci --no-audit --no-fund; } && SENTINEL_API_URL=http://127.0.0.1:8000 npm run build )

uvicorn sentinel.api:app --host 127.0.0.1 --port 8000 &
API_PID=$!
( cd web && PORT=3000 npx next start -H 127.0.0.1 -p 3000 ) &
WEB_PID=$!
trap 'kill $API_PID $WEB_PID 2>/dev/null' EXIT INT TERM

echo "==> SENTINEL AI running: UI http://localhost:3000  API http://localhost:8000/docs  (Ctrl+C to stop)"
wait
