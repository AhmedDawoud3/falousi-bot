import { cva, type VariantProps } from "class-variance-authority";
import type { ButtonHTMLAttributes } from "react";
import { forwardRef } from "react";
import { cn } from "@/lib/utils";

export const buttonVariants = cva(
  "inline-flex items-center justify-center rounded-control border font-medium pressable whitespace-nowrap cursor-pointer transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/40 focus-visible:ring-offset-1 focus-visible:ring-offset-surface disabled:opacity-45 disabled:cursor-not-allowed",
  {
    variants: {
      variant: {
        primary: "bg-primary text-on-primary border-transparent hover:bg-primary-hover",
        secondary: "bg-surface text-ink border-control hover:bg-raised",
        outline: "bg-transparent text-ink border-border hover:bg-raised hover:border-control",
        ghost: "bg-transparent text-muted border-transparent hover:bg-raised hover:text-ink",
        danger:
          "bg-negative-soft text-negative-ink border-transparent hover:bg-negative-soft-hover",
        brand: "bg-brand text-on-brand border-transparent hover:bg-brand-hover",
      },
      size: {
        xs: "h-7 px-2.5 text-xs gap-1.5",
        sm: "h-8 px-3 text-[13px] gap-1.5",
        md: "h-9 px-3.5 text-[13px] gap-2",
        lg: "h-10 px-4 text-sm gap-2",
        icon: "h-8 w-8 p-0",
      },
    },
    defaultVariants: {
      variant: "secondary",
      size: "md",
    },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { className, variant, size, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      className={cn(buttonVariants({ variant, size }), className)}
      {...rest}
    />
  );
});
