"""Runtime configuration from environment variables (all optional)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _path(env: str, default: Path) -> Path:
    v = os.environ.get(env)
    return Path(v) if v else default


@dataclass(frozen=True)
class Settings:
    runbook_dir: Path
    samples_dir: Path
    scenarios_dir: Path
    db_path: Path
    mode: str
    model: str
    api_token: str
    cors_origins: list[str]
    max_upload_bytes: int
    max_files: int
    rate_limit_per_min: int


def get_settings() -> Settings:
    return Settings(
        runbook_dir=_path("SENTINEL_RUNBOOK_DIR", REPO_ROOT / "data" / "samples" / "runbooks"),
        samples_dir=_path("SENTINEL_SAMPLES_DIR", REPO_ROOT / "data" / "samples" / "logs"),
        scenarios_dir=_path("SENTINEL_SCENARIOS_DIR", REPO_ROOT / "eval" / "scenarios"),
        db_path=_path("SENTINEL_DB_PATH", REPO_ROOT / "data" / "runtime" / "sentinel.db"),
        mode=os.environ.get("SENTINEL_MODE", "auto"),
        model=os.environ.get("SENTINEL_MODEL", "claude-opus-5-5"),
        api_token=os.environ.get("SENTINEL_API_TOKEN", ""),
        cors_origins=[o.strip() for o in os.environ.get(
            "SENTINEL_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()],
        max_upload_bytes=int(os.environ.get("SENTINEL_MAX_UPLOAD_MB", "20")) * 1024 * 1024,
        max_files=int(os.environ.get("SENTINEL_MAX_FILES", "20")),
        rate_limit_per_min=int(os.environ.get("SENTINEL_RATE_LIMIT_PER_MIN", "30")),
    )
