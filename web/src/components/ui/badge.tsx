import { cva, type VariantProps } from "class-variance-authority";
import type { HTMLAttributes } from "react";
import { cn } from "@/lib/utils";

export const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full border border-transparent px-2 py-0.5 text-xs font-medium leading-tight whitespace-nowrap",
  {
    variants: {
      tone: {
        neutral: "bg-raised text-muted",
        brand: "bg-brand-soft text-brand-ink",
        positive: "bg-positive-soft text-positive-ink",
        warning: "bg-warning-soft text-warning-ink border-warning-border/60",
        negative: "bg-negative-soft text-negative-ink",
      },
    },
    defaultVariants: {
      tone: "neutral",
    },
  },
);

export type BadgeTone = NonNullable<VariantProps<typeof badgeVariants>["tone"]>;

export interface BadgeProps
  extends HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ tone, className, ...rest }: BadgeProps) {
  return <span className={cn(badgeVariants({ tone }), className)} {...rest} />;
}
