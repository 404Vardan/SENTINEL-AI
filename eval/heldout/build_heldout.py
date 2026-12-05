#!/usr/bin/env python3
"""Generate the FROZEN held-out scenario set (eval/heldout/scenarios/).

These scenarios are deliberately different from the development set (eval/scenarios/, built by
scripts/generate_datasets.py): different date, service names, log formats (logfmt, epoch-JSON, ECS JSON,
RFC 5424 syslog, envoy access logs, klog, MySQL, Redis, Python logging), noise levels and failure modes.

They are written from realistic failure wording, not from the detector rules, and must NEVER be used to tune
detection. `eval/heldout/scenarios/MANIFEST.sha256` freezes the generated files; a test fails if they change.

Each scenario has a healthy period first (the behavioural baseline), then the incident (if any).
truth.json gives: incident (bool), onset (first abnormal event of the incident), root_cause_services
(acceptable answers: the service whose logs show the originating fault), root_cause_category (engine
vocabulary, or "novel" when no runbook/category exists), affected_services, kind.
"""

from __future__ import annotations

import hashlib
import json
import random
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parent / "scenarios"
T0 = datetime(2026, 12, 1, 9, 0, 0, tzinfo=timezone.utc)
WINDOW_MIN = 45


# ------------------------------------------------------------------------------------------------ formats
def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def logfmt(t, level, svc, msg, **kv) -> str:
    extra = " ".join(f'{k}={json.dumps(v) if isinstance(v, str) and " " in v else v}' for k, v in kv.items())
    return f'time={iso(t)} level={level} svc={svc} msg="{msg}"' + (f" {extra}" if extra else "")


def zap(t, level, msg, caller="main.go:1", **kv) -> str:
    obj = {"level": level, "ts": round(t.timestamp(), 3), "caller": caller, "msg": msg}
    obj.update(kv)
    return json.dumps(obj, separators=(",", ":"))


def ecs(t, level, svc, msg, **kv) -> str:
    obj = {"@timestamp": iso(t), "log.level": level, "service.name": svc, "message": msg}
    obj.update(kv)
    return json.dumps(obj, separators=(",", ":"))


def syslog5424(t, host, app, pid, msg, pri=30) -> str:
    return f"<{pri}>1 {iso(t)} {host} {app} {pid} - - {msg}"


def envoy(t, rng, method, path, status, flags, upstream_cluster, upstream_host, dur=None) -> str:
    dur = dur if dur is not None else rng.randint(2, 60)
    return (f'[{iso(t)}] "{method} {path} HTTP/1.1" {status} {flags} 0 {rng.randint(40, 2400)} {dur} - '
            f'"10.8.{rng.randint(0, 9)}.{rng.randint(2, 250)}" "app/3.2" "{rng.getrandbits(48):012x}" '
            f'"{upstream_cluster}" "{upstream_host}"')


def klog(t, sev, src, msg) -> str:
    return f"{sev}{t.strftime('%m%d %H:%M:%S.%f')}       1 {src}] {msg}"


def mysql(t, thread, prio, code, msg) -> str:
    return f"{t.strftime('%Y-%m-%dT%H:%M:%S.%f')}Z {thread} [{prio}] [{code}] [Server] {msg}"


def redis(t, role, sym, msg) -> str:
    return f"1:{role} {t.strftime('%d %b %Y %H:%M:%S.')}{t.microsecond // 1000:03d} {sym} {msg}"


def pylog(t, level, logger, msg) -> str:
    return f"{t.strftime('%Y-%m-%d %H:%M:%S')},{t.microsecond // 1000:03d} {level} [{logger}] {msg}"


# ------------------------------------------------------------------------------------------------ helpers
def ticks(rng, start_min: float, end_min: float, every: tuple[float, float]):
    t = T0 + timedelta(minutes=start_min)
    end = T0 + timedelta(minutes=end_min)
    while t < end:
        yield t
        t += timedelta(seconds=rng.uniform(*every))


class Files:
    def __init__(self):
        self.files: dict[str, list[tuple[datetime, str]]] = {}

    def add(self, name: str, t: datetime, line: str) -> None:
        self.files.setdefault(name, []).append((t, line))


def at(minute: float, sec: float = 0.0) -> datetime:
    return T0 + timedelta(minutes=minute, seconds=sec)


# ------------------------------------------------------------------------------------------------ background traffic
def edge_traffic(rng, f: Files, routes, rate=(0.6, 2.0), err=0.01, start=0, end=WINDOW_MIN):
    """envoy edge proxy access log; routes = [(path, cluster, host)]"""
    for t in ticks(rng, start, end, rate):
        path, cluster, host = rng.choice(routes)
        status = 200 if rng.random() > err else rng.choice([404, 401, 499])
        f.add("edge-proxy.log", t, envoy(t, rng, rng.choice(["GET", "GET", "POST"]), path, status, "-", cluster, host))


def logfmt_noise(rng, f: Files, svc, rate=(1.0, 3.0), start=0, end=WINDOW_MIN):
    msgs = [("info", "request handled", {"route": "/v1/entries", "status": 200}),
            ("info", "request handled", {"route": "/v1/balance", "status": 200}),
            ("debug", "cache refresh complete", {"keys": 512}),
            ("info", "health check ok", {}),
            ("warn", "slow request", {"route": "/v1/report", "elapsed_ms": 1300}),
            ("error", "request validation failed", {"field": "currency", "status": 400})]
    for t in ticks(rng, start, end, rate):
        lvl, msg, kv = rng.choices(msgs, weights=[30, 30, 8, 10, 3, 1])[0]
        f.add(f"{svc}.log", t, logfmt(t, lvl, svc, msg, **kv))


def zap_noise(rng, f: Files, svc, rate=(1.0, 3.0), start=0, end=WINDOW_MIN):
    msgs = [("info", "indexed batch", {"docs": 200}), ("info", "served query", {"took_ms": 14}),
            ("debug", "gc cycle", {"heap_mb": 410}), ("warn", "query exceeded soft timeout", {"took_ms": 950}),
            ("error", "client canceled request", {"code": "context canceled"})]
    for t in ticks(rng, start, end, rate):
        lvl, msg, kv = rng.choices(msgs, weights=[30, 35, 10, 3, 1])[0]
        f.add(f"{svc}.log", t, zap(t, lvl, msg, caller=f"{svc.split('-')[0]}/handler.go:{rng.randint(40, 300)}", **kv))


def ecs_noise(rng, f: Files, svc, rate=(1.0, 3.0), start=0, end=WINDOW_MIN):
    msgs = [("INFO", "Completed request", {"http.response.status_code": 200}),
            ("INFO", "Token issued", {"user.id": "u-redacted"}),
            ("WARN", "Deprecated API version used by client", {"client": "mobile-4.1"}),
            ("ERROR", "Invalid credentials supplied", {"http.response.status_code": 401})]
    for t in ticks(rng, start, end, rate):
        lvl, msg, kv = rng.choices(msgs, weights=[40, 15, 3, 2])[0]
        f.add(f"{svc}.log", t, ecs(t, lvl, svc, msg, **kv))


def py_noise(rng, f: Files, svc, logger, rate=(2.0, 5.0), start=0, end=WINDOW_MIN):
    msgs = [("INFO", "job picked up id={id}"), ("INFO", "job completed id={id} in {ms}ms"),
            ("WARNING", "retrying job id={id} after transient error (attempt 1)"), ("DEBUG", "heartbeat ok")]
    for t in ticks(rng, start, end, rate):
        lvl, msg = rng.choices(msgs, weights=[30, 30, 2, 10])[0]
        f.add(f"{svc}.log", t, pylog(t, lvl, logger, msg.format(id=rng.randint(10000, 99999), ms=rng.randint(30, 900))))


def klog_noise(rng, f: Files, start=0, end=WINDOW_MIN):
    msgs = [("I", "reconciler.go:88", "Successfully synced pod {p}"),
            ("I", "kubelet.go:2101", "SyncLoop (PLEG): event for pod {p}"),
            ("W", "reflector.go:441", "watch of *v1.Pod ended with: very short watch")]
    pods = ["ledger-api-7c9d-x1", "search-indexer-55f-k2", "cart-svc-6d8-z9", "auth-svc-9a1-p4"]
    for t in ticks(rng, start, end, (6, 15)):
        sev, src, msg = rng.choices(msgs, weights=[10, 10, 1])[0]
        f.add("kubelet.log", t, klog(t, sev, src, msg.format(p=rng.choice(pods))))


def mysql_noise(rng, f: Files, start=0, end=WINDOW_MIN):
    for t in ticks(rng, start, end, (20, 60)):
        f.add("mysql-primary.log", t, mysql(t, 0, "Note", "MY-010914",
                                            f"Aborted connection {rng.randint(100, 999)} to db: 'ledger' user: 'app' "
                                            "host: '10.8.3.4' (Got an error reading communication packets)"))


def redis_noise(rng, f: Files, start=0, end=WINDOW_MIN):
    for t in ticks(rng, start, end, (40, 90)):
        f.add("redis-cache.log", t, redis(t, "M", "*", "100 changes in 300 seconds. Saving..."))
        t2 = t + timedelta(seconds=1)
        f.add("redis-cache.log", t2, redis(t2, "M", "*", "Background saving terminated with success"))


def syslog_noise(rng, f: Files, host="node-3", start=0, end=WINDOW_MIN):
    for t in ticks(rng, start, end, (30, 80)):
        f.add("syslog.log", t, syslog5424(t, host, "chronyd", 612,
                                          f"Selected source 10.0.0.{rng.randint(2, 4)} (ntp.internal)"))
        t2 = t + timedelta(seconds=rng.uniform(1, 9))
        f.add("syslog.log", t2, syslog5424(t2, host, "systemd", 1, "Started Daily apt download activities.", pri=30))


# ------------------------------------------------------------------------------------------------ scenarios
def hs01_ledger_slow_queries(rng, f):
    """MySQL lock contention -> ledger-api pool exhaustion -> edge 503s. Root: mysql-primary."""
    edge_traffic(rng, f, [("/v1/entries", "ledger", "10.8.3.4:8080"), ("/v1/balance", "ledger", "10.8.3.4:8080")])
    logfmt_noise(rng, f, "ledger-api")
    mysql_noise(rng, f)
    for t in ticks(rng, 24, 44, (4, 9)):
        f.add("mysql-primary.log", t, mysql(t, rng.randint(900, 990), "Warning", "MY-013360",
                                            "InnoDB: Lock wait timeout exceeded; try restarting transaction "
                                            f"(table `ledger`.`entries`, trx {rng.getrandbits(32)})"))
    for t in ticks(rng, 25.5, 44, (1, 3)):
        f.add("ledger-api.log", t, logfmt(t, "error", "ledger-api", "could not acquire db connection",
                                          pool="mysql-ledger", in_use=50, max=50, waited_ms=5000,
                                          err="pool timed out while waiting for an open connection"))
    for t in ticks(rng, 26, 44, (0.8, 2.5)):
        f.add("edge-proxy.log", t, envoy(t, rng, "POST", "/v1/entries", 503, "UT", "ledger", "10.8.3.4:8080",
                                         dur=15000))
    return dict(incident=True, onset=iso(at(24)), root_cause_services=["mysql-primary"],
                root_cause_category="db_connection_pool_exhaustion",
                affected_services=["mysql-primary", "ledger-api", "edge-proxy"], kind="known-type, new wording")


def hs02_indexer_go_oom(rng, f):
    """Go runtime OOM in search-indexer, restarts via kubelet (klog). Root: search-indexer."""
    zap_noise(rng, f, "search-indexer")
    klog_noise(rng, f)
    edge_traffic(rng, f, [("/v2/search", "search", "10.8.5.2:9000")])
    for i, t in enumerate(ticks(rng, 21, 44, (170, 240))):
        f.add("search-indexer.log", t, zap(t, "warn", "heap growing", caller="indexer/merge.go:210",
                                            heap_mb=1800 + 60 * i))
        t1 = t + timedelta(seconds=25)
        f.add("search-indexer.log", t1, "fatal error: runtime: out of memory")
        f.add("search-indexer.log", t1, "")
        f.add("search-indexer.log", t1, "goroutine 812 [running]:")
        f.add("search-indexer.log", t1, "runtime.throw({0x1a2b3c, 0x16})")
        t2 = t1 + timedelta(seconds=1)
        f.add("kubelet.log", t2, klog(t2, "I", "kuberuntime_container.go:709",
                                      'Container exited: pod="search/search-indexer-55f-k2" container="indexer" '
                                      'exitCode=2 reason="Error"'))
        t3 = t1 + timedelta(seconds=12)
        f.add("kubelet.log", t3, klog(t3, "E", "pod_workers.go:1298",
                                      'Error syncing pod, skipping: failed to "StartContainer" for "indexer" with '
                                      'CrashLoopBackOff: "back-off 40s restarting failed container=indexer '
                                      'pod=search-indexer-55f-k2_search"'))
    for t in ticks(rng, 22, 44, (3, 8)):
        f.add("edge-proxy.log", t, envoy(t, rng, "GET", "/v2/search", 503, "UH", "search", "-"))
    return dict(incident=True, onset=iso(at(21)), root_cause_services=["search-indexer"],
                root_cause_category="oom_kill", affected_services=["search-indexer", "edge-proxy"],
                kind="known-type, new wording")


def hs03_payout_cert(rng, f):
    """Partner bank certificate expired; payout-worker (Python) fails every call. Root: payout-worker."""
    py_noise(rng, f, "payout-worker", "payouts.runner")
    logfmt_noise(rng, f, "ledger-api")
    for t in ticks(rng, 18, 44, (3, 7)):
        f.add("payout-worker.log", t, pylog(
            t, "ERROR", "payouts.bank_client",
            "POST https://api.partnerbank.example/v3/transfers failed: SSLError(SSLCertVerificationError(1, "
            "'[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: certificate has expired (_ssl.c:1006)'))"))
    for t in ticks(rng, 19, 44, (20, 40)):
        f.add("payout-worker.log", t, pylog(t, "WARNING", "payouts.runner",
                                            f"payout batch {rng.randint(100, 999)} parked: 0/{rng.randint(20, 80)} "
                                            "transfers succeeded"))
    return dict(incident=True, onset=iso(at(18)), root_cause_services=["payout-worker"],
                root_cause_category="tls_certificate_expired", affected_services=["payout-worker"],
                kind="known-type, new wording")


def hs04_healthy_batch(rng, f):
    """Healthy: noisy nightly batch with retries, client errors and a clean deploy. No incident."""
    py_noise(rng, f, "report-builder", "reports.batch", rate=(0.8, 2.0))
    logfmt_noise(rng, f, "ledger-api")
    edge_traffic(rng, f, [("/v1/entries", "ledger", "10.8.3.4:8080"), ("/v1/reports", "reports", "10.8.9.1:8000")],
                 err=0.03)
    klog_noise(rng, f)
    t = at(20)
    f.add("kubelet.log", t, klog(t, "I", "kuberuntime_manager.go:1005",
                                 'Pulling image "registry.internal/ledger-api:4.8.2" for pod ledger-api-7c9d-x1'))
    for t in ticks(rng, 30, 34, (10, 25)):
        f.add("report-builder.log", t, pylog(t, "WARNING", "reports.batch",
                                             "upstream returned 502, retrying in 2s (attempt 1 of 3)"))
        t2 = t + timedelta(seconds=2.1)
        f.add("report-builder.log", t2, pylog(t2, "INFO", "reports.batch", "retry succeeded"))
    return dict(incident=False, onset=None, root_cause_services=[], root_cause_category=None,
                affected_services=[], kind="healthy")


def hs05_healthy_traffic_spike(rng, f):
    """Healthy: marketing push triples traffic for 10 minutes; latency stays fine. No incident."""
    routes = [("/v1/cart", "cart", "10.8.7.7:8080"), ("/v1/cart/items", "cart", "10.8.7.7:8080")]
    edge_traffic(rng, f, routes, rate=(0.6, 2.0), end=25)
    edge_traffic(rng, f, routes, rate=(0.15, 0.5), start=25, end=35)
    edge_traffic(rng, f, routes, rate=(0.6, 2.0), start=35)
    ecs_noise(rng, f, "cart-svc", rate=(0.8, 2.5), end=25)
    ecs_noise(rng, f, "cart-svc", rate=(0.2, 0.6), start=25, end=35)
    ecs_noise(rng, f, "cart-svc", rate=(0.8, 2.5), start=35)
    for t in ticks(rng, 26, 33, (30, 60)):
        f.add("cart-svc.log", t, ecs(t, "INFO", "cart-svc", "Autoscaler added replica", replicas=rng.randint(4, 8)))
    return dict(incident=False, onset=None, root_cause_services=[], root_cause_category=None,
                affected_services=[], kind="healthy (volume spike)")


def hs06_bad_config_push(rng, f):
    """Ambiguous: config-service pushes a bad value; pricing & cart fail to reload; edge 5xx; unrelated
    network blip at the same time on auth-svc. Root: config-service."""
    edge_traffic(rng, f, [("/v1/quote", "pricing", "10.8.6.1:8080"), ("/v1/cart", "cart", "10.8.7.7:8080"),
                          ("/v1/login", "auth", "10.8.2.2:8443")])
    logfmt_noise(rng, f, "config-service", rate=(5, 12))
    zap_noise(rng, f, "pricing-svc")
    ecs_noise(rng, f, "cart-svc")
    ecs_noise(rng, f, "auth-svc")
    t = at(22)
    f.add("config-service.log", t, logfmt(t, "info", "config-service", "published config revision",
                                          revision=4182, author="ci-bot", keys_changed="upstream.timeout_ms"))
    for t in ticks(rng, 22.2, 44, (5, 12)):
        f.add("pricing-svc.log", t, zap(t, "error", "config reload rejected, keeping last good config",
                                        caller="config/watch.go:77", revision=4182,
                                        error='strconv.Atoi: parsing "1500ms": invalid syntax (key upstream.timeout_ms)'))
    for t in ticks(rng, 22.4, 44, (4, 10)):
        f.add("cart-svc.log", t, ecs(t, "ERROR", "cart-svc", "Configuration reload failed",
                                     **{"error.message": "Value '1500ms' for 'upstream.timeout_ms' is not a valid Int32",
                                        "config.revision": 4182}))
    for t in ticks(rng, 23, 44, (2, 5)):
        f.add("edge-proxy.log", t, envoy(t, rng, "GET", rng.choice(["/v1/quote", "/v1/cart"]), 503, "URX",
                                         rng.choice(["pricing", "cart"]), "-"))
    for t in ticks(rng, 23.5, 25.5, (5, 10)):  # red herring: brief auth network blip
        f.add("auth-svc.log", t, ecs(t, "WARN", "auth-svc", "Upstream connect timeout to user-db, retrying",
                                     **{"peer": "user-db:5432"}))
    return dict(incident=True, onset=iso(at(22)), root_cause_services=["config-service"],
                root_cause_category="novel", affected_services=["config-service", "pricing-svc", "cart-svc",
                                                                "edge-proxy"],
                kind="ambiguous multi-service (bad config push, red herring)")


def hs07_kafka_broker_disk(rng, f):
    """Ambiguous: kafka-2 log dir fills; producers in orders-svc fail; consumer lag grows. Root: kafka-2."""
    logfmt_noise(rng, f, "orders-svc")
    py_noise(rng, f, "shipment-consumer", "shipments.consumer")
    for t in ticks(rng, 0, 44, (20, 50)):
        f.add("kafka-2.log", t, f"[{t.strftime('%Y-%m-%d %H:%M:%S,')}{t.microsecond // 1000:03d}] INFO [Log "
                                f"partition=orders-{rng.randint(0, 5)}, dir=/var/lib/kafka] Rolled new log segment "
                                f"at offset {rng.randint(10**6, 10**7)} (kafka.log.LocalLog)")
    for t in ticks(rng, 19, 21, (20, 40)):
        f.add("kafka-2.log", t, f"[{t.strftime('%Y-%m-%d %H:%M:%S,')}{t.microsecond // 1000:03d}] WARN "
                                "Log directory /var/lib/kafka usage above 95% (kafka.log.LogManager)")
    t = at(21, 10)
    f.add("kafka-2.log", t, f"[{t.strftime('%Y-%m-%d %H:%M:%S,')}{t.microsecond // 1000:03d}] ERROR Error while "
                            "appending records to orders-3 in dir /var/lib/kafka (kafka.server.LogDirFailureChannel)")
    f.add("kafka-2.log", t, "java.io.IOException: No space left on device")
    t = at(21, 12)
    f.add("kafka-2.log", t, f"[{t.strftime('%Y-%m-%d %H:%M:%S,')}{t.microsecond // 1000:03d}] ERROR Shutdown "
                            "broker because all log dirs in /var/lib/kafka have failed (kafka.log.LogManager)")
    for t in ticks(rng, 21.5, 44, (1.5, 4)):
        f.add("orders-svc.log", t, logfmt(t, "error", "orders-svc", "failed to publish order event",
                                          topic="orders", err="kafka: Failed to produce message to topic orders: "
                                          "kafka server: Request exceeded the user-specified time limit"))
    for t in ticks(rng, 23, 44, (30, 60)):
        f.add("shipment-consumer.log", t, pylog(t, "WARNING", "shipments.consumer",
                                                f"consumer lag on orders is {rng.randint(5000, 90000)} messages"))
    return dict(incident=True, onset=iso(at(19)), root_cause_services=["kafka-2"], root_cause_category="disk_full",
                affected_services=["kafka-2", "orders-svc", "shipment-consumer"],
                kind="ambiguous (disk vs kafka lag)")


def hs08_clock_skew_novel(rng, f):
    """Novel, no runbook: node clock jumps; auth-svc rejects tokens (nbf/iat in future). Root: chronyd/node-3."""
    ecs_noise(rng, f, "auth-svc")
    edge_traffic(rng, f, [("/v1/login", "auth", "10.8.2.2:8443"), ("/v1/profile", "profile", "10.8.4.4:8080")])
    syslog_noise(rng, f)
    t = at(23)
    f.add("syslog.log", t, syslog5424(t, "node-3", "chronyd", 612, "Can't synchronise: no selectable sources", 28))
    for t in ticks(rng, 23.5, 44, (60, 120)):
        f.add("syslog.log", t, syslog5424(t, "node-3", "chronyd", 612,
                                          f"System clock wrong by {rng.uniform(280, 330):.6f} seconds, adjustment "
                                          "started", 28))
    for t in ticks(rng, 25, 44, (1.5, 4)):
        f.add("auth-svc.log", t, ecs(t, "ERROR", "auth-svc", "Rejected token: issued in the future",
                                     **{"jwt.iat_skew_s": rng.randint(280, 330), "http.response.status_code": 401}))
    for t in ticks(rng, 25.2, 44, (1.2, 3)):
        f.add("edge-proxy.log", t, envoy(t, rng, "GET", "/v1/profile", 401, "-", "profile", "10.8.4.4:8080"))
    return dict(incident=True, onset=iso(at(23)), root_cause_services=["chronyd", "node-3"],
                root_cause_category="novel", affected_services=["chronyd", "auth-svc", "edge-proxy"],
                kind="novel failure, no runbook")


def hs09_node_local_dns(rng, f):
    """node-local-dns loses upstreams; profile-svc (.NET-ish ECS) cannot resolve. Root: node-local-dns."""
    ecs_noise(rng, f, "profile-svc")
    edge_traffic(rng, f, [("/v1/profile", "profile", "10.8.4.4:8080")])
    for t in ticks(rng, 0, 44, (30, 70)):
        f.add("node-local-dns.log", t, f"{iso(t)} [INFO] 10.8.4.4:51122 - {rng.randint(1000, 65000)} \"A IN "
                                       "user-db.prod.svc.cluster.local. udp 50 false 512\" NOERROR qr,aa,rd 106 "
                                       f"0.000{rng.randint(100, 999)}s")
    for t in ticks(rng, 20, 44, (5, 12)):
        f.add("node-local-dns.log", t, f"{iso(t)} [ERROR] plugin/forward: no healthy upstreams (10.96.0.10:53)")
    for t in ticks(rng, 20.5, 44, (2, 5)):
        f.add("profile-svc.log", t, ecs(t, "ERROR", "profile-svc", "Failed to open connection to user store",
                                        **{"error.type": "System.Net.Sockets.SocketException",
                                           "error.message": "No such host is known. (user-db.prod.svc.cluster.local:5432)"}))
    for t in ticks(rng, 21, 44, (2, 5)):
        f.add("edge-proxy.log", t, envoy(t, rng, "GET", "/v1/profile", 500, "-", "profile", "10.8.4.4:8080"))
    return dict(incident=True, onset=iso(at(20)), root_cause_services=["node-local-dns"],
                root_cause_category="dns_resolution_failure",
                affected_services=["node-local-dns", "profile-svc", "edge-proxy"], kind="known-type, new wording")


def hs10_geocoder_quota(rng, f):
    """Third-party geocoder quota exhausted; geo-client gets 429 JSON bodies; shipping estimates degrade."""
    zap_noise(rng, f, "geo-client")
    logfmt_noise(rng, f, "orders-svc")
    for t in ticks(rng, 17, 44, (0.8, 2.5)):
        f.add("geo-client.log", t, zap(t, "error", "geocode request failed", caller="geo/client.go:133",
                                       provider="maps.example", http_status=429,
                                       body='{"error":{"code":429,"status":"RESOURCE_EXHAUSTED","message":"Quota '
                                            'exceeded for quota metric requests per day"}}'))
    for t in ticks(rng, 18, 44, (8, 20)):
        f.add("orders-svc.log", t, logfmt(t, "warn", "orders-svc", "shipping estimate unavailable, using default",
                                          reason="geo lookup failed"))
    return dict(incident=True, onset=iso(at(17)), root_cause_services=["geo-client"],
                root_cause_category="upstream_rate_limited", affected_services=["geo-client", "orders-svc"],
                kind="known-type, new wording")


def hs11_redis_persist(rng, f):
    """Redis cannot write its RDB snapshot (disk full) -> MISCONF -> writes rejected in cart-svc. Root: redis-cache."""
    redis_noise(rng, f, end=22)
    ecs_noise(rng, f, "cart-svc")
    for t in ticks(rng, 22, 44, (30, 70)):
        f.add("redis-cache.log", t, redis(t, "M", "#", "Write error saving DB on disk: No space left on device"))
        t2 = t + timedelta(seconds=1)
        f.add("redis-cache.log", t2, redis(t2, "M", "#", "Background saving error"))
    for t in ticks(rng, 23, 44, (1.5, 4)):
        f.add("cart-svc.log", t, ecs(t, "ERROR", "cart-svc", "Failed to persist cart",
                                     **{"error.message": "MISCONF Redis is configured to save RDB snapshots, but it's "
                                                         "currently unable to persist to disk. Commands that may modify "
                                                         "the data set are disabled."}))
    return dict(incident=True, onset=iso(at(22)), root_cause_services=["redis-cache"], root_cause_category="disk_full",
                affected_services=["redis-cache", "cart-svc"], kind="ambiguous (redis vs disk)")


def hs12_healthy_maintenance(rng, f):
    """Healthy: planned rolling restart; graceful shutdowns and readiness flaps. No incident."""
    logfmt_noise(rng, f, "ledger-api")
    klog_noise(rng, f)
    edge_traffic(rng, f, [("/v1/entries", "ledger", "10.8.3.4:8080")])
    for i, t in enumerate(ticks(rng, 25, 33, (90, 130))):
        f.add("ledger-api.log", t, logfmt(t, "info", "ledger-api", "received SIGTERM, draining connections",
                                          inflight=rng.randint(0, 12)))
        t2 = t + timedelta(seconds=3)
        f.add("kubelet.log", t2, klog(t2, "W", "prober.go:104",
                                      f'Readiness probe failed for pod ledger-api-7c9d-r{i}: Get '
                                      '"http://10.8.3.4:8080/ready": dial tcp 10.8.3.4:8080: connect: connection refused'))
        t3 = t + timedelta(seconds=14)
        f.add("ledger-api.log", t3, logfmt(t3, "info", "ledger-api", "server started", port=8080))
    return dict(incident=False, onset=None, root_cause_services=[], root_cause_category=None,
                affected_services=[], kind="healthy (planned restarts)")


SCENARIOS = [hs01_ledger_slow_queries, hs02_indexer_go_oom, hs03_payout_cert, hs04_healthy_batch,
             hs05_healthy_traffic_spike, hs06_bad_config_push, hs07_kafka_broker_disk, hs08_clock_skew_novel,
             hs09_node_local_dns, hs10_geocoder_quota, hs11_redis_persist, hs12_healthy_maintenance]


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    manifest = []
    for i, fn in enumerate(SCENARIOS):
        sid = fn.__name__
        rng = random.Random(7000 + i)
        files = Files()
        truth = fn(rng, files)
        truth = {"id": sid, "description": (fn.__doc__ or "").strip(), **truth}
        d = OUT / sid / "logs"
        d.mkdir(parents=True)
        for name, lines in sorted(files.files.items()):
            lines.sort(key=lambda x: x[0])  # stable: equal timestamps keep insertion order
            (d / name).write_text("\n".join(text for _, text in lines) + "\n")
        (OUT / sid / "truth.json").write_text(json.dumps(truth, indent=2) + "\n")
    for p in sorted(OUT.rglob("*")):
        if p.is_file():
            manifest.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(OUT)}")
    (OUT / "MANIFEST.sha256").write_text("\n".join(manifest) + "\n")
    print(f"wrote {len(SCENARIOS)} held-out scenarios to {OUT}")


if __name__ == "__main__":
    main()
