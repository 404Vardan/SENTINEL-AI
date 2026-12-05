"""Format coverage added in v0.2 (one realistic line per format; not taken from the held-out set)."""

from sentinel.pipeline.parse import parse_log, parse_logs


def one(line: str, name: str = "svc-a.log"):
    evs, _, _ = parse_log(name, line)
    assert len(evs) == 1
    return evs[0]


def test_epoch_json_and_ecs():
    e = one('{"level":"error","ts":1700000000.5,"msg":"write failed","error":"disk quota"}')
    assert e.ts == "2023-11-14T22:13:20.500Z" and e.level == "ERROR" and "disk quota" in e.message
    e = one('{"@timestamp":"2025-01-02T03:04:05.000Z","log.level":"WARN","service.name":"billing","message":"x"}')
    assert e.service == "billing" and e.level == "WARN"


def test_logfmt():
    e = one('time=2025-01-02T03:04:05Z level=error svc=billing msg="charge failed" err="card network timeout"')
    assert (e.ts, e.level, e.service) == ("2025-01-02T03:04:05.000Z", "ERROR", "billing")
    assert e.message == "charge failed: card network timeout"


def test_python_logger_is_not_a_service():
    e = one("2025-01-02 03:04:05,123 ERROR [billing.client.http] request failed", name="billing-worker.log")
    assert e.service == "billing-worker" and e.attrs["logger"] == "billing.client.http"
    assert e.ts == "2025-01-02T03:04:05.123Z"


def test_envoy_syslog_mysql_redis():
    e = one('[2025-01-02T03:04:05.000Z] "GET /a HTTP/1.1" 503 UF 0 10 3 - "1.2.3.4" "ua" "id" "billing" "-"',
            name="gw.log")
    assert e.level == "ERROR" and e.attrs["upstream"] == "billing"
    e = one("<27>1 2025-01-02T03:04:05.000Z host-1 ntpd 99 - - clock unsynchronized")
    assert e.service == "ntpd" and e.level == "ERROR" and e.attrs["host"] == "host-1"
    e = one("2025-01-02T03:04:05.123456Z 7 [Warning] [MY-010055] [Server] something odd")
    assert e.level == "WARN" and e.ts.startswith("2025-01-02T03:04:05")
    e = one("1:M 02 Jan 2025 03:04:05.120 # Background saving error")
    assert e.level == "WARN" and e.ts == "2025-01-02T03:04:05.120Z"


def test_klog_year_and_inherited_timestamps():
    logs = {"kube.log": "E0102 03:04:05.000000       1 pod.go:1] sync failed\nplain continuation without time",
            "app.log": "2025-01-02T03:00:00Z INFO [app] hello"}
    evs = {e.file + str(e.line_no): e for e in parse_logs(logs)[0]}
    assert evs["kube.log1"].ts == "2025-01-02T03:04:05.000Z" and evs["kube.log1"].level == "ERROR"
    assert evs["kube.log2"].ts == evs["kube.log1"].ts and evs["kube.log2"].attrs["ts_inherited"]
