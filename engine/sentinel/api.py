"""SENTINEL AI REST API (FastAPI).

Security model (see SECURITY.md):
  * Every data endpoint requires ``X-API-Key`` when ``SENTINEL_API_TOKEN`` is set (reads included).
    ``SENTINEL_ENV=production`` refuses to start without a strong token.
  * The token is compared in constant time; failed attempts are counted per socket IP *before* the
    comparison, so token guessing is locked out.
  * Data is scoped to an anonymous session owner: reports and uploaded runbooks are listed, mutated and
    applied only for the session that created them. A single report stays readable by anyone who holds its
    128-bit id (shareable link) but cannot be enumerated.
  * Request bodies are size-capped before they are parsed; responses carry strict security headers; unexpected
    errors return a generic message plus a request id (no stack traces); docs are off in production.
"""

from __future__ import annotations

import hmac
import ipaddress
import json
import logging
import re
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import MutableHeaders

from sentinel import ENGINE_VERSION
from sentinel.config import get_settings
from sentinel.pipeline.risk import classify_risk, is_read_only
from sentinel.pipeline.runbooks import parse_runbook
from sentinel.pipeline.sanitize import clean, defang, redact, scan_injection
from sentinel.schema.export import report_schema
from sentinel.schema.report import IncidentReport, SimilarIncident
from sentinel.service import LOG_EXT, RUNBOOK_EXT, TriageService, decode, safe_name
from sentinel.store import PUBLIC_OWNER

log = logging.getLogger("sentinel.security")

MIN_TOKEN_LEN = 24
BODY_SLACK_BYTES = 1024 * 1024  # multipart framing overhead allowed on top of max_upload_bytes
RE_REPORT_ID = re.compile(r"[0-9a-f]{32}")
RE_RUNBOOK_ID = re.compile(r"[A-Za-z0-9._-]{1,120}")
RE_SESSION_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")

_boot = get_settings()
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


@asynccontextmanager
async def lifespan(_: FastAPI):
    svc = service()
    s = svc.settings
    if s.production:
        if not s.api_token:
            raise RuntimeError("SENTINEL_ENV=production requires SENTINEL_API_TOKEN: refusing to start an open API")
        if len(s.api_token) < MIN_TOKEN_LEN:
            raise RuntimeError(f"SENTINEL_API_TOKEN must be at least {MIN_TOKEN_LEN} characters")
    elif not s.api_token:
        log.warning("SENTINEL_API_TOKEN is not set: the API is OPEN (fine for local development only)")
    removed = svc.store.prune(s.max_reports, s.retention_days)
    if any(removed.values()):
        log.info("retention: removed %s", removed)
    yield


app = FastAPI(
    title="SENTINEL AI",
    version=ENGINE_VERSION,
    description="Grounded, injection-resistant incident triage: logs + runbooks in, cited JSON incident reports out.",
    lifespan=lifespan,
    docs_url="/docs" if _boot.enable_docs else None,
    redoc_url="/redoc" if _boot.enable_docs else None,
    openapi_url="/openapi.json" if _boot.enable_docs else None,
)


# ------------------------------------------------------------------ middleware (pure ASGI)
async def _reply(send, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


class _TooLarge(Exception):
    pass


class BodyLimitMiddleware:
    """Reject oversized request bodies *before* they are parsed (declared length and streamed length)."""

    def __init__(self, app, limit: Callable[[], int]):
        self.app = app
        self.limit = limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = self.limit()
        declared = dict(scope["headers"]).get(b"content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            return await _reply(send, 413, "request body too large")
        received = 0
        exceeded = False
        started = False

        async def limited_receive():
            nonlocal received, exceeded
            msg = await receive()
            if msg["type"] == "http.request":
                received += len(msg.get("body", b""))
                if received > limit:
                    exceeded = True  # the framework may swallow the exception below: remember it
                    raise _TooLarge
            return msg

        async def tracking_send(msg):
            nonlocal started
            if exceeded:  # whatever the app answered (e.g. a generic 400), the truthful answer is 413
                if msg["type"] == "http.response.start" and not started:
                    started = True
                    await _reply(send, 413, "request body too large")
                return
            if msg["type"] == "http.response.start":
                started = True
            await send(msg)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _TooLarge:
            if not started:
                await _reply(send, 413, "request body too large")


class SecurityHeadersMiddleware:
    """Strict defaults on every response; JSON API responses are never cacheable and cannot be framed/scripted."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        is_api = scope["path"].startswith("/api/")
        rid = uuid.uuid4().hex

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                h = MutableHeaders(scope=message)
                h["X-Content-Type-Options"] = "nosniff"
                h["X-Frame-Options"] = "DENY"
                h["Referrer-Policy"] = "no-referrer"
                h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
                h["Cross-Origin-Resource-Policy"] = "same-origin"
                h["X-Request-ID"] = rid
                if is_api:
                    h["Cache-Control"] = "no-store"
                    h["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
            await send(message)

        await self.app(scope, receive, send_with_headers)


if _boot.cors_origins:  # same-origin deployments (the Next.js proxy) need no CORS at all
    app.add_middleware(CORSMiddleware, allow_origins=_boot.cors_origins, allow_methods=["GET", "POST", "DELETE"],
                       allow_headers=["Content-Type", "X-API-Key"])
app.add_middleware(BodyLimitMiddleware, limit=lambda: service().settings.max_upload_bytes + BODY_SLACK_BYTES)
app.add_middleware(SecurityHeadersMiddleware)  # added last = outermost: also covers 413s and CORS replies


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    rid = uuid.uuid4().hex
    log.exception("unhandled error request_id=%s path=%s", rid, request.url.path)
    return JSONResponse({"detail": "internal server error", "request_id": rid}, status_code=500)


# ------------------------------------------------------------------ rate limiting + auth
class RateLimiter:
    """Sliding-window limiter with bounded memory (expired keys are purged; hard cap on tracked keys)."""

    WINDOW = 60.0

    def __init__(self, max_keys: int = 20000):
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self.max_keys = max_keys

    def hit(self, key: str, limit: int) -> bool:
        """Record one event; False (and not recorded) if `key` already has `limit` events in the window."""
        now = time.monotonic()
        with self._lock:
            q = self._hits.get(key)
            if q is None:
                if len(self._hits) >= self.max_keys:
                    self._purge(now)
                q = self._hits[key] = deque()
            while q and now - q[0] > self.WINDOW:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def count(self, key: str) -> int:
        now = time.monotonic()
        with self._lock:
            q = self._hits.get(key)
            if not q:
                return 0
            while q and now - q[0] > self.WINDOW:
                q.popleft()
            return len(q)

    def _purge(self, now: float) -> None:
        for k in [k for k, q in self._hits.items() if not q or now - q[-1] > self.WINDOW]:
            del self._hits[k]
        if len(self._hits) >= self.max_keys:  # still full: under attack, shed the oldest half
            for k in list(self._hits)[: self.max_keys // 2]:
                del self._hits[k]

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


_hits = RateLimiter()


@dataclass(frozen=True)
class Principal:
    owner: str  # anonymous session id (or "public"): scopes every list/mutation
    client: str  # address used for rate limiting


def _make_guard(kind: Literal["read", "write"]):
    def guard(request: Request,
              x_api_key: Annotated[str | None, Header()] = None,
              x_sentinel_session: Annotated[str | None, Header()] = None,
              x_sentinel_client_ip: Annotated[str | None, Header()] = None) -> Principal:
        s = service().settings
        sock = request.client.host if request.client else "unknown"
        authed = False
        if s.api_token:
            if _hits.count(f"authfail:{sock}") >= s.preauth_limit_per_min:
                raise HTTPException(429, "too many failed attempts, retry in a minute")
            if not hmac.compare_digest((x_api_key or "").encode(), s.api_token.encode()):
                _hits.hit(f"authfail:{sock}", s.preauth_limit_per_min)
                log.warning("auth failure ip=%s path=%s", sock, request.url.path)
                raise HTTPException(401, "invalid or missing X-API-Key")
            authed = True
        owner, client = PUBLIC_OWNER, sock
        if authed:  # these headers are honoured ONLY from a caller that proved it holds the token (the web tier)
            if x_sentinel_session and RE_SESSION_ID.fullmatch(x_sentinel_session):
                owner = x_sentinel_session
            if x_sentinel_client_ip:
                try:
                    client = str(ipaddress.ip_address(x_sentinel_client_ip.strip()))
                except ValueError:
                    pass
        limit = s.rate_limit_per_min if kind == "write" else s.read_limit_per_min
        if not _hits.hit(f"{kind}:{client}", limit) or (
                owner != PUBLIC_OWNER and not _hits.hit(f"{kind}-sid:{owner}", limit)):
            raise HTTPException(429, "rate limit exceeded, retry in a minute")
        return Principal(owner, client)

    return guard


guard_read = _make_guard("read")
guard_write = _make_guard("write")
guard = guard_write  # backwards-compatible name
Reader = Annotated[Principal, Depends(guard_read)]
Writer = Annotated[Principal, Depends(guard_write)]


# ------------------------------------------------------------------ helpers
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
            text = decode(data)
        except ValueError as exc:
            raise HTTPException(415, str(exc)) from exc
        if name in out:  # never let one upload silently replace another
            raise HTTPException(422, f"duplicate file name after sanitising: {name}")
        out[name] = text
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
    model_config = ConfigDict(extra="forbid")  # unknown fields (e.g. "runbooks") are an error, not silently ignored

    logs: dict[str, str] = Field(description="Mapping of log file name to log text")
    mode: Literal["auto", "offline"] = "auto"


# ------------------------------------------------------------------ routes
@app.get("/api/v1/health", response_model=HealthResponse, tags=["meta"])
def health():
    """Liveness probe: deliberately unauthenticated (Docker/orchestrator health checks) and non-sensitive."""
    svc = service()
    return {"status": "ok", "version": ENGINE_VERSION, "llm_available": svc.reasoner.available,
            "model": svc.reasoner.model, "default_mode": svc.settings.mode,
            "bundled_runbooks": len(svc.bundled), "uploaded_runbooks": 0}


@app.get("/api/v1/schema", tags=["meta"], summary="JSON Schema of IncidentReport v1")
def schema():
    return report_schema()


@app.post("/api/v1/triage", response_model=IncidentReport, tags=["triage"],
          summary="Triage uploaded log files (multipart)")
async def triage(who: Writer, logs: Annotated[list[UploadFile], File(description="Log files")],
                 runbooks: Annotated[list[UploadFile] | None, File(description="Optional extra Markdown runbooks "
                                                                              "(treated as untrusted)")] = None,
                 mode: Annotated[Literal["auto", "offline"], Form()] = "auto"):
    svc = service()
    log_texts = await _read_uploads(logs, LOG_EXT, svc)
    rb_texts = await _read_uploads(runbooks or [], RUNBOOK_EXT, svc)
    uploaded = [parse_runbook(n, t, trust="uploaded") for n, t in rb_texts.items()]
    try:
        return svc.triage(log_texts, uploaded, mode, owner=who.owner)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/v1/triage/json", response_model=IncidentReport, tags=["triage"], summary="Triage logs sent as JSON")
def triage_json(who: Writer, body: JsonTriageRequest):
    svc = service()
    if len(body.logs) > svc.settings.max_files:
        raise HTTPException(413, f"too many files (max {svc.settings.max_files})")
    logs: dict[str, str] = {}
    for name, text in body.logs.items():
        try:
            safe = safe_name(name, LOG_EXT)
        except ValueError as exc:
            raise HTTPException(415, str(exc)) from exc
        if safe in logs:
            raise HTTPException(422, f"duplicate file name after sanitising: {safe}")
        logs[safe] = text
    if sum(len(t.encode("utf-8")) for t in logs.values()) > svc.settings.max_upload_bytes:
        raise HTTPException(413, "upload too large")
    try:
        return svc.triage(logs, [], body.mode, source="json", owner=who.owner)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/v1/samples", tags=["samples"])
def samples(_: Reader):
    return service().samples()


@app.post("/api/v1/samples/{sample_id}/triage", response_model=IncidentReport, tags=["samples"])
def triage_sample(sample_id: str, who: Writer, mode: Literal["auto", "offline"] = "auto"):
    try:
        return service().triage_sample(sample_id, mode, owner=who.owner)
    except KeyError as exc:
        raise HTTPException(404, "sample not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/v1/reports", tags=["reports"], summary="Reports created by the calling session")
def reports(who: Reader, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    return service().store.list_reports(limit, who.owner)


@app.get("/api/v1/reports/{report_id}", response_model=IncidentReport, tags=["reports"])
def report(report_id: str, _: Reader):
    found = service().store.get_report(report_id) if RE_REPORT_ID.fullmatch(report_id) else None
    if not found:
        raise HTTPException(404, "report not found")
    return found[0]


@app.delete("/api/v1/reports/{report_id}", tags=["reports"], summary="Delete a report you created, with its stored sources")
def delete_report(report_id: str, who: Writer):
    if not RE_REPORT_ID.fullmatch(report_id) or not service().store.delete_report(report_id, who.owner):
        raise HTTPException(404, "report not found")
    return {"deleted": report_id}


@app.get("/api/v1/reports/{report_id}/sources", tags=["reports"],
         summary="Full text of every log line and runbook section referenced by a report")
def report_sources(report_id: str, _: Reader):
    found = service().store.get_report(report_id) if RE_REPORT_ID.fullmatch(report_id) else None
    if not found:
        raise HTTPException(404, "report not found")
    return found[1]


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: Literal["confirmed", "rejected", "different_cause"] = Field(
        description="Engineer verdict on the ranked root cause. Nothing counts as correct until 'confirmed'.")
    cause_service: str | None = Field(default=None, min_length=1, max_length=128,
                                      pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$",
                                      description="The actual cause service (required with 'different_cause')")
    resolution: str | None = Field(default=None, max_length=2000, description="How it was resolved (redacted)")


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(default="", max_length=20_000,
                      description="Log or runbook text to check for prompt injection and secrets. Nothing is stored.")
    commands: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(
        default_factory=list, max_length=50, description="Shell commands to classify by risk")


class ScanResponse(BaseModel):
    redacted_text: str
    redactions: int
    redaction_kinds: list[str]
    injection_lines: list[dict]
    commands: list[dict]
    method: str


class SimilarResponse(BaseModel):
    report_id: str
    feedback: dict
    ranked_cause: dict
    items: list[SimilarIncident]
    method: str


@app.get("/api/v1/reports/{report_id}/similar", response_model=SimilarResponse, tags=["memory"],
         summary="Past incidents of the calling session that resemble this one")
def similar_incidents(report_id: str, who: Reader, k: Annotated[int, Query(ge=1, le=20)] = 5):
    found = service().similar_incidents(report_id, who.owner, k) if RE_REPORT_ID.fullmatch(report_id) else None
    if found is None:
        raise HTTPException(404, "no incident with this id in your session's memory")
    return found


@app.post("/api/v1/reports/{report_id}/feedback", tags=["memory"],
          summary="Record an engineer's verdict on a report's ranked root cause")
def report_feedback(report_id: str, who: Writer, body: FeedbackRequest):
    if not RE_REPORT_ID.fullmatch(report_id):
        raise HTTPException(404, "no incident with this id in your session's memory")
    try:
        out = service().record_feedback(report_id, body.verdict, body.cause_service, body.resolution, who.owner)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if out is None:
        raise HTTPException(404, "no incident with this id in your session's memory")
    return out


@app.get("/api/v1/runbooks", tags=["runbooks"], summary="Bundled runbooks plus the caller's own uploads")
def runbooks(who: Reader):
    svc = service()
    out = []
    for rb in svc.bundled + svc.stored_runbooks(who.owner):
        out.append({"id": rb.id, "title": rb.title, "doc": rb.doc, "tags": rb.tags, "trust": rb.trust,
                    "severity": rb.severity, "sections": [c.heading for c in rb.chunks],
                    "commands": sum(len(c.commands) for c in rb.chunks),
                    "flagged_sections": [c.id for c in rb.chunks if c.injection]})
    return out


@app.get("/api/v1/runbooks/{runbook_id}", tags=["runbooks"])
def runbook(runbook_id: str, who: Reader):
    svc = service()
    if RE_RUNBOOK_ID.fullmatch(runbook_id):
        for rb in svc.bundled + svc.stored_runbooks(who.owner):
            if rb.id == runbook_id:
                return {"id": rb.id, "title": rb.title, "doc": rb.doc, "trust": rb.trust, "tags": rb.tags,
                        "chunks": [{"id": c.id, "section_path": c.section_path, "line_start": c.line_start,
                                    "line_end": c.line_end, "text": c.text, "flagged": c.injection,
                                    "commands": [{"id": x.id, "text": x.text} for x in c.commands]}
                                   for c in rb.chunks]}
    raise HTTPException(404, "runbook not found")


@app.post("/api/v1/runbooks", tags=["runbooks"], summary="Upload Markdown runbooks (stored as untrusted, private to the session)")
async def upload_runbooks(who: Writer, files: Annotated[list[UploadFile], File()]):
    svc = service()
    texts = await _read_uploads(files, RUNBOOK_EXT, svc)
    bundled_ids = {r.id for r in svc.bundled}
    parsed = [(name, text, parse_runbook(name, text, trust="uploaded")) for name, text in texts.items()]
    for _, _, rb in parsed:
        if rb.id in bundled_ids:
            raise HTTPException(409, f"runbook id '{rb.id}' collides with a bundled runbook")
    new = sum(1 for _, _, rb in parsed if not svc.store.has_runbook(rb.id, who.owner))
    if svc.store.count_runbooks(who.owner) + new > svc.settings.max_runbooks_per_owner:
        raise HTTPException(409, f"too many stored runbooks (max {svc.settings.max_runbooks_per_owner}); delete some first")
    out = []
    for name, text, rb in parsed:
        svc.store.save_runbook(rb.id, name, text, who.owner)
        out.append({"id": rb.id, "title": rb.title, "sections": len(rb.chunks),
                    "flagged_sections": [c.id for c in rb.chunks if c.injection]})
    return out


@app.delete("/api/v1/runbooks/{runbook_id}", tags=["runbooks"])
def delete_runbook(runbook_id: str, who: Writer):
    if not RE_RUNBOOK_ID.fullmatch(runbook_id) or not service().store.delete_runbook(runbook_id, who.owner):
        raise HTTPException(404, "uploaded runbook not found (bundled runbooks cannot be deleted)")
    return {"deleted": runbook_id}


@app.post("/api/v1/scan", response_model=ScanResponse, tags=["security"],
          summary="Check text for prompt injection and secrets, and classify commands by risk (stateless)")
def scan(body: ScanRequest, _: Writer):
    cleaned = clean(body.text)
    redacted, n = redact(cleaned)
    kinds = sorted(set(re.findall(r"\[REDACTED:([a-z_]+)\]", redacted)))
    lines = []
    for i, line in enumerate(redacted.splitlines(), start=1):
        found = scan_injection(line)
        if found:
            lines.append({"line": i, "patterns": found, "excerpt": defang(line.strip())})
    cmds = [{"command": redact(clean(c))[0], "risk": classify_risk(c), "read_only": is_read_only(c)}
            for c in body.commands]
    return {"redacted_text": redacted, "redactions": n, "redaction_kinds": kinds, "injection_lines": lines,
            "commands": cmds, "method": "Deterministic regex scanners and a shell-token risk classifier, the same ones "
                                        "the triage pipeline uses. Nothing is stored; a clean result is not proof "
                                        "that text is safe."}
