// Mirrors engine/sentinel/schema/report.py (IncidentReport v1).
export type Severity = "SEV1" | "SEV2" | "SEV3" | "SEV4";
export type Status = "confirmed" | "probable" | "hypothesis";
export type Origin = "rule" | "statistic" | "llm";
export type Phase = "diagnose" | "mitigate" | "resolve" | "verify";

export interface EvidenceRef {
  kind: "log" | "doc";
  id: string;
  quote: string;
}

export interface Finding {
  id: string;
  type: "anomaly" | "root_cause" | "contributing_factor";
  status: Status;
  origin: Origin;
  category: string | null;
  statement: string;
  confidence: number;
  evidence: EvidenceRef[];
  reasoning: string;
}

export interface RemediationStep {
  step: number;
  phase: Phase;
  action: string;
  command: { id: string; text: string; verbatim: true; source_doc_id: string } | null;
  risk: "low" | "medium" | "high";
  requires_approval: boolean;
  origin: Origin;
  citations: EvidenceRef[];
}

export interface Citation {
  id: string;
  doc: string;
  title: string;
  section_path: string;
  line_start: number;
  line_end: number;
  trust: "bundled" | "uploaded";
}

export interface IncidentReport {
  schema_version: "1.0";
  report_id: string;
  generated_at: string;
  generation: {
    mode: "deterministic" | "llm_assisted";
    model: string | null;
    engine_version: string;
    prompt_version: string | null;
    fallback_reason: string | null;
  };
  input: { log_files: string[]; log_lines: number; parsed_events: number; runbooks_considered: number };
  incident: {
    title: string;
    summary: string;
    severity: Severity;
    severity_basis: string[];
    affected_services: string[];
    time_window: { start: string | null; end: string | null };
  };
  findings: Finding[];
  root_cause: { primary_finding_id: string | null; status: Status | "undetermined"; alternatives: string[] };
  remediation_checklist: RemediationStep[];
  citations: Citation[];
  security: {
    injection_flags: { location: string; pattern: string; excerpt: string }[];
    untrusted_sources: string[];
    redactions: number;
  };
  validation: { passed: boolean; rejected_items: { item: string; reason: string }[]; ungrounded_claims_removed: number };
  limitations: string[];
  investigation?: Investigation | null;
}

export type ClusterReason = "novel" | "rate" | "stopped";

export interface AnomalyCluster {
  id: string;
  service: string;
  template: string;
  level: string;
  reason: ClusterReason;
  explanation: string;
  first_flagged: string | null;
  last_flagged: string | null;
  flagged_minutes: number;
  flagged_count: number;
  baseline_per_min: number;
  incident_per_min: number;
  score: number;
  first_event_id: string | null;
  sample_event_ids: string[];
  in_incident: boolean;
}

export interface Suspect {
  rank: number;
  service: string;
  score: number;
  onset: string | null;
  category: string | null;
  status: "probable" | "hypothesis";
  reasons: string[];
  evidence: EvidenceRef[];
}

export interface ServiceComparison {
  service: string;
  baseline_events_per_min: number;
  incident_events_per_min: number;
  baseline_error_ratio: number;
  incident_error_ratio: number;
  new_templates: number;
  rate_changes: number;
  stopped_templates: number;
}

export interface Investigation {
  analyzer: string;
  caveat: string;
  baseline: Record<string, string | number>;
  incident_detected: boolean;
  onset: string | null;
  clusters: AnomalyCluster[];
  timeline: { ts: string; service: string; cluster_id: string; text: string }[];
  services: { service: string; anomalous: boolean; onset: string | null; events: number }[];
  edges: { source: string; target: string; evidence: string; example_event_id: string | null }[];
  suspects: Suspect[];
  comparison: ServiceComparison[];
}

export type Verdict = "confirmed" | "rejected" | "different_cause";

export interface SimilarIncident {
  report_id: string;
  similarity: number;
  title: string;
  created_at: string;
  root_cause_service: string | null;
  cause_category: string | null;
  shared_services: string[];
  template_similarity: number;
  feedback: Verdict | null;
  resolution: string | null;
}

export interface SimilarResponse {
  report_id: string;
  feedback: { feedback: Verdict | null; feedback_cause_service: string | null; resolution: string | null; feedback_at: string | null };
  ranked_cause: { service: string | null; category: string | null };
  items: SimilarIncident[];
  method: string;
}

export interface Sources {
  logs: Record<string, { text: string; ts: string | null; level: string; service: string; flagged: boolean }>;
  chunks: Record<
    string,
    { text: string; section_path: string; doc: string; line_start: number; line_end: number; trust: string; flagged: boolean }
  >;
  timeline: { minute: string; total: number; warn: number; error: number }[];
}

export interface Health {
  status: "ok";
  version: string;
  llm_available: boolean;
  model: string;
  default_mode: string;
  bundled_runbooks: number;
  uploaded_runbooks: number;
}

export interface Sample {
  id: string;
  description: string;
  log_files: string[];
  uploaded_runbooks: string[];
}

export interface ReportSummary {
  report_id: string;
  created_at: string;
  title: string;
  severity: Severity;
  mode: string;
  root_cause_status: string;
  source: string;
}

export interface RunbookSummary {
  id: string;
  title: string;
  doc: string;
  tags: string[];
  trust: "bundled" | "uploaded";
  severity: string | null;
  sections: string[];
  commands: number;
  flagged_sections: string[];
}

export interface RunbookChunk {
  id: string;
  section_path: string;
  line_start: number;
  line_end: number;
  text: string;
  /** injection patterns matched in this section; empty when clean */
  flagged: string[];
  commands: { id: string; text: string }[];
}

export interface RunbookDetail {
  id: string;
  title: string;
  doc: string;
  trust: "bundled" | "uploaded";
  tags: string[];
  chunks: RunbookChunk[];
}

export interface ScanResponse {
  redacted_text: string;
  redactions: number;
  redaction_kinds: string[];
  injection_lines: { line: number; patterns: string[]; excerpt: string }[];
  commands: { command: string; risk: "low" | "medium" | "high"; read_only: boolean }[];
  method: string;
}
