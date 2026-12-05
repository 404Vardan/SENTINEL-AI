"""SQLite persistence (single local file, no external database).

Data is scoped to an *owner* (an opaque anonymous session id minted by the web tier, or "public" when
there is none, e.g. the CLI). Listing and mutation only ever see the caller's own rows. Reading a single
report by its 128-bit id stays open to anyone who holds the id (a capability URL), which is what makes
report links shareable without making reports enumerable.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

PUBLIC_OWNER = "public"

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

# Owner-scoped runbooks: the same runbook id can exist for different owners without overwriting each other.
RUNBOOKS_V2 = """
CREATE TABLE IF NOT EXISTS runbooks_v2 (
  owner TEXT NOT NULL, runbook_id TEXT NOT NULL, filename TEXT NOT NULL, created_at TEXT NOT NULL,
  content TEXT NOT NULL, PRIMARY KEY (owner, runbook_id)
);
"""


# Incident memory (fingerprints + human feedback), scoped per owner like everything else.
MEMORY = """
CREATE TABLE IF NOT EXISTS incident_memory (
  owner TEXT NOT NULL, report_id TEXT NOT NULL, created_at TEXT NOT NULL, title TEXT NOT NULL,
  services_json TEXT NOT NULL, cause_service TEXT, cause_category TEXT, terms_json TEXT NOT NULL,
  feedback TEXT, feedback_cause_service TEXT, resolution TEXT, feedback_at TEXT,
  PRIMARY KEY (owner, report_id)
);
CREATE INDEX IF NOT EXISTS idx_memory_owner ON incident_memory(owner, created_at);
"""
MEMORY_COLS = ["report_id", "created_at", "title", "services", "cause_service", "cause_category", "terms",
               "feedback", "feedback_cause_service", "resolution", "feedback_at"]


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
        self._migrate()
        self._db.commit()

    def _migrate(self) -> None:
        cols = {r[1] for r in self._db.execute("PRAGMA table_info(reports)")}
        if "owner" not in cols:
            self._db.execute(f"ALTER TABLE reports ADD COLUMN owner TEXT NOT NULL DEFAULT '{PUBLIC_OWNER}'")
        self._db.execute("CREATE INDEX IF NOT EXISTS idx_reports_owner ON reports(owner, created_at)")
        self._db.executescript(RUNBOOKS_V2)
        # one-time copy of pre-ownership runbooks into the public owner
        self._db.execute(
            "INSERT OR IGNORE INTO runbooks_v2 SELECT ?, runbook_id, filename, created_at, content FROM runbooks",
            (PUBLIC_OWNER,))
        self._db.executescript(MEMORY)

    # LLM cache (duck-typed interface used by TriageEngine)
    def get(self, key: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT response FROM llm_cache WHERE cache_key=?", (key,)).fetchone()
        return row[0] if row else None

    def set(self, key: str, value: str) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO llm_cache VALUES (?,?,?)", (key, _now(), value))
            self._db.commit()

    # ---------------------------------------------------------------- reports
    def save_report(self, report: dict, sources: dict, source: str, owner: str = PUBLIC_OWNER) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO reports "
                "(report_id, created_at, title, severity, mode, root_cause_status, source, report_json, "
                "sources_json, owner) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (report["report_id"], _now(), report["incident"]["title"], report["incident"]["severity"],
                 report["generation"]["mode"], report["root_cause"]["status"], source, json.dumps(report),
                 json.dumps(sources), owner))
            self._db.commit()

    def list_reports(self, limit: int = 50, owner: str = PUBLIC_OWNER) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT report_id, created_at, title, severity, mode, root_cause_status, source FROM reports "
                "WHERE owner=? ORDER BY created_at DESC, report_id LIMIT ?", (owner, limit)).fetchall()
        keys = ["report_id", "created_at", "title", "severity", "mode", "root_cause_status", "source"]
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def get_report(self, report_id: str) -> tuple[dict, dict] | None:
        with self._lock:
            row = self._db.execute("SELECT report_json, sources_json FROM reports WHERE report_id=?",
                                   (report_id,)).fetchone()
        return (json.loads(row[0]), json.loads(row[1])) if row else None

    def delete_report(self, report_id: str, owner: str = PUBLIC_OWNER) -> bool:
        """Delete a report and its stored source text; only the session that created it may do so."""
        with self._lock:
            cur = self._db.execute("DELETE FROM reports WHERE report_id=? AND owner=?", (report_id, owner))
            self._db.execute("DELETE FROM incident_memory WHERE report_id=? AND owner=?", (report_id, owner))
            self._db.commit()
        return cur.rowcount > 0

    def count_llm_reports_today(self, owner: str | None = None) -> int:
        """LLM-assisted reports created since 00:00 UTC (the spend proxy used by the daily caps)."""
        day = datetime.now(UTC).strftime("%Y-%m-%d")
        q = "SELECT COUNT(*) FROM reports WHERE mode='llm_assisted' AND created_at >= ?"
        args: list = [day]
        if owner is not None:
            q += " AND owner=?"
            args.append(owner)
        with self._lock:
            return self._db.execute(q, args).fetchone()[0]

    # --------------------------------------------------------------- runbooks
    def save_runbook(self, runbook_id: str, filename: str, content: str, owner: str = PUBLIC_OWNER) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO runbooks_v2 VALUES (?,?,?,?,?)",
                             (owner, runbook_id, filename, _now(), content))
            self._db.commit()

    def list_runbooks(self, owner: str = PUBLIC_OWNER) -> list[tuple[str, str, str]]:
        with self._lock:
            return self._db.execute(
                "SELECT runbook_id, filename, content FROM runbooks_v2 WHERE owner=? ORDER BY runbook_id",
                (owner,)).fetchall()

    def count_runbooks(self, owner: str = PUBLIC_OWNER) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM runbooks_v2 WHERE owner=?", (owner,)).fetchone()[0]

    def has_runbook(self, runbook_id: str, owner: str = PUBLIC_OWNER) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM runbooks_v2 WHERE owner=? AND runbook_id=?",
                                    (owner, runbook_id)).fetchone() is not None

    def delete_runbook(self, runbook_id: str, owner: str = PUBLIC_OWNER) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM runbooks_v2 WHERE owner=? AND runbook_id=?", (owner, runbook_id))
            self._db.commit()
        return cur.rowcount > 0

    # ---------------------------------------------------------- incident memory
    def save_fingerprint(self, fp: dict, owner: str = PUBLIC_OWNER) -> None:
        """Insert or refresh a fingerprint; feedback already recorded for the same report is kept."""
        with self._lock:
            self._db.execute(
                "INSERT INTO incident_memory (owner, report_id, created_at, title, services_json, cause_service, "
                "cause_category, terms_json) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(owner, report_id) DO UPDATE SET "
                "title=excluded.title, services_json=excluded.services_json, cause_service=excluded.cause_service, "
                "cause_category=excluded.cause_category, terms_json=excluded.terms_json",
                (owner, fp["report_id"], _now(), fp["title"], json.dumps(fp["services"]), fp["cause_service"],
                 fp["cause_category"], json.dumps(fp["terms"])))
            self._db.commit()

    _MEMORY_SELECT = ("SELECT report_id, created_at, title, services_json, cause_service, cause_category, "
                      "terms_json, feedback, feedback_cause_service, resolution, feedback_at FROM incident_memory ")

    @staticmethod
    def _memory_dicts(rows: list) -> list[dict]:
        out = []
        for r in rows:
            d = dict(zip(MEMORY_COLS, r, strict=True))
            d["services"], d["terms"] = json.loads(d["services"]), json.loads(d["terms"])
            out.append(d)
        return out

    def get_fingerprint(self, report_id: str, owner: str = PUBLIC_OWNER) -> dict | None:
        with self._lock:
            rows = self._db.execute(self._MEMORY_SELECT + "WHERE owner=? AND report_id=?",
                                    (owner, report_id)).fetchall()
        found = self._memory_dicts(rows)
        return found[0] if found else None

    def list_fingerprints(self, owner: str = PUBLIC_OWNER, limit: int = 500) -> list[dict]:
        with self._lock:
            rows = self._db.execute(self._MEMORY_SELECT + "WHERE owner=? ORDER BY created_at DESC, report_id LIMIT ?",
                                    (owner, limit)).fetchall()
        return self._memory_dicts(rows)

    def set_feedback(self, report_id: str, verdict: str, cause_service: str | None, resolution: str | None,
                     owner: str = PUBLIC_OWNER) -> bool:
        with self._lock:
            cur = self._db.execute(
                "UPDATE incident_memory SET feedback=?, feedback_cause_service=?, resolution=?, feedback_at=? "
                "WHERE owner=? AND report_id=?", (verdict, cause_service, resolution, _now(), owner, report_id))
            self._db.commit()
        return cur.rowcount > 0

    # -------------------------------------------------------------- retention
    def prune(self, max_reports: int, retention_days: int) -> dict[str, int]:
        """Bound disk growth: drop expired rows, then keep only the newest `max_reports` reports."""
        cutoff = (datetime.now(UTC) - timedelta(days=retention_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._lock:
            old_reports = self._db.execute("DELETE FROM reports WHERE created_at < ?", (cutoff,)).rowcount
            old_cache = self._db.execute("DELETE FROM llm_cache WHERE created_at < ?", (cutoff,)).rowcount
            old_rb = self._db.execute("DELETE FROM runbooks_v2 WHERE created_at < ?", (cutoff,)).rowcount
            old_mem = self._db.execute("DELETE FROM incident_memory WHERE created_at < ?", (cutoff,)).rowcount
            over = self._db.execute(
                "DELETE FROM reports WHERE report_id IN (SELECT report_id FROM reports "
                "ORDER BY created_at DESC, report_id LIMIT -1 OFFSET ?)", (max_reports,)).rowcount
            self._db.commit()
        return {"reports": old_reports + over, "llm_cache": old_cache, "runbooks": old_rb, "memory": old_mem}
