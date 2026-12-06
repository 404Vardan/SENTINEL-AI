#!/usr/bin/env python3
"""Generate the SECOND frozen held-out scenario set (eval/heldout2/scenarios/).

Why a second set: the first held-out set (eval/heldout/) exposed a false positive on a healthy traffic spike
(hs05). Fixing that failure and then re-measuring on the same set would be tuning on the test. This set was
written and frozen BEFORE the fix, with new dates, service names and wording, and its v0.2 baseline is recorded
before any detector change.

Honesty note: it was written by the same developer (an AI agent) who builds the detectors, *knowing* which
failure mode the next change targets. It therefore deliberately contains several healthy volume changes and an
incident that starts during a spike, so a fix that simply ignores volume changes is penalised. It is a targeted
test, not an unbiased sample of real incidents.

Formats are reused from the first builder; scenarios, names, dates and wording are new.
"""

from __future__ import annotations

import hashlib
import json
import random
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "heldout"))
import build_heldout as fmt  # noqa: E402  (format helpers only: envoy/logfmt/zap/ecs/pylog/syslog/klog)

OUT = Path(__file__).resolve().parent / "scenarios"
T0 = datetime(2027, 1, 14, 16, 0, 0, tzinfo=timezone.utc)
WINDOW_MIN = 40


def at(minute: float, sec: float = 0.0) -> datetime:
    return T0 + timedelta(minutes=minute, seconds=sec)


def ticks(rng, start_min, end_min, every):
    t, end = at(start_min), at(end_min)
    while t < end:
        yield t
        t += timedelta(seconds=rng.uniform(*every))


def ramp_ticks(rng, start_min, end_min, every, mult):
    """Like ticks(), but the gap shrinks by mult(minute) (traffic multiplier as a function of time)."""
    t, end = at(start_min), at(end_min)
    while t < end:
        yield t
        m = mult((t - T0).total_seconds() / 60)
        t += timedelta(seconds=rng.uniform(*every) / max(m, 0.05))


class Files:
    def __init__(self):
        self.files: dict[str, list[tuple[datetime, str]]] = {}

    def add(self, name, t, line):
        self.files.setdefault(name, []).append((t, line))


# ------------------------------------------------------------------------------------------------ background
def gateway(rng, f, routes, mult=lambda m: 1.0, err=0.01, every=(0.5, 1.6), start=0, end=WINDOW_MIN):
    """envoy access log for 'api-gateway'; 4xx/499 noise is proportional to traffic."""
    for t in ramp_ticks(rng, start, end, every, mult):
        path, cluster, host = rng.choice(routes)
        status = 200 if rng.random() > err else rng.choice([404, 401, 429, 499])
        f.add("api-gateway.log", t, fmt.envoy(t, rng, rng.choice(["GET", "GET", "POST"]), path, status, "-", cluster,
                                              host))


def logfmt_app(rng, f, svc, mult=lambda m: 1.0, every=(0.8, 2.5), start=0, end=WINDOW_MIN):
    msgs = [("info", "handled request", {"path": "/api/items", "code": 200}),
            ("info", "handled request", {"path": "/api/cart", "code": 200}),
            ("debug", "refreshed price cache", {"entries": 2048}),
            ("warn", "request took longer than budget", {"path": "/api/search", "ms": 1800}),
            ("error", "rejected malformed payload", {"code": 422})]
    for t in ramp_ticks(rng, start, end, every, mult):
        lvl, msg, kv = rng.choices(msgs, weights=[30, 30, 6, 3, 1])[0]
        f.add(f"{svc}.log", t, fmt.logfmt(t, lvl, svc, msg, **kv))


def zap_app(rng, f, svc, mult=lambda m: 1.0, every=(0.8, 2.5), start=0, end=WINDOW_MIN):
    msgs = [("info", "scored candidates", {"n": 50}), ("info", "served recommendation", {"took_ms": 21}),
            ("debug", "model weights cached", {}), ("warn", "feature store slow", {"took_ms": 700}),
            ("error", "request aborted by client", {"err": "context canceled"})]
    for t in ramp_ticks(rng, start, end, every, mult):
        lvl, msg, kv = rng.choices(msgs, weights=[30, 30, 6, 3, 1])[0]
        f.add(f"{svc}.log", t, fmt.zap(t, lvl, msg, caller=f"{svc}/svc.go:{rng.randint(20, 400)}", **kv))


def ecs_app(rng, f, svc, mult=lambda m: 1.0, every=(1.0, 3.0), start=0, end=WINDOW_MIN):
    msgs = [("INFO", "Order lookup served", {"http.response.status_code": 200}),
            ("INFO", "Report page rendered", {"http.response.status_code": 200}),
            ("WARN", "Retrying idempotent call", {"attempt": 1}),
            ("ERROR", "Request rejected: missing tenant header", {"http.response.status_code": 400})]
    for t in ramp_ticks(rng, start, end, every, mult):
        lvl, msg, kv = rng.choices(msgs, weights=[40, 20, 3, 1])[0]
        f.add(f"{svc}.log", t, fmt.ecs(t, lvl, svc, msg, **kv))


def py_worker(rng, f, svc, logger, every=(2.0, 5.0), start=0, end=WINDOW_MIN):
    msgs = [("INFO", "task {id} started"), ("INFO", "task {id} finished in {ms} ms"),
            ("WARNING", "task {id} retried after transient failure"), ("DEBUG", "worker alive")]
    for t in ticks(rng, start, end, every):
        lvl, msg = rng.choices(msgs, weights=[30, 30, 2, 8])[0]
        f.add(f"{svc}.log", t, fmt.pylog(t, lvl, logger, msg.format(id=rng.randint(1000, 9999), ms=rng.randint(20, 800))))


ROUTES = [("/api/items", "catalog", "10.20.1.5:8080"), ("/api/cart", "basket", "10.20.1.9:8080"),
          ("/api/orders", "orderbook", "10.20.2.3:8080")]


def spike(lo, hi, factor):
    return lambda m: factor if lo <= m < hi else 1.0


# ------------------------------------------------------------------------------------------------ healthy
def h2s01_healthy_flash_sale(rng, f):
    """Healthy: a flash sale multiplies traffic by 4 for 12 minutes. Error and warning counts rise in proportion
    to traffic (same ratio as before). No incident."""
    m = spike(18, 30, 4.0)
    gateway(rng, f, ROUTES, mult=m)
    logfmt_app(rng, f, "basket", mult=m)
    zap_app(rng, f, "recommender", mult=m)
    return dict(incident=False, onset=None, root_cause_services=[], root_cause_category=None, affected_services=[],
                kind="healthy (volume spike, proportional errors)")


def h2s02_healthy_daily_ramp(rng, f):
    """Healthy: morning ramp, traffic grows steadily to about 3x over the window with a constant error ratio."""
    m = lambda x: 1.0 + 2.0 * x / WINDOW_MIN  # noqa: E731
    gateway(rng, f, ROUTES, mult=m)
    ecs_app(rng, f, "orderbook", mult=m)
    return dict(incident=False, onset=None, root_cause_services=[], root_cause_category=None, affected_services=[],
                kind="healthy (gradual volume ramp)")


def h2s03_healthy_cron_bursts(rng, f):
    """Healthy: a reconciliation cron runs every 5 minutes from the start and logs a burst of work, including a
    few retry warnings, each time. Same pattern throughout. No incident."""
    gateway(rng, f, ROUTES)
    py_worker(rng, f, "reconciler", "reconcile.runner")
    for k in range(0, WINDOW_MIN, 5):
        for t in ticks(rng, k + 0.5, k + 1.5, (0.2, 0.6)):
            f.add("reconciler.log", t, fmt.pylog(t, "INFO", "reconcile.batch", f"matched ledger row {rng.randint(1, 10**6)}"))
        for t in ticks(rng, k + 0.6, k + 1.4, (6, 14)):
            f.add("reconciler.log", t, fmt.pylog(t, "WARNING", "reconcile.batch",
                                                 f"row {rng.randint(1, 10**6)} locked, will retry next run"))
    return dict(incident=False, onset=None, root_cause_services=[], root_cause_category=None, affected_services=[],
                kind="healthy (periodic bursts)")


def h2s04_healthy_rolling_release(rng, f):
    """Healthy: a rolling release at minute 22. New INFO start-up lines appear once per pod; no errors follow."""
    gateway(rng, f, ROUTES)
    logfmt_app(rng, f, "catalog")
    for i, t in enumerate(ticks(rng, 22, 25, (20, 40))):
        f.add("catalog.log", t, fmt.logfmt(t, "info", "catalog", "starting server", version="5.12.0", pod=f"catalog-{i}"))
        t2 = t + timedelta(seconds=2)
        f.add("catalog.log", t2, fmt.logfmt(t2, "info", "catalog", "listening", addr=":8080"))
    return dict(incident=False, onset=None, root_cause_services=[], root_cause_category=None, affected_services=[],
                kind="healthy (release, informational only)")


def h2s05_healthy_double_spike(rng, f):
    """Healthy: two short marketing pushes (3x for 4 minutes each). Proportional 4xx noise and slow-request
    warnings. No incident."""
    m = lambda x: 3.0 if (14 <= x < 18 or 28 <= x < 32) else 1.0  # noqa: E731
    gateway(rng, f, ROUTES, mult=m, err=0.02)
    logfmt_app(rng, f, "basket", mult=m)
    return dict(incident=False, onset=None, root_cause_services=[], root_cause_category=None, affected_services=[],
                kind="healthy (repeated volume spikes)")


# ------------------------------------------------------------------------------------------------ incidents
def h2i06_bad_release_orderbook(rng, f):
    """Bad release: orderbook 7.3.0 rolls out at minute 21 and every order write throws; the gateway returns 500s.
    Root: orderbook."""
    gateway(rng, f, ROUTES)
    ecs_app(rng, f, "orderbook")
    t = at(21)
    f.add("orderbook.log", t, fmt.ecs(t, "INFO", "orderbook", "Rolling update complete", **{"service.version": "7.3.0"}))
    for t in ticks(rng, 21.4, WINDOW_MIN, (0.8, 2.2)):
        f.add("orderbook.log", t, fmt.ecs(t, "ERROR", "orderbook", "Unhandled exception in POST /orders",
                                          **{"error.type": "System.NullReferenceException",
                                             "error.message": "Object reference not set to an instance of an object",
                                             "service.version": "7.3.0"}))
    for t in ticks(rng, 21.5, WINDOW_MIN, (1.0, 2.5)):
        f.add("api-gateway.log", t, fmt.envoy(t, rng, "POST", "/api/orders", 500, "-", "orderbook", "10.20.2.3:8080"))
    return dict(incident=True, onset=fmt.iso(at(21)), root_cause_services=["orderbook"],
                root_cause_category="bad_deployment", affected_services=["orderbook", "api-gateway"],
                kind="known-type, new wording")


def h2i07_recommender_memory_leak(rng, f):
    """Memory leak: recommender heap grows from minute 16, GC pressure warnings, then the Go runtime runs out of
    memory and the pod restarts repeatedly; the gateway sees 502s. Root: recommender."""
    gateway(rng, f, ROUTES + [("/api/recs", "recommender", "10.20.3.7:8080")])
    zap_app(rng, f, "recommender", end=27)
    for i, t in enumerate(ticks(rng, 16, 27, (25, 45))):
        f.add("recommender.log", t, fmt.zap(t, "warn", "heap above soft limit", caller="runtime/mem.go:88",
                                            heap_mb=900 + 120 * i, limit_mb=2048))
    for k, t in enumerate(ticks(rng, 27, WINDOW_MIN, (60, 90))):
        f.add("recommender.log", t, "fatal error: runtime: out of memory")
        t2 = t + timedelta(seconds=1)
        f.add("recommender.log", t2, fmt.zap(t2, "info", "service starting", caller="main.go:40", restart=k + 1))
    for t in ticks(rng, 27.1, WINDOW_MIN, (1.0, 3.0)):
        f.add("api-gateway.log", t, fmt.envoy(t, rng, "GET", "/api/recs", 502, "UC", "recommender", "10.20.3.7:8080"))
    return dict(incident=True, onset=fmt.iso(at(16)), root_cause_services=["recommender"], root_cause_category="oom_kill",
                affected_services=["recommender", "api-gateway"], kind="known-type, gradual onset")


def h2i08_replica_disk_full(rng, f):
    """Disk full: the reporting database replica's volume fills at minute 23; replication stops and the reporting
    service's queries fail. Root: pg-replica."""
    gateway(rng, f, ROUTES)
    ecs_app(rng, f, "reporting")
    for t in ticks(rng, 0, WINDOW_MIN, (20, 50)):
        f.add("pg-replica.log", t, f"{t.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]} UTC [2211] LOG:  restartpoint complete: "
                                   f"wrote {rng.randint(20, 400)} buffers")
    for t in ticks(rng, 23, WINDOW_MIN, (5, 12)):
        f.add("pg-replica.log", t, f"{t.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]} UTC [2211] PANIC:  could not write to "
                                   "file \"pg_wal/xlogtemp.2211\": No space left on device")
    for t in ticks(rng, 23.5, WINDOW_MIN, (1.5, 4.0)):
        f.add("reporting.log", t, fmt.ecs(t, "ERROR", "reporting", "Query failed against replica",
                                          **{"db.instance": "pg-replica", "error.message": "server closed the connection "
                                                                                           "unexpectedly"}))
    return dict(incident=True, onset=fmt.iso(at(23)), root_cause_services=["pg-replica"], root_cause_category="disk_full",
                affected_services=["pg-replica", "reporting"], kind="known-type, new wording")


def h2i09_internal_cert_expired(rng, f):
    """TLS: the internal certificate of the 'stockkeeper' service expires at minute 20; its callers fail the TLS
    handshake. Root: stockkeeper (its certificate)."""
    gateway(rng, f, ROUTES)
    logfmt_app(rng, f, "basket")
    for t in ticks(rng, 0, WINDOW_MIN, (5, 12)):
        f.add("stockkeeper.log", t, fmt.logfmt(t, "info", "stockkeeper", "stock level synced", sku=rng.randint(1, 9999)))
    for t in ticks(rng, 20, WINDOW_MIN, (1.0, 3.0)):
        f.add("basket.log", t, fmt.logfmt(t, "error", "basket", "stock check failed", upstream="stockkeeper",
                                          err="tls: failed to verify certificate: x509: certificate has expired or is "
                                              "not yet valid"))
    return dict(incident=True, onset=fmt.iso(at(20)), root_cause_services=["stockkeeper"],
                root_cause_category="tls_certificate_expired", affected_services=["basket", "stockkeeper"],
                kind="ambiguous (fault visible only in callers)")


def h2i10_pool_exhaustion_during_spike(rng, f):
    """Incident during a spike: traffic triples at minute 14 (healthy so far); at minute 22 the primary database
    starts refusing new connections and the API's pool is exhausted. Root: pg-main. A fix that ignores volume
    changes wholesale would miss this."""
    m = spike(14, WINDOW_MIN, 3.0)
    gateway(rng, f, ROUTES, mult=m)
    logfmt_app(rng, f, "orderbook-api", mult=m)
    for t in ticks(rng, 0, WINDOW_MIN, (20, 50)):
        f.add("pg-main.log", t, f"{t.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]} UTC [88] LOG:  checkpoint complete")
    for t in ticks(rng, 22, WINDOW_MIN, (3, 8)):
        f.add("pg-main.log", t, f"{t.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]} UTC [{rng.randint(4000, 9000)}] FATAL:  "
                                "remaining connection slots are reserved for non-replication superuser connections")
    for t in ticks(rng, 22.3, WINDOW_MIN, (0.8, 2.0)):
        f.add("orderbook-api.log", t, fmt.logfmt(t, "error", "orderbook-api", "timed out acquiring connection",
                                                 pool="pg-main", active=80, max=80, wait_ms=3000))
    return dict(incident=True, onset=fmt.iso(at(22)), root_cause_services=["pg-main"],
                root_cause_category="db_connection_pool_exhaustion", affected_services=["pg-main", "orderbook-api"],
                kind="ambiguous (incident during a volume spike)")


def h2i11_flag_service_bad_payload(rng, f):
    """Novel: the feature-flag service starts serving a truncated JSON document at minute 19; every consumer
    fails to parse flags and falls back to defaults, breaking checkout pricing. No runbook. Root: flagd."""
    gateway(rng, f, ROUTES)
    logfmt_app(rng, f, "basket")
    for t in ticks(rng, 0, WINDOW_MIN, (10, 20)):
        f.add("flagd.log", t, fmt.zap(t, "info", "flag configuration served", caller="flagd/serve.go:61", bytes=18432))
    t = at(19)
    f.add("flagd.log", t, fmt.zap(t, "info", "flag configuration reloaded", caller="flagd/sync.go:120", source="s3"))
    for t in ticks(rng, 19.2, WINDOW_MIN, (10, 20)):
        f.add("flagd.log", t, fmt.zap(t, "info", "flag configuration served", caller="flagd/serve.go:61", bytes=4096))
    for t in ticks(rng, 19.3, WINDOW_MIN, (1.0, 3.0)):
        f.add("basket.log", t, fmt.logfmt(t, "error", "basket", "could not decode feature flags from flagd",
                                          err="unexpected end of JSON input", fallback="defaults"))
    return dict(incident=True, onset=fmt.iso(at(19)), root_cause_services=["flagd"], root_cause_category="novel",
                affected_services=["flagd", "basket"], kind="novel")


def h2i12_search_cluster_slow(rng, f):
    """Dependency slowdown: the search cluster's node 'search-data-2' starts long GC pauses at minute 24; the
    catalog service times out calling it and the gateway returns 504s. Root: search-data-2."""
    gateway(rng, f, ROUTES)
    logfmt_app(rng, f, "catalog")
    for t in ticks(rng, 0, WINDOW_MIN, (15, 30)):
        f.add("search-data-2.log", t, f"[{t.strftime('%Y-%m-%dT%H:%M:%S,%f')[:-3]}][INFO ][o.e.c.r.a.DiskThresholdMonitor] "
                                      "[search-data-2] low disk watermark not exceeded")
    for t in ticks(rng, 24, WINDOW_MIN, (6, 15)):
        f.add("search-data-2.log", t, f"[{t.strftime('%Y-%m-%dT%H:%M:%S,%f')[:-3]}][WARN ][o.e.m.j.JvmGcMonitorService] "
                                      f"[search-data-2] [gc][{rng.randint(1000, 9000)}] overhead, spent "
                                      f"[{rng.randint(8, 20)}s] collecting in the last [{rng.randint(20, 30)}s]")
    for t in ticks(rng, 24.5, WINDOW_MIN, (1.0, 3.0)):
        f.add("catalog.log", t, fmt.logfmt(t, "error", "catalog", "search request failed", upstream="search-data-2",
                                           err="context deadline exceeded", timeout_ms=2000))
    for t in ticks(rng, 24.6, WINDOW_MIN, (1.5, 4.0)):
        f.add("api-gateway.log", t, fmt.envoy(t, rng, "GET", "/api/items", 504, "UT", "catalog", "10.20.1.5:8080",
                                              dur=15000))
    return dict(incident=True, onset=fmt.iso(at(24)), root_cause_services=["search-data-2"],
                root_cause_category="novel", affected_services=["search-data-2", "catalog", "api-gateway"],
                kind="ambiguous (slow dependency, no runbook)")


SCENARIOS = [h2s01_healthy_flash_sale, h2s02_healthy_daily_ramp, h2s03_healthy_cron_bursts,
             h2s04_healthy_rolling_release, h2s05_healthy_double_spike, h2i06_bad_release_orderbook,
             h2i07_recommender_memory_leak, h2i08_replica_disk_full, h2i09_internal_cert_expired,
             h2i10_pool_exhaustion_during_spike, h2i11_flag_service_bad_payload, h2i12_search_cluster_slow]


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    for i, fn in enumerate(SCENARIOS):
        sid = fn.__name__
        rng = random.Random(91000 + i)
        files = Files()
        truth = {"id": sid, "description": " ".join((fn.__doc__ or "").split()), **fn(rng, files)}
        d = OUT / sid / "logs"
        d.mkdir(parents=True)
        for name, lines in sorted(files.files.items()):
            lines.sort(key=lambda x: x[0])
            (d / name).write_text("\n".join(text for _, text in lines) + "\n")
        (OUT / sid / "truth.json").write_text(json.dumps(truth, indent=2) + "\n")
    manifest = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(OUT)}"
                for p in sorted(OUT.rglob("*")) if p.is_file()]
    (OUT / "MANIFEST.sha256").write_text("\n".join(manifest) + "\n")
    print(f"wrote {len(SCENARIOS)} held-out-2 scenarios to {OUT}")


if __name__ == "__main__":
    main()
