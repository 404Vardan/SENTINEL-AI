"""Incident memory: fingerprints of past incidents and similarity search over them.

A fingerprint is the incident's **template distribution**: the masked templates of its WARN+ log events inside the
incident window, with sublinear term frequency. Similarity is the TF-IDF cosine of two fingerprints (IDF computed
over the caller's own stored incidents at query time), blended with the overlap of affected services and whether
the ranked cause has the same category:

    similarity = 0.70 * tfidf_cosine + 0.15 * jaccard(services) + 0.15 * same_cause_category

Memory is per session (owner). A past incident's resolution is shown only if an engineer recorded feedback on it;
a ranked cause counts as correct only once a human marked it "confirmed".
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import datetime

from sentinel.pipeline.models import LogEvent
from sentinel.pipeline.parse import LEVEL_RANK, parse_logs, template_of

MAX_TERMS = 200
W_TEXT, W_SERVICES, W_CAUSE = 0.70, 0.15, 0.15
MIN_SIMILARITY = 0.05


def _dt(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def fingerprint_terms(events: list[LogEvent], start: str | None = None, end: str | None = None) -> dict[str, float]:
    """Sublinear TF of WARN+ templates inside [start, end] (or the whole input when the window is unknown)."""
    lo, hi = _dt(start), _dt(end)
    counts: Counter[str] = Counter()
    for e in events:
        if e.injection or LEVEL_RANK.get(e.level, 1) < LEVEL_RANK["WARN"]:
            continue
        t = _dt(e.ts)
        if lo and hi and t and not (lo <= t <= hi):
            continue
        counts[template_of(e.message).strip().lower()] += 1
    return {k: round(1 + math.log(v), 4) for k, v in counts.most_common(MAX_TERMS) if k}


def fingerprint(report: dict, logs: dict[str, str]) -> dict | None:
    """Fingerprint of a report, or None when the report found no incident (nothing worth remembering)."""
    if report["incident"]["severity"] == "SEV4":
        return None
    window = report["incident"].get("time_window") or {}
    terms = fingerprint_terms(parse_logs(logs)[0], window.get("start"), window.get("end"))
    if not terms:
        return None
    inv = report.get("investigation") or {}
    suspects = inv.get("suspects") or []
    findings = {f["id"]: f for f in report["findings"]}
    primary = findings.get(report["root_cause"]["primary_finding_id"] or "")
    return {
        "report_id": report["report_id"],
        "title": report["incident"]["title"],
        "services": sorted(report["incident"]["affected_services"]),
        "cause_service": suspects[0]["service"] if suspects else None,
        "cause_category": primary.get("category") if primary else None,
        "terms": terms,
    }


def _idf(docs: list[dict[str, float]]) -> dict[str, float]:
    df: Counter[str] = Counter()
    for d in docs:
        df.update(d.keys())
    n = len(docs)
    return {t: math.log((n + 1) / (c + 1)) + 1 for t, c in df.items()}


def _cosine(a: dict[str, float], b: dict[str, float], idf: dict[str, float]) -> float:
    va = {t: w * idf.get(t, 1.0) for t, w in a.items()}
    vb = {t: w * idf.get(t, 1.0) for t, w in b.items()}
    dot = sum(v * vb[t] for t, v in va.items() if t in vb)
    na = math.sqrt(sum(v * v for v in va.values()))
    nb = math.sqrt(sum(v * v for v in vb.values()))
    return dot / (na * nb) if na and nb else 0.0


def _jaccard(a: list[str], b: list[str]) -> float:
    sa, sb = set(a), set(b)
    return len(sa & sb) / len(sa | sb) if sa | sb else 0.0


def similar(query: dict, past: list[dict], k: int = 5) -> list[dict]:
    """Rank `past` fingerprints by similarity to `query`. Each result carries the score's components."""
    idf = _idf([query["terms"], *(p["terms"] for p in past)])
    out = []
    for p in past:
        if p["report_id"] == query["report_id"]:
            continue
        text = _cosine(query["terms"], p["terms"], idf)
        svc = _jaccard(query["services"], p["services"])
        cause = 1.0 if query.get("cause_category") and query["cause_category"] == p.get("cause_category") else 0.0
        score = W_TEXT * text + W_SERVICES * svc + W_CAUSE * cause
        if score < MIN_SIMILARITY:
            continue
        human = p.get("feedback") in ("confirmed", "different_cause")
        out.append({
            "report_id": p["report_id"],
            "similarity": round(min(score, 1.0), 3),
            "title": p["title"],
            "created_at": p["created_at"],
            "root_cause_service": p.get("feedback_cause_service") if p.get("feedback") == "different_cause"
            else p.get("cause_service"),
            "cause_category": p.get("cause_category"),
            "shared_services": sorted(set(query["services"]) & set(p["services"])),
            "template_similarity": round(text, 3),
            "feedback": p.get("feedback"),
            "resolution": p.get("resolution") if human else None,
        })
    out.sort(key=lambda r: (-r["similarity"], r["created_at"], r["report_id"]))
    return out[:k]
