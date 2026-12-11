"use client";

import { ArrowRight, Download, GitCompare } from "lucide-react";
import Link from "next/link";
import { useCallback, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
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

type Tab = "overview" | "investigation" | "remediation" | "evidence" | "security" | "memory" | "json";

function Stat({ value, label, tone }: { value: string | number; label: string; tone?: "red" | "ok" }) {
  return (
    <div className="min-w-0">
      <div className={cn("font-display text-4xl leading-none", tone === "red" ? "text-red-ink" : tone === "ok" ? "text-ok" : "text-ink")}>{value}</div>
      <div className="label mt-2 text-dim">{label}</div>
    </div>
  );
}

/** A quiet section heading used inside tabs instead of yet another bordered card. */
function Section({ title, note, children, className, ...rest }: React.HTMLAttributes<HTMLElement> & { title: string; note?: React.ReactNode }) {
  return (
    <section className={cn("min-w-0", className)} {...rest}>
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2 border-b border-rule pb-2">
        <h2 className="label font-medium text-ink">{title}</h2>
        {note && <span className="text-xs text-dim">{note}</span>}
      </div>
      {children}
    </section>
  );
}

export function ReportView({ report, sources }: { report: IncidentReport; sources: Sources | null }) {
  const [open, setOpen] = useState<EvidenceRef | null>(null);
  const [tab, setTab] = useState<Tab>("overview");
  const close = useCallback(() => setOpen(null), []);
  const g = report.generation;
  const inc = report.incident;
  const sec = report.security;
  const steps = report.remediation_checklist;
  const commands = steps.filter((s) => s.command).length;
  const verbatim = steps.filter((s) => s.command?.verbatim).length;
  const inv = report.investigation;
  const primary = report.findings.find((f) => f.id === report.root_cause.primary_finding_id) ?? null;
  const top = inv?.suspects?.[0];

  const tabs: { id: Tab; label: string; count?: number; alert?: boolean; hidden?: boolean }[] = [
    { id: "overview", label: "Overview" },
    { id: "investigation", label: "Investigation", count: inv?.suspects.length, hidden: !inv },
    { id: "remediation", label: "Remediation", count: steps.length },
    { id: "evidence", label: "Evidence", count: report.findings.length },
    { id: "security", label: "Security", count: sec.injection_flags.length, alert: sec.injection_flags.length > 0 },
    { id: "memory", label: "Memory", hidden: !inv },
    { id: "json", label: "JSON" },
  ];

  return (
    <div data-testid="report">
      {/* sticky identity bar: what this incident is, always visible while scrolling a tab */}
      <header className="z-30 -mx-4 lg:sticky lg:top-12 border-b border-ink bg-paper/95 px-4 pt-5 backdrop-blur sm:-mx-6 sm:px-6">
        <div className="flex flex-wrap items-center gap-2">
          <SeverityBadge severity={inc.severity} />
          <StatusBadge status={report.root_cause.status} />
          {g.mode === "llm_assisted" ? (
            <Badge tone="outline" data-testid="mode">
              AI-assisted · {g.model}
            </Badge>
          ) : (
            <Badge tone="neutral" data-testid="mode" title={g.fallback_reason ?? undefined}>
              Deterministic
            </Badge>
          )}
          {report.validation.passed ? <Badge tone="ok">✓ Grounding verified</Badge> : <Badge tone="red">Validation issues</Badge>}
          <div className="ml-auto flex flex-wrap gap-2">
            <Button variant="outline" size="sm" onClick={() => downloadMarkdown(report)} data-testid="export-markdown">
              <Download className="h-3.5 w-3.5" aria-hidden /> Markdown
            </Button>
            <Button variant="outline" size="sm" onClick={() => download(report)}>
              <Download className="h-3.5 w-3.5" aria-hidden /> JSON
            </Button>
            <Link
              href={`/compare?a=${report.report_id}`}
              className="inline-flex h-8 items-center gap-1.5 border border-ink px-3 text-[11px] uppercase tracking-[0.08em] text-ink hover:bg-ink hover:text-paper"
            >
              <GitCompare className="h-3.5 w-3.5" aria-hidden /> Compare
            </Link>
          </div>
        </div>
        <h1 className="mt-3 font-display text-3xl leading-tight text-ink sm:text-4xl" data-testid="incident-title">
          {inc.title}
        </h1>
        <nav className="-mb-px mt-4 flex gap-1 overflow-x-auto" role="tablist" aria-label="Report sections">
          {tabs
            .filter((t) => !t.hidden)
            .map((t) => (
              <button
                key={t.id}
                role="tab"
                aria-selected={tab === t.id}
                onClick={() => setTab(t.id)}
                data-testid={`tab-${t.id}`}
                className={cn(
                  "label flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2.5",
                  tab === t.id ? "border-red-ink text-ink" : "border-transparent text-dim hover:text-ink",
                )}
              >
                {t.label}
                {t.count !== undefined && t.count > 0 && (
                  <span className={cn("px-1 text-[10px]", t.alert ? "bg-red-ink text-paper" : "bg-rule text-ink")}>{t.count}</span>
                )}
              </button>
            ))}
        </nav>
      </header>

      <div className="py-8" role="tabpanel">
        {tab === "overview" && (
          <div className="space-y-10" data-testid="panel-overview">
            <p className="max-w-3xl text-base leading-relaxed text-ink">{inc.summary}</p>

            <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
              <Card className="border-2 border-ink">
                <CardContent className="space-y-3 p-6">
                  <div className="label text-red-ink">Most likely cause</div>
                  {primary ? (
                    <>
                      <p className="text-lg leading-snug text-ink">{primary.statement}</p>
                      <div className="flex flex-wrap items-center gap-2 text-xs text-dim">
                        <StatusBadge status={primary.status} />
                        {primary.category && <span className="font-mono">{primary.category}</span>}
                        <span>· {primary.evidence.length} evidence item(s)</span>
                      </div>
                    </>
                  ) : (
                    <p className="text-lg text-ink">No root cause met the evidence bar.</p>
                  )}
                  {top && (
                    <p className="border-t border-rule pt-3 text-sm text-ink">
                      Top suspect: <span className="font-medium">{top.service}</span>
                      <span className="text-dim"> · {top.status} · {inv?.caveat}</span>
                    </p>
                  )}
                  {inv && (
                    <button onClick={() => setTab("investigation")} className="label inline-flex items-center gap-1 text-ink hover:text-red-ink">
                      See the investigation <ArrowRight className="h-3 w-3" />
                    </button>
                  )}
                </CardContent>
              </Card>

              <div className="space-y-3" data-testid="first-steps">
                <div className="label text-dim">First steps</div>
                {steps.length === 0 ? (
                  <p className="text-sm text-dim">No remediation steps: nothing met the evidence bar.</p>
                ) : (
                  <ol className="space-y-2">
                    {steps.slice(0, 3).map((s) => (
                      <li key={s.step} className="flex gap-3 border-b border-rule pb-2 text-sm text-ink last:border-0">
                        <span className="font-display text-xl leading-none text-dim">{s.step}</span>
                        <span className="min-w-0">
                          {s.action}
                          <span className="ml-2 text-[11px] uppercase tracking-wider text-dim">{s.phase}</span>
                        </span>
                      </li>
                    ))}
                  </ol>
                )}
                {steps.length > 0 && (
                  <button onClick={() => setTab("remediation")} className="label inline-flex items-center gap-1 text-ink hover:text-red-ink">
                    All {steps.length} steps with commands <ArrowRight className="h-3 w-3" />
                  </button>
                )}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-6 border-y border-rule py-6 sm:grid-cols-4">
              <Stat value={report.input.log_lines.toLocaleString("en-US")} label={`log lines · ${report.input.log_files.length} files`} />
              <Stat value={`${verbatim}/${commands}`} label="commands verbatim" tone={commands && verbatim === commands ? "ok" : undefined} />
              <Stat value={report.citations.length} label="runbook citations" tone={report.citations.length ? "ok" : undefined} />
              <Stat value={sec.injection_flags.length} label="injections contained" tone={sec.injection_flags.length ? "red" : undefined} />
            </div>

            <dl className="grid gap-6 text-xs sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <dt className="label text-dim">Time window</dt>
                <dd className="mt-1.5 text-ink">
                  {fmtTime(inc.time_window.start)}
                  <br />→ {fmtTime(inc.time_window.end)}
                </dd>
              </div>
              <div>
                <dt className="label text-dim">Affected services</dt>
                <dd className="mt-1.5 flex flex-wrap gap-1">
                  {inc.affected_services.length ? inc.affected_services.map((s) => <Badge key={s} tone="outline">{s}</Badge>) : <span className="text-dim">—</span>}
                </dd>
              </div>
              <div>
                <dt className="label text-dim">Runbooks considered</dt>
                <dd className="mt-1.5 text-ink">{report.input.runbooks_considered}</dd>
              </div>
              <div>
                <dt className="label text-dim">Report ID</dt>
                <dd className="mt-1.5 truncate font-mono text-ink">{report.report_id}</dd>
              </div>
            </dl>
            {g.mode === "deterministic" && g.fallback_reason && (
              <p className="border-l-2 border-ink pl-3 text-xs text-dim">
                Deterministic findings only — {g.fallback_reason}. Items labelled <em>Rule</em> or <em>Statistic</em> come from code, not an LLM.
              </p>
            )}
          </div>
        )}

        {tab === "investigation" && inv && (
          <div className="space-y-10" data-testid="investigation" aria-label="Investigation workspace">
            <Section title="Ranked suspects" note={inv.analyzer}>
              <div className="space-y-3">
                <Caveat inv={inv} />
                <Suspects inv={inv} onOpen={setOpen} />
              </div>
            </Section>
            <div className="grid gap-10 xl:grid-cols-2">
              <Section title="Dependency graph" note="declared + inferred">
                <DependencyGraph inv={inv} />
              </Section>
              <Section title="Healthy vs failed">
                <Comparison rows={inv.comparison} />
              </Section>
            </div>
            <Section
              title="Anomaly timeline"
              note={`${inv.clusters.length} cluster(s) vs a ${String(inv.baseline.warmup_minutes ?? "?")}-min warm-up baseline · ${String(inv.baseline.templates_learned ?? "?")} templates learned`}
            >
              <AnomalyTimeline inv={inv} onOpen={setOpen} />
            </Section>
          </div>
        )}

        {tab === "remediation" && (
          <div className="grid gap-10 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            <Section title="Remediation checklist" note="commands are verbatim from cited runbooks">
              <Checklist report={report} onOpen={setOpen} />
            </Section>
            <Section title="Citations" note={`${report.citations.length} runbook section(s)`}>
              <div className="space-y-2">
                {report.citations.length === 0 && <p className="text-sm text-dim">No runbook sections cited.</p>}
                {report.citations.map((c) => (
                  <button
                    key={c.id}
                    onClick={() => setOpen({ kind: "doc", id: c.id, quote: "" })}
                    className="block w-full border border-rule bg-sheet p-3 text-left hover:border-ok"
                  >
                    <div className="text-sm text-ink">{c.section_path}</div>
                    <div className="mt-1 flex items-center gap-2 text-[11px] text-dim">
                      <span className="text-ok">✓ verified</span> {c.doc} · L{c.line_start}–{c.line_end} · {c.trust}
                    </div>
                  </button>
                ))}
              </div>
            </Section>
          </div>
        )}

        {tab === "evidence" && (
          <div className="space-y-10">
            {sources && (
              <Section title="Error events per minute" note="dashed box = incident window">
                <Timeline data={sources.timeline} start={inc.time_window.start} end={inc.time_window.end} />
              </Section>
            )}
            <Section title="Findings" note="click any evidence to see the exact source line">
              <Findings report={report} onOpen={setOpen} />
            </Section>
          </div>
        )}

        {tab === "security" && (
          <div className="grid gap-10 xl:grid-cols-2">
            <Section title="Prompt injection" note={`${sec.redactions} secret(s) redacted before analysis`}>
              <div className="space-y-3 text-sm">
                <p className="text-ink" data-testid="injection-count">
                  {sec.injection_flags.length
                    ? `${sec.injection_flags.length} possible prompt-injection attempt(s) quarantined — never used as evidence or instructions.`
                    : "No prompt-injection patterns detected."}
                </p>
                {sec.injection_flags.map((f) => (
                  <button
                    key={f.location}
                    onClick={() => setOpen({ kind: f.location.startsWith("D:") ? "doc" : "log", id: f.location, quote: "" })}
                    className="block w-full border border-red-ink/60 border-l-4 border-l-red bg-sheet p-3 text-left hover:border-red-ink"
                  >
                    <div className="text-[11px] font-medium text-red-ink">{f.location}</div>
                    <div className="mt-0.5 text-[11px] text-dim">{f.pattern.replaceAll(",", " · ")}</div>
                    <div className="mt-1 line-clamp-2 break-all text-xs text-ink">{f.excerpt}</div>
                  </button>
                ))}
                {sec.untrusted_sources.length > 0 && (
                  <p className="text-xs text-dim">Untrusted runbooks: {sec.untrusted_sources.join(", ")} (commands from them always need approval).</p>
                )}
              </div>
            </Section>
            <Section title="Validation & limitations">
              <div className="space-y-3 text-sm text-ink">
                <p>
                  {report.validation.rejected_items.length} item(s) rejected · {report.validation.ungrounded_claims_removed} ungrounded claim(s) removed
                </p>
                {report.validation.rejected_items.map((r, i) => (
                  <div key={i} className="border border-rule bg-sheet p-2 text-xs">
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
              </div>
            </Section>
          </div>
        )}

        {tab === "memory" && inv && (
          <div className="max-w-3xl">
            <Section title="Incident memory" note="similar past incidents in this session">
              <SimilarIncidents reportId={report.report_id} services={inv.services.map((s) => s.service)} />
            </Section>
          </div>
        )}

        {tab === "json" && (
          <pre className="max-h-[75vh] overflow-auto bg-ink p-4 font-mono text-xs text-paper" data-testid="raw-json">
            {JSON.stringify(report, null, 2)}
          </pre>
        )}
      </div>
      <EvidenceDrawer evidence={open} sources={sources} onClose={close} />
    </div>
  );
}
