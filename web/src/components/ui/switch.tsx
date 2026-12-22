import { Switch as BaseSwitch } from "@base-ui/react/switch";
import type { ComponentPropsWithoutRef } from "react";
import { cn } from "@/lib/utils";

export function Switch({ className, ...rest }: ComponentPropsWithoutRef<typeof BaseSwitch.Root>) {
  return (
    <BaseSwitch.Root
      className={cn(
        "relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border border-transparent bg-control transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/40 data-[checked]:bg-brand disabled:opacity-50 disabled:cursor-not-allowed",
        className,
      )}
      {...rest}
    >
      <BaseSwitch.Thumb className="pointer-events-none block h-5 w-5 rounded-full bg-surface shadow-card transition-transform duration-150 translate-x-0.5 data-[checked]:translate-x-[22px] rtl:-translate-x-0.5 rtl:data-[checked]:-translate-x-[22px]" />
    </BaseSwitch.Root>
  );
}
