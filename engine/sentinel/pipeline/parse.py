"""Multi-format log parsing and normalization.

Supported: JSON lines, ``<iso-ts> LEVEL [service] msg``, nginx/apache combined access logs,
Kubernetes event lines, PostgreSQL logs, CoreDNS logs, generic lines containing a level keyword.
Continuation lines (stack traces) are folded into the preceding event.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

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

LEVEL_MAP = {
    "TRACE": "DEBUG", "DEBUG": "DEBUG", "LOG": "INFO", "INFO": "INFO", "NOTICE": "INFO",
    "WARN": "WARN", "WARNING": "WARN", "ERROR": "ERROR", "FATAL": "CRITICAL", "CRITICAL": "CRITICAL",
    "PANIC": "CRITICAL", "Normal": "INFO", "Warning": "WARN",
}
LEVEL_RANK = {"DEBUG": 0, "INFO": 1, "WARN": 2, "ERROR": 3, "CRITICAL": 4}

_MASKS = [
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<uuid>"),
    (re.compile(r"\b\d{1,3}(\.\d{1,3}){3}(:\d+)?\b"), "<ip>"),
    (re.compile(r"\b[0-9a-f]{8,}\b", re.I), "<hex>"),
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
    for fmt in ("%d/%b/%Y:%H:%M:%S %z",):
        try:
            return datetime.strptime(v, fmt).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        except ValueError:
            pass
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(timezone.utc)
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
            level = str(obj.get("level") or obj.get("severity") or obj.get("lvl") or "INFO").upper()
            service = str(obj.get("service") or obj.get("app") or obj.get("logger") or fallback_service)
            msg = str(obj.get("msg") or obj.get("message") or obj.get("error") or s)
            attrs = {k: v for k, v in obj.items() if k not in {"ts", "timestamp", "time", "@timestamp", "level",
                                                               "severity", "lvl", "service", "app", "msg",
                                                               "message"}}
            return norm_ts(str(ts) if ts else None), LEVEL_MAP.get(level, "INFO"), service, msg, attrs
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
        return norm_ts(ts), LEVEL_MAP.get(lvl, "INFO"), svc, msg, {}
    if m := RE_BRACKET_LEVEL.match(s):
        ts, lvl, msg = m.groups()
        return norm_ts(ts), LEVEL_MAP.get(lvl, "INFO"), fallback_service, msg, {}
    if m := RE_NGINX.match(s):
        ip, ts, method, path, status, _size, rest = m.groups()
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
        events.append(LogEvent(
            id=f"L:{name}:{idx}", file=name, line_no=idx, ts=ts, level=level, service=service,
            message=msg, raw=line, template=template_of(msg), attrs=attrs, injection=scan_injection(line),
        ))
    return events, len(lines), redactions
