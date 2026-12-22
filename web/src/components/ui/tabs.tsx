import { Tabs as BaseTabs } from "@base-ui/react/tabs";
import type { ComponentPropsWithoutRef } from "react";
import { cn } from "@/lib/utils";

export const Tabs = BaseTabs.Root;
export const TabsPanel = BaseTabs.Panel;

export function TabsList({ className, ...rest }: ComponentPropsWithoutRef<typeof BaseTabs.List>) {
  return (
    <BaseTabs.List
      className={cn(
        "relative flex items-center gap-5 border-b border-border overflow-x-auto",
        className,
      )}
      {...rest}
    />
  );
}

export function TabsTrigger({ className, ...rest }: ComponentPropsWithoutRef<typeof BaseTabs.Tab>) {
  return (
    <BaseTabs.Tab
      className={cn(
        "relative py-2.5 text-[13px] font-medium whitespace-nowrap transition-colors border-b-2 -mb-px cursor-pointer border-transparent text-muted hover:text-ink data-[active]:border-brand data-[active]:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/30",
        className,
      )}
      {...rest}
    />
  );
}

export function TabsIndicator({
  className,
  ...rest
}: ComponentPropsWithoutRef<typeof BaseTabs.Indicator>) {
  return (
    <BaseTabs.Indicator
      className={cn(
        "absolute bottom-0 start-0 h-0.5 bg-brand transition-all duration-150 ease-[cubic-bezier(0.22,1,0.36,1)]",
        className,
      )}
      {...rest}
    />
  );
}
