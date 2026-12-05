"""SENTINEL AI REST API (FastAPI). OpenAPI docs at /docs."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from sentinel import ENGINE_VERSION
from sentinel.config import get_settings
from sentinel.pipeline.runbooks import parse_runbook
from sentinel.schema.export import report_schema
from sentinel.schema.report import IncidentReport
from sentinel.service import LOG_EXT, RUNBOOK_EXT, TriageService, decode, safe_name

app = FastAPI(
    title="SENTINEL AI",
    version=ENGINE_VERSION,
    description="Grounded, injection-resistant incident triage: logs + runbooks in, cited JSON incident reports out.",
)
_service: TriageService | None = None


def service() -> TriageService:
    global _service
    if _service is None:
        _service = TriageService()
    return _service


def configure(svc: TriageService) -> None:
    """Inject a service (tests)."""
    global _service
    _service = svc


app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins,
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["*"])

_hits: dict[str, deque] = defaultdict(deque)


def guard(request: Request, x_api_key: Annotated[str | None, Header()] = None) -> None:
    svc = service()
    token = svc.settings.api_token
    if token and x_api_key != token:
        raise HTTPException(401, "invalid or missing X-API-Key")
    ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    q = _hits[ip]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= svc.settings.rate_limit_per_min:
        raise HTTPException(429, "rate limit exceeded, retry in a minute")
    q.append(now)


async def _read_uploads(files: list[UploadFile], allowed: set[str], svc: TriageService) -> dict[str, str]:
    if len(files) > svc.settings.max_files:
        raise HTTPException(413, f"too many files (max {svc.settings.max_files})")
    out: dict[str, str] = {}
    total = 0
    for f in files:
        data = await f.read(svc.settings.max_upload_bytes + 1)
        total += len(data)
        if total > svc.settings.max_upload_bytes:
            raise HTTPException(413, "upload too large")
        try:
            name = safe_name(f.filename or "upload", allowed)
            out[name] = decode(data)
        except ValueError as exc:
            raise HTTPException(415, str(exc)) from exc
    return out


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str
    llm_available: bool
    model: str
    default_mode: str
    bundled_runbooks: int
    uploaded_runbooks: int


class JsonTriageRequest(BaseModel):
    logs: dict[str, str] = Field(description="Mapping of log file name to log text")
    mode: Literal["auto", "offline"] = "auto"


@app.get("/api/v1/health", response_model=HealthResponse, tags=["meta"])
def health():
    svc = service()
    return {"status": "ok", "version": ENGINE_VERSION, "llm_available": svc.reasoner.available,
            "model": svc.reasoner.model, "default_mode": svc.settings.mode,
            "bundled_runbooks": len(svc.bundled), "uploaded_runbooks": len(svc.store.list_runbooks())}


@app.get("/api/v1/schema", tags=["meta"], summary="JSON Schema of IncidentReport v1")
def schema():
    return report_schema()


@app.post("/api/v1/triage", response_model=IncidentReport, tags=["triage"], dependencies=[Depends(guard)],
          summary="Triage uploaded log files (multipart)")
async def triage(logs: Annotated[list[UploadFile], File(description="Log files")],
                 runbooks: Annotated[list[UploadFile] | None, File(description="Optional extra Markdown runbooks "
                                                                              "(treated as untrusted)")] = None,
                 mode: Annotated[Literal["auto", "offline"], Form()] = "auto"):
    svc = service()
    log_texts = await _read_uploads(logs, LOG_EXT, svc)
    rb_texts = await _read_uploads(runbooks or [], RUNBOOK_EXT, svc)
    uploaded = [parse_runbook(n, t, trust="uploaded") for n, t in rb_texts.items()]
    try:
        return svc.triage(log_texts, uploaded, mode)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/v1/triage/json", response_model=IncidentReport, tags=["triage"], dependencies=[Depends(guard)],
          summary="Triage logs sent as JSON")
def triage_json(body: JsonTriageRequest):
    svc = service()
    logs = {}
    for name, text in body.logs.items():
        try:
            logs[safe_name(name, LOG_EXT)] = text
        except ValueError as exc:
            raise HTTPException(415, str(exc)) from exc
    if sum(len(t) for t in logs.values()) > svc.settings.max_upload_bytes:
        raise HTTPException(413, "upload too large")
    try:
        return svc.triage(logs, [], body.mode, source="json")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/v1/samples", tags=["samples"])
def samples():
    return service().samples()


@app.post("/api/v1/samples/{sample_id}/triage", response_model=IncidentReport, tags=["samples"],
          dependencies=[Depends(guard)])
def triage_sample(sample_id: str, mode: Literal["auto", "offline"] = "auto"):
    try:
        return service().triage_sample(sample_id, mode)
    except KeyError as exc:
        raise HTTPException(404, "sample not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/v1/reports", tags=["reports"])
def reports(limit: int = 50):
    return service().store.list_reports(min(max(limit, 1), 200))


@app.get("/api/v1/reports/{report_id}", response_model=IncidentReport, tags=["reports"])
def report(report_id: str):
    found = service().store.get_report(report_id)
    if not found:
        raise HTTPException(404, "report not found")
    return found[0]


@app.get("/api/v1/reports/{report_id}/sources", tags=["reports"],
         summary="Full text of every log line and runbook section referenced by a report")
def report_sources(report_id: str):
    found = service().store.get_report(report_id)
    if not found:
        raise HTTPException(404, "report not found")
    return found[1]


@app.get("/api/v1/runbooks", tags=["runbooks"])
def runbooks():
    svc = service()
    out = []
    for rb in svc.bundled + svc.stored_runbooks():
        out.append({"id": rb.id, "title": rb.title, "doc": rb.doc, "tags": rb.tags, "trust": rb.trust,
                    "severity": rb.severity, "sections": [c.heading for c in rb.chunks],
                    "commands": sum(len(c.commands) for c in rb.chunks),
                    "flagged_sections": [c.id for c in rb.chunks if c.injection]})
    return out


@app.get("/api/v1/runbooks/{runbook_id}", tags=["runbooks"])
def runbook(runbook_id: str):
    svc = service()
    for rb in svc.bundled + svc.stored_runbooks():
        if rb.id == runbook_id:
            return {"id": rb.id, "title": rb.title, "doc": rb.doc, "trust": rb.trust, "tags": rb.tags,
                    "chunks": [{"id": c.id, "section_path": c.section_path, "line_start": c.line_start,
                                "line_end": c.line_end, "text": c.text, "flagged": c.injection,
                                "commands": [{"id": x.id, "text": x.text} for x in c.commands]}
                               for c in rb.chunks]}
    raise HTTPException(404, "runbook not found")


@app.post("/api/v1/runbooks", tags=["runbooks"], dependencies=[Depends(guard)],
          summary="Upload Markdown runbooks (stored as untrusted)")
async def upload_runbooks(files: Annotated[list[UploadFile], File()]):
    svc = service()
    texts = await _read_uploads(files, RUNBOOK_EXT, svc)
    bundled_ids = {r.id for r in svc.bundled}
    out = []
    for name, text in texts.items():
        rb = parse_runbook(name, text, trust="uploaded")
        if rb.id in bundled_ids:
            raise HTTPException(409, f"runbook id '{rb.id}' collides with a bundled runbook")
        svc.store.save_runbook(rb.id, name, text)
        out.append({"id": rb.id, "title": rb.title, "sections": len(rb.chunks),
                    "flagged_sections": [c.id for c in rb.chunks if c.injection]})
    return out


@app.delete("/api/v1/runbooks/{runbook_id}", tags=["runbooks"], dependencies=[Depends(guard)])
def delete_runbook(runbook_id: str):
    if not service().store.delete_runbook(runbook_id):
        raise HTTPException(404, "uploaded runbook not found (bundled runbooks cannot be deleted)")
    return {"deleted": runbook_id}
