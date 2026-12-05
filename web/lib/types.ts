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
