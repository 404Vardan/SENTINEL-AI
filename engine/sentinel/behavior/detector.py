"""Behavioural baseline and anomaly detection over learned log templates.

For every (service, template) the per-minute event count is tracked as a time series. Each minute after a warm-up
is compared with that series' own history (only minutes not already flagged, so an ongoing incident never becomes
"normal"):

* rate:  a one-sided Poisson tail test of the count in a short trailing window against the historical rate.
         The historical rate is the larger of the median and the (pseudo-count smoothed) mean of past minutes,
         so neither a single past spike nor a sparse template with median 0 distorts it.
* novel: the same test for a template that has never been seen before; the +0.5 pseudo-count means a template
         absent for a long time and then appearing steadily is flagged, while a rare template that simply had not
         shown up yet during a short warm-up is not.
* stopped: a template with a steady baseline rate that disappears for several minutes.

Traffic normalisation (rate flags only): a known template's expected count is scaled by its service's traffic
multiplier, i.e. how much the service's *other* templates grew in the same window compared with their own
history (never below 1). Errors that rise in proportion to a healthy traffic spike are therefore not flagged,
while a template that grows faster than the traffic around it still is. Novel and stopped flags are unchanged.

Every flag carries a human-readable explanation of why it was raised.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import datetime

from sentinel.behavior.drain import Drain
from sentinel.pipeline.models import LogEvent
from sentinel.pipeline.parse import LEVEL_RANK

LEVELS = ["DEBUG", "INFO", "WARN", "ERROR", "CRITICAL"]
LEVEL_WEIGHT = {"DEBUG": 0.1, "INFO": 0.3, "WARN": 0.6, "ERROR": 1.0, "CRITICAL": 1.2}


@dataclass
class DetectorConfig:
    warmup_min: int = 5          # minutes of history before any judgement
    window_min: int = 3          # trailing window for the tail test
    alpha: float = 1e-4          # Poisson tail probability needed to flag
    min_count: int = 3           # never flag a window with fewer events than this
    stop_rate: float = 1.5       # baseline events/min needed before "stopped" can be raised
    stop_min: int = 5            # consecutive empty minutes for "stopped"
    normalize_traffic: bool = True  # scale rate expectations by the service's traffic multiplier


@dataclass
class Series:
    service: str
    template_id: int
    counts: list[int]
    events: dict[int, list[LogEvent]] = field(default_factory=dict)
    level: str = "INFO"
    flags: dict[int, str] = field(default_factory=dict)  # minute -> reason
    baseline_rate: float = 0.0
    drain_key: str = ""


def _dt(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def poisson_sf(k: int, mu: float) -> float:
    """P(X >= k) for X ~ Poisson(mu)."""
    if k <= 0:
        return 1.0
    if mu <= 0:
        return 0.0
    # sum the upper tail in log space starting at k (terms decay once i > mu)
    log_p = -mu + k * math.log(mu) - math.lgamma(k + 1)
    total, term, i = 0.0, log_p, k
    while True:
        total += math.exp(term)
        i += 1
        term += math.log(mu) - math.log(i)
        if term < log_p - 30 or i > k + 10_000:
            break
    return min(1.0, total)


def hist_rate(hist: list[int]) -> float:
    if not hist:
        return 0.0
    return max(statistics.median(hist), (sum(hist) + 0.5) / len(hist))


def build_series(events: list[LogEvent]) -> tuple[list[Series], dict[str, Drain], datetime | None, int,
                                                   dict[str, int]]:
    """Learn templates per service and bucket events per minute. Returns (series, drains, t0, minutes, tpl_of)."""
    timed = sorted((e for e in events if e.ts and not e.injection), key=lambda e: (e.ts, e.file, e.line_no))
    if not timed:
        return [], {}, None, 0, {}
    t0 = _dt(timed[0].ts).replace(second=0, microsecond=0)
    minutes = int((_dt(timed[-1].ts) - t0).total_seconds() // 60) + 1
    drains: dict[str, Drain] = {}
    by_key: dict[tuple[str, int], Series] = {}
    tpl_of: dict[str, int] = {}
    for e in timed:
        # one Drain per (service, level): masking turns status codes and similar into placeholders, so a 200 and
        # a 504 access-log line would otherwise share a template and hide the change in error behaviour
        dkey = f"{e.service}\x00{e.level}"
        d = drains.setdefault(dkey, Drain())
        tpl = d.add(e.message, e.id)
        tpl_of[e.id] = tpl.id
        key = (dkey, tpl.id)
        s = by_key.get(key)
        if s is None:
            s = by_key[key] = Series(e.service, tpl.id, [0] * minutes, drain_key=dkey)
        m = int((_dt(e.ts) - t0).total_seconds() // 60)
        s.counts[m] += 1
        s.events.setdefault(m, []).append(e)
        if LEVEL_RANK.get(e.level, 1) > LEVEL_RANK.get(s.level, 1):
            s.level = e.level
    return list(by_key.values()), drains, t0, minutes, tpl_of


def traffic_multiplier(other: list[int], lo: int, t: int) -> float:
    """Volume of the service's other templates in minutes [lo, t] relative to their own history before lo."""
    if lo <= 0:
        return 1.0
    base = hist_rate(other[:lo])
    if base <= 0:
        return 1.0
    return max(1.0, sum(other[lo:t + 1]) / (base * (t - lo + 1)))


def detect_series(s: Series, cfg: DetectorConfig, service_counts: list[int] | None = None) -> None:
    hist: list[int] = []
    seen = False
    other = [a - b for a, b in zip(service_counts, s.counts, strict=True)] if service_counts else None
    for t, c in enumerate(s.counts):
        if t >= cfg.warmup_min:
            lo = max(0, t - cfg.window_min + 1)
            window = [s.counts[i] for i in range(lo, t + 1) if i not in s.flags or i == t]
            k = sum(window)
            lam = hist_rate(hist)
            expect = lam
            if seen and other is not None:  # rate test only: expected count follows the service's traffic
                expect = lam * traffic_multiplier(other, lo, t)
            if c > 0 and k >= cfg.min_count and poisson_sf(k, expect * len(window)) < cfg.alpha:
                s.flags[t] = "rate" if seen else "novel"
            elif (lam >= cfg.stop_rate and t >= cfg.stop_min - 1 + cfg.warmup_min
                  and all(s.counts[i] == 0 for i in range(t - cfg.stop_min + 1, t + 1))
                  and t < len(s.counts) - 1):  # the last (partial) minute is never judged "stopped"
                s.flags[t] = "stopped"
        if c > 0 and t not in s.flags:
            seen = True
        elif c > 0 and s.flags.get(t) == "rate":
            seen = True
        if t not in s.flags:
            hist.append(c)
        if t < cfg.warmup_min and c > 0:
            seen = True
    s.baseline_rate = round(hist_rate(hist) if hist else 0.0, 3)


def detect(events: list[LogEvent], cfg: DetectorConfig | None = None):
    cfg = cfg or DetectorConfig()
    series, drains, t0, minutes, tpl_of = build_series(events)
    totals: dict[str, list[int]] = {}
    for s in series:
        tot = totals.setdefault(s.service, [0] * minutes)
        for i, c in enumerate(s.counts):
            tot[i] += c
    for s in series:
        detect_series(s, cfg, totals[s.service] if cfg.normalize_traffic else None)
    return series, drains, t0, minutes, tpl_of
