import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

export interface AnimatedNumberProps {
  value: number;
  format?: (val: number) => string;
  durationMs?: number;
  className?: string;
}

function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true
  );
}

/**
 * Tabular spring-eased numeric counter for focal KPIs (Home hero balance, net worth).
 * Renders the exact target immediately on first mount and under prefers-reduced-motion,
 * then smoothly eases live updates using ease-out-expo in requestAnimationFrame.
 */
export function AnimatedNumber({
  value,
  format = (n) => Math.round(n).toLocaleString("en-US"),
  durationMs = 420,
  className,
}: AnimatedNumberProps) {
  const [display, setDisplay] = useState<number>(value);
  const fromRef = useRef<number>(value);
  const mountedRef = useRef<boolean>(false);

  useEffect(() => {
    if (!mountedRef.current) {
      mountedRef.current = true;
      fromRef.current = value;
      setDisplay(value);
      return;
    }
    const startVal = fromRef.current;
    if (startVal === value || prefersReducedMotion() || durationMs <= 0) {
      fromRef.current = value;
      setDisplay(value);
      return;
    }

    let rafId = 0;
    const startTime = performance.now();
    const delta = value - startVal;

    const tick = (now: number) => {
      const elapsed = now - startTime;
      const t = Math.min(1, elapsed / durationMs);
      const eased = t === 1 ? 1 : 1 - 2 ** (-10 * t);
      const current = startVal + delta * eased;
      fromRef.current = current;
      setDisplay(current);
      if (t < 1) {
        rafId = requestAnimationFrame(tick);
      } else {
        fromRef.current = value;
        setDisplay(value);
      }
    };

    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [value, durationMs]);

  return (
    <bdi dir="ltr" className={cn("num", className)}>
      {format(display)}
    </bdi>
  );
}
