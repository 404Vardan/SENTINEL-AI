"use client";

import { Bot, CheckCircle2, Clock, Cpu, Download, FileJson, ServerCrash, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";
import { useCallback, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { EvidenceRef, IncidentReport, Sources } from "@/lib/types";
import { fmtTime } from "@/lib/utils";

import { SeverityBadge, StatusBadge } from "./badges";
import { Checklist } from "./Checklist";
import { EvidenceDrawer } from "./EvidenceDrawer";
import { Findings } from "./Findings";
import { Timeline } from "./Timeline";

function download(report: IncidentReport) {
  const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `incident-${report.report_id}.json`;
  a.click();
  URL.revokeObjectURL(a.href);
}

export function ReportView({ report, sources }: { report: IncidentReport; sources: Sources | null }) {
  const [open, setOpen] = useState<EvidenceRef | null>(null);
  const [showJson, setShowJson] = useState(false);
  const close = useCallback(() => setOpen(null), []);
  const g = report.generation;
  const inc = report.incident;
  const sec = report.security;

  return (
    <div className="space-y-5" data-testid="report">
      <Card>
        <CardContent className="pt-5">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={inc.severity} />
            <StatusBadge status={report.root_cause.status} />
            {g.mode === "llm_assisted" ? (
              <Badge tone="violet" data-testid="mode">
                <Bot className="h-3.5 w-3.5" aria-hidden /> AI-assisted · {g.model}
              </Badge>
            ) : (
              <Badge tone="signal" data-testid="mode" title={g.fallback_reason ?? undefined}>
                <Cpu className="h-3.5 w-3.5" aria-hidden /> Deterministic
              </Badge>
            )}
            {report.validation.passed ? (
              <Badge tone="ok">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden /> Grounding verified
              </Badge>
            ) : (
              <Badge tone="sev1">
                <XCircle className="h-3.5 w-3.5" aria-hidden /> Validation issues
              </Badge>
            )}
            <div className="ml-auto flex gap-2">
              <Button variant="outline" size="sm" onClick={() => setShowJson((v) => !v)}>
                <FileJson className="h-3.5 w-3.5" aria-hidden /> {showJson ? "Hide" : "View"} JSON
              </Button>
              <Button variant="outline" size="sm" onClick={() => download(report)}>
                <Download className="h-3.5 w-3.5" aria-hidden /> Download
              </Button>
            </div>
          </div>
          <h1 className="mt-4 text-2xl font-semibold tracking-tight" data-testid="incident-title">
            {inc.title}
          </h1>
          <p className="mt-2 max-w-4xl text-sm leading-relaxed text-ink-300">{inc.summary}</p>
          <dl className="mt-4 grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <dt className="text-ink-400">Time window</dt>
              <dd className="mt-0.5 flex items-center gap-1 font-mono text-ink-100">
                <Clock className="h-3 w-3" aria-hidden /> {fmtTime(inc.time_window.start)} → {fmtTime(inc.time_window.end)}
              </dd>
            </div>
            <div>
              <dt className="text-ink-400">Affected services</dt>
              <dd className="mt-0.5 flex flex-wrap gap-1">
                {inc.affected_services.length ? inc.affected_services.map((s) => <Badge key={s}>{s}</Badge>) : <span className="text-ink-300">—</span>}
              </dd>
            </div>
            <div>
              <dt className="text-ink-400">Input</dt>
              <dd className="mt-0.5 text-ink-100">
                {report.input.log_files.length} files · {report.input.log_lines.toLocaleString()} lines · {report.input.runbooks_considered} runbooks
              </dd>
            </div>
            <div>
              <dt className="text-ink-400">Report ID</dt>
              <dd className="mt-0.5 truncate font-mono text-ink-100">{report.report_id}</dd>
            </div>
          </dl>
          {g.mode === "deterministic" && g.fallback_reason && (
            <p className="mt-3 text-xs text-ink-400">
              Deterministic findings only — {g.fallback_reason}. Items labelled <em>Rule</em> or <em>Statistic</em> come from code, not an LLM.
            </p>
          )}
          {showJson && (
            <pre className="mt-4 max-h-[480px] overflow-auto rounded-lg border border-ink-700 bg-ink-950 p-4 font-mono text-xs text-ink-100" data-testid="raw-json">
              {JSON.stringify(report, null, 2)}
            </pre>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-5 xl:grid-cols-3">
        <div className="space-y-5 xl:col-span-2">
          {sources && (
            <Card>
              <CardHeader>
                <CardTitle>Error events per minute</CardTitle>
                <span className="text-xs text-ink-400">shaded = incident window</span>
              </CardHeader>
              <CardContent>
                <Timeline data={sources.timeline} start={inc.time_window.start} end={inc.time_window.end} />
              </CardContent>
            </Card>
          )}
          <Card>
            <CardHeader>
              <CardTitle>Findings</CardTitle>
            </CardHeader>
            <CardContent>
              <Findings report={report} onOpen={setOpen} />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Remediation checklist</CardTitle>
              <span className="text-xs text-ink-400">commands are verbatim from cited runbooks</span>
            </CardHeader>
            <CardContent>
              <Checklist report={report} onOpen={setOpen} />
            </CardContent>
          </Card>
        </div>

        <div className="space-y-5">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                {sec.injection_flags.length ? <ShieldAlert className="h-4 w-4 text-sev1" aria-hidden /> : <ShieldCheck className="h-4 w-4 text-ok" aria-hidden />}
                Security
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <p className="text-ink-300" data-testid="injection-count">
                {sec.injection_flags.length
                  ? `${sec.injection_flags.length} possible prompt-injection attempt(s) quarantined — never used as evidence or instructions.`
                  : "No prompt-injection patterns detected."}
              </p>
              {sec.injection_flags.slice(0, 8).map((f) => (
                <button
                  key={f.location}
                  onClick={() => setOpen({ kind: f.location.startsWith("D:") ? "doc" : "log", id: f.location, quote: "" })}
                  className="block w-full rounded-lg border border-sev1/30 bg-sev1/5 p-2 text-left hover:bg-sev1/10"
                >
                  <div className="font-mono text-[11px] text-sev1">{f.location}</div>
                  <div className="mt-0.5 text-[11px] text-ink-400">{f.pattern.replaceAll(",", " · ")}</div>
                  <div className="mt-1 line-clamp-2 break-all font-mono text-[11px] text-ink-300">{f.excerpt}</div>
                </button>
              ))}
              {sec.untrusted_sources.length > 0 && (
                <p className="text-xs text-ink-400">
                  Untrusted runbooks: {sec.untrusted_sources.join(", ")} (commands from them always need approval).
                </p>
              )}
              <p className="text-xs text-ink-400">{sec.redactions} secret(s) redacted before analysis.</p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Citations</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {report.citations.length === 0 && <p className="text-sm text-ink-400">No runbook sections cited.</p>}
              {report.citations.map((c) => (
                <button
                  key={c.id}
                  onClick={() => setOpen({ kind: "doc", id: c.id, quote: "" })}
                  className="block w-full rounded-lg border border-ink-700 bg-ink-950/60 p-2.5 text-left hover:border-ok/50"
                >
                  <div className="text-sm text-ink-100">{c.section_path}</div>
                  <div className="mt-0.5 font-mono text-[11px] text-ink-400">
                    {c.doc} · L{c.line_start}–{c.line_end} · {c.trust}
                  </div>
                </button>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <ServerCrash className="h-4 w-4 text-ink-300" aria-hidden /> Validation & limitations
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm text-ink-300">
              <p>
                {report.validation.rejected_items.length} item(s) rejected · {report.validation.ungrounded_claims_removed} ungrounded claim(s)
                removed
              </p>
              {report.validation.rejected_items.slice(0, 6).map((r, i) => (
                <div key={i} className="rounded-md border border-ink-700 bg-ink-950/60 p-2 text-xs">
                  <div className="break-all font-mono text-ink-100">{r.item}</div>
                  <div className="text-ink-400">{r.reason}</div>
                </div>
              ))}
              <ul className="list-disc space-y-1 pl-4 text-xs">
                {report.limitations.map((l, i) => (
                  <li key={i}>{l}</li>
                ))}
              </ul>
              <p className="text-xs text-ink-400">
                Engine {g.engine_version}
                {g.prompt_version ? ` · prompt ${g.prompt_version}` : ""} · generated {fmtTime(report.generated_at)}
              </p>
            </CardContent>
          </Card>
        </div>
      </div>
      <EvidenceDrawer evidence={open} sources={sources} onClose={close} />
    </div>
  );
}
