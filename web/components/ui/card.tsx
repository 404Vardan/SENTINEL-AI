import * as React from "react";

import { cn } from "@/lib/utils";

/** A hairline instrument panel. No radius, no shadow. */
export function Card({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("border border-ink/70 bg-sheet", className)} {...props} />;
}

export function CardHeader({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("flex items-center justify-between gap-3 border-b border-rule px-4 py-2.5", className)} {...props} />;
}

/** Section title with an optional stencil code, e.g. <CardTitle code="03">Findings</CardTitle>. */
export function CardTitle({ className, code, children, ...props }: React.HTMLAttributes<HTMLHeadingElement> & { code?: string }) {
  return (
    <h2 className={cn("label flex items-center gap-2 font-medium text-ink", className)} {...props}>
      {code && <span className="text-red-ink">§{code}</span>}
      {children}
    </h2>
  );
}

export function CardContent({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("px-4 py-4", className)} {...props} />;
}
