import type { CSSProperties } from "react";
import { cn } from "@/lib/utils";

export interface BorderBeamProps {
  className?: string;
  size?: number;
  duration?: number;
  colorFrom?: string;
  colorTo?: string;
  borderWidth?: number;
  active?: boolean;
}

/**
 * Refined 1px Aceternity border beam traveling smoothly around focal containers
 * (Home hero card, active Quick Capture bar). Pauses automatically under
 * prefers-reduced-motion via Tailwind's motion-reduce utility.
 */
export function BorderBeam({
  className,
  size = 180,
  duration = 10,
  colorFrom = "var(--brand)",
  colorTo = "color-mix(in oklch, var(--brand) 0%, transparent)",
  borderWidth = 1.5,
  active = true,
}: BorderBeamProps) {
  if (!active) return null;

  const maskStyle: CSSProperties = {
    padding: `${borderWidth}px`,
    WebkitMask: "linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0)",
    WebkitMaskComposite: "xor",
    mask: "linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0)",
    maskComposite: "exclude",
  };

  const beamStyle: CSSProperties = {
    width: `${size}px`,
    height: `${size}px`,
    offsetPath: "rect(0 auto auto 0 round 12px)",
    background: `linear-gradient(to left, ${colorFrom}, ${colorTo})`,
    ["--beam-duration" as string]: `${duration}s`,
  };

  return (
    <div
      aria-hidden="true"
      style={maskStyle}
      className={cn(
        "pointer-events-none absolute inset-0 rounded-[inherit] motion-reduce:hidden",
        className,
      )}
    >
      <div
        style={beamStyle}
        className="absolute aspect-square animate-border-beam rounded-full opacity-80"
      />
    </div>
  );
}
