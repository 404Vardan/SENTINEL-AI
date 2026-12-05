import { cva, type VariantProps } from "class-variance-authority";
import * as React from "react";

import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 border px-1.5 py-0.5 text-[11px] font-medium uppercase tracking-[0.08em] whitespace-nowrap",
  {
    variants: {
      tone: {
        neutral: "border-rule text-dim",
        ink: "border-ink bg-ink text-paper",
        outline: "border-ink text-ink",
        dashed: "border-dashed border-ink text-dim",
        red: "border-red bg-red text-ink",
        redline: "border-red-ink text-red-ink",
        amber: "border-amber bg-amber text-ink",
        amberline: "border-amber-ink text-amber-ink",
        ok: "border-ok text-ok",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

export type BadgeTone = NonNullable<VariantProps<typeof badgeVariants>["tone"]>;

export function Badge({
  className,
  tone,
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
