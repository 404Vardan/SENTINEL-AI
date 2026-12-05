import { Bot, Sigma, Workflow } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { Origin, Severity, Status } from "@/lib/types";

// Severity: red = critical/major, amber = minor, neutral = no incident. Always labelled, never colour alone.
const SEV = {
  SEV1: { tone: "red", label: "SEV1 · Critical" },
  SEV2: { tone: "redline", label: "SEV2 · Major" },
  SEV3: { tone: "amberline", label: "SEV3 · Minor" },
  SEV4: { tone: "neutral", label: "SEV4 · No incident" },
} as const;

export function SeverityBadge({ severity }: { severity: Severity }) {
  const s = SEV[severity];
  return (
    <Badge tone={s.tone} data-testid="severity">
      {s.label}
    </Badge>
  );
}

/** Confirmed is a solid stamp; probable an outline; a hypothesis is dashed (the ghost of an unproven claim). */
export function StatusBadge({ status }: { status: Status | "undetermined" }) {
  const tone = status === "confirmed" ? "ink" : status === "probable" ? "outline" : "dashed";
  const label = { confirmed: "Confirmed", probable: "Probable", hypothesis: "Hypothesis", undetermined: "Undetermined" }[status];
  return <Badge tone={tone}>{label}</Badge>;
}

export function OriginBadge({ origin }: { origin: Origin }) {
  if (origin === "llm")
    return (
      <Badge tone="outline" title="Proposed by the LLM and verified by code">
        <Bot className="h-3 w-3" aria-hidden /> AI reasoning
      </Badge>
    );
  if (origin === "statistic")
    return (
      <Badge title="Statistical detector">
        <Sigma className="h-3 w-3" aria-hidden /> Statistic
      </Badge>
    );
  return (
    <Badge title="Deterministic signature rule">
      <Workflow className="h-3 w-3" aria-hidden /> Rule
    </Badge>
  );
}
