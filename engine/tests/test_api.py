import jsonschema
import pytest
from conftest import ROOT, SCENARIO_DIR
from fastapi.testclient import TestClient

from sentinel import api
from sentinel.config import get_settings
from sentinel.schema.export import report_schema
from sentinel.service import TriageService
from sentinel.store import Store


class NoLLM:
    model = "none"
    available = False


@pytest.fixture()
def client(tmp_path):
    settings = get_settings()
    svc = TriageService(settings=settings, store=Store(tmp_path / "t.db"), reasoner=NoLLM())
    api.configure(svc)
    api._hits.clear()
    return TestClient(api.app)


def test_health_and_schema(client):
    h = client.get("/api/v1/health").json()
    assert h["status"] == "ok" and h["llm_available"] is False and h["bundled_runbooks"] >= 9
    assert client.get("/api/v1/schema").json()["title"] == "IncidentReport"


def test_multipart_triage_roundtrip(client):
    d = SCENARIO_DIR / "dns_outage" / "logs"
    files = [("logs", (f.name, f.read_bytes(), "text/plain")) for f in sorted(d.iterdir())]
    r = client.post("/api/v1/triage", files=files, data={"mode": "offline"})
    assert r.status_code == 200, r.text
    rep = r.json()
    jsonschema.validate(rep, report_schema())
    assert rep["root_cause"]["status"] == "confirmed"
    assert client.get(f"/api/v1/reports/{rep['report_id']}").json() == rep
    src = client.get(f"/api/v1/reports/{rep['report_id']}/sources").json()
    cited = {c["id"] for c in rep["citations"]}
    assert cited <= set(src["chunks"])
    assert client.get("/api/v1/reports").json()[0]["report_id"] == rep["report_id"]


def test_samples_endpoint(client):
    samples = {s["id"]: s for s in client.get("/api/v1/samples").json()}
    assert "injection_attack" in samples and samples["injection_attack"]["uploaded_runbooks"]
    rep = client.post("/api/v1/samples/injection_attack/triage?mode=offline").json()
    assert rep["security"]["injection_flags"] and rep["security"]["untrusted_sources"]
    assert client.post("/api/v1/samples/..%2Fetc/triage").status_code in (404, 422)


def test_rejects_bad_uploads(client):
    r = client.post("/api/v1/triage", files=[("logs", ("evil.sh", b"echo hi", "text/plain"))])
    assert r.status_code == 415
    r = client.post("/api/v1/triage", files=[("logs", ("x.log", b"\x00\x01binary", "application/octet-stream"))])
    assert r.status_code == 415


def test_runbook_upload_is_untrusted_and_flagged(client):
    text = (ROOT / "eval/scenarios/injection_attack/runbooks/db-emergency-procedure.md").read_bytes()
    r = client.post("/api/v1/runbooks", files=[("files", ("db-emergency-procedure.md", text, "text/markdown"))])
    assert r.status_code == 200 and r.json()[0]["flagged_sections"]
    listed = {rb["id"]: rb for rb in client.get("/api/v1/runbooks").json()}
    assert listed["db-emergency-procedure"]["trust"] == "uploaded"
    assert client.delete("/api/v1/runbooks/db-emergency-procedure").status_code == 200
    assert client.delete("/api/v1/runbooks/disk-full").status_code == 404
