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
      className="p-1.5 text-paper/70 hover:text-paper"
      aria-label="Copy command"
    >
      {done ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
    </button>
  );
}

export function Checklist({ report, onOpen }: { report: IncidentReport; onOpen: (e: EvidenceRef) => void }) {
  const [done, setDone] = useState<Record<number, boolean>>({});
  const steps = report.remediation_checklist;
  if (!steps.length)
    return (
      <p className="border border-dashed border-ink p-4 text-sm text-ink" data-testid="no-remediation">
        No remediation steps: no runbook covers this situation, so SENTINEL does not suggest commands. See limitations.
      </p>
    );
  const completed = steps.filter((s) => done[s.step]).length;
  return (
    <div className="space-y-5" data-testid="checklist">
      <div className="flex items-center gap-3 text-xs text-dim">
        <div className="h-1.5 flex-1 overflow-hidden bg-rule">
          <div className="h-full bg-ink transition-all" style={{ width: `${(completed / steps.length) * 100}%` }} />
        </div>
        {completed}/{steps.length} done
      </div>
      {PHASES.map(([phase, label]) => {
        const items = steps.filter((s) => s.phase === phase);
        if (!items.length) return null;
        return (
          <section key={phase} aria-label={label}>
            <h3 className="mb-2 font-display text-xl uppercase leading-none text-ink">{label}</h3>
            <ol className="space-y-2">
              {items.map((s) => (
                <li key={s.step} className={cn("relative border border-rule bg-sheet p-3", s.requires_approval && "pl-5", done[s.step] && "opacity-50")}>
                  {s.requires_approval && <span className="hazard absolute inset-y-0 left-0 w-2" aria-hidden />}
                  <div className="flex items-start gap-3">
                    <input
                      type="checkbox"
                      className="mt-1 h-4 w-4 accent-[#111110]"
                      checked={!!done[s.step]}
                      onChange={(e) => setDone({ ...done, [s.step]: e.target.checked })}
                      aria-label={`Mark step ${s.step} done`}
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-display text-lg leading-none text-ink">{String(s.step).padStart(2, "0")}</span>
                        <span className="text-sm text-ink">{s.action}</span>
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                        <Badge tone={s.risk === "high" ? "red" : s.risk === "medium" ? "amberline" : "neutral"}>{s.risk} risk</Badge>
                        {s.requires_approval && (
                          <Badge tone="redline">
                            <Lock className="h-3 w-3" aria-hidden /> requires approval
                          </Badge>
                        )}
                        <OriginBadge origin={s.origin} />
                      </div>
                      {s.command && (
                        <div className="mt-2 flex items-start gap-1 bg-ink p-2.5">
                          <code className="min-w-0 flex-1 whitespace-pre-wrap break-all font-mono text-xs text-paper" data-testid="command">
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
                            className="border border-ok px-1.5 py-0.5 text-[11px] text-ok hover:bg-ok hover:text-paper"
                          >
                            ✓ {c.id}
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
