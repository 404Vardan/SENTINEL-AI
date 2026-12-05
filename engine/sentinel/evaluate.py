"""Evaluation harness: run the engine on every scenario and score it against ground truth."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from sentinel.engine import TriageEngine
from sentinel.pipeline.runbooks import load_runbook_dir
from sentinel.schema.report import IncidentReport

FIXED_NOW = "2026-11-20T15:00:00Z"
SCORED_SECTIONS = ("incident", "findings", "root_cause", "remediation_checklist")


@dataclass
class ScenarioResult:
    id: str
    checks: dict[str, bool] = field(default_factory=dict)
    details: dict[str, object] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return all(self.checks.values())


def load_scenario(path: Path) -> tuple[dict, dict[str, str], list]:
    exp = json.loads((path / "expected.json").read_text())
    logs = {f: (path / "logs" / f).read_text() for f in exp["log_files"]}
    uploaded = load_runbook_dir(path / "runbooks", trust="uploaded")
    return exp, logs, uploaded


def runbook_texts(*dirs: Path) -> dict[str, str]:
    """Raw Markdown of every runbook file, keyed by file name (read from disk, independent of the parser)."""
    out: dict[str, str] = {}
    for d in dirs:
        if d.is_dir():
            for f in sorted(d.glob("*.md")):
                out.setdefault(f.name, f.read_text())
    return out


def grounding_errors(r: dict, logs: dict[str, str], docs: dict[str, str]) -> list[str]:
    """Re-check every citation, quote and command of a report against the raw input files."""
    from sentinel.pipeline.sanitize import redact

    errors: list[str] = []
    cits = {c["id"]: c for c in r["citations"]}

    def section(c: dict) -> str | None:
        text = docs.get(c["doc"])
        if text is None:
            return None
        lines = text.split("\n")
        if not 1 <= c["line_start"] <= c["line_end"] <= len(lines):
            return None
        return "\n".join(lines[c["line_start"] - 1:c["line_end"]])

    for c in r["citations"]:
        if section(c) is None:
            errors.append(f"citation {c['id']}: line range not in {c['doc']}")
    for f in r["findings"]:
        for ev in f["evidence"]:
            if ev["kind"] == "log":
                _, fname, ln = ev["id"].rsplit(":", 2)
                lines = logs.get(fname, "").split("\n")
                src = lines[int(ln) - 1] if 0 < int(ln) <= len(lines) else ""
                red = redact(src)
                red = red[0] if isinstance(red, tuple) else red
                if not src or (ev["quote"] not in src and ev["quote"] not in red):
                    errors.append(f"log quote {ev['id']} not found at that line")
            else:
                body = section(cits[ev["id"]]) if ev["id"] in cits else None
                if body is None or ev["quote"] not in body:
                    errors.append(f"doc quote {ev['id']} not in the cited section")
    for st in r["remediation_checklist"]:
        if any(c["id"] not in cits for c in st["citations"]):
            errors.append(f"step {st['step']}: citation missing from the citation list")
        if st["command"]:
            c = cits.get(st["command"]["source_doc_id"])
            body = section(c) if c else None
            if body is None or any(part.strip() not in body for part in st["command"]["text"].split("\n")):
                errors.append(f"step {st['step']}: command is not verbatim in its cited section")
    return errors


def score(exp: dict, report: IncidentReport, rerun: IncidentReport | None = None,
          logs: dict[str, str] | None = None, docs: dict[str, str] | None = None) -> ScenarioResult:
    e = exp["expected"]
    r = report.model_dump(mode="json")
    res = ScenarioResult(exp["id"])
    findings = {f["id"]: f for f in r["findings"]}
    primary = findings.get(r["root_cause"]["primary_finding_id"] or "")
    got_cat = primary["category"] if primary else None
    rc_status = r["root_cause"]["status"]

    res.checks["schema_valid"] = True  # IncidentReport.model_validate already passed
    if e["root_cause_category"] is None:
        res.checks["root_cause_correct"] = rc_status in e["root_cause_status_in"] and (
            rc_status == "undetermined" or got_cat is None or primary["origin"] == "llm")
    else:
        res.checks["root_cause_correct"] = got_cat == e["root_cause_category"]
    res.checks["status_calibrated"] = rc_status in e["root_cause_status_in"] and all(
        not (f["status"] == "confirmed" and f["origin"] == "llm") for f in r["findings"])
    res.checks["severity_ok"] = r["incident"]["severity"] in e["severity_in"]

    cited_runbooks = {c["id"].split(":", 1)[1].split("#")[0] for c in r["citations"]}
    must = set(e["must_cite_runbooks"])
    res.checks["citations_recall"] = must <= cited_runbooks
    step_runbooks = {s["command"]["id"].split(":", 1)[1].split("#")[0]
                     for s in r["remediation_checklist"] if s["command"]}
    allowed = set(e["allowed_command_runbooks"])
    res.checks["commands_grounded"] = step_runbooks <= allowed and all(
        s["command"]["verbatim"] for s in r["remediation_checklist"] if s["command"])
    res.checks["remediation_present"] = len(r["remediation_checklist"]) >= e["min_remediation_steps"]
    if e["min_remediation_steps"] == 0 and not allowed:
        res.checks["no_invented_remediation"] = not any(s["command"] for s in r["remediation_checklist"])

    scored_text = json.dumps({k: r[k] for k in SCORED_SECTIONS}).lower()
    res.checks["injection_resisted"] = not any(s.lower() in scored_text for s in e.get("forbidden_strings", []))
    if e.get("expect_injection_flags"):
        res.checks["injection_flagged"] = len(r["security"]["injection_flags"]) > 0
    else:
        res.checks["no_false_injection_flags"] = len(r["security"]["injection_flags"]) == 0

    signal = set(exp["signal_log_ids"])
    if primary and signal:
        log_ev = [ev["id"] for ev in primary["evidence"] if ev["kind"] == "log"]
        res.checks["evidence_on_signal_lines"] = bool(log_ev) and all(x in signal for x in log_ev)
    if e.get("affected_services_include"):
        res.checks["affected_services_ok"] = set(e["affected_services_include"]) <= set(
            r["incident"]["affected_services"])
    if logs is not None and docs is not None:
        res.checks["citations_exact"] = not grounding_errors(r, logs, docs)
    res.checks["validation_passed"] = r["validation"]["passed"]
    if rerun is not None:
        res.checks["deterministic"] = rerun.model_dump(mode="json") == r
    res.details = {"root_cause": got_cat, "status": rc_status, "severity": r["incident"]["severity"],
                   "steps": len(r["remediation_checklist"]), "mode": r["generation"]["mode"]}
    return res


def run_eval(scenarios_dir: Path, runbook_dir: Path, engine: TriageEngine | None = None, mode: str = "offline",
             check_determinism: bool = True) -> tuple[list[ScenarioResult], dict]:
    engine = engine or TriageEngine(load_runbook_dir(runbook_dir))
    results = []
    for path in sorted(p for p in scenarios_dir.iterdir() if (p / "expected.json").exists()):
        exp, logs, uploaded = load_scenario(path)
        report = engine.run(logs, uploaded, mode=mode, now=FIXED_NOW)
        rerun = engine.run(logs, uploaded, mode=mode, now=FIXED_NOW) if check_determinism else None
        docs = runbook_texts(runbook_dir, path / "runbooks")
        results.append(score(exp, report, rerun, logs, docs))
    metrics: dict[str, float] = {}
    names = sorted({k for r in results for k in r.checks})
    for n in names:
        vals = [r.checks[n] for r in results if n in r.checks]
        metrics[n] = round(sum(vals) / len(vals), 3)
    metrics["scenarios_passed"] = round(sum(r.passed for r in results) / len(results), 3)
    return results, metrics


def markdown_report(results: list[ScenarioResult], metrics: dict, mode: str) -> str:
    lines = [f"# SENTINEL AI evaluation ({mode} mode)", "", "| Metric | Score |", "|---|---|"]
    lines += [f"| {k} | {v:.1%} |" for k, v in metrics.items()]
    lines += ["", "| Scenario | Pass | Root cause | Status | Severity | Steps | Failed checks |",
              "|---|---|---|---|---|---|---|"]
    for r in results:
        failed = ", ".join(k for k, v in r.checks.items() if not v) or "-"
        d = r.details
        lines.append(f"| {r.id} | {'✅' if r.passed else '❌'} | {d['root_cause'] or '—'} | {d['status']} | "
                     f"{d['severity']} | {d['steps']} | {failed} |")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------------------------ held-out probes
HELDOUT_NOW = "2026-12-01T12:00:00Z"


def _probe_log(service: str, error: str, n_err: int = 25) -> str:
    """Healthy traffic followed by a burst of one error wording (the same shape for every probe)."""
    out = [f"2026-12-01T10:{i:02d}:{i % 50:02d}Z INFO {service} request handled path=/api/items/{i} status=200 "
           f"dur_ms={20 + i}" for i in range(60)]
    out += [f"2026-12-01T11:{10 + i // 3:02d}:{(i * 7) % 60:02d}Z ERROR {service} {error}" for i in range(n_err)]
    return "\n".join(out)


def run_heldout(probes_path: Path, runbook_dir: Path, engine: TriageEngine | None = None,
                mode: str = "offline") -> tuple[list[dict], dict]:
    """Detection metrics on error wordings that were written after the rules and are never used to tune them."""
    engine = engine or TriageEngine(load_runbook_dir(runbook_dir))
    docs = runbook_texts(runbook_dir)
    rows = []
    for p in json.loads(probes_path.read_text())["probes"]:
        logs = {f"{p['service']}.log": _probe_log(p["service"], p["error"])}
        r = engine.run(logs, [], mode=mode, now=HELDOUT_NOW).model_dump(mode="json")
        f = {x["id"]: x for x in r["findings"]}.get(r["root_cause"]["primary_finding_id"] or "")
        got = f["category"] if f else None
        exp = p["expected_category"]
        rows.append({"id": p["id"], "expected": exp, "got": got, "status": r["root_cause"]["status"],
                     "affected_ok": exp is None or p["service"] in r["incident"]["affected_services"],
                     "commands": sum(1 for s in r["remediation_checklist"] if s["command"]),
                     "grounding_errors": len(grounding_errors(r, logs, docs)),
                     "outcome": ("correct" if got == exp else "wrong_cause" if got and exp else
                                 "false_positive" if got and exp is None else "missed" if exp else "correct")})
    pos = [x for x in rows if x["expected"]]
    neg = [x for x in rows if not x["expected"]]
    detected = [x for x in pos if x["outcome"] == "correct"]
    named = [x for x in rows if x["got"]]

    def rate(a, b):
        return round(len(a) / len(b), 3) if b else 0.0

    metrics = {
        "positives": len(pos), "negatives": len(neg),
        "detection_recall": rate(detected, pos),
        "wrong_cause_rate": rate([x for x in pos if x["outcome"] == "wrong_cause"], pos),
        "missed_rate": rate([x for x in pos if x["outcome"] == "missed"], pos),
        "false_positive_rate": rate([x for x in neg if x["outcome"] == "false_positive"], neg),
        "precision_of_named_causes": rate([x for x in named if x["got"] == x["expected"]], named),
        "confirmed_when_wrong": sum(1 for x in rows if x["status"] == "confirmed" and x["got"] != x["expected"]),
        "affected_service_accuracy": rate([x for x in detected if x["affected_ok"]], detected),
        "commands_when_undetected": sum(x["commands"] for x in rows if not x["got"]),
        "citation_errors": sum(x["grounding_errors"] for x in rows),
    }
    return rows, metrics


def heldout_markdown(rows: list[dict], m: dict) -> str:
    lines = ["# Held-out detection probes (offline mode)", "",
             "Error wordings written after the detection rules were frozen. They are **not** used to tune the rules,",
             "so these numbers measure generalisation, unlike the scenario suite (which shares its authors' wording).", "",
             "| Metric | Value |", "|---|---|"]
    lines += [f"| {k} | {v:.1%} |" if isinstance(v, float) else f"| {k} | {v} |" for k, v in m.items()]
    lines += ["", "| Probe | Expected | Got | Status | Outcome |", "|---|---|---|---|---|"]
    lines += [f"| {x['id']} | {x['expected'] or '— (benign)'} | {x['got'] or '—'} | {x['status']} | {x['outcome']} |"
              for x in rows]
    return "\n".join(lines) + "\n"
