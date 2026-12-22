import { m } from "motion/react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export const SPRING_SNAPPY = {
  type: "spring" as const,
  stiffness: 420,
  damping: 34,
  mass: 0.8,
};

export interface SlidingPillProps {
  layoutId: string;
  className?: string;
}

/**
 * Shared-layout animated indicator for active Sidebar nav items, Mobile Bottom Dock,
 * Segmented pills, and UnderlineTabs. Uses LazyMotion-compatible `m.span`.
 */
export function SlidingPill({ layoutId, className }: SlidingPillProps) {
  return (
    <m.span
      layoutId={layoutId}
      transition={SPRING_SNAPPY}
      aria-hidden="true"
      className={cn("pointer-events-none absolute", className)}
    />
  );
}

export interface FadeSlideViewProps {
  viewKey: string;
  className?: string;
  children: ReactNode;
}

/**
 * Snappy Doherty-threshold (<160ms) route/section transition respecting reduced motion.
 */
export function FadeSlideView({ viewKey, className, children }: FadeSlideViewProps) {
  return (
    <m.div
      key={viewKey}
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.15, ease: [0.22, 1, 0.36, 1] }}
      className={className}
    >
      {children}
    </m.div>
  );
}
