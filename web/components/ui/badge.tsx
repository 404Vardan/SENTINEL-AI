import { cva, type VariantProps } from "class-variance-authority";
import * as React from "react";

import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium whitespace-nowrap",
  {
    variants: {
      tone: {
        neutral: "border-ink-600 bg-ink-800 text-ink-300",
        signal: "border-signal/40 bg-signal-soft/60 text-[#9ccbff]",
        sev1: "border-sev1/50 bg-sev1/15 text-sev1",
        sev2: "border-sev2/50 bg-sev2/15 text-sev2",
        sev3: "border-sev3/50 bg-sev3/15 text-sev3",
        sev4: "border-ink-600 bg-ink-800 text-ink-300",
        ok: "border-ok/40 bg-ok/10 text-ok",
        violet: "border-[#9887ef]/40 bg-[#9887ef]/15 text-[#bcb2f5]",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

export function Badge({
  className,
  tone,
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
