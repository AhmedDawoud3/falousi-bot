import { Menu as BaseMenu } from "@base-ui/react/menu";
import type { ComponentPropsWithoutRef, ReactNode } from "react";
import { cn } from "@/lib/utils";

export const DropdownMenu = BaseMenu.Root;
export const DropdownMenuTrigger = BaseMenu.Trigger;
export const DropdownMenuSeparator = ({
  className,
  ...rest
}: ComponentPropsWithoutRef<typeof BaseMenu.Separator>) => (
  <BaseMenu.Separator className={cn("my-1 h-px bg-border", className)} {...rest} />
);

export interface DropdownMenuContentProps extends ComponentPropsWithoutRef<typeof BaseMenu.Popup> {
  align?: "start" | "center" | "end";
  side?: "top" | "bottom" | "left" | "right";
  sideOffset?: number;
  children: ReactNode;
}

export function DropdownMenuContent({
  className,
  align = "end",
  side = "bottom",
  sideOffset = 6,
  children,
  ...rest
}: DropdownMenuContentProps) {
  return (
    <BaseMenu.Portal>
      <BaseMenu.Positioner
        align={align}
        side={side}
        sideOffset={sideOffset}
        collisionPadding={12}
        className="z-50"
      >
        <BaseMenu.Popup
          className={cn(
            "min-w-[180px] rounded-control border border-border bg-elevated p-1 text-ink shadow-float focus:outline-none transition-all duration-120 data-[starting-style]:opacity-0 data-[starting-style]:scale-[0.98] data-[ending-style]:opacity-0",
            className,
          )}
          {...rest}
        >
          {children}
        </BaseMenu.Popup>
      </BaseMenu.Positioner>
    </BaseMenu.Portal>
  );
}

export function DropdownMenuItem({
  className,
  ...rest
}: ComponentPropsWithoutRef<typeof BaseMenu.Item>) {
  return (
    <BaseMenu.Item
      className={cn(
        "flex w-full cursor-pointer select-none items-center gap-2 rounded-[6px] px-2.5 py-2 text-[13px] text-ink outline-none transition-colors data-[highlighted]:bg-active data-[disabled]:opacity-45 data-[disabled]:pointer-events-none",
        className,
      )}
      {...rest}
    />
  );
}
