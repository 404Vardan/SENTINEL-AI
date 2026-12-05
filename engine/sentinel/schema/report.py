"""IncidentReport v1 — the public, strict output contract of SENTINEL AI.

Every model forbids extra fields. The exported JSON Schema (``report.schema.json``)
is generated from these models and is the contract judges / clients validate against.

Grounding rules enforced here (structural) and in the validator (semantic):
  * every finding carries >= 1 evidence reference;
  * every remediation step carries >= 1 citation;
  * a command is always a verbatim copy of a runbook code line (``verbatim`` is the literal True).
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"

# IDs produced by the deterministic pipeline.
#   log lines:       L:<log-file>:<line-number>          e.g. L:api.log:42
#   runbook chunks:  D:<runbook-id>#<section-slug>        e.g. D:db-connection-pool-exhaustion#mitigation
#   commands:        C:<runbook-id>#<section-slug>:<n>    e.g. C:db-connection-pool-exhaustion#mitigation:1
#   anomalies:       A<n>, findings: F<n>
LOG_ID_PATTERN = r"^L:[^\s]+:\d+$"
DOC_ID_PATTERN = r"^D:[a-z0-9][a-z0-9._-]*#[a-z0-9][a-z0-9-]*$"
CMD_ID_PATTERN = r"^C:[a-z0-9][a-z0-9._-]*#[a-z0-9][a-z0-9-]*:\d+$"
FINDING_ID_PATTERN = r"^F\d+$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=False, use_enum_values=True)


class Severity(str, Enum):
    SEV1 = "SEV1"  # critical: outage / data loss
    SEV2 = "SEV2"  # major: significant degradation
    SEV3 = "SEV3"  # minor: partial / limited impact
    SEV4 = "SEV4"  # informational / no incident


class GenerationMode(str, Enum):
    deterministic = "deterministic"
    llm_assisted = "llm_assisted"


class FindingType(str, Enum):
    anomaly = "anomaly"
    root_cause = "root_cause"
    contributing_factor = "contributing_factor"


class FindingStatus(str, Enum):
    confirmed = "confirmed"  # rule signature + log evidence + matching runbook symptom
    probable = "probable"  # statistical signal or LLM claim with >= 2 independent log evidences
    hypothesis = "hypothesis"  # anything weaker; never presented as fact


class Origin(str, Enum):
    rule = "rule"
    statistic = "statistic"
    llm = "llm"


class Phase(str, Enum):
    diagnose = "diagnose"
    mitigate = "mitigate"
    resolve = "resolve"
    verify = "verify"


class Risk(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class EvidenceRef(_Strict):
    kind: Literal["log", "doc"]
    id: str = Field(description="L:<file>:<line> for logs, D:<runbook>#<section> for runbook chunks")
    quote: str = Field(description="Exact substring of the referenced log line or runbook chunk")


class Generation(_Strict):
    mode: GenerationMode
    model: str | None = None
    engine_version: str
    prompt_version: str | None = None
    fallback_reason: str | None = Field(
        default=None, description="Why the LLM step was skipped or discarded, if it was"
    )


class TimeWindow(_Strict):
    start: str | None = Field(default=None, description="ISO-8601 timestamp of the first anomalous event")
    end: str | None = Field(default=None, description="ISO-8601 timestamp of the last anomalous event")


class Incident(_Strict):
    title: str
    summary: str
    severity: Severity
    severity_basis: list[str] = Field(description="Evidence / finding IDs that justify the severity")
    affected_services: list[str]
    time_window: TimeWindow


class Finding(_Strict):
    id: str = Field(pattern=FINDING_ID_PATTERN)
    type: FindingType
    status: FindingStatus
    origin: Origin
    category: str | None = Field(default=None, description="Failure category from the signature taxonomy")
    statement: str
    confidence: float = Field(ge=0.0, le=1.0, description="Deterministically computed, not model-reported")
    evidence: list[EvidenceRef] = Field(min_length=1)
    reasoning: str


class RootCause(_Strict):
    primary_finding_id: str | None = Field(
        description="Finding ID of the most likely root cause, or null when evidence is insufficient"
    )
    status: FindingStatus | Literal["undetermined"]
    alternatives: list[str] = Field(default_factory=list, description="Other root-cause finding IDs")


class Command(_Strict):
    id: str = Field(pattern=CMD_ID_PATTERN)
    text: str = Field(description="Verbatim command copied from the cited runbook code block")
    verbatim: Literal[True] = True
    source_doc_id: str = Field(pattern=DOC_ID_PATTERN)


class RemediationStep(_Strict):
    step: int = Field(ge=1)
    phase: Phase
    action: str
    command: Command | None = None
    risk: Risk
    requires_approval: bool
    origin: Origin
    citations: list[EvidenceRef] = Field(min_length=1)


class Citation(_Strict):
    id: str = Field(pattern=DOC_ID_PATTERN)
    doc: str = Field(description="Runbook file name")
    title: str
    section_path: str = Field(description="Heading path, e.g. 'DB pool exhaustion > Mitigation'")
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    trust: Literal["bundled", "uploaded"]


class InjectionFlag(_Strict):
    location: str = Field(description="Log line ID or runbook chunk ID where the pattern was found")
    pattern: str
    excerpt: str


class Security(_Strict):
    injection_flags: list[InjectionFlag] = Field(default_factory=list)
    untrusted_sources: list[str] = Field(default_factory=list)
    redactions: int = Field(default=0, ge=0, description="Number of secrets redacted before analysis")


class RejectedItem(_Strict):
    item: str
    reason: str


class Validation(_Strict):
    passed: bool
    rejected_items: list[RejectedItem] = Field(default_factory=list)
    ungrounded_claims_removed: int = Field(default=0, ge=0)


class InputSummary(_Strict):
    log_files: list[str]
    log_lines: int = Field(ge=0)
    parsed_events: int = Field(ge=0)
    runbooks_considered: int = Field(ge=0)


class AnomalyCluster(_Strict):
    id: str = Field(pattern=r"^K\d+$")
    service: str
    template: str = Field(description="Log template learned by the Drain parser (<*> = variable)")
    level: Literal["DEBUG", "INFO", "WARN", "ERROR", "CRITICAL"]
    reason: Literal["novel", "rate", "stopped"] = Field(
        description="novel: never seen in the baseline; rate: frequency far above the baseline; stopped: a steady "
                    "baseline template disappeared")
    explanation: str
    first_flagged: str | None
    last_flagged: str | None
    flagged_minutes: int = Field(ge=0)
    flagged_count: int = Field(ge=0)
    baseline_per_min: float = Field(ge=0)
    incident_per_min: float = Field(ge=0)
    score: float = Field(ge=0)
    first_event_id: str | None = None
    sample_event_ids: list[str] = Field(default_factory=list)
    in_incident: bool = False


class TimelineEntry(_Strict):
    ts: str
    service: str
    cluster_id: str
    text: str


class ServiceNode(_Strict):
    service: str
    anomalous: bool
    onset: str | None = None
    events: int = Field(ge=0)


class DependencyEdge(_Strict):
    source: str = Field(description="Caller (depends on target)")
    target: str
    evidence: str = Field(description="How the dependency was inferred from the logs")
    example_event_id: str | None = None


class Suspect(_Strict):
    rank: int = Field(ge=1)
    service: str
    score: float
    onset: str | None
    category: str | None = Field(default=None, description="Failure category if a signature matched this service")
    status: Literal["probable", "hypothesis"]
    reasons: list[str]
    evidence: list[EvidenceRef] = Field(min_length=1)


class ServiceComparison(_Strict):
    service: str
    baseline_events_per_min: float = Field(ge=0)
    incident_events_per_min: float = Field(ge=0)
    baseline_error_ratio: float = Field(ge=0, le=1)
    incident_error_ratio: float = Field(ge=0, le=1)
    new_templates: int = Field(ge=0)
    rate_changes: int = Field(ge=0)
    stopped_templates: int = Field(ge=0)


class SimilarIncident(_Strict):
    report_id: str
    similarity: float = Field(ge=0, le=1)
    title: str
    created_at: str
    root_cause_service: str | None = Field(default=None, description="Ranked cause of the past incident, or the "
                                           "engineer's correction when the feedback was 'different_cause'")
    cause_category: str | None = None
    shared_services: list[str] = Field(default_factory=list)
    template_similarity: float = Field(default=0, ge=0, le=1, description="TF-IDF cosine of the template "
                                       "distributions (the main similarity component)")
    feedback: Literal["confirmed", "rejected", "different_cause"] | None = Field(
        default=None, description="Engineer feedback; null means the ranked cause was never verified")
    resolution: str | None = Field(default=None, description="Engineer-recorded resolution (only shown when an "
                                   "engineer confirmed or corrected the cause)")


class Investigation(_Strict):
    analyzer: str
    caveat: str = "Ranking reflects temporal correlation and inferred dependencies, not proven causation."
    baseline: dict[str, float | int | str]
    incident_detected: bool
    onset: str | None = None
    clusters: list[AnomalyCluster]
    timeline: list[TimelineEntry]
    services: list[ServiceNode]
    edges: list[DependencyEdge]
    suspects: list[Suspect]
    comparison: list[ServiceComparison]
    similar_incidents: list[SimilarIncident] = Field(default_factory=list)


class IncidentReport(_Strict):
    schema_version: Literal["1.0"] = SCHEMA_VERSION
    report_id: str = Field(pattern=r"^[0-9a-f]{16,64}$", description="Hash of inputs + engine version")
    generated_at: str
    generation: Generation
    input: InputSummary
    incident: Incident
    findings: list[Finding]
    root_cause: RootCause
    remediation_checklist: list[RemediationStep]
    citations: list[Citation]
    security: Security
    validation: Validation
    limitations: list[str]
    investigation: Investigation | None = Field(
        default=None, description="Behavioural analysis: baseline anomalies, timeline, dependency graph, ranked "
                                  "suspects and similar past incidents (analyzer=behavioral)")
