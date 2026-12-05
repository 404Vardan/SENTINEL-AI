import { AlertOctagon, AlertTriangle, Bot, CircleDot, Info, Sigma, Workflow } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { Origin, Severity, Status } from "@/lib/types";

const SEV = {
  SEV1: { tone: "sev1", label: "SEV1 · Critical", Icon: AlertOctagon },
  SEV2: { tone: "sev2", label: "SEV2 · Major", Icon: AlertTriangle },
  SEV3: { tone: "sev3", label: "SEV3 · Minor", Icon: AlertTriangle },
  SEV4: { tone: "sev4", label: "SEV4 · No incident", Icon: Info },
} as const;

export function SeverityBadge({ severity }: { severity: Severity }) {
  const s = SEV[severity];
  return (
    <Badge tone={s.tone} data-testid="severity">
      <s.Icon className="h-3.5 w-3.5" aria-hidden /> {s.label}
    </Badge>
  );
}

export function StatusBadge({ status }: { status: Status | "undetermined" }) {
  const tone = status === "confirmed" ? "ok" : status === "probable" ? "signal" : status === "hypothesis" ? "violet" : "neutral";
  const label = { confirmed: "Confirmed", probable: "Probable", hypothesis: "Hypothesis", undetermined: "Undetermined" }[status];
  return (
    <Badge tone={tone}>
      <CircleDot className="h-3 w-3" aria-hidden /> {label}
    </Badge>
  );
}

export function OriginBadge({ origin }: { origin: Origin }) {
  if (origin === "llm")
    return (
      <Badge tone="violet" title="Proposed by the LLM and verified by code">
        <Bot className="h-3 w-3" aria-hidden /> AI reasoning
      </Badge>
    );
  if (origin === "statistic")
    return (
      <Badge tone="neutral" title="Statistical detector">
        <Sigma className="h-3 w-3" aria-hidden /> Statistic
      </Badge>
    );
  return (
    <Badge tone="neutral" title="Deterministic signature rule">
      <Workflow className="h-3 w-3" aria-hidden /> Rule
    </Badge>
  );
}
