"""Multi-format log parsing and normalization.

Supported: JSON lines, ``<iso-ts> LEVEL [service] msg``, nginx/apache combined access logs,
Kubernetes event lines, PostgreSQL logs, CoreDNS logs, generic lines containing a level keyword.
Continuation lines (stack traces) are folded into the preceding event.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import UTC, datetime

from sentinel.pipeline.models import LogEvent
from sentinel.pipeline.sanitize import clean, redact, scan_injection

MAX_LINE_LEN = 8_000

ISO = r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)"
RE_PLAIN = re.compile(ISO + r"\s+(TRACE|DEBUG|INFO|NOTICE|WARN|WARNING|ERROR|FATAL|CRITICAL)\s+\[([\w.-]+)\]\s+(.*)$")
RE_NGINX = re.compile(
    r'^(\S+) \S+ \S+ \[([^\]]+)\] "(\S+) (\S+) [^"]*" (\d{3}) (\d+|-)(?: "[^"]*" "[^"]*")?(.*)$')
RE_K8S = re.compile(ISO + r"\s+(Normal|Warning)\s+(\w+)\s+(\S+/\S+)\s+(.*)$")
RE_PG = re.compile(ISO + r"\s+\[(\d+)\]\s+(LOG|DEBUG\d?|INFO|NOTICE|WARNING|ERROR|FATAL|PANIC):\s+(.*)$")
RE_BRACKET_LEVEL = re.compile(ISO + r"\s+\[(DEBUG|INFO|WARN|WARNING|ERROR|FATAL)\]\s+(.*)$")
RE_ANY_TS = re.compile(ISO)
RE_ANY_LEVEL = re.compile(r"\b(TRACE|DEBUG|INFO|WARN|WARNING|ERROR|FATAL|CRITICAL|PANIC)\b")
RE_CONTINUATION = re.compile(r"^(\s+|at\s|Caused by:|\.\.\. \d+ more|Traceback |  File )")
# additional formats (v0.2): envoy access log, RFC 5424 syslog, klog, MySQL error log, Redis, logfmt
RE_ENVOY = re.compile(r'^\[' + ISO + r'\] "(\S+) (\S+) [^"]*" (\d{3}) (\S+) .*"([^"]*)" "([^"]*)"\s*$')
RE_SYSLOG5424 = re.compile(r"^<(\d{1,3})>1 " + ISO + r" (\S+) (\S+) (\S+) \S+ (?:-|\[.*?\]) ?(.*)$")
RE_KLOG = re.compile(r"^([IWEF])(\d{2})(\d{2}) (\d{2}:\d{2}:\d{2}\.\d+)\s+\d+ ([\w./-]+:\d+)\] (.*)$")
RE_MYSQL = re.compile(ISO + r"\s+\d+\s+\[(Note|Warning|Error|System|ERROR|Warning)\]\s+\[(MY-\d+)\]\s+\[\w+\]\s+(.*)$")
RE_REDIS = re.compile(r"^\d+:[MSCX] (\d{2} \w{3} \d{4} \d{2}:\d{2}:\d{2}\.\d+) ([.\-*#]) (.*)$")
RE_LOGFMT_PAIR = re.compile(r'([\w.@-]+)=("(?:[^"\\]|\\.)*"|\S*)')
RE_DOTTED_LOGGER = re.compile(r"^[a-z_][\w]*(\.[a-z_][\w]*)+$")

LEVEL_MAP = {
    "TRACE": "DEBUG", "DEBUG": "DEBUG", "LOG": "INFO", "INFO": "INFO", "NOTICE": "INFO",
    "WARN": "WARN", "WARNING": "WARN", "ERROR": "ERROR", "FATAL": "CRITICAL", "CRITICAL": "CRITICAL",
    "PANIC": "CRITICAL", "Normal": "INFO", "Warning": "WARN", "ERR": "ERROR", "CRIT": "CRITICAL",
    "Note": "INFO", "System": "INFO", "Error": "ERROR", "DPANIC": "CRITICAL",
}
KLOG_LEVEL = {"I": "INFO", "W": "WARN", "E": "ERROR", "F": "CRITICAL"}
REDIS_LEVEL = {".": "DEBUG", "-": "DEBUG", "*": "INFO", "#": "WARN"}
# RFC 5424 severity (PRI % 8): 0-2 emergency/alert/critical, 3 error, 4 warning, 5-6 notice/info, 7 debug
SYSLOG_LEVEL = ["CRITICAL", "CRITICAL", "CRITICAL", "ERROR", "WARN", "INFO", "INFO", "DEBUG"]
ERROR_KEYS = ("error.message", "err", "error", "exception", "reason")
LEVEL_RANK = {"DEBUG": 0, "INFO": 1, "WARN": 2, "ERROR": 3, "CRITICAL": 4}

_MASKS = [
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE), "<uuid>"),
    (re.compile(r"\b\d{1,3}(\.\d{1,3}){3}(:\d+)?\b"), "<ip>"),
    (re.compile(r"\b[0-9a-f]{8,}\b", re.IGNORECASE), "<hex>"),
    (re.compile(r"'[^']*'|\"[^\"]*\""), "<str>"),
    (re.compile(r"\d+"), "<n>"),
]


def template_of(message: str) -> str:
    t = message
    for pattern, repl in _MASKS:
        t = pattern.sub(repl, t)
    return t[:300]


def norm_ts(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().replace(",", ".")
    if re.fullmatch(r"\d{9,13}(\.\d+)?", v):  # epoch seconds (or milliseconds)
        x = float(v)
        dt = datetime.fromtimestamp(x / 1000 if x > 1e11 else x, tz=UTC)
        return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"
    for fmt in ("%d/%b/%Y:%H:%M:%S %z", "%d %b %Y %H:%M:%S.%f"):
        try:
            dt = datetime.strptime(v, fmt)
            dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
            return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"
        except ValueError:
            pass
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    dt = dt.astimezone(UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def service_from_file(name: str) -> str:
    stem = re.sub(r"\.(log|txt|jsonl|json)$", "", name)
    stem = re.sub(r"-(access|error|app|server)$", "", stem)
    return stem or "unknown"


def workload_from_k8s_object(obj: str) -> str:
    kind, _, name = obj.partition("/")
    if kind == "pod":
        parts = name.split("-")
        if len(parts) > 2:
            return "-".join(parts[:-2])
    return name if kind in ("deployment", "pod", "statefulset", "daemonset", "replicaset") else obj


def _with_error(msg: str, attrs: dict) -> str:
    """Structured logs often keep the cause in a separate field: append it so it is part of the message."""
    for k in ERROR_KEYS:
        v = attrs.get(k)
        if isinstance(v, str) and v and v not in msg:
            return f"{msg}: {v}"
    return msg


def _parse_line(text: str, fallback_service: str) -> tuple[str | None, str, str, str, dict]:
    """Return (ts, level, service, message, attrs)."""
    s = text.strip()
    if s.startswith("{") and s.endswith("}"):
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            obj = None
        if isinstance(obj, dict):
            ts = obj.get("ts") or obj.get("timestamp") or obj.get("time") or obj.get("@timestamp")
            level = str(obj.get("level") or obj.get("log.level") or obj.get("severity") or obj.get("lvl")
                        or "INFO").upper()
            service = str(obj.get("service") or obj.get("service.name") or obj.get("app") or obj.get("logger")
                          or fallback_service)
            msg = str(obj.get("msg") or obj.get("message") or obj.get("error") or s)
            attrs = {k: v for k, v in obj.items() if k not in {"ts", "timestamp", "time", "@timestamp", "level",
                                                               "log.level", "severity", "lvl", "service",
                                                               "service.name", "app", "msg", "message"}}
            return norm_ts(str(ts) if ts else None), LEVEL_MAP.get(level, "INFO"), service, _with_error(msg, attrs), attrs
    if m := RE_K8S.match(s):
        ts, typ, reason, obj, msg = m.groups()
        return norm_ts(ts), LEVEL_MAP[typ], workload_from_k8s_object(obj), f"{reason} {obj} {msg}", {
            "k8s_reason": reason, "k8s_object": obj}
    if m := RE_PG.match(s):
        ts, pid, lvl, msg = m.groups()
        level = LEVEL_MAP.get(re.sub(r"\d", "", lvl), "INFO")
        return norm_ts(ts), level, fallback_service, f"{lvl}: {msg}", {"pid": int(pid)}
    if m := RE_PLAIN.match(s):
        ts, lvl, svc, msg = m.groups()
        if RE_DOTTED_LOGGER.match(svc):  # a dotted logger name (e.g. Python "payouts.bank_client"), not a service
            return norm_ts(ts), LEVEL_MAP.get(lvl, "INFO"), fallback_service, msg, {"logger": svc}
        return norm_ts(ts), LEVEL_MAP.get(lvl, "INFO"), svc, msg, {}
    if m := RE_ENVOY.match(s):
        ts, method, path, status, flags, cluster, host = m.groups()
        st = int(status)
        level = "ERROR" if st >= 500 else "WARN" if st in (408, 429) else "INFO"
        attrs = {"status": st, "method": method, "path": path, "response_flags": flags}
        if cluster and cluster != "-":
            attrs["upstream"] = cluster
        if host and host != "-":
            attrs["upstream_host"] = host
        return norm_ts(ts), level, fallback_service, f"{method} {path} {status} {flags}", attrs
    if m := RE_SYSLOG5424.match(s):
        pri, ts, host, app, _pid, msg = m.groups()
        return norm_ts(ts), SYSLOG_LEVEL[int(pri) % 8], app, msg, {"host": host}
    if m := RE_KLOG.match(s):
        sev, month, day, clock, src, msg = m.groups()  # klog has no year: filled in by fill_partial_timestamps
        return None, KLOG_LEVEL[sev], fallback_service, msg, {"source": src, "partial_ts": f"{month}-{day}T{clock}"}
    if m := RE_MYSQL.match(s):
        ts, lvl, code, msg = m.groups()
        return norm_ts(ts), LEVEL_MAP.get(lvl, "INFO"), fallback_service, msg, {"code": code}
    if m := RE_REDIS.match(s):
        ts, sym, msg = m.groups()
        return norm_ts(ts), REDIS_LEVEL[sym], fallback_service, msg, {}
    if (pairs := dict(RE_LOGFMT_PAIR.findall(s))) and len(pairs) >= 3 and ({"level", "lvl"} & pairs.keys()) and (
            {"msg", "message"} & pairs.keys()):
        kv = {k: (v[1:-1].replace('\\"', '"') if v.startswith('"') else v) for k, v in pairs.items()}
        ts = kv.pop("time", None) or kv.pop("ts", None) or kv.pop("timestamp", None)
        level = (kv.pop("level", None) or kv.pop("lvl", None) or "info").upper()
        service = kv.pop("svc", None) or kv.pop("service", None) or kv.pop("app", None) or fallback_service
        msg = kv.pop("msg", None) or kv.pop("message", None) or ""
        return norm_ts(ts), LEVEL_MAP.get(level, "INFO"), service, _with_error(msg, kv), kv
    if m := RE_BRACKET_LEVEL.match(s):
        ts, lvl, msg = m.groups()
        return norm_ts(ts), LEVEL_MAP.get(lvl, "INFO"), fallback_service, msg, {}
    if m := RE_NGINX.match(s):
        _ip, ts, method, path, status, _size, rest = m.groups()
        st = int(status)
        level = "ERROR" if st >= 500 else "WARN" if st in (408, 429) else "INFO"
        attrs = {"status": st, "method": method, "path": path}
        if um := re.search(r"upstream=([\w.-]+)", rest or ""):
            attrs["upstream"] = um.group(1)
        return norm_ts(ts), level, fallback_service, f"{method} {path} {status}", attrs
    ts_m = RE_ANY_TS.search(s)
    lvl_m = RE_ANY_LEVEL.search(s)
    return (norm_ts(ts_m.group(1)) if ts_m else None, LEVEL_MAP.get(lvl_m.group(1), "INFO") if lvl_m else "INFO",
            fallback_service, s, {})


def parse_log(name: str, text: str) -> tuple[list[LogEvent], int, int]:
    """Parse one log file. Returns (events, total_lines, redaction_count)."""
    fallback_service = service_from_file(name)
    events: list[LogEvent] = []
    redactions = 0
    lines = text.splitlines()
    for idx, rawline in enumerate(lines, start=1):
        line = clean(rawline)[:MAX_LINE_LEN]
        if not line.strip():
            continue
        line, n = redact(line)
        redactions += n
        if events and RE_CONTINUATION.match(line) and not RE_ANY_TS.match(line.strip()):
            prev = events[-1]
            prev.raw += "\n" + line
            prev.injection = sorted(set(prev.injection) | set(scan_injection(line)))
            continue
        ts, level, service, msg, attrs = _parse_line(line, fallback_service)
        if ts is None and "partial_ts" not in attrs:
            prev_ts = next((e.ts for e in reversed(events) if e.ts), None)
            if prev_ts:  # an untimestamped line (e.g. "fatal error: ...") belongs to the time of the line before it
                ts, attrs = prev_ts, {**attrs, "ts_inherited": True}
        events.append(LogEvent(
            id=f"L:{name}:{idx}", file=name, line_no=idx, ts=ts, level=level, service=service,
            message=msg, raw=line, template=template_of(msg), attrs=attrs, injection=scan_injection(line),
        ))
    return events, len(lines), redactions


def parse_logs(logs: dict[str, str], max_bytes: int | None = None) -> tuple[list[LogEvent], int, int]:
    """Parse several files. Year-less timestamps (klog) take the most common year seen in the other events."""
    events: list[LogEvent] = []
    total = red = 0
    for name in sorted(logs):
        text = logs[name] if max_bytes is None else logs[name][:max_bytes]
        evs, n, r = parse_log(name, text)
        events.extend(evs)
        total += n
        red += r
    partial = [e for e in events if e.ts is None and "partial_ts" in e.attrs]
    if partial:
        years = Counter(e.ts[:4] for e in events if e.ts)
        if years:
            year = years.most_common(1)[0][0]
            for e in partial:
                e.ts = norm_ts(f"{year}-{e.attrs.pop('partial_ts')}Z")
        last: dict[str, str] = {}
        for e in events:  # untimestamped lines after a klog line inherit its (now known) time
            if e.ts:
                last[e.file] = e.ts
            elif e.file in last:
                e.ts = last[e.file]
                e.attrs["ts_inherited"] = True
    return events, total, red
