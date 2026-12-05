"""Application service shared by the REST API and the CLI."""

from __future__ import annotations

import re
from pathlib import Path

from sentinel.config import Settings, get_settings
from sentinel.engine import TriageEngine
from sentinel.memory import fingerprint, similar
from sentinel.pipeline.models import Runbook
from sentinel.pipeline.reason import Reasoner
from sentinel.pipeline.runbooks import load_runbook_dir, parse_runbook
from sentinel.pipeline.sanitize import clean, redact
from sentinel.schema.report import IncidentReport
from sentinel.store import PUBLIC_OWNER, Store

LOG_EXT = {".log", ".txt", ".jsonl", ".json", ".out"}
RUNBOOK_EXT = {".md", ".markdown"}


def safe_name(name: str, allowed: set[str]) -> str:
    base = Path(name or "upload").name
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base).lstrip(".") or "upload"
    if Path(base).suffix.lower() not in allowed:
        raise ValueError(f"file type not allowed: {base} (allowed: {', '.join(sorted(allowed))})")
    return base[:120]


def decode(data: bytes) -> str:
    if b"\x00" in data[:4096]:
        raise ValueError("binary files are not accepted")
    return data.decode("utf-8", errors="replace")


class TriageService:
    def __init__(self, settings: Settings | None = None, store: Store | None = None,
                 reasoner: Reasoner | None = None):
        self.settings = settings or get_settings()
        self.store = store or Store(self.settings.db_path)
        self.reasoner = reasoner if reasoner is not None else Reasoner(model=self.settings.model)
        self.bundled = load_runbook_dir(self.settings.runbook_dir, trust="bundled")

    def stored_runbooks(self, owner: str = PUBLIC_OWNER) -> list[Runbook]:
        """Uploaded runbooks belonging to `owner` only: one visitor's upload never reaches another's reports."""
        return [parse_runbook(fn, content, trust="uploaded") for _, fn, content in self.store.list_runbooks(owner)]

    def engine(self, owner: str = PUBLIC_OWNER) -> TriageEngine:
        return TriageEngine(self.bundled + self.stored_runbooks(owner), reasoner=self.reasoner, llm_cache=self.store,
                            analyzer=self.settings.analyzer)

    def llm_budget_reason(self, owner: str = PUBLIC_OWNER) -> str | None:
        """Why an LLM call must NOT be made right now (spend protection), or None if it may proceed."""
        s = self.settings
        if s.llm_daily_cap <= 0:
            return "LLM reasoning is disabled on this instance"
        if self.store.count_llm_reports_today() >= s.llm_daily_cap:
            return "the instance's daily LLM budget is used up"
        if self.store.count_llm_reports_today(owner) >= s.llm_owner_daily_cap:
            return "this session's daily LLM limit is used up"
        return None

    def triage(self, logs: dict[str, str], uploaded: list[Runbook] | None = None, mode: str | None = None,
               source: str = "upload", owner: str = PUBLIC_OWNER) -> IncidentReport:
        mode = mode or self.settings.mode
        if mode not in ("auto", "offline"):
            raise ValueError("mode must be 'auto' or 'offline'")
        if not logs:
            raise ValueError("at least one log file is required")
        capped: str | None = None
        if mode == "auto" and getattr(self.reasoner, "available", False):
            capped = self.llm_budget_reason(owner)
            if capped:
                mode = "offline"  # fall back to the deterministic engine instead of spending money
        engine = self.engine(owner)
        report = engine.run(logs, uploaded or [], mode=mode)
        if capped:
            report.generation.fallback_reason = f"{capped}; deterministic mode used"
            report.limitations = [x.replace("offline mode requested", capped) for x in report.limitations]
        data = report.model_dump(mode="json")
        self.store.save_report(data, self.sources(engine, logs, uploaded or [], data), source, owner)
        fp = fingerprint(data, logs)
        if fp:
            self.store.save_fingerprint(fp, owner)
        return report

    def similar_incidents(self, report_id: str, owner: str = PUBLIC_OWNER, k: int = 5) -> dict | None:
        """Past incidents of this session that resemble `report_id`, or None if that report is not in its memory."""
        query = self.store.get_fingerprint(report_id, owner)
        if query is None:
            return None
        past = self.store.list_fingerprints(owner)
        return {"report_id": report_id,
                "feedback": {k_: query[k_] for k_ in ("feedback", "feedback_cause_service", "resolution",
                                                      "feedback_at")},
                "ranked_cause": {"service": query["cause_service"], "category": query["cause_category"]},
                "items": similar(query, past, k),
                "method": "TF-IDF cosine of WARN+ template distributions (0.70) + shared services (0.15) + same "
                          "cause category (0.15); scoped to this session's incidents"}

    def record_feedback(self, report_id: str, verdict: str, cause_service: str | None, resolution: str | None,
                        owner: str = PUBLIC_OWNER) -> dict | None:
        if verdict == "different_cause" and not cause_service:
            raise ValueError("'different_cause' needs cause_service")
        if verdict != "different_cause" and cause_service:
            raise ValueError("cause_service is only accepted with 'different_cause'")
        if verdict == "rejected" and resolution:
            raise ValueError("a resolution is only accepted with 'confirmed' or 'different_cause'")
        if resolution:
            resolution = redact(clean(resolution))[0].strip() or None
        if not self.store.set_feedback(report_id, verdict, cause_service, resolution, owner):
            return None
        fp = self.store.get_fingerprint(report_id, owner) or {}
        return {"report_id": report_id, "feedback": verdict, "feedback_cause_service": cause_service,
                "resolution": resolution, "feedback_at": fp.get("feedback_at")}

    @staticmethod
    def sources(engine: TriageEngine, logs: dict[str, str], uploaded: list[Runbook], report: dict) -> dict:
        """Full text of every log line / runbook section the report references (for the evidence viewer)."""
        from sentinel.pipeline.parse import parse_logs

        ids = {ev["id"] for f in report["findings"] for ev in f["evidence"]}
        ids |= {c["id"] for s in report["remediation_checklist"] for c in s["citations"]}
        ids |= {c["id"] for c in report["citations"]} | {f["location"] for f in report["security"]["injection_flags"]}
        inv = report.get("investigation") or {}
        ids |= {ev["id"] for sp in inv.get("suspects", []) for ev in sp["evidence"]}
        ids |= {x for c in inv.get("clusters", []) for x in [c.get("first_event_id"), *c.get("sample_event_ids", [])] if x}
        ids |= {e["example_event_id"] for e in inv.get("edges", []) if e.get("example_event_id")}
        out: dict = {"logs": {}, "chunks": {}, "timeline": []}
        buckets: dict[str, dict[str, int]] = {}
        for e in parse_logs(logs)[0]:
            if e.ts:
                b = buckets.setdefault(e.ts[:16], {"total": 0, "warn": 0, "error": 0})
                b["total"] += 1
                if e.level == "WARN":
                    b["warn"] += 1
                elif e.level in ("ERROR", "CRITICAL"):
                    b["error"] += 1
            if e.id in ids:
                out["logs"][e.id] = {"text": e.raw, "ts": e.ts, "level": e.level, "service": e.service,
                                     "flagged": bool(e.injection)}
        out["timeline"] = [{"minute": m, **v} for m, v in sorted(buckets.items())][-720:]
        for rb in engine_runbooks(engine) + uploaded:
            for c in rb.chunks:
                if c.id in ids:
                    out["chunks"][c.id] = {"text": c.text, "section_path": c.section_path, "doc": c.doc,
                                           "line_start": c.line_start, "line_end": c.line_end, "trust": c.trust,
                                           "flagged": bool(c.injection)}
        return out

    def samples(self) -> list[dict]:
        out = []
        for d in sorted(p for p in self.settings.samples_dir.iterdir() if p.is_dir()) \
                if self.settings.samples_dir.exists() else []:
            exp = self.settings.scenarios_dir / d.name / "expected.json"
            desc = ""
            if exp.exists():
                import json
                desc = json.loads(exp.read_text())["description"]
            out.append({"id": d.name, "description": desc,
                        "log_files": sorted(f.name for f in d.iterdir() if f.is_file()),
                        "uploaded_runbooks": sorted(f.name for f in (d / "uploaded-runbooks").glob("*.md"))})
        return out

    def triage_sample(self, sample_id: str, mode: str | None = None, owner: str = PUBLIC_OWNER) -> IncidentReport:
        if not re.fullmatch(r"[a-z0-9_]+", sample_id):
            raise ValueError("invalid sample id")
        d = self.settings.samples_dir / sample_id
        if not d.is_dir():
            raise KeyError(sample_id)
        logs = {f.name: f.read_text() for f in sorted(d.iterdir()) if f.is_file()}
        uploaded = load_runbook_dir(d / "uploaded-runbooks", trust="uploaded")
        return self.triage(logs, uploaded, mode, source=f"sample:{sample_id}", owner=owner)


def engine_runbooks(engine: TriageEngine) -> list[Runbook]:
    return engine.bundled
