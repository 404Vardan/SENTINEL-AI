"use client";

import { Check, Copy, Lock } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import type { EvidenceRef, IncidentReport, Phase } from "@/lib/types";
import { cn } from "@/lib/utils";

import { OriginBadge } from "./badges";

const PHASES: [Phase, string][] = [
  ["diagnose", "Diagnose"],
  ["mitigate", "Mitigate"],
  ["resolve", "Resolve"],
  ["verify", "Verify"],
];

function CopyButton({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      onClick={() => {
        navigator.clipboard?.writeText(text).then(() => {
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        });
      }}
      className="rounded-md p-1.5 text-ink-400 hover:bg-ink-800 hover:text-ink-100"
      aria-label="Copy command"
    >
      {done ? <Check className="h-3.5 w-3.5 text-ok" /> : <Copy className="h-3.5 w-3.5" />}
    </button>
  );
}

export function Checklist({ report, onOpen }: { report: IncidentReport; onOpen: (e: EvidenceRef) => void }) {
  const [done, setDone] = useState<Record<number, boolean>>({});
  const steps = report.remediation_checklist;
  if (!steps.length)
    return (
      <p className="text-sm text-ink-400" data-testid="no-remediation">
        No remediation steps: no runbook covers this situation, so SENTINEL does not suggest commands. See limitations.
      </p>
    );
  const completed = steps.filter((s) => done[s.step]).length;
  return (
    <div className="space-y-5" data-testid="checklist">
      <div className="flex items-center gap-3 text-xs text-ink-400">
        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-ink-800">
          <div className="h-full rounded-full bg-ok transition-all" style={{ width: `${(completed / steps.length) * 100}%` }} />
        </div>
        {completed}/{steps.length} done
      </div>
      {PHASES.map(([phase, label]) => {
        const items = steps.filter((s) => s.phase === phase);
        if (!items.length) return null;
        return (
          <section key={phase} aria-label={label}>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-400">{label}</h3>
            <ol className="space-y-2">
              {items.map((s) => (
                <li key={s.step} className={cn("rounded-xl border border-ink-700 bg-ink-900/60 p-3", done[s.step] && "opacity-60")}>
                  <div className="flex items-start gap-3">
                    <input
                      type="checkbox"
                      className="mt-1 h-4 w-4 accent-[#2fd48a]"
                      checked={!!done[s.step]}
                      onChange={(e) => setDone({ ...done, [s.step]: e.target.checked })}
                      aria-label={`Mark step ${s.step} done`}
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs text-ink-400">#{s.step}</span>
                        <span className="text-sm text-ink-100">{s.action}</span>
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                        <Badge tone={s.risk === "high" ? "sev1" : s.risk === "medium" ? "sev3" : "ok"}>{s.risk} risk</Badge>
                        {s.requires_approval && (
                          <Badge tone="sev2">
                            <Lock className="h-3 w-3" aria-hidden /> needs approval
                          </Badge>
                        )}
                        <OriginBadge origin={s.origin} />
                      </div>
                      {s.command && (
                        <div className="mt-2 flex items-start gap-1 rounded-lg border border-ink-700 bg-ink-950 p-2">
                          <code className="min-w-0 flex-1 whitespace-pre-wrap break-all font-mono text-xs text-[#c7e3ff]" data-testid="command">
                            {s.command.text}
                          </code>
                          <CopyButton text={s.command.text} />
                        </div>
                      )}
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {s.citations.map((c) => (
                          <button
                            key={c.id}
                            onClick={() => onOpen(c)}
                            className="rounded-md border border-ok/30 bg-ok/5 px-2 py-0.5 font-mono text-[11px] text-ok hover:bg-ok/15"
                          >
                            {c.id}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                </li>
              ))}
            </ol>
          </section>
        );
      })}
    </div>
  );
}
