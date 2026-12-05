"""Incident memory: fingerprints, similarity, feedback endpoint (auth, session scoping, validation)."""

import dataclasses

import pytest
from fastapi.testclient import TestClient

from sentinel import api
from sentinel.config import get_settings
from sentinel.memory import fingerprint_terms, similar
from sentinel.pipeline.parse import parse_logs
from sentinel.service import TriageService
from sentinel.store import Store

TOKEN = "t0ken-" + "m" * 30
A = {"X-API-Key": TOKEN, "X-Sentinel-Session": "session-a-" + "a" * 12}
B = {"X-API-Key": TOKEN, "X-Sentinel-Session": "session-b-" + "b" * 12}


class NoLLM:
    model = "none"
    available = False


@pytest.fixture()
def client(tmp_path):
    s = dataclasses.replace(get_settings(), api_token=TOKEN, db_path=tmp_path / "m.db")
    svc = TriageService(settings=s, store=Store(tmp_path / "m.db"), reasoner=NoLLM())
    api.configure(svc)
    api._hits.clear()
    return TestClient(api.app)


def _fp(rid, terms, services=("a",), cat=None, **kw):
    return {"report_id": rid, "title": rid, "created_at": "2030-01-01T00:00:00Z", "services": list(services),
            "cause_service": services[0], "cause_category": cat, "terms": terms, **kw}


def test_fingerprint_counts_only_warn_and_above_and_masks_values():
    logs = {"a.log": "2030-01-01T00:00:00Z INFO all good 1\n2030-01-01T00:00:01Z ERROR timeout after 30 ms\n"
                     "2030-01-01T00:00:02Z ERROR timeout after 45 ms\n"}
    terms = fingerprint_terms(parse_logs(logs)[0])
    assert len(terms) == 1 and next(iter(terms.values())) > 1  # one masked template, sublinear tf for 2 hits


def test_similarity_prefers_same_templates_and_hides_unverified_resolutions():
    q = _fp("q", {"pool exhausted": 2.0, "timeout": 1.0}, ("api", "db"), "db_pool")
    past = [_fp("same", {"pool exhausted": 2.0, "timeout": 1.0}, ("api", "db"), "db_pool",
                feedback=None, resolution="restart"),
            _fp("other", {"disk full": 2.0}, ("x",), "disk_full"),
            _fp("confirmed", {"pool exhausted": 1.0}, ("db",), "db_pool", feedback="confirmed",
                resolution="raised pool size")]
    out = similar(q, past + [q], k=5)
    assert [r["report_id"] for r in out][:2] == ["same", "confirmed"]  # the query itself is excluded
    assert all(r["report_id"] != "other" or r["similarity"] < out[1]["similarity"] for r in out)
    by = {r["report_id"]: r for r in out}
    assert by["same"]["resolution"] is None  # never verified by a human: no resolution shown
    assert by["confirmed"]["resolution"] == "raised pool size"
    assert 0 < by["same"]["similarity"] <= 1


def test_similar_and_feedback_endpoints_are_session_scoped(client):
    first = client.post("/api/v1/samples/db_pool_exhaustion/triage?mode=offline", headers=A).json()["report_id"]
    second = client.post("/api/v1/samples/injection_attack/triage?mode=offline", headers=A).json()["report_id"]
    assert client.post("/api/v1/samples/bad_deploy/triage?mode=offline", headers=A).status_code == 200

    r = client.get(f"/api/v1/reports/{second}/similar", headers=A)
    assert r.status_code == 200
    items = r.json()["items"]
    assert items[0]["report_id"] == first  # the other pool-exhaustion incident is the closest
    assert items[0]["feedback"] is None and items[0]["resolution"] is None

    # another session can neither see A's memory nor give feedback on A's incidents
    assert client.get(f"/api/v1/reports/{second}/similar", headers=B).status_code == 404
    assert client.post(f"/api/v1/reports/{first}/feedback", headers=B,
                       json={"verdict": "confirmed"}).status_code == 404

    ok = client.post(f"/api/v1/reports/{first}/feedback", headers=A,
                     json={"verdict": "confirmed", "resolution": "Raised max pool size; key sk-ant-abcdefghijklmnopqrstuv"})
    assert ok.status_code == 200 and ok.json()["feedback"] == "confirmed"
    assert "sk-ant-abcdefghijklmnopqrstuv" not in ok.json()["resolution"]  # redacted before storage
    top = client.get(f"/api/v1/reports/{second}/similar", headers=A).json()["items"][0]
    assert top["feedback"] == "confirmed" and top["resolution"].startswith("Raised max pool size")


def test_feedback_validation(client):
    rid = client.post("/api/v1/samples/oom_crashloop/triage?mode=offline", headers=A).json()["report_id"]
    url = f"/api/v1/reports/{rid}/feedback"
    bad = [{"verdict": "maybe"}, {"verdict": "different_cause"}, {"verdict": "confirmed", "cause_service": "x"},
           {"verdict": "rejected", "resolution": "did a thing"}, {"verdict": "confirmed", "extra": 1},
           {"verdict": "different_cause", "cause_service": "../etc"},
           {"verdict": "confirmed", "resolution": "x" * 2001}]
    for body in bad:
        assert client.post(url, headers=A, json=body).status_code == 422, body
    assert client.post("/api/v1/reports/not-an-id/feedback", headers=A, json={"verdict": "confirmed"}).status_code == 404
    r = client.post(url, headers=A, json={"verdict": "different_cause", "cause_service": "node-pool-2"})
    assert r.status_code == 200 and r.json()["feedback_cause_service"] == "node-pool-2"
    assert client.get(f"/api/v1/reports/{rid}/similar", headers=A).json()["feedback"]["feedback"] == "different_cause"


def test_healthy_reports_are_not_remembered(client):
    rid = client.post("/api/v1/samples/healthy_noise/triage?mode=offline", headers=A).json()["report_id"]
    assert client.get(f"/api/v1/reports/{rid}/similar", headers=A).status_code == 404


def test_deleting_a_report_forgets_its_fingerprint(client):
    rid = client.post("/api/v1/samples/oom_crashloop/triage?mode=offline", headers=A).json()["report_id"]
    assert client.delete(f"/api/v1/reports/{rid}", headers=A).status_code == 200
    assert client.get(f"/api/v1/reports/{rid}/similar", headers=A).status_code == 404
