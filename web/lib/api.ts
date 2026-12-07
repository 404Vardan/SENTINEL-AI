import type {
  Health,
  IncidentReport,
  ReportSummary,
  RunbookDetail,
  RunbookSummary,
  ScanResponse,
  Sample,
  SimilarResponse,
  Sources,
  Verdict,
} from "./types";

const BASE = "/api/v1";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { cache: "no-store", ...init });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* non-JSON error */
    }
    throw new Error(`${res.status}: ${detail}`);
  }
  return res.json() as Promise<T>;
}

export type Mode = "auto" | "offline";

export const api = {
  health: () => req<Health>("/health"),
  samples: () => req<Sample[]>("/samples"),
  reports: (limit = 20) => req<ReportSummary[]>(`/reports?limit=${limit}`),
  deleteReport: (id: string) => req<{ deleted: string }>(`/reports/${encodeURIComponent(id)}`, { method: "DELETE" }),
  runbooks: () => req<RunbookSummary[]>("/runbooks"),
  runbook: (id: string) => req<RunbookDetail>(`/runbooks/${encodeURIComponent(id)}`),
  deleteRunbook: (id: string) => req<{ deleted: string }>(`/runbooks/${encodeURIComponent(id)}`, { method: "DELETE" }),
  uploadRunbooks: (files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f, f.name));
    return req<{ id: string; title: string; sections: number; flagged_sections: string[] }[]>("/runbooks", { method: "POST", body: fd });
  },
  report: (id: string) => req<IncidentReport>(`/reports/${encodeURIComponent(id)}`),
  sources: (id: string) => req<Sources>(`/reports/${encodeURIComponent(id)}/sources`),
  similar: (id: string) => req<SimilarResponse>(`/reports/${encodeURIComponent(id)}/similar`),
  feedback: (id: string, body: { verdict: Verdict; cause_service?: string; resolution?: string }) =>
    req<{ feedback: Verdict }>(`/reports/${encodeURIComponent(id)}/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  scan: (body: { text?: string; commands?: string[] }) =>
    req<ScanResponse>("/scan", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  triageSample: (id: string, mode: Mode) =>
    req<IncidentReport>(`/samples/${encodeURIComponent(id)}/triage?mode=${mode}`, { method: "POST" }),
  triageFiles: (logs: File[], runbooks: File[], mode: Mode) => {
    const fd = new FormData();
    logs.forEach((f) => fd.append("logs", f, f.name));
    runbooks.forEach((f) => fd.append("runbooks", f, f.name));
    fd.append("mode", mode);
    return req<IncidentReport>("/triage", { method: "POST", body: fd });
  },
};
