import { Select as BaseSelect } from "@base-ui/react/select";
import { Check, ChevronDown } from "lucide-react";
import type { ComponentPropsWithoutRef, ReactNode } from "react";
import { cn } from "@/lib/utils";

export const SelectRoot = BaseSelect.Root;
export const SelectValue = BaseSelect.Value;
export const SelectGroup = BaseSelect.Group;
export const SelectGroupLabel = BaseSelect.GroupLabel;

export interface SelectTriggerProps extends ComponentPropsWithoutRef<typeof BaseSelect.Trigger> {
  compact?: boolean;
  children?: ReactNode;
}

export function SelectTrigger({
  className,
  compact = false,
  children,
  ...rest
}: SelectTriggerProps) {
  return (
    <BaseSelect.Trigger
      className={cn(
        "flex w-full shrink-0 items-center justify-between gap-2 rounded-control border border-control bg-surface text-ink text-start transition-colors cursor-pointer focus:outline-none focus:border-brand focus-visible:ring-2 focus-visible:ring-brand/25 disabled:opacity-50 disabled:cursor-not-allowed",
        compact
          ? "h-8 min-h-8 px-2.5 py-1 text-[13px] leading-tight"
          : "h-10 min-h-10 px-3 py-1.5 text-sm leading-normal",
        className,
      )}
      {...rest}
    >
      <span className="truncate flex-1 min-w-0">{children ?? <BaseSelect.Value />}</span>
      <BaseSelect.Icon className="text-faint shrink-0 flex items-center">
        <ChevronDown className="w-3.5 h-3.5" />
      </BaseSelect.Icon>
    </BaseSelect.Trigger>
  );
}

export interface SelectContentProps extends ComponentPropsWithoutRef<typeof BaseSelect.Popup> {
  align?: "start" | "center" | "end";
  sideOffset?: number;
  children: ReactNode;
}

export function SelectContent({
  className,
  align = "start",
  sideOffset = 4,
  children,
  ...rest
}: SelectContentProps) {
  return (
    <BaseSelect.Portal>
      <BaseSelect.Positioner
        align={align}
        sideOffset={sideOffset}
        alignItemWithTrigger={false}
        collisionPadding={12}
        className="z-[60]"
      >
        <BaseSelect.Popup
          className={cn(
            "min-w-[var(--anchor-width)] max-h-72 overflow-y-auto scroll-contain rounded-control border border-border bg-elevated p-1 text-ink shadow-float focus:outline-none transition-all duration-120 data-[starting-style]:opacity-0 data-[starting-style]:scale-[0.98] data-[ending-style]:opacity-0",
            className,
          )}
          {...rest}
        >
          {children}
        </BaseSelect.Popup>
      </BaseSelect.Positioner>
    </BaseSelect.Portal>
  );
}

export function SelectItem({
  className,
  children,
  ...rest
}: ComponentPropsWithoutRef<typeof BaseSelect.Item>) {
  return (
    <BaseSelect.Item
      className={cn(
        "relative flex w-full cursor-pointer select-none items-center justify-between gap-2 rounded-[6px] px-2.5 py-2 text-[13px] text-ink outline-none transition-colors data-[highlighted]:bg-active data-[selected]:bg-raised data-[selected]:font-medium data-[disabled]:opacity-45 data-[disabled]:pointer-events-none",
        className,
      )}
      {...rest}
    >
      <BaseSelect.ItemText className="truncate flex-1 min-w-0">{children}</BaseSelect.ItemText>
      <BaseSelect.ItemIndicator className="text-brand shrink-0">
        <Check className="w-3.5 h-3.5" />
      </BaseSelect.ItemIndicator>
    </BaseSelect.Item>
  );
}
