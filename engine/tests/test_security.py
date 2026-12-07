"""Security regression tests: auth, brute-force lockout, tenant isolation, spend caps, body limits, headers."""

import dataclasses
import importlib
import sqlite3

import pytest
from fastapi.testclient import TestClient

from sentinel import api
from sentinel.config import get_settings
from sentinel.service import TriageService
from sentinel.store import Store

TOKEN = "t0ken-" + "x" * 30
A = {"X-API-Key": TOKEN, "X-Sentinel-Session": "session-a-" + "a" * 12}
B = {"X-API-Key": TOKEN, "X-Sentinel-Session": "session-b-" + "b" * 12}
RB = b"---\nid: my-private\ntitle: Mine\n---\n# Mine\n## Symptoms\nsomething broke\n## Resolution\n```bash\nuptime\n```\n"


class NoLLM:
    model = "none"
    available = False


class Boom:
    """An *available* LLM that must never be reached when a budget cap applies."""

    model = "boom"
    available = True

    def analyze(self, *_a, **_k):
        raise AssertionError("LLM was called despite the budget cap")


@pytest.fixture()
def make(tmp_path):
    def _make(reasoner=None, token=TOKEN, **overrides):
        s = dataclasses.replace(get_settings(), api_token=token, db_path=tmp_path / "t.db", **overrides)
        svc = TriageService(settings=s, store=Store(tmp_path / "t.db"), reasoner=reasoner or NoLLM())
        api.configure(svc)
        api._hits.clear()
        return TestClient(api.app), svc

    return _make


# ----------------------------------------------------------------------------- authentication
def test_every_data_endpoint_requires_the_token(make):
    client, _ = make(preauth_limit_per_min=10_000)  # this test makes many deliberate bad attempts
    rid = "0" * 32
    guarded = [("GET", "/api/v1/samples"), ("GET", "/api/v1/reports"), ("GET", f"/api/v1/reports/{rid}"),
               ("GET", f"/api/v1/reports/{rid}/sources"), ("GET", "/api/v1/runbooks"),
               ("GET", "/api/v1/runbooks/disk-full"), ("POST", "/api/v1/triage"), ("POST", "/api/v1/triage/json"),
               ("POST", "/api/v1/samples/oom_crashloop/triage"), ("POST", "/api/v1/runbooks"),
               ("DELETE", "/api/v1/runbooks/x"), ("GET", f"/api/v1/reports/{rid}/similar"),
               ("POST", f"/api/v1/reports/{rid}/feedback"), ("POST", "/api/v1/scan")]
    for method, path in guarded:
        assert client.request(method, path).status_code == 401, (method, path)
        assert client.request(method, path, headers={"X-API-Key": "wrong"}).status_code == 401, (method, path)
    assert client.get("/api/v1/health").status_code == 200  # liveness stays open
    assert client.get("/api/v1/schema").status_code == 200
    assert client.get("/api/v1/samples", headers=A).status_code == 200


def test_failed_attempts_lock_out_even_the_right_token(make):
    client, _ = make(preauth_limit_per_min=3)
    for _ in range(3):
        assert client.get("/api/v1/reports", headers={"X-API-Key": "guess"}).status_code == 401
    assert client.get("/api/v1/reports", headers=A).status_code == 429


def test_client_ip_header_is_ignored_without_the_token(make):
    client, _ = make(token="", rate_limit_per_min=2, read_limit_per_min=2)
    codes = [client.get("/api/v1/samples", headers={"X-Sentinel-Client-IP": f"10.0.0.{i}"}).status_code
             for i in range(4)]
    assert codes == [200, 200, 429, 429]  # spoofing the header does not buy a fresh rate-limit bucket


def test_rate_limiter_memory_is_bounded():
    rl = api.RateLimiter(max_keys=50)
    for i in range(500):
        rl.hit(f"k{i}", 5)
    assert len(rl._hits) <= 50


# ------------------------------------------------------------------------ tenant isolation
def test_reports_are_listed_per_session_but_shareable_by_id(make):
    client, _ = make()
    rep = client.post("/api/v1/samples/oom_crashloop/triage?mode=offline", headers=A).json()
    rid = rep["report_id"]
    assert [r["report_id"] for r in client.get("/api/v1/reports", headers=A).json()] == [rid]
    assert client.get("/api/v1/reports", headers=B).json() == []  # B cannot enumerate A's reports
    assert client.get(f"/api/v1/reports/{rid}", headers=B).status_code == 200  # but the link works
    assert client.get(f"/api/v1/reports/{rid}/sources", headers=B).status_code == 200
    for bad in ("../etc/passwd", "ZZ" * 16, "0" * 31, "%27%20OR%201=1"):
        assert client.get(f"/api/v1/reports/{bad}", headers=B).status_code == 404


def test_uploaded_runbooks_are_private_to_the_session(make):
    client, svc = make()
    up = client.post("/api/v1/runbooks", files=[("files", ("my-private.md", RB, "text/markdown"))], headers=A)
    assert up.status_code == 200, up.text
    ids = lambda h: {r["id"] for r in client.get("/api/v1/runbooks", headers=h).json()}  # noqa: E731
    assert "my-private" in ids(A) and "my-private" not in ids(B)
    assert client.get("/api/v1/runbooks/my-private", headers=B).status_code == 404
    assert client.delete("/api/v1/runbooks/my-private", headers=B).status_code == 404  # cannot delete others'
    assert [r.id for r in svc.stored_runbooks(B["X-Sentinel-Session"])] == []  # never reaches B's triage
    # the same id for another session is stored separately and does not overwrite A's copy
    assert client.post("/api/v1/runbooks", files=[("files", ("my-private.md", RB + b"more\n", "text/markdown"))],
                       headers=B).status_code == 200
    assert svc.store.count_runbooks(A["X-Sentinel-Session"]) == svc.store.count_runbooks(B["X-Sentinel-Session"]) == 1
    assert client.delete("/api/v1/runbooks/my-private", headers=A).status_code == 200
    assert "my-private" in ids(B)


def test_runbook_quota_per_session(make):
    client, _ = make(max_runbooks_per_owner=1)
    other = RB.replace(b"my-private", b"second-one")
    assert client.post("/api/v1/runbooks", files=[("files", ("a.md", RB, "text/markdown"))], headers=A).status_code == 200
    assert client.post("/api/v1/runbooks", files=[("files", ("a.md", RB, "text/markdown"))], headers=A).status_code == 200  # replace ok
    assert client.post("/api/v1/runbooks", files=[("files", ("b.md", other, "text/markdown"))], headers=A).status_code == 409


def test_bundled_runbook_ids_cannot_be_shadowed(make):
    client, svc = make()
    bundled = svc.bundled[0]
    md = f"---\nid: {bundled.id}\n---\n# x\n## Symptoms\ny\n".encode()
    r = client.post("/api/v1/runbooks", files=[("files", ("x.md", md, "text/markdown"))], headers=A)
    assert r.status_code == 409


# ------------------------------------------------------------------------------ spend caps
def test_llm_is_never_called_when_the_budget_is_disabled(make):
    client, _ = make(reasoner=Boom(), llm_daily_cap=0)
    r = client.post("/api/v1/samples/oom_crashloop/triage?mode=auto", headers=A)
    assert r.status_code == 200, r.text
    gen = r.json()["generation"]
    assert gen["mode"] == "deterministic" and "disabled" in gen["fallback_reason"]


def test_per_session_llm_cap_forces_deterministic_mode(make):
    client, svc = make(reasoner=Boom(), llm_daily_cap=100, llm_owner_daily_cap=1)
    owner = A["X-Sentinel-Session"]
    fake = {"report_id": "f" * 32, "incident": {"title": "t", "severity": "SEV3"},
            "generation": {"mode": "llm_assisted"}, "root_cause": {"status": "confirmed"}}
    svc.store.save_report(fake, {}, "test", owner)  # this session already used its one LLM report today
    r = client.post("/api/v1/samples/oom_crashloop/triage?mode=auto", headers=A)
    assert r.status_code == 200, r.text
    assert "session" in r.json()["generation"]["fallback_reason"]
    assert svc.llm_budget_reason(B["X-Sentinel-Session"]) is None  # other sessions are unaffected


# ------------------------------------------------------------------------- request hardening
def test_oversized_bodies_are_rejected_before_parsing(make):
    client, _ = make(token="", max_upload_bytes=1024)
    big = b"x" * (3 * 1024 * 1024)
    assert client.post("/api/v1/triage/json", content=big, headers={"Content-Type": "application/json"}).status_code == 413
    chunks = (b"x" * 65536 for _ in range(64))  # chunked upload with no Content-Length header
    assert client.post("/api/v1/triage/json", content=chunks, headers={"Content-Type": "application/json"}).status_code == 413
    ok = client.post("/api/v1/triage/json", json={"logs": {"a.log": "2026-01-01T00:00:00Z ERROR x"}, "mode": "offline"})
    assert ok.status_code == 200


def test_too_many_files_in_json_body(make):
    client, _ = make(token="", max_files=2)
    logs = {f"f{i}.log": "x" for i in range(3)}
    assert client.post("/api/v1/triage/json", json={"logs": logs}).status_code == 413


def test_security_headers_on_api_responses(make):
    client, _ = make(token="")
    r = client.get("/api/v1/health")
    h = r.headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
    assert h["cache-control"] == "no-store" and "default-src 'none'" in h["content-security-policy"]
    assert h["referrer-policy"] == "no-referrer" and len(h["x-request-id"]) == 32


def test_unexpected_errors_do_not_leak_internals(make):
    client, svc = make(token="")
    svc.samples = lambda: (_ for _ in ()).throw(RuntimeError("secret /etc/shadow path"))
    quiet = TestClient(api.app, raise_server_exceptions=False)
    r = quiet.get("/api/v1/samples")
    assert r.status_code == 500 and "secret" not in r.text and "request_id" in r.json()


# --------------------------------------------------------------------------- production mode
def test_production_mode_fails_closed_and_hides_docs(monkeypatch, tmp_path):
    monkeypatch.setenv("SENTINEL_ENV", "production")
    monkeypatch.setenv("SENTINEL_DB_PATH", str(tmp_path / "p.db"))
    try:
        monkeypatch.delenv("SENTINEL_API_TOKEN", raising=False)
        importlib.reload(api)
        assert TestClient(api.app).get("/docs").status_code == 404
        assert TestClient(api.app).get("/openapi.json").status_code == 404
        with pytest.raises(RuntimeError, match="requires SENTINEL_API_TOKEN"), TestClient(api.app):
            pass
        monkeypatch.setenv("SENTINEL_API_TOKEN", "short")
        importlib.reload(api)
        with pytest.raises(RuntimeError, match="at least"), TestClient(api.app):
            pass
        monkeypatch.setenv("SENTINEL_API_TOKEN", TOKEN)
        importlib.reload(api)
        with TestClient(api.app) as c:  # a strong token starts fine
            assert c.get("/api/v1/health").status_code == 200
    finally:
        monkeypatch.undo()
        importlib.reload(api)


# --------------------------------------------------------------------------- storage safety
def test_retention_prunes_old_and_excess_reports(tmp_path):
    store = Store(tmp_path / "r.db")

    def rep(i):
        return {"report_id": f"{i:032x}", "incident": {"title": "t", "severity": "SEV3"},
                "generation": {"mode": "deterministic"}, "root_cause": {"status": "confirmed"}}

    for i in range(5):
        store.save_report(rep(i), {}, "test")
    store._db.execute("UPDATE reports SET created_at='2000-01-01T00:00:00Z' WHERE report_id=?", (f"{0:032x}",))
    store._db.commit()
    assert store.prune(max_reports=3, retention_days=30)["reports"] == 2  # 1 expired + 1 over the cap
    assert len(store.list_reports(50)) == 3


def test_legacy_database_is_migrated_not_lost(tmp_path):
    path = tmp_path / "legacy.db"
    db = sqlite3.connect(path)
    db.executescript(
        "CREATE TABLE reports (report_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, title TEXT, severity TEXT, "
        "mode TEXT, root_cause_status TEXT, source TEXT, report_json TEXT NOT NULL, sources_json TEXT NOT NULL);"
        "CREATE TABLE runbooks (runbook_id TEXT PRIMARY KEY, filename TEXT NOT NULL, created_at TEXT NOT NULL, "
        "content TEXT NOT NULL);"
        "INSERT INTO reports VALUES ('a','2026-01-01T00:00:00Z','t','SEV3','deterministic','confirmed','upload','{}','{}');"
        "INSERT INTO runbooks VALUES ('old','old.md','2026-01-01T00:00:00Z','# old');")
    db.commit()
    db.close()
    store = Store(path)
    assert [r["report_id"] for r in store.list_reports(10)] == ["a"]
    assert [r[0] for r in store.list_runbooks()] == ["old"]


# --------------------------------------------------------------------------- input validation
def test_json_triage_rejects_unknown_fields(make):
    client, _ = make(token="")
    r = client.post("/api/v1/triage/json", json={"logs": {"a.log": "x"}, "runbooks": {"x.md": "# x"}})
    assert r.status_code == 422  # previously accepted and silently ignored


def test_json_size_limit_counts_utf8_bytes(make):
    client, _ = make(token="", max_upload_bytes=1000)
    text = "é" * 600  # 600 characters, 1200 UTF-8 bytes
    assert client.post("/api/v1/triage/json", json={"logs": {"a.log": text}, "mode": "offline"}).status_code == 413


def test_duplicate_file_names_are_rejected_not_dropped(make):
    client, _ = make(token="")
    line = b"2026-01-01T00:00:00Z ERROR boom\n"
    files = [("logs", ("app.log", line, "text/plain")), ("logs", ("dir/app.log", line, "text/plain"))]
    assert client.post("/api/v1/triage", files=files, data={"mode": "offline"}).status_code == 422
    body = {"logs": {"app.log": "x", "../app.log": "y"}, "mode": "offline"}
    assert client.post("/api/v1/triage/json", json=body).status_code == 422


def test_reports_can_be_deleted_only_by_their_session(make):
    client, svc = make()
    rid = client.post("/api/v1/samples/oom_crashloop/triage?mode=offline", headers=A).json()["report_id"]
    assert client.delete(f"/api/v1/reports/{rid}", headers=B).status_code == 404
    assert client.delete(f"/api/v1/reports/{rid}", headers=A).status_code == 200
    assert svc.store.get_report(rid) is None  # report and its stored source text are gone
    assert client.get(f"/api/v1/reports/{rid}", headers=A).status_code == 404
