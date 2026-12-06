"""Unit tests for the behavioural analyzer: template extraction, baseline/novelty detection, incident
reconstruction and causal ranking. Logs are generated inside the tests (not taken from the eval sets)."""

from datetime import datetime, timedelta

from sentinel.behavior.analyze import CAVEAT, analyze, infer_edges
from sentinel.behavior.detector import DetectorConfig, detect, hist_rate, poisson_sf
from sentinel.behavior.drain import WILDCARD, Drain
from sentinel.pipeline.parse import parse_logs

T0 = datetime(2030, 1, 1, 10, 0, 0)


def _ts(sec: float) -> str:
    return (T0 + timedelta(seconds=sec)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _line(sec: float, level: str, msg: str) -> str:
    return f"{_ts(sec)} {level} {msg}"


def test_drain_merges_variable_fields_and_separates_shapes():
    d = Drain()
    a = d.add("GET /api/orders/123 completed in 45 ms")
    b = d.add("GET /api/orders/987 completed in 12 ms")
    c = d.add("connection to db-primary refused after 3 retries")
    assert a.id == b.id and a.count == 2
    assert c.id != a.id
    assert any(t == WILDCARD or t.startswith("<") for t in a.tokens)


def test_poisson_tail_and_history_rate():
    assert poisson_sf(0, 1.0) == 1.0
    assert abs(poisson_sf(1, 1.0) - (1 - 2.718281828 ** -1)) < 1e-6
    assert poisson_sf(30, 1.0) < 1e-20
    assert hist_rate([0, 0, 0, 0]) == 0.5 / 4  # pseudo-count keeps a never-seen template from rate 0
    assert hist_rate([5, 5, 5, 50]) == max(5, 65.5 / 4)


def _healthy_with_failure(fail_at_min: int | None, minutes: int = 20) -> dict[str, str]:
    db, api = [], []
    for s in range(0, minutes * 60, 6):
        db.append(_line(s, "INFO", f"query ok rows={s % 17} took={s % 9}ms"))
        api.append(_line(s + 1, "INFO", f"GET /orders/{s} status=200 upstream=db-primary latency={s % 30}ms"))
    if fail_at_min is not None:
        start = fail_at_min * 60
        for s in range(start, minutes * 60, 4):
            db.append(_line(s, "ERROR", f"too many connections for pool main (active={50 + s % 3})"))
        for s in range(start + 30, minutes * 60, 3):
            api.append(_line(s, "ERROR", f"upstream db-primary timeout after 5000ms request_id={s}"))
    return {"db-primary.log": "\n".join(sorted(db)), "orders-api.log": "\n".join(sorted(api))}


def test_healthy_logs_raise_no_incident():
    events = parse_logs(_healthy_with_failure(None))[0]
    inv = analyze(events)
    assert inv["incident_detected"] is False
    assert inv["caveat"] == CAVEAT


def test_novel_error_template_is_flagged_and_earliest_service_ranked_first():
    events = parse_logs(_healthy_with_failure(12))[0]
    series, *_ = detect(events, DetectorConfig())
    flagged = [s for s in series if s.flags]
    assert flagged and all(min(s.flags) >= 12 for s in flagged)  # nothing flagged in the healthy part
    assert {s.flags[min(s.flags)] for s in flagged} <= {"novel", "rate", "stopped"}

    inv = analyze(events)
    assert inv["incident_detected"] is True
    assert inv["suspects"][0]["service"] == "db-primary"  # earlier onset and the API depends on it
    onset = datetime.fromisoformat(inv["onset"].replace("Z", "+00:00")).replace(tzinfo=None)
    assert abs((onset - (T0 + timedelta(minutes=12))).total_seconds()) <= 60
    # suspects are ordered and carry reasons; ranks are never "confirmed" by the statistics alone
    assert all(s["status"] in ("probable", "hypothesis") for s in inv["suspects"])
    assert inv["timeline"] == sorted(inv["timeline"], key=lambda t: t["ts"])


def test_dependency_edges_inferred_from_attributes_and_mentions():
    events = parse_logs(_healthy_with_failure(12))[0]
    edges = infer_edges(events, ["db-primary", "orders-api"])
    assert any(e["source"] == "orders-api" and e["target"] == "db-primary" for e in edges)
    assert not any(e["source"] == "db-primary" and e["target"] == "orders-api" for e in edges)


def test_rate_spike_of_known_template_is_flagged_as_rate():
    lines = [_line(s, "WARN", f"cache miss for key user:{s}") for s in range(0, 600, 30)]
    lines += [_line(600 + s / 10, "WARN", f"cache miss for key user:{s}") for s in range(600)]
    events = parse_logs({"cache.log": "\n".join(lines)})[0]
    series, *_ = detect(events, DetectorConfig())
    reasons = set(series[0].flags.values())
    assert "rate" in reasons and "novel" not in reasons


def _volume_logs(spike_from: int, traffic_x: float, error_x: float, minutes: int = 30) -> dict[str, str]:
    """INFO traffic plus a steady low error rate; from `spike_from` traffic and errors are multiplied."""
    lines = []
    for m in range(minutes):
        tx = traffic_x if m >= spike_from else 1.0
        ex = error_x if m >= spike_from else 1.0
        for i in range(int(20 * tx)):
            lines.append(_line(m * 60 + i * 60 / (20 * tx), "INFO", f"GET /items/{i} served in {i % 40} ms"))
        for i in range(int(2 * ex)):
            lines.append(_line(m * 60 + 7 + i * 50 / (2 * ex), "ERROR", f"upstream reset by peer request_id={m}-{i}"))
    return {"shop-api.log": "\n".join(sorted(lines))}


def _error_flags(logs, normalize=True):
    series, *_ = detect(parse_logs(logs)[0], DetectorConfig(normalize_traffic=normalize))
    return {m: r for s in series if s.level == "ERROR" for m, r in s.flags.items()}


def test_errors_proportional_to_a_traffic_spike_are_not_flagged():
    logs = _volume_logs(spike_from=15, traffic_x=4, error_x=4)
    assert _error_flags(logs, normalize=False)  # the plain rate test fires on the spike ...
    assert _error_flags(logs) == {}  # ... the traffic-normalised one does not
    assert analyze(parse_logs(logs)[0])["incident_detected"] is False


def test_errors_growing_faster_than_traffic_are_still_flagged():
    flags = _error_flags(_volume_logs(spike_from=15, traffic_x=2, error_x=12))
    assert "rate" in flags.values() and min(flags) >= 15
