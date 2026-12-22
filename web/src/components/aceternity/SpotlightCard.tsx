import type { HTMLAttributes, PointerEvent, ReactNode } from "react";
import { useCallback, useRef } from "react";
import { cn } from "@/lib/utils";

export interface SpotlightCardProps extends HTMLAttributes<HTMLDivElement> {
  children: ReactNode;
  spotlightColor?: string;
  spotlightSize?: number;
  disabled?: boolean;
}

/**
 * Refined Fintech Aceternity spotlight container: tracks pointer coordinates via
 * CSS custom properties on a DOM ref (zero React re-renders per pointermove) and
 * stays inert on coarse touch pointers or reduced-motion environments.
 */
export function SpotlightCard({
  children,
  className,
  spotlightColor = "color-mix(in oklch, var(--brand) 12%, transparent)",
  spotlightSize = 360,
  disabled = false,
  onPointerMove,
  onPointerLeave,
  ...rest
}: SpotlightCardProps) {
  const ref = useRef<HTMLDivElement>(null);

  const handleMove = useCallback(
    (e: PointerEvent<HTMLDivElement>) => {
      onPointerMove?.(e);
      if (disabled || e.pointerType === "touch") return;
      const el = ref.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      el.style.setProperty("--spot-x", `${e.clientX - rect.left}px`);
      el.style.setProperty("--spot-y", `${e.clientY - rect.top}px`);
      el.style.setProperty("--spot-opacity", "1");
    },
    [disabled, onPointerMove],
  );

  const handleLeave = useCallback(
    (e: PointerEvent<HTMLDivElement>) => {
      onPointerLeave?.(e);
      const el = ref.current;
      if (!el) return;
      el.style.setProperty("--spot-opacity", "0");
    },
    [onPointerLeave],
  );

  return (
    <div
      ref={ref}
      onPointerMove={handleMove}
      onPointerLeave={handleLeave}
      className={cn(
        "group/spot relative overflow-hidden rounded-panel border border-border bg-surface shadow-card transition-colors duration-200 hover:border-control/80",
        className,
      )}
      {...rest}
    >
      {!disabled && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 rounded-[inherit] opacity-0 transition-opacity duration-300 motion-reduce:hidden"
          style={{
            opacity: "var(--spot-opacity, 0)",
            background: `radial-gradient(${spotlightSize}px circle at var(--spot-x, 50%) var(--spot-y, 50%), ${spotlightColor}, transparent 72%)`,
          }}
        />
      )}
      <div className="relative z-[1]">{children}</div>
    </div>
  );
}
