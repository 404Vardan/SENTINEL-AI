"""Incident-level benchmark: detection, root-cause ranking, time-to-detection and calibration.

Runs any engine configuration on a scenario set whose ground truth is in ``truth.json`` and reports, per set:

* detection precision / recall and false-positive rate on healthy scenarios
  (a scenario is "detected" when the report's severity is SEV1-SEV3, i.e. not "no incident");
* root-cause **service** top-1 / top-3 accuracy over incident scenarios (a miss counts as wrong);
* root-cause **category** top-1 accuracy over incidents with a known category;
* time to detection: first flagged abnormal event (``incident.time_window.start``) minus the true onset;
* calibration: novel failures must not get a confident known cause, and no "confirmed" category may be wrong.

The development set is ``eval/scenarios`` (written together with the rules); the held-out set is
``eval/heldout/scenarios`` (frozen, never used for tuning).
"""

from __future__ import annotations

import json
import statistics
from collections import Counter
from datetime import datetime
from pathlib import Path

from sentinel.engine import TriageEngine
from sentinel.pipeline.parse import parse_log
from sentinel.pipeline.runbooks import load_runbook_dir

BENCH_NOW = "2026-12-02T00:00:00Z"


def load_suite(scenarios_dir: Path) -> list[tuple[dict, dict[str, str], list]]:
    out = []
    for p in sorted(x for x in scenarios_dir.iterdir() if (x / "truth.json").exists()):
        truth = json.loads((p / "truth.json").read_text())
        logs = {f.name: f.read_text() for f in sorted((p / "logs").iterdir()) if f.is_file()}
        uploaded = load_runbook_dir(p / "runbooks", trust="uploaded")
        out.append((truth, logs, uploaded))
    return out


def _dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def ranked_suspects(report: dict, logs: dict[str, str]) -> list[dict]:
    """Ordered root-cause suspects as [{service, category, status}].

    Uses ``investigation.suspects`` when the report has it (behavioural analyzer); otherwise derives the order from
    the findings: primary root cause, then alternatives, then the remaining findings, each mapped to the service
    that owns most of its log evidence."""
    inv = report.get("investigation") or {}
    if inv.get("suspects"):
        return [{"service": s["service"], "category": s.get("category"), "status": s.get("status")}
                for s in inv["suspects"]]
    svc_of: dict[str, str] = {}
    for name, text in logs.items():
        for e in parse_log(name, text)[0]:
            svc_of[e.id] = e.service
    findings = {f["id"]: f for f in report["findings"]}
    order = [report["root_cause"]["primary_finding_id"], *report["root_cause"]["alternatives"]]
    order = [x for x in order if x in findings] + [f for f in findings if f not in order]
    out, seen = [], set()
    for fid in order:
        f = findings[fid]
        svcs = Counter(svc_of.get(ev["id"]) for ev in f["evidence"] if ev["kind"] == "log")
        svcs.pop(None, None)
        if not svcs:
            continue
        svc = svcs.most_common(1)[0][0]
        if svc in seen:
            continue
        seen.add(svc)
        out.append({"service": svc, "category": f.get("category"), "status": f["status"]})
    return out


def predict(report: dict, logs: dict[str, str]) -> dict:
    suspects = ranked_suspects(report, logs)
    primary = {f["id"]: f for f in report["findings"]}.get(report["root_cause"]["primary_finding_id"] or "")
    return {
        "detected": report["incident"]["severity"] != "SEV4",
        "suspects": suspects,
        "category": primary.get("category") if primary else None,
        "status": report["root_cause"]["status"],
        "first_flagged": (report["incident"].get("time_window") or {}).get("start"),
    }


def score_one(truth: dict, pred: dict) -> dict:
    services = [s["service"] for s in pred["suspects"]]
    ok_svc = set(truth["root_cause_services"])
    row = {"id": truth["id"], "incident": truth["incident"], "detected": pred["detected"],
           "top": services[:3], "category": pred["category"], "status": pred["status"]}
    if truth["incident"]:
        row["top1"] = pred["detected"] and bool(services) and services[0] in ok_svc
        row["top3"] = pred["detected"] and any(s in ok_svc for s in services[:3])
        cat = truth["root_cause_category"]
        if cat and cat != "novel":
            row["category_top1"] = pred["category"] == cat
        else:  # novel failure: no confident known cause is the calibrated answer
            row["novel_calibrated"] = not (pred["status"] in ("confirmed", "probable") and pred["category"])
        onset, first = _dt(truth.get("onset")), _dt(pred["first_flagged"])
        if pred["detected"] and onset and first:
            row["ttd_s"] = round((first - onset).total_seconds(), 1)
    # "confirmed" asserts a failure category; service attribution is scored separately by top-1/top-3
    row["confirmed_wrong"] = pred["status"] == "confirmed" and not (
        truth["incident"] and pred["category"] == truth["root_cause_category"])
    return row


def _rate(n: int, d: int) -> float | None:
    return round(n / d, 3) if d else None


def aggregate(rows: list[dict]) -> dict:
    inc = [r for r in rows if r["incident"]]
    healthy = [r for r in rows if not r["incident"]]
    tp = sum(r["detected"] for r in inc)
    fp = sum(r["detected"] for r in healthy)
    known = [r for r in inc if "category_top1" in r]
    novel = [r for r in inc if "novel_calibrated" in r]
    ttd = [r["ttd_s"] for r in inc if "ttd_s" in r]
    return {
        "scenarios": len(rows), "incidents": len(inc), "healthy": len(healthy),
        "detection_precision": _rate(tp, tp + fp),
        "detection_recall": _rate(tp, len(inc)),
        "false_positive_rate": _rate(fp, len(healthy)),
        "root_cause_top1": _rate(sum(r["top1"] for r in inc), len(inc)),
        "root_cause_top3": _rate(sum(r["top3"] for r in inc), len(inc)),
        "category_top1": _rate(sum(r["category_top1"] for r in known), len(known)),
        "novel_calibrated": _rate(sum(r["novel_calibrated"] for r in novel), len(novel)),
        "confirmed_wrong": sum(r["confirmed_wrong"] for r in rows),
        "ttd_median_s": statistics.median(ttd) if ttd else None,
        "ttd_median_abs_s": statistics.median(abs(x) for x in ttd) if ttd else None,
        "ttd_within_60s": _rate(sum(abs(x) <= 60 for x in ttd), len(ttd)),
    }


def run_benchmark(scenarios_dir: Path, runbook_dir: Path, engine: TriageEngine | None = None,
                  mode: str = "offline") -> tuple[list[dict], dict]:
    engine = engine or TriageEngine(load_runbook_dir(runbook_dir))
    rows = []
    for truth, logs, uploaded in load_suite(scenarios_dir):
        report = engine.run(logs, uploaded, mode=mode, now=BENCH_NOW).model_dump(mode="json")
        rows.append(score_one(truth, predict(report, logs)))
    return rows, aggregate(rows)


def _fmt(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float) and v <= 1.0 and not isinstance(v, bool):
        return f"{v:.1%}"
    return str(v)


METRIC_ORDER = ["scenarios", "incidents", "healthy", "detection_precision", "detection_recall",
                "false_positive_rate", "root_cause_top1", "root_cause_top3", "category_top1", "novel_calibrated",
                "confirmed_wrong", "ttd_median_s", "ttd_median_abs_s", "ttd_within_60s"]


def _mark(row: dict, key: str) -> str:
    return "—" if key not in row else ("✅" if row[key] else "❌")


def benchmark_markdown(results: dict[str, tuple[list[dict], dict]], title: str) -> str:
    names = list(results)
    lines = [f"# {title}", "", "| Metric | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for m in METRIC_ORDER:
        vals = []
        for n in names:
            v = results[n][1].get(m)
            vals.append(f"{v} s" if m.startswith("ttd_median") and v is not None else
                        (str(v) if m in ("scenarios", "incidents", "healthy", "confirmed_wrong") else _fmt(v)))
        lines.append(f"| {m} | " + " | ".join(vals) + " |")
    for n in names:
        lines += ["", f"## {n}", "", "| Scenario | Incident | Detected | Top suspects | Top-1 | Top-3 | Category | "
                  "Status | TTD (s) |", "|---|---|---|---|---|---|---|---|---|"]
        for r in results[n][0]:
            lines.append(f"| {r['id']} | {'yes' if r['incident'] else 'no'} | {'yes' if r['detected'] else 'no'} | "
                         f"{', '.join(r['top']) or '—'} | {_mark(r, 'top1')} | {_mark(r, 'top3')} | {r['category'] or '—'} | "
                         f"{r['status']} | {r.get('ttd_s', '—')} |")
    return "\n".join(lines) + "\n"
