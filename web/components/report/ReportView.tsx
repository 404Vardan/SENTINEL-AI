"use client";

import { Download, FileJson } from "lucide-react";
import Link from "next/link";
import { useCallback, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { reportToMarkdown } from "@/lib/markdown";
import type { EvidenceRef, IncidentReport, Sources } from "@/lib/types";
import { cn, fmtTime } from "@/lib/utils";

import { SeverityBadge, StatusBadge } from "./badges";
import { Checklist } from "./Checklist";
import { EvidenceDrawer } from "./EvidenceDrawer";
import { Findings } from "./Findings";
import { AnomalyTimeline, Caveat, Comparison, DependencyGraph, Suspects } from "./Investigation";
import { SimilarIncidents } from "./SimilarIncidents";
import { Timeline } from "./Timeline";

function saveFile(name: string, text: string, type: string) {
  const blob = new Blob([text], { type });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}

const download = (report: IncidentReport) =>
  saveFile(`incident-${report.report_id}.json`, JSON.stringify(report, null, 2), "application/json");

const downloadMarkdown = (report: IncidentReport) =>
  saveFile(`incident-${report.report_id}.md`, reportToMarkdown(report), "text/markdown");

function Stat({ value, label, tone }: { value: string | number; label: string; tone?: "red" | "ok" }) {
  return (
    <div className="border-l border-rule px-4 first:border-l-0 first:pl-0">
      <div className={cn("font-display text-4xl leading-none", tone === "red" ? "text-red-ink" : tone === "ok" ? "text-ok" : "text-ink")}>
        {value}
      </div>
      <div className="label mt-1.5 text-dim">{label}</div>
    </div>
  );
}

export function ReportView({ report, sources }: { report: IncidentReport; sources: Sources | null }) {
  const [open, setOpen] = useState<EvidenceRef | null>(null);
  const [showJson, setShowJson] = useState(false);
  const close = useCallback(() => setOpen(null), []);
  const g = report.generation;
  const inc = report.incident;
  const sec = report.security;
  const steps = report.remediation_checklist;
  const commands = steps.filter((s) => s.command).length;
  const verbatim = steps.filter((s) => s.command?.verbatim).length;
  const inv = report.investigation;

  return (
    <div className="space-y-5" data-testid="report">
      <Card className="border-2 border-ink">
        <CardContent className="pt-4">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={inc.severity} />
            <StatusBadge status={report.root_cause.status} />
            {g.mode === "llm_assisted" ? (
              <Badge tone="outline" data-testid="mode">
                AI-assisted · {g.model}
              </Badge>
            ) : (
              <Badge tone="outline" data-testid="mode" title={g.fallback_reason ?? undefined}>
                Deterministic
              </Badge>
            )}
            {report.validation.passed ? (
              <Badge tone="ok">✓ Grounding verified</Badge>
            ) : (
              <Badge tone="red">Validation issues</Badge>
            )}
            <div className="ml-auto flex gap-2">
              <Button variant="outline" size="sm" onClick={() => setShowJson((v) => !v)}>
                <FileJson className="h-3.5 w-3.5" aria-hidden /> {showJson ? "Hide" : "View"} JSON
              </Button>
              <Button variant="outline" size="sm" onClick={() => download(report)}>
                <Download className="h-3.5 w-3.5" aria-hidden /> JSON
              </Button>
              <Button variant="outline" size="sm" onClick={() => downloadMarkdown(report)} data-testid="export-markdown">
                <Download className="h-3.5 w-3.5" aria-hidden /> Markdown
              </Button>
              <Link href={`/compare?a=${report.report_id}`} className="inline-flex h-8 items-center border border-ink px-3 text-[11px] uppercase tracking-[0.08em] text-ink hover:bg-ink hover:text-paper">
                Compare
              </Link>
            </div>
          </div>
          <h1 className="mt-5 font-display text-4xl uppercase leading-[0.95] text-ink sm:text-5xl" data-testid="incident-title">
            {inc.title}
          </h1>
          <p className="mt-3 max-w-4xl text-sm leading-relaxed text-ink">{inc.summary}</p>

          <div className="mt-6 flex flex-wrap gap-y-4 border-y border-rule py-4">
            <Stat value={report.input.log_lines.toLocaleString("en-US")} label={`lines · ${report.input.log_files.length} files`} />
            <Stat value={report.findings.length} label="findings" />
            <Stat value={steps.length} label="checklist steps" />
            <Stat value={`${verbatim}/${commands}`} label="commands verbatim" tone={commands && verbatim === commands ? "ok" : undefined} />
            <Stat value={report.citations.length} label="runbook citations" tone={report.citations.length ? "ok" : undefined} />
            <Stat value={sec.injection_flags.length} label="injections contained" tone={sec.injection_flags.length ? "red" : undefined} />
          </div>

          <dl className="mt-4 grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <dt className="label text-dim">Time window</dt>
              <dd className="mt-1 text-ink">
                {fmtTime(inc.time_window.start)} → {fmtTime(inc.time_window.end)}
              </dd>
            </div>
            <div>
              <dt className="label text-dim">Affected services</dt>
              <dd className="mt-1 flex flex-wrap gap-1">
                {inc.affected_services.length ? inc.affected_services.map((s) => <Badge key={s} tone="outline">{s}</Badge>) : <span className="text-dim">—</span>}
              </dd>
            </div>
            <div>
              <dt className="label text-dim">Runbooks considered</dt>
              <dd className="mt-1 text-ink">{report.input.runbooks_considered}</dd>
            </div>
            <div>
              <dt className="label text-dim">Report ID</dt>
              <dd className="mt-1 truncate text-ink">{report.report_id}</dd>
            </div>
          </dl>
          {g.mode === "deterministic" && g.fallback_reason && (
            <p className="mt-4 border-l-2 border-ink pl-3 text-xs text-dim">
              Deterministic findings only — {g.fallback_reason}. Items labelled <em>Rule</em> or <em>Statistic</em> come from code, not an LLM.
            </p>
          )}
          {showJson && (
            <pre className="mt-4 max-h-[480px] overflow-auto bg-ink p-4 font-mono text-xs text-paper" data-testid="raw-json">
              {JSON.stringify(report, null, 2)}
            </pre>
          )}
        </CardContent>
      </Card>

      {inv && (
        <section className="space-y-5" data-testid="investigation" aria-label="Investigation workspace">
          <div className="grid gap-5 xl:grid-cols-5">
            <Card className="min-w-0 xl:col-span-3">
              <CardHeader>
                <CardTitle code="01">Ranked suspects</CardTitle>
                <span className="text-xs text-dim">{inv.analyzer}</span>
              </CardHeader>
              <CardContent className="space-y-3">
                <Caveat inv={inv} />
                <Suspects inv={inv} onOpen={setOpen} />
              </CardContent>
            </Card>
            <Card className="min-w-0 xl:col-span-2">
              <CardHeader>
                <CardTitle code="02">Dependency graph</CardTitle>
                <span className="text-xs text-dim">declared + inferred</span>
              </CardHeader>
              <CardContent>
                <DependencyGraph inv={inv} />
              </CardContent>
            </Card>
          </div>
          <Card>
            <CardHeader>
              <CardTitle code="03">Anomaly timeline</CardTitle>
              <span className="text-xs text-dim">
                {inv.clusters.length} cluster(s) vs a {String(inv.baseline.warmup_minutes ?? "?")}-min warm-up baseline · {String(inv.baseline.templates_learned ?? "?")} templates learned
              </span>
            </CardHeader>
            <CardContent>
              <AnomalyTimeline inv={inv} onOpen={setOpen} />
            </CardContent>
          </Card>
          <div className="grid gap-5 xl:grid-cols-5">
            <Card className="min-w-0 xl:col-span-3">
              <CardHeader>
                <CardTitle code="04">Healthy vs failed</CardTitle>
              </CardHeader>
              <CardContent>
                <Comparison rows={inv.comparison} />
              </CardContent>
            </Card>
            <Card className="min-w-0 xl:col-span-2">
              <CardHeader>
                <CardTitle code="05">Incident memory</CardTitle>
              </CardHeader>
              <CardContent>
                <SimilarIncidents reportId={report.report_id} services={inv.services.map((s) => s.service)} />
              </CardContent>
            </Card>
          </div>
        </section>
      )}

      <div className="grid gap-5 xl:grid-cols-3">
        <div className="min-w-0 space-y-5 xl:col-span-2">
          {sources && (
            <Card>
              <CardHeader>
                <CardTitle code="06">Error events per minute</CardTitle>
                <span className="text-xs text-dim">dashed box = incident window</span>
              </CardHeader>
              <CardContent>
                <Timeline data={sources.timeline} start={inc.time_window.start} end={inc.time_window.end} />
              </CardContent>
            </Card>
          )}
          <Card>
            <CardHeader>
              <CardTitle code="07">Findings</CardTitle>
            </CardHeader>
            <CardContent>
              <Findings report={report} onOpen={setOpen} />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle code="08">Remediation checklist</CardTitle>
              <span className="text-xs text-dim">commands are verbatim from cited runbooks</span>
            </CardHeader>
            <CardContent>
              <Checklist report={report} onOpen={setOpen} />
            </CardContent>
          </Card>
        </div>

        <div className="min-w-0 space-y-5">
          <Card className={sec.injection_flags.length ? "border-red-ink" : undefined}>
            <CardHeader>
              <CardTitle code="09">Security</CardTitle>
              {sec.injection_flags.length > 0 && <Badge tone="red">Contained</Badge>}
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <p className="text-ink" data-testid="injection-count">
                {sec.injection_flags.length
                  ? `${sec.injection_flags.length} possible prompt-injection attempt(s) quarantined — never used as evidence or instructions.`
                  : "No prompt-injection patterns detected."}
              </p>
              {sec.injection_flags.slice(0, 8).map((f) => (
                <button
                  key={f.location}
                  onClick={() => setOpen({ kind: f.location.startsWith("D:") ? "doc" : "log", id: f.location, quote: "" })}
                  className="block w-full border border-red-ink/60 border-l-4 border-l-red bg-paper p-2 text-left hover:border-red-ink"
                >
                  <div className="text-[11px] font-medium text-red-ink">{f.location}</div>
                  <div className="mt-0.5 text-[11px] text-dim">{f.pattern.replaceAll(",", " · ")}</div>
                  <div className="mt-1 line-clamp-2 break-all text-[11px] text-ink">{f.excerpt}</div>
                </button>
              ))}
              {sec.untrusted_sources.length > 0 && (
                <p className="text-xs text-dim">
                  Untrusted runbooks: {sec.untrusted_sources.join(", ")} (commands from them always need approval).
                </p>
              )}
              <p className="text-xs text-dim">{sec.redactions} secret(s) redacted before analysis.</p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle code="10">Citations</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {report.citations.length === 0 && <p className="text-sm text-dim">No runbook sections cited.</p>}
              {report.citations.map((c) => (
                <button
                  key={c.id}
                  onClick={() => setOpen({ kind: "doc", id: c.id, quote: "" })}
                  className="block w-full border border-rule bg-paper p-2.5 text-left hover:border-ok"
                >
                  <div className="text-sm text-ink">{c.section_path}</div>
                  <div className="mt-1 flex items-center gap-2 text-[11px] text-dim">
                    <span className="text-ok">✓ verified</span> {c.doc} · L{c.line_start}–{c.line_end} · {c.trust}
                  </div>
                </button>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle code="11">Validation &amp; limitations</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm text-ink">
              <p>
                {report.validation.rejected_items.length} item(s) rejected · {report.validation.ungrounded_claims_removed} ungrounded claim(s)
                removed
              </p>
              {report.validation.rejected_items.slice(0, 6).map((r, i) => (
                <div key={i} className="border border-rule bg-paper p-2 text-xs">
                  <div className="break-all text-ink">{r.item}</div>
                  <div className="text-dim">{r.reason}</div>
                </div>
              ))}
              <ul className="list-disc space-y-1 pl-4 text-xs">
                {report.limitations.map((l, i) => (
                  <li key={i}>{l}</li>
                ))}
              </ul>
              <p className="text-xs text-dim">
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
