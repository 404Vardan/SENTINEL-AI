"""Runtime configuration from environment variables (all optional in development)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _path(env: str, default: Path) -> Path:
    v = os.environ.get(env)
    return Path(v) if v else default


def _flag(env: str, default: bool) -> bool:
    v = os.environ.get(env)
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _int(env: str, default: int) -> int:
    try:
        return int(os.environ.get(env, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    runbook_dir: Path
    samples_dir: Path
    scenarios_dir: Path
    db_path: Path
    mode: str
    analyzer: str  # "behavioral" (default: rules + learned baseline + ranking) or "rules" (v0.1 fallback)
    model: str
    api_token: str
    cors_origins: list[str]
    max_upload_bytes: int
    max_files: int
    rate_limit_per_min: int
    # --- hardening ---
    environment: str  # "development" (default) or "production" (fail-closed)
    enable_docs: bool  # /docs, /redoc, /openapi.json
    preauth_limit_per_min: int  # FAILED auth attempts per socket IP per minute before lockout (blunts token guessing)
    read_limit_per_min: int  # per-client limit for read endpoints
    llm_daily_cap: int  # max LLM-assisted triages per UTC day, whole instance (0 = LLM disabled)
    llm_owner_daily_cap: int  # max LLM-assisted triages per UTC day per session
    max_runbooks_per_owner: int
    max_reports: int  # retention: newest N reports are kept
    retention_days: int  # retention: reports and LLM cache older than this are deleted

    @property
    def production(self) -> bool:
        return self.environment == "production"


def get_settings() -> Settings:
    env = os.environ.get("SENTINEL_ENV", "development").strip().lower()
    production = env == "production"
    # In production the browser talks to the Next.js server (same origin), so no CORS origin is needed.
    default_cors = "" if production else "http://localhost:3000,http://127.0.0.1:3000"
    return Settings(
        runbook_dir=_path("SENTINEL_RUNBOOK_DIR", REPO_ROOT / "data" / "samples" / "runbooks"),
        samples_dir=_path("SENTINEL_SAMPLES_DIR", REPO_ROOT / "data" / "samples" / "logs"),
        scenarios_dir=_path("SENTINEL_SCENARIOS_DIR", REPO_ROOT / "eval" / "scenarios"),
        db_path=_path("SENTINEL_DB_PATH", REPO_ROOT / "data" / "runtime" / "sentinel.db"),
        mode=os.environ.get("SENTINEL_MODE", "auto"),
        analyzer=os.environ.get("SENTINEL_ANALYZER", "behavioral").strip().lower(),
        model=os.environ.get("SENTINEL_MODEL", "claude-opus-5-5"),
        api_token=os.environ.get("SENTINEL_API_TOKEN", ""),
        cors_origins=[o.strip() for o in os.environ.get("SENTINEL_CORS_ORIGINS", default_cors).split(",") if o.strip()],
        max_upload_bytes=_int("SENTINEL_MAX_UPLOAD_MB", 20) * 1024 * 1024,
        max_files=_int("SENTINEL_MAX_FILES", 20),
        rate_limit_per_min=_int("SENTINEL_RATE_LIMIT_PER_MIN", 30),
        environment=env,
        enable_docs=_flag("SENTINEL_ENABLE_DOCS", not production),
        preauth_limit_per_min=_int("SENTINEL_PREAUTH_LIMIT_PER_MIN", 10),
        read_limit_per_min=_int("SENTINEL_READ_LIMIT_PER_MIN", 120),
        llm_daily_cap=_int("SENTINEL_LLM_DAILY_CAP", 100),
        llm_owner_daily_cap=_int("SENTINEL_LLM_OWNER_DAILY_CAP", 10),
        max_runbooks_per_owner=_int("SENTINEL_MAX_RUNBOOKS_PER_OWNER", 10),
        max_reports=_int("SENTINEL_MAX_REPORTS", 2000),
        retention_days=_int("SENTINEL_RETENTION_DAYS", 30),
    )
