import type { InputHTMLAttributes } from "react";
import { forwardRef } from "react";
import { cn } from "@/lib/utils";

export const CONTROL_BASE =
  "block w-full shrink-0 rounded-control border border-control bg-surface text-ink placeholder:text-faint transition-colors focus:outline-none focus:border-brand focus-visible:ring-2 focus-visible:ring-brand/25 disabled:opacity-50 disabled:cursor-not-allowed";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  compact?: boolean;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(function Input(
  { className, compact = false, ...rest },
  ref,
) {
  return (
    <input
      ref={ref}
      className={cn(
        CONTROL_BASE,
        compact
          ? "h-8 min-h-8 px-2.5 py-1 text-[13px] leading-tight"
          : "h-10 min-h-10 px-3 py-1.5 text-sm leading-normal",
        className,
      )}
      {...rest}
    />
  );
});
