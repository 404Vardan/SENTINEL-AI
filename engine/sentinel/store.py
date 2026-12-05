"""SQLite persistence (single local file, no external database)."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
  report_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, title TEXT, severity TEXT, mode TEXT,
  root_cause_status TEXT, source TEXT, report_json TEXT NOT NULL, sources_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runbooks (
  runbook_id TEXT PRIMARY KEY, filename TEXT NOT NULL, created_at TEXT NOT NULL, content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS llm_cache (cache_key TEXT PRIMARY KEY, created_at TEXT NOT NULL, response TEXT NOT NULL);
"""


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.executescript(SCHEMA)
        self._db.commit()

    # LLM cache (duck-typed interface used by TriageEngine)
    def get(self, key: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT response FROM llm_cache WHERE cache_key=?", (key,)).fetchone()
        return row[0] if row else None

    def set(self, key: str, value: str) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO llm_cache VALUES (?,?,?)", (key, _now(), value))
            self._db.commit()

    def save_report(self, report: dict, sources: dict, source: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO reports VALUES (?,?,?,?,?,?,?,?,?)",
                (report["report_id"], _now(), report["incident"]["title"], report["incident"]["severity"],
                 report["generation"]["mode"], report["root_cause"]["status"], source, json.dumps(report),
                 json.dumps(sources)))
            self._db.commit()

    def list_reports(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT report_id, created_at, title, severity, mode, root_cause_status, source FROM reports "
                "ORDER BY created_at DESC, report_id LIMIT ?", (limit,)).fetchall()
        keys = ["report_id", "created_at", "title", "severity", "mode", "root_cause_status", "source"]
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def get_report(self, report_id: str) -> tuple[dict, dict] | None:
        with self._lock:
            row = self._db.execute("SELECT report_json, sources_json FROM reports WHERE report_id=?",
                                   (report_id,)).fetchone()
        return (json.loads(row[0]), json.loads(row[1])) if row else None

    def save_runbook(self, runbook_id: str, filename: str, content: str) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO runbooks VALUES (?,?,?,?)", (runbook_id, filename, _now(), content))
            self._db.commit()

    def list_runbooks(self) -> list[tuple[str, str, str]]:
        with self._lock:
            return self._db.execute("SELECT runbook_id, filename, content FROM runbooks ORDER BY runbook_id").fetchall()

    def delete_runbook(self, runbook_id: str) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM runbooks WHERE runbook_id=?", (runbook_id,))
            self._db.commit()
        return cur.rowcount > 0
