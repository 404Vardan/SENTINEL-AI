import { cva, type VariantProps } from "class-variance-authority";
import * as React from "react";

import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap border text-xs font-medium uppercase tracking-[0.16em] transition-colors disabled:pointer-events-none disabled:opacity-40",
  {
    variants: {
      variant: {
        default: "border-ink bg-ink text-paper hover:border-red hover:bg-red hover:text-ink",
        outline: "border-ink bg-transparent text-ink hover:bg-ink hover:text-paper",
        ghost: "border-transparent text-dim hover:text-ink",
      },
      size: { default: "h-10 px-4", sm: "h-8 px-3 text-[11px]", lg: "h-14 px-7 text-sm", icon: "h-8 w-8" },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export function Button({ className, variant, size, ...props }: ButtonProps) {
  return <button className={cn(buttonVariants({ variant, size }), className)} {...props} />;
}

export { buttonVariants };
