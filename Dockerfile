# Single-container image for Google Cloud Run: `gcloud run deploy sentinel --source .`
# The engine listens on 127.0.0.1 only (never public); the Next.js server is the only public port and its
# server-side proxy holds the API token, which is generated at container start and never sent to the browser.
FROM node:22-slim AS web
WORKDIR /app
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
COPY --from=web /usr/local/bin/node /usr/local/bin/node
WORKDIR /app
COPY engine/ /app/engine/
RUN pip install /app/engine
COPY data/samples/ /app/data/samples/
COPY eval/ /app/eval/
COPY --from=web /app/.next/standalone /app/web/
COPY --from=web /app/.next/static /app/web/.next/static
COPY --from=web /app/public /app/web/public
COPY deploy/cloudrun-start.sh /app/start.sh
# Cloud Run's filesystem is in memory: SQLite data lasts only as long as the instance (not persistent).
ENV SENTINEL_RUNBOOK_DIR=/app/data/samples/runbooks \
    SENTINEL_SAMPLES_DIR=/app/data/samples/logs \
    SENTINEL_SCENARIOS_DIR=/app/eval/scenarios \
    SENTINEL_DB_PATH=/tmp/sentinel.db \
    SENTINEL_ENV=production \
    SENTINEL_MODE=offline \
    SENTINEL_RATE_LIMIT_PER_MIN=120 \
    SENTINEL_READ_LIMIT_PER_MIN=600
RUN useradd --create-home --uid 10001 sentinel && chmod +x /app/start.sh
USER sentinel
EXPOSE 8080
CMD ["/app/start.sh"]
