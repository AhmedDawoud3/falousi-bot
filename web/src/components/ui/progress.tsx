import { Progress as BaseProgress } from "@base-ui/react/progress";
import { Separator as BaseSeparator } from "@base-ui/react/separator";
import type { ComponentPropsWithoutRef } from "react";
import { cn } from "@/lib/utils";

export type ProgressTone = "brand" | "positive" | "warning" | "negative";

const PROGRESS_TONES: Record<ProgressTone, string> = {
  brand: "bg-brand",
  positive: "bg-positive",
  warning: "bg-warning",
  negative: "bg-negative",
};

export interface ProgressProps {
  value: number;
  max?: number;
  tone?: ProgressTone;
  className?: string;
}

export function Progress({ value = 0, max = 100, tone = "brand", className }: ProgressProps) {
  const safeMax = Math.max(1, max);
  const clamped = Math.max(0, Math.min(safeMax, value));
  return (
    <BaseProgress.Root value={clamped} max={safeMax} className={cn("w-full", className)}>
      <BaseProgress.Track className="h-2 w-full overflow-hidden rounded-full bg-raised">
        <BaseProgress.Indicator
          className={cn(
            "h-full rounded-full transition-[width] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)]",
            PROGRESS_TONES[tone] || PROGRESS_TONES.brand,
          )}
        />
      </BaseProgress.Track>
    </BaseProgress.Root>
  );
}

export function Separator({
  className,
  orientation = "horizontal",
  ...rest
}: ComponentPropsWithoutRef<typeof BaseSeparator>) {
  return (
    <BaseSeparator
      orientation={orientation}
      className={cn(
        "shrink-0 bg-border",
        orientation === "horizontal" ? "h-px w-full" : "h-full w-px",
        className,
      )}
      {...rest}
    />
  );
}
