import { Dialog as BaseDialog } from "@base-ui/react/dialog";
import { X } from "lucide-react";
import type { ComponentPropsWithoutRef, ReactNode } from "react";
import { cn } from "@/lib/utils";

export const Dialog = BaseDialog.Root;
export const DialogTrigger = BaseDialog.Trigger;
export const DialogPortal = BaseDialog.Portal;
export const DialogClose = BaseDialog.Close;

export function DialogBackdrop({
  className,
  ...rest
}: ComponentPropsWithoutRef<typeof BaseDialog.Backdrop>) {
  return (
    <BaseDialog.Backdrop
      className={cn(
        "fixed inset-0 z-50 bg-black/55 backdrop-blur-[2px] transition-opacity duration-150 data-[starting-style]:opacity-0 data-[ending-style]:opacity-0",
        className,
      )}
      {...rest}
    />
  );
}

export interface DialogContentProps extends ComponentPropsWithoutRef<typeof BaseDialog.Popup> {
  variant?: "modal" | "drawer";
  size?: "sm" | "md" | "lg";
  children: ReactNode;
}

export function DialogContent({
  className,
  variant = "modal",
  size = "md",
  children,
  ...rest
}: DialogContentProps) {
  const isDrawer = variant === "drawer";
  const widthClass = isDrawer
    ? size === "lg"
      ? "sm:max-w-2xl"
      : size === "sm"
        ? "sm:max-w-md"
        : "sm:max-w-xl"
    : size === "lg"
      ? "sm:max-w-2xl"
      : size === "sm"
        ? "sm:max-w-md"
        : "sm:max-w-lg";

  return (
    <DialogPortal>
      <DialogBackdrop />
      <div
        className={cn(
          "fixed inset-0 z-50 flex pointer-events-none",
          isDrawer
            ? "items-end sm:items-stretch sm:justify-end p-0"
            : "items-end sm:items-center justify-center p-0 sm:p-4",
        )}
      >
        <BaseDialog.Popup
          className={cn(
            "pointer-events-auto w-full bg-surface border border-border flex flex-col shadow-float focus:outline-none transition-all duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] data-[starting-style]:opacity-0 data-[ending-style]:opacity-0",
            isDrawer
              ? "rounded-t-[14px] sm:rounded-none sm:border-s sm:border-t-0 sm:border-b-0 sm:border-e-0 max-h-[92dvh] sm:max-h-full sm:h-full data-[starting-style]:translate-y-4 sm:data-[starting-style]:translate-y-0 sm:data-[starting-style]:translate-x-4 rtl:sm:data-[starting-style]:-translate-x-4"
              : "rounded-t-[14px] sm:rounded-panel max-h-[90dvh] data-[starting-style]:translate-y-3 sm:data-[starting-style]:scale-[0.98]",
            widthClass,
            className,
          )}
          {...rest}
        >
          {children}
        </BaseDialog.Popup>
      </div>
    </DialogPortal>
  );
}

export function DialogTitle({
  className,
  ...rest
}: ComponentPropsWithoutRef<typeof BaseDialog.Title>) {
  return (
    <BaseDialog.Title className={cn("text-base font-semibold text-ink", className)} {...rest} />
  );
}

export function DialogDescription({
  className,
  ...rest
}: ComponentPropsWithoutRef<typeof BaseDialog.Description>) {
  return (
    <BaseDialog.Description className={cn("text-xs text-muted mt-0.5", className)} {...rest} />
  );
}

export function DialogCloseButton({
  className,
  label = "Close",
}: {
  className?: string;
  label?: string;
}) {
  return (
    <BaseDialog.Close
      aria-label={label}
      className={cn(
        "w-8 h-8 inline-flex items-center justify-center rounded-control text-muted hover:text-ink hover:bg-raised pressable shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/40",
        className,
      )}
    >
      <X className="w-4 h-4" />
    </BaseDialog.Close>
  );
}
