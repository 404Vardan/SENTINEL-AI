"use client";

import { ChevronRight, Crown } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { EvidenceRef, Finding, IncidentReport } from "@/lib/types";
import { cn } from "@/lib/utils";

import { OriginBadge, StatusBadge } from "./badges";

export function EvidenceChip({ ev, onOpen }: { ev: EvidenceRef; onOpen: (e: EvidenceRef) => void }) {
  return (
    <button
      onClick={() => onOpen(ev)}
      className="group flex w-full items-start gap-2 rounded-lg border border-ink-700 bg-ink-950/60 px-3 py-2 text-left hover:border-signal/60"
    >
      <span className={cn("mt-0.5 shrink-0 rounded px-1.5 font-mono text-[10px] uppercase", ev.kind === "log" ? "bg-signal-soft text-[#9ccbff]" : "bg-ok/15 text-ok")}>
        {ev.kind === "log" ? "log" : "doc"}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate font-mono text-xs text-cyan-glow">{ev.id}</span>
        <span className="block truncate font-mono text-xs text-ink-400">{ev.quote}</span>
      </span>
      <ChevronRight className="mt-1 h-3.5 w-3.5 shrink-0 text-ink-400 group-hover:text-ink-100" aria-hidden />
    </button>
  );
}

function FindingCard({ f, primary, onOpen }: { f: Finding; primary: boolean; onOpen: (e: EvidenceRef) => void }) {
  return (
    <article
      className={cn("rounded-xl border bg-ink-900/60 p-4", primary ? "border-signal/60 shadow-[0_0_30px_-12px_var(--color-signal)]" : "border-ink-700")}
      data-testid={`finding-${f.id}`}
    >
      <div className="flex flex-wrap items-center gap-2">
        {primary && (
          <Badge tone="signal">
            <Crown className="h-3 w-3" aria-hidden /> Primary root cause
          </Badge>
        )}
        <StatusBadge status={f.status} />
        <OriginBadge origin={f.origin} />
        <Badge>{f.type.replace("_", " ")}</Badge>
        <span className="ml-auto font-mono text-xs text-ink-400">{f.id}</span>
      </div>
      <p className="mt-3 text-sm leading-relaxed text-ink-100">{f.statement}</p>
      <div className="mt-3 flex items-center gap-2 text-xs text-ink-400">
        <span>Confidence</span>
        <div className="h-1.5 w-32 overflow-hidden rounded-full bg-ink-800" aria-hidden>
          <div className="h-full rounded-full bg-signal" style={{ width: `${Math.round(f.confidence * 100)}%` }} />
        </div>
        <span className="font-mono text-ink-300">{Math.round(f.confidence * 100)}%</span>
        <span className="text-ink-400">(computed by rules)</span>
      </div>
      <details className="mt-3 text-xs text-ink-300">
        <summary className="cursor-pointer select-none text-ink-400">Reasoning</summary>
        <p className="mt-2 leading-relaxed">{f.reasoning}</p>
      </details>
      <div className="mt-3 space-y-1.5">
        {f.evidence.map((ev) => (
          <EvidenceChip key={ev.kind + ev.id} ev={ev} onOpen={onOpen} />
        ))}
      </div>
    </article>
  );
}

export function Findings({ report, onOpen }: { report: IncidentReport; onOpen: (e: EvidenceRef) => void }) {
  const pid = report.root_cause.primary_finding_id;
  const groups: [string, string, Finding[]][] = [
    ["Confirmed", "Rule signature + log evidence + matching runbook symptom", report.findings.filter((f) => f.status === "confirmed")],
    ["Probable", "Strong signal, but not every confirmation criterion is met", report.findings.filter((f) => f.status === "probable")],
    ["Hypotheses", "Plausible but weakly supported — verify before acting", report.findings.filter((f) => f.status === "hypothesis")],
  ];
  if (!report.findings.length) return <p className="text-sm text-ink-400">No findings: no anomalies were detected.</p>;
  return (
    <div className="space-y-6">
      {groups.map(([title, hint, items]) =>
        items.length ? (
          <section key={title} aria-label={title}>
            <div className="mb-2 flex items-baseline gap-2">
              <h3 className="text-sm font-semibold text-ink-100">{title}</h3>
              <span className="text-xs text-ink-400">{hint}</span>
            </div>
            <div className="space-y-3">
              {[...items]
                .sort((a, b) => (a.id === pid ? -1 : b.id === pid ? 1 : 0))
                .map((f) => (
                  <FindingCard key={f.id} f={f} primary={f.id === pid} onOpen={onOpen} />
                ))}
            </div>
          </section>
        ) : null,
      )}
    </div>
  );
}
