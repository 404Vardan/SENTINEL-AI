# SENTINEL AI engine (FastAPI). Build context: repository root.
FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY engine/ /app/engine/
RUN pip install /app/engine

COPY data/samples/ /app/data/samples/
COPY eval/ /app/eval/

ENV SENTINEL_RUNBOOK_DIR=/app/data/samples/runbooks \
    SENTINEL_SAMPLES_DIR=/app/data/samples/logs \
    SENTINEL_SCENARIOS_DIR=/app/eval/scenarios \
    SENTINEL_DB_PATH=/data/sentinel.db \
    SENTINEL_MODE=auto

RUN useradd --create-home --uid 10001 sentinel && mkdir -p /data && chown sentinel /data
USER sentinel
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health')"

CMD ["uvicorn", "sentinel.api:app", "--host", "0.0.0.0", "--port", "8000"]
