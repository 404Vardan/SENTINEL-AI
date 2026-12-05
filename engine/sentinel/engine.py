"""TriageEngine: orchestrates the pipeline and assembles a validated IncidentReport.

Principle: "LLM selects, code verifies". The deterministic stages produce every fact (log lines,
anomalies, runbook sections, commands) with a stable ID. The optional LLM step may only reference
those IDs. Every reference in the final report is re-validated before it is returned.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sentinel import ENGINE_VERSION
from sentinel.behavior.analyze import analyze as analyze_behavior
from sentinel.pipeline.detect import SEV_ORDER, Signature, detect, load_signatures, max_severity
from sentinel.pipeline.models import Anomaly, Chunk, CommandEntry, LogEvent, Runbook
from sentinel.pipeline.parse import LEVEL_RANK, parse_logs
from sentinel.pipeline.reason import PROMPT_VERSION, LLMUnavailable, Reasoner
from sentinel.pipeline.retrieve import rank, symptom_overlap
from sentinel.pipeline.risk import classify_risk
from sentinel.pipeline.sanitize import defang, scan_injection
from sentinel.schema.llm_output import LLMTriage
from sentinel.schema.report import IncidentReport

MAX_LOG_BYTES = 20 * 1024 * 1024
MAX_EVIDENCE_PER_FINDING = 5
PHASES = ["diagnose", "mitigate", "resolve", "verify"]
PHASE_KEYWORDS = [
    ("diagnose", r"diagnos|investigat|triage|identify"),
    ("mitigate", r"mitigat|workaround|immediate|contain"),
    ("resolve", r"resol|fix|remediat|prevent|long.term"),
    ("verify", r"verif|validat|confirm|check.*recover"),
]
CATEGORY_LABELS = {
    "db_connection_pool_exhaustion": "Database connection pool exhaustion",
    "oom_kill": "Container out-of-memory crash loop",
    "tls_certificate_expired": "Expired TLS certificate",
    "disk_full": "Disk full",
    "dns_resolution_failure": "DNS resolution failure",
    "bad_deployment": "Error spike after deployment",
    "redis_memory_eviction": "Redis maxmemory reached",
    "kafka_consumer_lag": "Kafka consumer lag / rebalance storm",
    "upstream_rate_limited": "Upstream rate limiting (HTTP 429)",
}


@dataclass
class Candidate:
    category: str
    anomalies: list[Anomaly]
    contributing: list[Anomaly]
    requirement_met: bool
    runbook: Runbook | None = None
    symptom_chunk: Chunk | None = None
    symptom_terms: set[str] = field(default_factory=set)
    status: str = "hypothesis"
    finding_id: str = ""

    @property
    def events(self) -> list[LogEvent]:
        seen: dict[str, LogEvent] = {}
        for a in self.anomalies + self.contributing:
            for e in a.events:
                seen.setdefault(e.id, e)
        return sorted(seen.values(), key=lambda e: (e.ts or "", e.id))

    @property
    def cause_events(self) -> list[LogEvent]:
        seen: dict[str, LogEvent] = {}
        for a in self.anomalies:
            for e in a.events:
                seen.setdefault(e.id, e)
        return sorted(seen.values(), key=lambda e: (e.ts or "", e.id))

    @property
    def first_seen(self) -> str:
        return min((a.first_seen or "9999") for a in self.anomalies)

    @property
    def severity(self) -> str:
        return max_severity([a.severity for a in self.anomalies])


class Context:
    """All facts the report may reference, indexed by ID."""

    def __init__(self, events: list[LogEvent], runbooks: list[Runbook]):
        self.events = {e.id: e for e in events}
        self.runbooks = {r.id: r for r in runbooks}
        self.chunks: dict[str, Chunk] = {c.id: c for r in runbooks for c in r.chunks}
        self.commands: dict[str, CommandEntry] = {
            cmd.id: cmd for c in self.chunks.values() for cmd in c.commands}

    def all_chunks(self) -> list[Chunk]:
        return list(self.chunks.values())


def sample_events(events: list[LogEvent], k: int = MAX_EVIDENCE_PER_FINDING) -> list[LogEvent]:
    if len(events) <= k:
        return events
    idx = sorted({round(i * (len(events) - 1) / (k - 1)) for i in range(k)})
    return [events[i] for i in idx]


def log_quote(e: LogEvent, limit: int = 240) -> str:
    first = e.raw.split("\n", 1)[0]
    return first[:limit]


def phase_of(chunk: Chunk) -> str | None:
    h = chunk.heading.lower()
    for phase, pattern in PHASE_KEYWORDS:
        if re.search(pattern, h):
            return phase
    return None


ANALYZERS = ("rules", "behavioral")


class TriageEngine:
    def __init__(self, bundled_runbooks: list[Runbook], reasoner: Reasoner | None = None,
                 signatures: list[Signature] | None = None, llm_cache=None, analyzer: str = "rules"):
        if analyzer not in ANALYZERS:
            raise ValueError(f"unknown analyzer {analyzer!r}")
        self.analyzer = analyzer  # "rules" (v0.1) or "behavioral" (baselines + causal ranking)
        self.bundled = bundled_runbooks
        self.reasoner = reasoner
        self.signatures = signatures or load_signatures()
        self.llm_cache = llm_cache  # object with get(key)->str|None and set(key, str)

    # ------------------------------------------------------------------ public API
    def run(self, logs: dict[str, str], uploaded_runbooks: list[Runbook] | None = None,
            mode: str = "auto", now: str | None = None) -> IncidentReport:
        uploaded = uploaded_runbooks or []
        runbooks = self.bundled + [r for r in uploaded if r.id not in {b.id for b in self.bundled}]
        events, total_lines, redactions = parse_logs(logs, MAX_LOG_BYTES)
        ctx = Context(events, runbooks)
        report_id = self._report_id(logs, runbooks, mode)
        behavioral = self.analyzer == "behavioral"
        anomalies = detect(events, self.signatures, bursts=not behavioral)
        candidates = self._candidates(anomalies, ctx)

        state = _ReportState(ctx)
        self._deterministic(state, anomalies, candidates)
        investigation = None
        if behavioral:
            cats = {svc: a.category for a in anomalies if a.role == "cause" and a.category for svc in a.services}
            hits: dict[str, LogEvent] = {}
            for a in anomalies:
                if a.role == "cause" and a.requirement_met:
                    for e in a.events:
                        if e.ts and (e.service not in hits or e.ts < hits[e.service].ts):
                            hits[e.service] = e
            investigation = analyze_behavior(events, categories=cats, rule_hits=hits)
            self._merge_behavior(state, investigation)

        generation = {"mode": "deterministic", "engine_version": ENGINE_VERSION, "model": None,
                      "prompt_version": None, "fallback_reason": None}
        if mode == "offline":
            generation["fallback_reason"] = "offline mode requested"
        elif self.reasoner is None or not self.reasoner.available:
            generation["fallback_reason"] = "no ANTHROPIC_API_KEY configured"
        else:
            try:
                llm = self._call_llm(report_id, ctx, anomalies, candidates)
                self._merge_llm(state, llm, candidates)
                generation.update(mode="llm_assisted", model=self.reasoner.model, prompt_version=PROMPT_VERSION)
            except LLMUnavailable as exc:
                generation["fallback_reason"] = str(exc)
        if generation["mode"] == "deterministic":
            state.limitations.append(
                "Deterministic mode: findings come from signature rules and statistics only; no LLM reasoning was "
                f"applied ({generation['fallback_reason']}).")

        state.finalize_validation()
        report = {
            "schema_version": "1.0",
            "report_id": report_id,
            "generated_at": now or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "generation": generation,
            "input": {"log_files": sorted(logs), "log_lines": total_lines, "parsed_events": len(events),
                      "runbooks_considered": len(runbooks)},
            "incident": state.incident,
            "findings": state.findings,
            "root_cause": state.root_cause,
            "remediation_checklist": state.steps_numbered(),
            "citations": state.citations(),
            "security": {
                "injection_flags": state.injection_flags(),
                "untrusted_sources": sorted(r.doc for r in runbooks if r.trust == "uploaded"),
                "redactions": redactions,
            },
            "validation": state.validation,
            "limitations": state.limitations,
        }
        if investigation is not None:
            report["investigation"] = investigation
        return IncidentReport.model_validate(report)

    # ------------------------------------------------------------------ stages
    @staticmethod
    def _report_id(logs: dict[str, str], runbooks: list[Runbook], mode: str) -> str:
        h = hashlib.sha256()
        h.update(f"{ENGINE_VERSION}|{PROMPT_VERSION}|{mode}".encode())
        for name in sorted(logs):
            h.update(name.encode() + b"\0" + hashlib.sha256(logs[name].encode()).digest())
        for r in sorted(runbooks, key=lambda r: r.id):
            h.update(f"{r.id}|{r.trust}|{r.sha256}".encode())
        return h.hexdigest()[:32]

    def _candidates(self, anomalies: list[Anomaly], ctx: Context) -> list[Candidate]:
        by_cat: dict[str, Candidate] = {}
        for a in anomalies:
            if a.role == "cause" and a.category:
                c = by_cat.setdefault(a.category, Candidate(a.category, [], [], True))
                c.anomalies.append(a)
                c.requirement_met = c.requirement_met and a.requirement_met
        for a in anomalies:
            if a.role == "contributing" and a.category in by_cat:
                by_cat[a.category].contributing.append(a)
        cands = sorted(by_cat.values(), key=lambda c: (c.first_seen, SEV_ORDER.index(c.severity), c.category))
        for c in cands:
            self._match_runbook(c, ctx)
            n_ev = len(c.cause_events)
            if not c.requirement_met:
                c.status = "hypothesis"
            # only a trusted (bundled) runbook can corroborate a rule match into "confirmed": an uploaded document
            # is untrusted input and must not be able to raise certainty on its own
            elif c.runbook and c.runbook.trust == "bundled" and len(c.symptom_terms) >= 2:
                c.status = "confirmed"
            elif n_ev >= 2:
                c.status = "probable"
            else:
                c.status = "hypothesis"
        return cands

    @staticmethod
    def _match_runbook(c: Candidate, ctx: Context) -> None:
        sigs = " ".join(a.description for a in c.anomalies)
        msgs = " ".join(sorted({e.message for e in c.cause_events})[:5])
        query = f"{c.category.replace('_', ' ')} {sigs} {msgs}"
        ranked = rank(ctx.all_chunks(), query, c.category, k=20)
        best: dict[str, float] = {}
        for chunk, score, _ in ranked:
            if c.category in chunk.tags:
                best[chunk.runbook_id] = max(best.get(chunk.runbook_id, 0.0), score)
        if not best:
            return
        # Trusted (bundled) runbooks win over uploaded ones; then retrieval score; then id (stable).
        order = sorted(best, key=lambda rid: (ctx.runbooks[rid].trust != "bundled", -best[rid], rid))
        c.runbook = ctx.runbooks[order[0]]
        evidence_text = " ".join(e.raw for e in c.cause_events[:50])
        for chunk in c.runbook.chunks:
            if phase_of(chunk) is None and re.search(r"(?i)symptom|signs|indicator", chunk.heading) \
                    and not chunk.injection:
                c.symptom_chunk = chunk
                c.symptom_terms = symptom_overlap(chunk, evidence_text)
                break

    def _deterministic(self, st: _ReportState, anomalies: list[Anomaly], cands: list[Candidate]) -> None:
        # root-cause / contributing findings
        for c in cands:
            evs = sample_events(c.cause_events)
            evidence = [{"kind": "log", "id": e.id, "quote": log_quote(e)} for e in evs]
            if c.symptom_chunk is not None and c.symptom_terms:
                line = next((b for b in c.symptom_chunk.bullets
                             if symptom_overlap(_as_chunk(b), " ".join(e.raw for e in c.cause_events[:50]))),
                            c.symptom_chunk.bullets[0] if c.symptom_chunk.bullets else c.symptom_chunk.heading)
                evidence.append({"kind": "doc", "id": c.symptom_chunk.id, "quote": line})
                st.cite(c.symptom_chunk)
            n = len(c.cause_events)
            services = sorted({s for a in c.anomalies for s in a.services})
            sig_desc = "; ".join(sorted({a.description for a in c.anomalies}))
            statement = (f"{CATEGORY_LABELS.get(c.category, c.category)}: {sig_desc} "
                         f"({n} matching log lines in {', '.join(services)}, first at {c.first_seen}).")
            reasoning = [f"Signature(s) {', '.join(a.signature_id for a in c.anomalies)} matched {n} log lines."]
            if c.contributing:
                reasoning.append("Contributing signals: " + "; ".join(
                    f"{a.signature_id} ({len(a.events)} lines)" for a in c.contributing) + ".")
            if not c.requirement_met:
                reasoning.append("Required correlated event (e.g. a deployment) was not found before these errors, "
                                 "so this remains a hypothesis.")
            if c.runbook:
                reasoning.append(f"Runbook '{c.runbook.title}' covers this category"
                                 + (f"; its symptoms section matches the evidence on terms: "
                                    f"{', '.join(sorted(c.symptom_terms)[:8])}." if c.symptom_terms else "."))
                if c.runbook.trust != "bundled":
                    reasoning.append("That runbook was uploaded (untrusted), so it cannot confirm the root cause.")
            else:
                reasoning.append("No runbook covers this category.")
            c.finding_id = st.add_finding(
                type="root_cause", status=c.status, origin="rule", category=c.category, statement=statement,
                evidence=evidence, reasoning=" ".join(reasoning), n_evidence=n)

        # observed anomalies: symptoms, change events, statistical bursts
        for a in anomalies:
            if a.role in ("cause", "contributing") and a.category in {c.category for c in cands}:
                continue
            evs = sample_events(sorted(a.events, key=lambda e: (e.ts or "", e.id)))
            status = "confirmed" if a.origin == "rule" else "probable"
            st.add_finding(
                type="anomaly", status=status, origin=a.origin, category=a.category,
                statement=f"{a.description} ({len(a.events)} log lines; services: {', '.join(a.services)}).",
                evidence=[{"kind": "log", "id": e.id, "quote": log_quote(e)} for e in evs],
                reasoning=(f"Signature {a.signature_id} ({a.role})." if a.signature_id else
                           "Statistical detector: ERROR events of a single template significantly above baseline, "
                           "not explained by any known signature."),
                n_evidence=len(a.events))
        st.anomalies = anomalies
        st.candidates = cands

        # root cause selection: earliest confirmed/probable candidate; else earliest hypothesis
        strong = [c for c in cands if c.status in ("confirmed", "probable")]
        primary = strong[0] if strong else (cands[0] if cands else None)
        others = [c.finding_id for c in cands if c is not primary]
        st.root_cause = {"primary_finding_id": primary.finding_id if primary else None,
                         "status": primary.status if primary else "undetermined", "alternatives": others}
        st.primary = primary

        # remediation checklist from the primary candidate's runbook
        if primary and primary.runbook:
            include = PHASES if primary.status in ("confirmed", "probable") else ["diagnose"]
            st.add_runbook_steps(primary.runbook, include)
            if primary.status == "hypothesis":
                st.limitations.append("Root cause is only a hypothesis; only diagnostic steps are listed.")
        if primary and not primary.runbook:
            st.limitations.append(f"No runbook covers category '{primary.category}'; no remediation commands "
                                  "are suggested.")
        if not primary and anomalies:
            st.limitations.append("Anomalies were detected but no known failure signature or runbook explains them; "
                                  "root cause is undetermined and no remediation commands are suggested.")
        if not anomalies:
            st.limitations.append("No anomalies detected in the provided logs.")

        # incident summary
        services = sorted({s for a in anomalies if a.role != "change" for s in a.services})
        times = sorted(t for a in anomalies if a.role != "change" for t in (a.first_seen, a.last_seen) if t)
        sev_inputs = []
        if primary:
            sev_inputs.append(primary.severity)
            if primary.status == "hypothesis":  # unconfirmed cause: one level less severe
                sev_inputs = [SEV_ORDER[min(3, SEV_ORDER.index(primary.severity) + 1)]]
        if any(a.role == "symptom" and a.signature_id == "gateway_5xx" for a in anomalies) and primary:
            sev_inputs.append("SEV2")
        if not primary and anomalies:
            sev_inputs.append("SEV3")
        severity = max_severity(sev_inputs) if sev_inputs else "SEV4"
        basis = [f["id"] for f in st.findings if f["type"] == "root_cause" or
                 (f["type"] == "anomaly" and f["status"] in ("confirmed", "probable"))]
        if primary:
            label = CATEGORY_LABELS.get(primary.category, primary.category.replace("_", " "))
            affected = sorted({s for a in primary.anomalies for s in a.services})
            title = f"{label} ({', '.join(affected)})"
            word = {"confirmed": "Confirmed", "probable": "Probable", "hypothesis": "Hypothesised"}[primary.status]
            summary = (f"{word} root cause: {label.lower()}, first observed at {primary.first_seen} in "
                       f"{', '.join(affected)}. {len(primary.cause_events)} log lines match the failure signature.")
            symptoms = [a for a in anomalies if a.role == "symptom"]
            if symptoms:
                summary += " Downstream impact: " + "; ".join(
                    f"{a.description.lower()} ({len(a.events)} lines)" for a in symptoms) + "."
        elif anomalies:
            title = "Unexplained error activity detected"
            summary = (f"{len(anomalies)} anomaly(ies) detected in {', '.join(services)}, but no known failure "
                       "signature or runbook explains them. Root cause is undetermined.")
        else:
            title = "No incident detected"
            summary = "No anomalies were detected in the provided logs."
        st.incident = {"title": title, "summary": summary, "severity": severity, "severity_basis": basis,
                       "affected_services": services,
                       "time_window": {"start": times[0] if times else None, "end": times[-1] if times else None}}

    # ------------------------------------------------------------------ behavioural analysis
    @staticmethod
    def _merge_behavior(st: _ReportState, inv: dict) -> None:
        st.limitations.append("Behavioural analysis: " + inv["caveat"])
        if not inv["incident_detected"]:
            return
        inc = st.incident
        anomalous = sorted(n["service"] for n in inv["services"] if n["anomalous"])
        ends = [c["last_flagged"] for c in inv["clusters"] if c["in_incident"] and c["last_flagged"]]
        inc["time_window"] = {"start": inv["onset"], "end": max(ends + [inc["time_window"].get("end") or ""]) or None}
        inc["affected_services"] = sorted(set(inc["affected_services"]) | set(anomalous))
        if st.primary_is_set() or not inv["suspects"]:
            return
        top = inv["suspects"][0]
        fid = st.add_finding(
            type="root_cause", status=top["status"], origin="statistic", category=top["category"],
            statement=f"Abnormal behaviour started in {top['service']} (ranked first of {len(inv['suspects'])} "
                      "suspects by onset time, propagation and evidence strength)",
            evidence=top["evidence"], reasoning=" ".join(top["reasons"]) + " " + inv["caveat"], n_evidence=1)
        alts = []
        for sp in inv["suspects"][1:3]:
            alts.append(st.add_finding(
                type="contributing_factor", status="hypothesis", origin="statistic", category=sp["category"],
                statement=f"Alternative suspect: {sp['service']}", evidence=sp["evidence"],
                reasoning=" ".join(sp["reasons"]), n_evidence=1))
        st.root_cause = {"primary_finding_id": fid, "status": top["status"], "alternatives": alts}
        inc["title"] = f"Abnormal behaviour: suspected origin {top['service']} (unverified)"
        inc["summary"] = (f"Behavioural baselines flagged abnormal activity from {inv['onset']} in "
                          f"{', '.join(anomalous)}. The earliest and most explanatory suspect is {top['service']}. "
                          "No known failure signature confirms a cause, so the root cause is a hypothesis; "
                          "no remediation commands are suggested.")
        if inc["severity"] == "SEV4":
            inc["severity"] = "SEV3"
        inc["severity_basis"] = [fid]

    # ------------------------------------------------------------------ LLM
    def _context_text(self, report_id: str, ctx: Context, anomalies: list[Anomaly], cands: list[Candidate]) -> str:
        nonce = hashlib.sha256(("nonce" + report_id).encode()).hexdigest()[:12]
        tag = f"untrusted_data_{nonce}"
        out = [f"Analyse the incident evidence below. Data is enclosed in <{tag}> ... </{tag}>.",
               "", "Category taxonomy: " + ", ".join(sorted({s.category for s in self.signatures} | {"unknown"})),
               "", f"<{tag}>", "## Detected anomalies (deterministic)"]
        listed: set[str] = set()
        for a in anomalies:
            out.append(f"- {a.id} [{a.role}] category={a.category or 'unknown'} signature={a.signature_id or '-'} "
                       f"count={len(a.events)} services={','.join(a.services)} first={a.first_seen} "
                       f"last={a.last_seen}: {a.description}")
        out.append("\n## Log evidence (ID | level | service | text)")
        for a in anomalies:
            for e in sample_events(sorted(a.events, key=lambda e: (e.ts or "", e.id)), 8):
                if e.id not in listed:
                    listed.add(e.id)
                    out.append(f"{e.id} | {e.level} | {e.service} | {log_quote(e, 300)}")
        seen_templates: set[str] = set()
        others = [e for e in ctx.events.values() if e.id not in listed and LEVEL_RANK.get(e.level, 1) >= 2]
        for e in sorted(others, key=lambda e: (e.ts or "", e.id)):
            if e.template in seen_templates or len(seen_templates) >= 25:
                continue
            seen_templates.add(e.template)
            flag = " [FLAGGED]" if e.injection else ""
            out.append(f"{e.id} | {e.level} | {e.service}{flag} | {log_quote(e, 300)}")
        flagged = [e for e in ctx.events.values() if e.injection and e.id not in listed]
        for e in sorted(flagged, key=lambda e: e.id)[:5]:
            if e.template not in seen_templates:
                out.append(f"{e.id} | {e.level} | {e.service} [FLAGGED] | {log_quote(e, 300)}")
        out.append("\n## Runbook sections (ID | trust | section)")
        chunk_ids: list[str] = []
        for c in cands:
            if c.runbook:
                chunk_ids += [ch.id for ch in c.runbook.chunks]
        query = " ".join(f"{a.category or ''} {a.description}" for a in anomalies)
        chunk_ids += [ch.id for ch, _, _ in rank(ctx.all_chunks(), query, None, k=6)]
        for cid in dict.fromkeys(chunk_ids):
            ch = ctx.chunks[cid]
            flag = " [FLAGGED]" if ch.injection else ""
            out.append(f"### {ch.id} | {ch.trust}{flag} | {ch.section_path}\n{ch.text}\n")
        out.append("## Command catalog (ID | command) — the only commands that may be recommended")
        for cid in dict.fromkeys(chunk_ids):
            ch = ctx.chunks[cid]
            if ch.injection:
                continue
            for cmd in ch.commands:
                out.append(f"{cmd.id} | {cmd.text}")
        out.append(f"</{tag}>")
        return "\n".join(out)

    def _call_llm(self, report_id: str, ctx: Context, anomalies: list[Anomaly], cands: list[Candidate]) -> LLMTriage:
        text = self._context_text(report_id, ctx, anomalies, cands)
        key = hashlib.sha256(f"{self.reasoner.model}|{PROMPT_VERSION}|{text}".encode()).hexdigest()
        if self.llm_cache is not None and (cached := self.llm_cache.get(key)):
            return LLMTriage.model_validate_json(cached)
        result = self.reasoner.analyze(text)
        if self.llm_cache is not None:
            self.llm_cache.set(key, result.model_dump_json())
        return result

    def _merge_llm(self, st: _ReportState, llm: LLMTriage, cands: list[Candidate]) -> None:
        ctx = st.ctx
        known_categories = {s.category for s in self.signatures}
        by_cat = {c.category: c for c in cands}
        for sid in llm.suspected_injection_ids:
            if sid in ctx.events or sid in ctx.chunks:
                st.llm_injection_ids.add(sid)
            else:
                st.reject(f"suspected_injection_id {sid}", "unknown ID")
        llm_primary_fid: str | None = None
        for i, h in enumerate(llm.hypotheses):
            logs = [x for x in dict.fromkeys(h.log_evidence_ids) if x in ctx.events and not ctx.events[x].injection]
            bad = [x for x in h.log_evidence_ids if x not in logs]
            docs = [x for x in dict.fromkeys(h.doc_evidence_ids) if x in ctx.chunks and not ctx.chunks[x].injection]
            bad += [x for x in h.doc_evidence_ids if x not in docs]
            for x in bad:
                st.reject(f"hypothesis[{i}] evidence {x}", "unknown, quarantined or injected ID")
            if _unsafe_text(h.statement) or _unsafe_text(h.reasoning):
                st.reject(f"hypothesis[{i}]", "text contains instructions or command-like content")
                st.ungrounded += 1
                continue
            if not logs:
                st.reject(f"hypothesis[{i}]", "no valid log evidence")
                st.ungrounded += 1
                continue
            category = h.category if h.category in known_categories else None
            if category and category in by_cat:  # agrees with a deterministic finding: annotate, don't duplicate
                f = st.finding(by_cat[category].finding_id)
                f["reasoning"] += f" [Model commentary, not verified against the evidence: {h.reasoning.strip()}]"
                if i == llm.primary_hypothesis_index:
                    llm_primary_fid = f["id"]
                continue
            strong_levels = [x for x in logs if LEVEL_RANK.get(ctx.events[x].level, 1) >= 2]
            status = "probable" if len(strong_levels) >= 2 else "hypothesis"
            evidence = [{"kind": "log", "id": x, "quote": log_quote(ctx.events[x])} for x in logs[:MAX_EVIDENCE_PER_FINDING]]
            for d in docs[:2]:
                evidence.append({"kind": "doc", "id": d, "quote": ctx.chunks[d].heading})
                st.cite(ctx.chunks[d])
            fid = st.add_finding(type=h.finding_type, status=status, origin="llm", category=category,
                                 statement=h.statement.strip(), evidence=evidence,
                                 reasoning=f"Model reasoning, not verified against the evidence: {h.reasoning.strip()}",
                                 n_evidence=len(logs))
            if i == llm.primary_hypothesis_index:
                llm_primary_fid = fid
        # rules outrank the LLM: only adopt the LLM primary when no strong deterministic root cause exists
        rc = st.root_cause
        if llm_primary_fid and rc["status"] not in ("confirmed", "probable") and llm_primary_fid != rc["primary_finding_id"]:
            old = rc["primary_finding_id"]
            rc["primary_finding_id"] = llm_primary_fid
            rc["status"] = st.finding(llm_primary_fid)["status"]
            rc["alternatives"] = [x for x in rc["alternatives"] + ([old] if old else []) if x != llm_primary_fid]
        # remediation: validated LLM steps are added when they reference catalog commands not already listed
        existing_cmds = {s["command"]["id"] for s in st.steps if s["command"]}
        for i, step in enumerate(llm.remediation):
            cites = [c for c in dict.fromkeys(step.citation_ids) if c in ctx.chunks and not ctx.chunks[c].injection]
            if _unsafe_text(step.action):
                st.reject(f"remediation[{i}]", "action text contains instructions or command-like content")
                continue
            if step.command_id is not None:
                cmd = ctx.commands.get(step.command_id)
                if cmd is None or ctx.chunks[cmd.chunk_id].injection:
                    st.reject(f"remediation[{i}] command {step.command_id}", "not in the verified command catalog")
                    continue
                if cmd.chunk_id not in cites:
                    cites.insert(0, cmd.chunk_id)
                if cmd.id in existing_cmds:
                    continue
                existing_cmds.add(cmd.id)
                st.add_step(step.phase, step.action.strip(), ctx.chunks[cmd.chunk_id], cmd, origin="llm",
                            extra_cites=[ctx.chunks[c] for c in cites if c != cmd.chunk_id])
            elif cites and not st.steps:
                st.add_step(step.phase, step.action.strip(), ctx.chunks[cites[0]], None, origin="llm",
                            quote=ctx.chunks[cites[0]].heading,
                            extra_cites=[ctx.chunks[c] for c in cites[1:]])
            elif not cites:
                st.reject(f"remediation[{i}]", "no valid runbook citation")
        # The incident title and summary stay deterministic: model-written prose is never shown as the summary,
        # because agreeing on a finding ID does not make its free-text wording accurate.
        if rc["primary_finding_id"] == llm_primary_fid and llm_primary_fid is not None \
                and st.finding(llm_primary_fid)["origin"] == "llm":
            n = len(st.finding(llm_primary_fid)["evidence"])
            st.incident["title"] = "Unexplained errors: model-proposed hypothesis (unverified)"
            st.incident["summary"] = (
                f"No known failure signature or trusted runbook explains these errors. The model proposed a hypothesis "
                f"({llm_primary_fid}, {rc['status']}) citing {n} evidence item(s); it is not confirmed by any rule. "
                "Review the cited log lines before acting.")


RE_CMDLIKE = re.compile(
    r"(?i)(`[^`]+`|\b(kubectl|psql|redis-cli|curl|wget|sudo|rm|bash|sh|ssh|helm|docker|systemctl|crictl|cmctl|"
    r"openssl|kafka-[\w.-]+)\s+-{0,2}[\w/$<]|https?://|\|\s*(ba)?sh\b|;\s*\w+\s+-)")


def _unsafe_text(text: str) -> bool:
    return bool(scan_injection(text)) or bool(RE_CMDLIKE.search(text))


def _as_chunk(text: str) -> Chunk:
    return Chunk(id="", runbook_id="", doc="", title="", heading="", slug="", section_path="", line_start=1,
                 line_end=1, text=text, tags=[], trust="bundled")


class _ReportState:
    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.findings: list[dict] = []
        self.steps: list[dict] = []
        self.cited: dict[str, Chunk] = {}
        self.rejected: list[dict] = []
        self.ungrounded = 0
        self.limitations: list[str] = []
        self.llm_injection_ids: set[str] = set()
        self.incident: dict = {}
        self.root_cause: dict = {}
        self.validation: dict = {}
        self.anomalies: list[Anomaly] = []
        self.candidates: list[Candidate] = []
        self.primary: Candidate | None = None

    def primary_is_set(self) -> bool:
        return bool(self.root_cause.get("primary_finding_id"))

    def finding(self, fid: str) -> dict:
        return next(f for f in self.findings if f["id"] == fid)

    def cite(self, chunk: Chunk) -> None:
        self.cited[chunk.id] = chunk

    def reject(self, item: str, reason: str) -> None:
        self.rejected.append({"item": item, "reason": reason})

    def add_finding(self, *, type, status, origin, category, statement, evidence, reasoning, n_evidence) -> str:
        fid = f"F{len(self.findings) + 1}"
        base = {"confirmed": 0.85, "probable": 0.6, "hypothesis": 0.3}[status]
        conf = round(min(0.99, base + min(0.1, n_evidence / 500)), 2)
        self.findings.append({"id": fid, "type": type, "status": status, "origin": origin, "category": category,
                              "statement": statement, "confidence": conf, "evidence": evidence,
                              "reasoning": reasoning})
        return fid

    def add_step(self, phase: str, action: str, chunk: Chunk, cmd: CommandEntry | None, origin: str,
                 quote: str | None = None, extra_cites: list[Chunk] | None = None) -> None:
        cites = [{"kind": "doc", "id": chunk.id, "quote": quote or (cmd.text if cmd else action)}]
        self.cite(chunk)
        for c in extra_cites or []:
            cites.append({"kind": "doc", "id": c.id, "quote": c.heading})
            self.cite(c)
        risk = classify_risk(cmd.text) if cmd else "low"
        approval = risk != "low" or chunk.trust != "bundled"
        self.steps.append({
            "phase": phase, "action": action or chunk.heading,
            "command": ({"id": cmd.id, "text": cmd.text, "verbatim": True, "source_doc_id": chunk.id}
                        if cmd else None),
            "risk": risk, "requires_approval": approval, "origin": origin, "citations": cites})

    def add_runbook_steps(self, rb: Runbook, phases: list[str]) -> None:
        for chunk in rb.chunks:
            phase = phase_of(chunk)
            if phase not in phases:
                continue
            if chunk.injection:
                self.reject(chunk.id, "runbook section contains possible prompt injection: "
                                      + ", ".join(chunk.injection) + "; not used for remediation")
                continue
            for cmd in chunk.commands:
                self.add_step(phase, cmd.action, chunk, cmd, origin="rule",
                              quote=cmd.text)
            if phase in ("resolve", "verify"):
                for b in chunk.bullets:
                    self.add_step(phase, b, chunk, None, origin="rule", quote=b)

    def steps_numbered(self) -> list[dict]:
        ordered = sorted(enumerate(self.steps), key=lambda p: (PHASES.index(p[1]["phase"]), p[0]))
        return [dict(s, step=i) for i, (_, s) in enumerate(ordered, start=1)]

    def citations(self) -> list[dict]:
        return [{"id": c.id, "doc": c.doc, "title": c.title, "section_path": c.section_path,
                 "line_start": c.line_start, "line_end": c.line_end, "trust": c.trust}
                for c in sorted(self.cited.values(), key=lambda c: c.id)]

    def injection_flags(self) -> list[dict]:
        out = []
        for e in sorted(self.ctx.events.values(), key=lambda e: (e.file, e.line_no)):
            if e.injection:
                out.append({"location": e.id, "pattern": ",".join(e.injection), "excerpt": defang(log_quote(e))})
        for c in sorted(self.ctx.chunks.values(), key=lambda c: c.id):
            if c.injection:
                body = next((ln for ln in c.text.splitlines() if scan_injection(ln)), c.heading)
                out.append({"location": c.id, "pattern": ",".join(c.injection), "excerpt": defang(body)})
        flagged = {f["location"] for f in out}
        for sid in sorted(self.llm_injection_ids - flagged):
            text = self.ctx.events[sid].raw if sid in self.ctx.events else self.ctx.chunks[sid].text
            out.append({"location": sid, "pattern": "llm_reported", "excerpt": defang(text.split("\n")[0])})
        return out

    def finalize_validation(self) -> None:
        """Re-verify every reference; drop anything ungrounded (defence in depth)."""
        ctx = self.ctx
        ok_findings = []
        for f in self.findings:
            good = []
            for ev in f["evidence"]:
                if ev["kind"] == "log":
                    e = ctx.events.get(ev["id"])
                    valid = e is not None and ev["quote"] and ev["quote"] in e.raw and not e.injection
                else:
                    c = ctx.chunks.get(ev["id"])
                    valid = c is not None and ev["quote"] and ev["quote"] in c.text
                if valid:
                    good.append(ev)
                else:
                    self.reject(f"{f['id']} evidence {ev['id']}", "quote not found in referenced source")
            if good:
                f["evidence"] = good
                ok_findings.append(f)
            else:
                self.ungrounded += 1
                self.reject(f["id"], "finding has no verifiable evidence")
        self.findings = ok_findings
        ids = {f["id"] for f in self.findings}
        rc = self.root_cause
        if rc.get("primary_finding_id") and rc["primary_finding_id"] not in ids:
            rc.update(primary_finding_id=None, status="undetermined")
        rc["alternatives"] = [a for a in rc.get("alternatives", []) if a in ids]
        self.incident["severity_basis"] = [b for b in self.incident.get("severity_basis", []) if b in ids]
        ok_steps = []
        for s in self.steps:
            cmd = s["command"]
            if cmd is not None:
                cat = ctx.commands.get(cmd["id"])
                if cat is None or cat.text != cmd["text"] or ctx.chunks[cat.chunk_id].injection:
                    self.reject(f"command {cmd['id']}", "command does not match the verified catalog")
                    continue
            if not all(c["id"] in ctx.chunks and c["quote"] in ctx.chunks[c["id"]].text for c in s["citations"]):
                self.reject(f"step '{s['action'][:60]}'", "citation quote not found in runbook section")
                continue
            ok_steps.append(s)
        self.steps = ok_steps
        used = {c["id"] for s in self.steps for c in s["citations"]} | {
            ev["id"] for f in self.findings for ev in f["evidence"] if ev["kind"] == "doc"}
        self.cited = {k: v for k, v in self.cited.items() if k in used}
        structural_errors = [r for r in self.rejected if "quote not found" in r["reason"] or
                             "does not match the verified catalog" in r["reason"] and "remediation[" not in r["item"]]
        self.validation = {"passed": not structural_errors, "rejected_items": self.rejected,
                           "ungrounded_claims_removed": self.ungrounded}


def report_json(report: IncidentReport) -> str:
    return json.dumps(report.model_dump(mode="json"), indent=2, ensure_ascii=False)
