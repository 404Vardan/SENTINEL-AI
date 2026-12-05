"""Deterministic anomaly detection: signature rules + statistical error bursts."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from sentinel.pipeline.models import Anomaly, LogEvent
from sentinel.pipeline.parse import LEVEL_RANK

RULES_PATH = Path(__file__).resolve().parent.parent / "rules" / "signatures.yaml"
SEV_ORDER = ["SEV1", "SEV2", "SEV3", "SEV4"]


@dataclass
class Signature:
    id: str
    category: str
    role: str
    severity: str
    description: str
    patterns: list[re.Pattern[str]]
    requires: list[str]
    requires_window_min: int


def load_signatures(path: Path = RULES_PATH) -> list[Signature]:
    data = yaml.safe_load(path.read_text())
    return [Signature(id=s["id"], category=s["category"], role=s["role"], severity=s["severity"],
                      description=s["description"], patterns=[re.compile(p) for p in s["patterns"]],
                      requires=s.get("requires", []), requires_window_min=s.get("requires_window_min", 30))
            for s in data["signatures"]]


def _dt(ts: str | None) -> datetime | None:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None


def _span(events: list[LogEvent]) -> tuple[str | None, str | None]:
    stamps = sorted(e.ts for e in events if e.ts)
    return (stamps[0], stamps[-1]) if stamps else (None, None)


def _services(sig_role: str, events: list[LogEvent]) -> list[str]:
    svcs = set()
    for e in events:
        svcs.add(e.service)
        if e.attrs.get("upstream") and sig_role == "symptom":
            svcs.add(str(e.attrs["upstream"]))
    return sorted(svcs)


def detect(events: list[LogEvent], signatures: list[Signature] | None = None, bursts: bool = True) -> list[Anomaly]:
    signatures = signatures if signatures is not None else load_signatures()
    matched: dict[str, list[LogEvent]] = defaultdict(list)
    explained: set[str] = set()
    for e in events:
        if e.injection:  # quarantined: injected text can never trigger (or fake) a signature
            continue
        for sig in signatures:
            if any(p.search(e.raw) for p in sig.patterns):
                matched[sig.id].append(e)
                explained.add(e.id)
    by_id = {s.id: s for s in signatures}
    anomalies: list[Anomaly] = []
    for sig in signatures:  # stable order = rules file order
        evs = matched.get(sig.id)
        if not evs:
            continue
        first, last = _span(evs)
        req_met = True
        if sig.requires:
            req_met = False
            f = _dt(first)
            for rid in sig.requires:
                for pre in matched.get(rid, []):
                    p = _dt(pre.ts)
                    if p and f and timedelta(0) <= f - p <= timedelta(minutes=by_id[sig.id].requires_window_min):
                        req_met = True
        anomalies.append(Anomaly(id="", signature_id=sig.id, category=sig.category, role=sig.role, origin="rule",
                                 description=sig.description, severity=sig.severity, events=evs,
                                 services=_services(sig.role, evs), first_seen=first, last_seen=last,
                                 requirement_met=req_met))
    if bursts:  # v0.1 statistical fallback; the behavioural analyzer replaces it with per-template baselines
        anomalies.extend(_error_bursts([e for e in events if e.id not in explained and not e.injection]))
    for i, a in enumerate(anomalies, start=1):
        a.id = f"A{i}"
    return anomalies


def _error_bursts(events: list[LogEvent], min_count: int = 5, min_minutes: int = 2) -> list[Anomaly]:
    """Unexplained ERROR+ bursts per (service, template): counts per minute well above the baseline."""
    errors = [e for e in events if LEVEL_RANK.get(e.level, 1) >= 3 and e.ts]
    if not errors:
        return []
    all_minutes = sorted({e.ts[:16] for e in events if e.ts})
    groups: dict[tuple[str, str], list[LogEvent]] = defaultdict(list)
    for e in errors:
        groups[(e.service, e.template)].append(e)
    out = []
    for (service, _template), evs in sorted(groups.items()):
        per_min = Counter(e.ts[:16] for e in evs)
        counts = sorted(per_min.get(m, 0) for m in all_minutes)
        baseline = counts[len(counts) // 2] if counts else 0
        threshold = max(min_count, 3 * baseline + min_count)
        burst_minutes = [m for m, c in per_min.items() if c >= threshold]
        if len(evs) >= 4 * min_count and len({e.ts[:16] for e in evs}) >= min_minutes and not burst_minutes:
            burst_minutes = sorted(per_min)  # sustained (not spiky) unexplained error stream
        if len(burst_minutes) < min_minutes and len(evs) < 4 * min_count:
            continue
        first, last = _span(evs)
        out.append(Anomaly(id="", signature_id=None, category=None, role="statistic", origin="statistic",
                           description=f"Unexplained error burst in {service}: {len(evs)} events of one template",
                           severity="SEV3", events=evs, services=[service], first_seen=first, last_seen=last))
    return out


def max_severity(values: list[str]) -> str:
    return min(values, key=SEV_ORDER.index) if values else "SEV4"
