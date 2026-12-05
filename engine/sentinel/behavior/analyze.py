"""Incident reconstruction and causal ranking on top of the behavioural detector.

1. Anomaly clusters: one per flagged (service, template), with the reason and the numbers behind it.
2. Incident decision: persistent error-level clusters (or a large, persistent warning stream) trigger an incident.
3. Reconstruction: clusters that start within a look-back window before the trigger are part of the incident;
   the earliest of them is the incident onset. A chronological timeline lists the first flagged event of each.
4. Dependency graph: caller -> callee edges inferred from the logs (upstream/peer/host fields of the events and
   mentions of another service's name in a message).
5. Causal ranking: services are scored on how early their abnormal behaviour started, how many other abnormal
   services depend on them and became abnormal later (propagation along the graph), whether they themselves depend
   on a service that broke first (then they are more likely a victim), and how strong their evidence is.
   The result is ranked suspects with reasons: temporal correlation and inferred dependency, not proven causation.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import timedelta

from sentinel.behavior.detector import LEVEL_WEIGHT, DetectorConfig, Series, detect
from sentinel.pipeline.models import LogEvent
from sentinel.pipeline.parse import LEVEL_RANK

ANALYZER = "behavioral-v1"
CAVEAT = "Ranking reflects temporal correlation and inferred dependencies, not proven causation."
LOOKBACK_MIN = 10
GENERIC_TOKENS = {"svc", "api", "service", "server", "worker", "app", "prod", "production", "cluster", "local",
                  "internal", "default", "http", "https", "com", "example", "the", "and", "for", "web", "proxy"}
ATTR_KEYS = ("upstream", "upstream_host", "peer", "host", "target", "pool", "db", "upstream_cluster", "dest",
             "destination", "remote", "server", "url", "provider")


@dataclass
class RankWeights:
    time: float = 0.45
    explain: float = 0.30
    strength: float = 0.25
    victim: float = 0.35
    time_tau_s: float = 300.0
    rule: float = 0.30  # a failure-signature match on the service is strong, specific evidence


def _quote(e: LogEvent, limit: int = 240) -> str:
    return e.raw.split("\n", 1)[0][:limit]


def _tokens(text: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", text.lower()) if len(t) >= 3}


def _service_keys(service: str) -> set[str]:
    toks = {t for t in re.split(r"[^a-z0-9]+", service.lower()) if t}
    specific = {t for t in toks if t not in GENERIC_TOKENS and len(t) >= 4 and not t.isdigit()}
    return specific


def infer_edges(events: list[LogEvent], services: list[str]) -> list[dict]:
    """caller -> callee edges from structured fields and name mentions. Deterministic order."""
    keys = {s: _service_keys(s) for s in services}
    edges: dict[tuple[str, str], dict] = {}

    def match(text: str, caller: str) -> list[str]:
        toks = _tokens(text)
        low = text.lower()
        out = []
        for s in services:
            if s == caller:
                continue
            if s.lower() in low or (keys[s] and keys[s] & toks and not (keys[s] & keys.get(caller, set()))):
                out.append(s)
        return out

    for e in events:
        sources = [(k, str(e.attrs[k])) for k in ATTR_KEYS if k in e.attrs and e.attrs[k] not in (None, "", "-")]
        if LEVEL_RANK.get(e.level, 1) >= 2:  # only abnormal-looking messages are searched for name mentions
            sources.append(("message", e.message))
        for how, text in sources:
            for callee in match(text, e.service):
                key = (e.service, callee)
                if key not in edges:
                    edges[key] = {"source": e.service, "target": callee,
                                  "evidence": f"{'field ' + how if how != 'message' else 'message'} mentions "
                                              f"{callee}", "example_event_id": e.id}
    return [edges[k] for k in sorted(edges)]


def _reach(edges: list[dict]) -> dict[str, set[str]]:
    """service -> set of services it depends on, transitively."""
    out: dict[str, set[str]] = defaultdict(set)
    adj: dict[str, set[str]] = defaultdict(set)
    for e in edges:
        adj[e["source"]].add(e["target"])
    for s in list(adj):
        stack, seen = list(adj[s]), set()
        while stack:
            x = stack.pop()
            if x in seen or x == s:
                continue
            seen.add(x)
            stack.extend(adj.get(x, ()))
        out[s] = seen
    return out


def is_trigger(c: dict) -> bool:
    lvl = LEVEL_RANK.get(c["level"], 1)
    if c["reason"] == "stopped":
        return False
    if lvl >= 3:
        return c["flagged_minutes"] >= 2 and c["flagged_count"] >= 5
    if lvl == 2:
        return c["flagged_minutes"] >= 5 and c["flagged_count"] >= 30
    return False


def analyze(events: list[LogEvent], cfg: DetectorConfig | None = None, weights: RankWeights | None = None,
            categories: dict[str, str] | None = None, rule_hits: dict[str, LogEvent] | None = None) -> dict:
    """Return the ``investigation`` section (schema: Investigation). ``categories`` maps service -> failure category
    from signature matches (labels); ``rule_hits`` maps service -> first event matching a *cause* signature."""
    cfg = cfg or DetectorConfig()
    w = weights or RankWeights()
    series, drains, t0, minutes, _ = detect(events, cfg)
    base = {"method": "per-template Poisson tail test vs own history (median/mean), Drain templates",
            "warmup_minutes": cfg.warmup_min, "minutes_analysed": minutes,
            "templates_learned": sum(len(d.templates) for d in drains.values()),
            "services": len({k.split(chr(0))[0] for k in drains})}
    empty = {"analyzer": ANALYZER, "caveat": CAVEAT, "baseline": base, "incident_detected": False, "onset": None, "clusters": [],
             "timeline": [], "services": [], "edges": [], "suspects": [], "comparison": []}
    if t0 is None:
        return empty

    def mts(m: int) -> str:
        return (t0 + timedelta(minutes=m)).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    # ---- clusters
    raw: list[tuple[Series, dict]] = []
    for s in series:
        if not s.flags:
            continue
        mins = sorted(s.flags)
        first = mins[0]
        reason = s.flags[first]
        flagged_events = [e for m in mins for e in s.events.get(m, [])]
        # the first flag judged a trailing window: its earliest event is where the abnormal behaviour began
        lead = [e for m in range(max(0, first - cfg.window_min + 1), first) if m not in s.flags
                for e in s.events.get(m, [])] if reason != "stopped" else []
        flagged_events = lead + flagged_events
        tpl = drains[s.drain_key].templates[s.template_id].text
        inc_rate = round(len(flagged_events) / len(mins), 2)
        if reason == "novel":
            expl = (f"New template: never seen in the {first} min before it appeared; {len(flagged_events)} events "
                    f"in {len(mins)} flagged minutes")
        elif reason == "rate":
            ratio = inc_rate / s.baseline_rate if s.baseline_rate else float("inf")
            expl = (f"Rate {inc_rate}/min in flagged minutes vs baseline {s.baseline_rate}/min "
                    f"(x{ratio:.1f})" if ratio != float("inf") else f"Rate {inc_rate}/min vs baseline ~0/min")
        else:
            expl = f"Steady template ({s.baseline_rate}/min in the baseline) stopped appearing"
        first_ev = flagged_events[0] if flagged_events else None
        lw = LEVEL_WEIGHT.get(s.level, 0.3)
        score = lw * math.log1p(len(flagged_events)) * min(1.0, len(mins) / 3) * (1.3 if reason == "novel" else 1.0)
        if reason == "stopped":
            score = 0.3 * min(1.0, len(mins) / 3)
        raw.append((s, {
            "service": s.service, "template": tpl[:300], "level": s.level if s.level in LEVEL_WEIGHT else "INFO",
            "reason": reason, "explanation": expl,
            "first_flagged": first_ev.ts if first_ev else mts(first),
            "last_flagged": (flagged_events[-1].ts if flagged_events else mts(mins[-1])),
            "flagged_minutes": len(mins), "flagged_count": len(flagged_events),
            "baseline_per_min": s.baseline_rate, "incident_per_min": inc_rate if reason != "stopped" else 0.0,
            "score": round(score, 3), "first_event_id": first_ev.id if first_ev else None,
            "sample_event_ids": [e.id for e in flagged_events[:: max(1, len(flagged_events) // 5)]][:5],
            "_first_event": first_ev, "_events": flagged_events,
        }))
    raw.sort(key=lambda x: (x[1]["first_flagged"], -x[1]["score"], x[1]["service"]))

    # ---- incident decision and reconstruction
    triggers = [c for _, c in raw if is_trigger(c)]
    detected = bool(triggers)
    onset = None
    if detected:
        t_trigger = min(c["first_flagged"] for c in triggers)
        lo = (_parse(t_trigger) - timedelta(minutes=LOOKBACK_MIN)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        for _, c in raw:
            relevant = c["reason"] != "stopped" and (LEVEL_RANK.get(c["level"], 1) >= 2 or c["reason"] == "novel")
            c["in_incident"] = relevant and c["first_flagged"] >= lo
        onset = min((c["first_flagged"] for _, c in raw if c["in_incident"]), default=t_trigger)
    clusters = []
    for i, (_, c) in enumerate(raw, start=1):
        c["id"] = f"K{i}"
        clusters.append(c)

    # ---- dependency graph
    services = sorted({k.split(chr(0))[0] for k in drains})
    edges = infer_edges(events, services)
    reach = _reach(edges)
    inc = [c for c in clusters if c.get("in_incident")]
    svc_onset: dict[str, str] = {}
    svc_strength: dict[str, float] = Counter()
    svc_best: dict[str, dict] = {}
    for c in inc:
        svc_onset[c["service"]] = min(svc_onset.get(c["service"], c["first_flagged"]), c["first_flagged"])
        svc_strength[c["service"]] += c["score"]
        if c["service"] not in svc_best or c["score"] > svc_best[c["service"]]["score"]:
            svc_best[c["service"]] = c

    # ---- signature evidence joins the candidates (sparse but specific errors rarely pass a count test)
    rule_hits = rule_hits or {}
    if detected:
        for svc, ev in rule_hits.items():
            if ev.ts and (svc not in svc_onset or ev.ts < svc_onset[svc]):
                svc_onset[svc] = ev.ts
                svc_strength.setdefault(svc, 0.0)
                if svc not in svc_best:
                    svc_best[svc] = {"explanation": "matches a known failure signature", "template": ev.message,
                                     "score": 0.0, "_first_event": ev}
        onset = min([onset, *svc_onset.values()]) if svc_onset else onset

    # ---- causal ranking
    suspects = []
    if detected and svc_onset:
        t_on = _parse(onset)
        max_strength = max(svc_strength.values(), default=0.0) or 1.0
        for s, on in svc_onset.items():
            dt = (_parse(on) - t_on).total_seconds()
            time_score = math.exp(-max(dt, 0) / w.time_tau_s)
            others = [v for v in svc_onset if v != s]
            downstream = [v for v in others if s in reach.get(v, set()) and svc_onset[v] >= on]
            explain = len(downstream) / len(others) if others else 0.0
            upstream_broken = [u for u in reach.get(s, set())
                               if u in svc_onset and (_parse(svc_onset[u]) - _parse(on)).total_seconds() <= 30]
            victim = 1.0 if upstream_broken else 0.0
            strength = svc_strength[s] / max_strength
            rule = 1.0 if s in rule_hits else 0.0
            score = (w.time * time_score + w.explain * explain + w.strength * strength + w.rule * rule
                     - w.victim * victim)
            best = svc_best[s]
            reasons = [f"First abnormal at {on} ({'+' if dt >= 0 else ''}{dt:.0f} s from incident onset)",
                       f"Strongest signal: {best['explanation']} — `{best['template'][:120]}`"]
            if downstream:
                reasons.append(f"{len(downstream)} abnormal service(s) depend on it and broke later: "
                               f"{', '.join(sorted(downstream))}")
            if rule:
                reasons.append(f"Matches a known failure signature ({(categories or {}).get(s) or 'cause'})")
            if upstream_broken:
                reasons.append(f"Depends on {', '.join(sorted(upstream_broken))}, which broke at the same time or "
                               "earlier: more likely a victim")
            ev = best["_first_event"]
            suspects.append({"service": s, "score": round(score, 3), "onset": on,
                             "category": (categories or {}).get(s), "reasons": reasons,
                             "evidence": [{"kind": "log", "id": ev.id, "quote": _quote(ev)}]})
        suspects.sort(key=lambda x: (-x["score"], x["onset"], x["service"]))
        for i, sp in enumerate(suspects, start=1):
            sp["rank"] = i
            sp["status"] = "probable" if (i == 1 and len(suspects) > 1
                                          and sp["score"] - suspects[1]["score"] >= 0.25) else "hypothesis"

    # ---- comparison (baseline = minutes before onset, incident = from onset)
    comparison = []
    split = int((_parse(onset) - t0).total_seconds() // 60) if onset else None
    by_svc: dict[str, list[Series]] = defaultdict(list)
    for s in series:
        by_svc[s.service].append(s)
    for svc in services:
        if split is None or svc not in svc_onset and not any(c["service"] == svc for c in clusters):
            continue
        b_min, i_min = max(split, 1), max(minutes - split, 1)
        b_ev = sum(sum(x.counts[:split]) for x in by_svc[svc])
        i_ev = sum(sum(x.counts[split:]) for x in by_svc[svc])
        b_err = sum(sum(x.counts[:split]) for x in by_svc[svc] if LEVEL_RANK.get(x.level, 1) >= 3)
        i_err = sum(sum(x.counts[split:]) for x in by_svc[svc] if LEVEL_RANK.get(x.level, 1) >= 3)
        cs = [c for c in clusters if c["service"] == svc]
        comparison.append({"service": svc, "baseline_events_per_min": round(b_ev / b_min, 2),
                           "incident_events_per_min": round(i_ev / i_min, 2),
                           "baseline_error_ratio": round(b_err / b_ev, 3) if b_ev else 0.0,
                           "incident_error_ratio": round(i_err / i_ev, 3) if i_ev else 0.0,
                           "new_templates": sum(c["reason"] == "novel" for c in cs),
                           "rate_changes": sum(c["reason"] == "rate" for c in cs),
                           "stopped_templates": sum(c["reason"] == "stopped" for c in cs)})

    timeline = [{"ts": c["first_flagged"], "service": c["service"], "cluster_id": c["id"],
                 "text": f"{c['reason']}: {c['template'][:160]}"} for c in clusters if c.get("in_incident")][:60]
    svc_events = Counter(e.service for e in events)
    nodes = [{"service": s, "anomalous": s in svc_onset, "onset": svc_onset.get(s), "events": svc_events.get(s, 0)}
             for s in services]
    for c in clusters:
        c.pop("_first_event", None)
        c.pop("_events", None)
        c.setdefault("in_incident", False)
    return {"analyzer": ANALYZER, "caveat": CAVEAT, "baseline": base, "incident_detected": detected, "onset": onset,
            "clusters": clusters[:200], "timeline": timeline, "services": nodes, "edges": edges,
            "suspects": suspects[:10], "comparison": comparison}


def _parse(ts: str):
    from datetime import datetime
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))
