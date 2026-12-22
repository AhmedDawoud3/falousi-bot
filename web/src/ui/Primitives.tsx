import {
  Children,
  type HTMLAttributes,
  isValidElement,
  type ReactElement,
  type ReactNode,
  type SelectHTMLAttributes,
  useId,
} from "react";
import { SlidingPill } from "@/components/aceternity";
import {
  type BadgeTone,
  Progress,
  type ProgressTone,
  SelectContent,
  SelectItem,
  SelectRoot,
  SelectTrigger,
  SelectValue,
  Badge as UiBadge,
  Button as UiButton,
  type ButtonProps as UiButtonProps,
  Input as UiInput,
  type InputProps as UiInputProps,
  Textarea as UiTextarea,
  type TextareaProps as UiTextareaProps,
} from "@/components/ui";
import { useLanguage } from "@/i18n/index.jsx";
import { cn } from "@/lib/utils";
import type { SelectOption, TabItem } from "@/types/domain";
import { egp, splitCategoryParts } from "./money";

const EMPTY_SENTINEL = "__falousi_empty__";

export interface PanelProps extends HTMLAttributes<HTMLElement> {
  padding?: string;
}

export function Panel({ children, className = "", padding = "p-5", ...rest }: PanelProps) {
  return (
    <section
      className={cn(
        "bg-surface border border-border rounded-panel shadow-card min-w-0",
        padding,
        className,
      )}
      {...rest}
    >
      {children}
    </section>
  );
}

export interface PanelHeaderProps {
  title: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
  help?: ReactNode;
  className?: string;
}

export function PanelHeader({ title, subtitle, action, help, className = "" }: PanelHeaderProps) {
  return (
    <header className={cn("flex flex-wrap items-center justify-between gap-3 mb-4", className)}>
      <div className="min-w-0">
        <div className="flex items-center gap-1.5">
          <h2 className="text-[15px] font-semibold text-ink leading-snug">{title}</h2>
          {help}
        </div>
        {subtitle && <p className="text-xs text-muted mt-0.5 leading-relaxed">{subtitle}</p>}
      </div>
      {action && <div className="flex items-center gap-2 shrink-0">{action}</div>}
    </header>
  );
}

export interface PageHeaderProps {
  title: ReactNode;
  subtitle?: ReactNode;
  meta?: ReactNode;
  actions?: ReactNode;
}

export function PageHeader({ title, subtitle, meta, actions }: PageHeaderProps) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4 mb-5">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-2xl font-semibold text-ink tracking-tight leading-tight">{title}</h1>
          {meta && <span className="text-xs text-faint num">{meta}</span>}
        </div>
        {subtitle && (
          <p className="text-[13px] text-muted mt-1 leading-relaxed max-w-[68ch]">{subtitle}</p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
    </div>
  );
}

const STRIP_COLS: Record<number, string> = {
  1: "grid-cols-1",
  2: "grid-cols-2",
  3: "grid-cols-2 lg:grid-cols-3",
  4: "grid-cols-2 lg:grid-cols-4",
  5: "grid-cols-2 md:grid-cols-3 lg:grid-cols-5",
  6: "grid-cols-2 md:grid-cols-3 lg:grid-cols-6",
};

const STRIP_TONES: Record<string, string> = {
  positive: "text-positive",
  negative: "text-negative",
  warning: "text-warning",
  brand: "text-brand",
  muted: "text-muted",
};

export interface DividedStripItem {
  key?: string | number;
  label: ReactNode;
  value: ReactNode;
  unit?: ReactNode;
  sub?: ReactNode;
  help?: ReactNode;
  tone?: string;
  toneClass?: string;
  spanMobile?: boolean;
}

export function DividedStrip({
  items,
  colsClass,
  className = "",
}: {
  items: DividedStripItem[];
  colsClass?: string;
  className?: string;
}) {
  const cols = colsClass || STRIP_COLS[items?.length] || "grid-cols-2 lg:grid-cols-4";
  return (
    <div
      className={cn(
        "bg-rule border border-border rounded-panel shadow-card grid gap-px overflow-hidden",
        cols,
        className,
      )}
    >
      {items.map((item, idx) => (
        <div
          key={item.key ?? idx}
          className={cn(
            "bg-surface px-4 py-3.5 min-w-0",
            item.spanMobile && "col-span-2 lg:col-span-1",
          )}
        >
          <div className="text-xs text-muted flex items-center gap-1.5">
            <span className="truncate">{item.label}</span>
            {item.help}
          </div>
          <div
            className={cn(
              "mt-1.5 text-[22px] leading-tight num font-semibold",
              item.toneClass || (item.tone ? STRIP_TONES[item.tone] : undefined) || "text-ink",
            )}
          >
            <bdi dir="ltr">{item.value}</bdi>
            {item.unit && <span className="text-xs font-normal text-faint ms-1">{item.unit}</span>}
          </div>
          {item.sub && <div className="text-xs text-faint mt-1 leading-snug">{item.sub}</div>}
        </div>
      ))}
    </div>
  );
}

export interface MoneyValueProps {
  pt?: number;
  showUnit?: boolean;
  signed?: boolean;
  className?: string;
  unitClass?: string;
}

export function MoneyValue({
  pt = 0,
  showUnit = true,
  signed = false,
  className = "",
  unitClass = "",
}: MoneyValueProps) {
  const { t } = useLanguage();
  const num = Number(pt) || 0;
  const formatted = signed && num > 0 ? `+${egp(num)}` : egp(num);
  return (
    <span className={cn("num inline-flex items-baseline gap-1", className)} dir="ltr">
      <span>{formatted}</span>
      {showUnit && <span className={cn("text-xs font-normal text-faint", unitClass)}>{t.egp}</span>}
    </span>
  );
}

export function Badge({
  tone = "neutral",
  children,
  className = "",
}: {
  tone?: BadgeTone | string;
  children: ReactNode;
  className?: string;
}) {
  const safeTone = (
    ["neutral", "brand", "positive", "warning", "negative"].includes(tone) ? tone : "neutral"
  ) as BadgeTone;
  return (
    <UiBadge tone={safeTone} className={className}>
      {children}
    </UiBadge>
  );
}

export function Button({ variant = "secondary", size = "md", ...rest }: UiButtonProps) {
  return <UiButton variant={variant} size={size} {...rest} />;
}

export function Field({
  label,
  hint,
  error,
  className = "",
  children,
}: {
  label?: ReactNode;
  hint?: ReactNode;
  error?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      {label && (
        <label className="block text-[13px] font-medium text-muted leading-snug">{label}</label>
      )}
      {children}
      {error && <p className="text-xs text-negative">{error}</p>}
      {hint && !error && <p className="text-xs text-faint">{hint}</p>}
    </div>
  );
}

export function Input(props: UiInputProps) {
  return <UiInput {...props} />;
}

export function Textarea(props: UiTextareaProps) {
  return <UiTextarea {...props} />;
}

interface ParsedOption {
  value: string;
  label: ReactNode;
  textLabel: string;
  disabled?: boolean;
}

function nodeToText(node: ReactNode): string {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(nodeToText).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) return nodeToText(node.props.children);
  return "";
}

function extractOptions(children: ReactNode): ParsedOption[] {
  const out: ParsedOption[] = [];
  Children.forEach(children, (child) => {
    if (!isValidElement(child)) return;
    if (child.type === "option") {
      const props = child.props as {
        value?: string | number;
        disabled?: boolean;
        children?: ReactNode;
      };
      const rawVal = props.value !== undefined ? String(props.value) : nodeToText(props.children);
      out.push({
        value: rawVal,
        label: props.children,
        textLabel: nodeToText(props.children),
        disabled: props.disabled,
      });
    } else if (child.type === "optgroup") {
      const props = child.props as { children?: ReactNode };
      out.push(...extractOptions(props.children));
    } else {
      const props = child.props as { children?: ReactNode };
      if (props?.children !== undefined) {
        out.push(...extractOptions(props.children));
      }
    }
  });
  return out;
}

export interface SelectProps
  extends Omit<SelectHTMLAttributes<HTMLSelectElement>, "children" | "onChange"> {
  compact?: boolean;
  options?: SelectOption[];
  children?: ReactNode;
  onChange?: (e: { target: { value: string; name?: string } }) => void;
}

export function Select({
  className = "",
  compact = false,
  options,
  children,
  value,
  defaultValue,
  onChange,
  disabled,
  name,
  "aria-label": ariaLabel,
  id,
}: SelectProps) {
  const parsed: ParsedOption[] = options
    ? options.map((o) => ({
        value: String(o.value),
        label: o.label,
        textLabel: o.label,
        disabled: o.disabled,
      }))
    : extractOptions(children);

  const encode = (v: string | number | readonly string[] | undefined) => {
    const s = v == null ? "" : String(v);
    return s === "" ? EMPTY_SENTINEL : s;
  };
  const decode = (v: unknown) => {
    const s = v == null ? "" : String(v);
    return s === EMPTY_SENTINEL ? "" : s;
  };

  const currentVal = value !== undefined ? encode(value) : undefined;
  const fallbackVal = defaultValue !== undefined ? encode(defaultValue) : undefined;
  const activeOption = parsed.find((o) => encode(o.value) === (currentVal ?? fallbackVal));

  const labelMap = new Map<string, string>();
  for (const o of parsed) labelMap.set(encode(o.value), o.textLabel);

  return (
    <SelectRoot
      value={currentVal}
      defaultValue={fallbackVal}
      disabled={disabled}
      name={name}
      onValueChange={(nextVal) => {
        onChange?.({ target: { value: decode(nextVal), name } });
      }}
    >
      <SelectTrigger id={id} compact={compact} aria-label={ariaLabel} className={className}>
        <SelectValue>
          {(val: unknown) =>
            labelMap.get(String(val ?? "")) ?? activeOption?.textLabel ?? parsed[0]?.textLabel ?? ""
          }
        </SelectValue>
      </SelectTrigger>
      <SelectContent>
        {parsed.map((opt, idx) => (
          <SelectItem key={`${opt.value}-${idx}`} value={encode(opt.value)} disabled={opt.disabled}>
            {opt.label}
          </SelectItem>
        ))}
      </SelectContent>
    </SelectRoot>
  );
}

export function UnderlineTabs<T extends string = string>({
  items,
  value,
  onChange,
  className = "",
}: {
  items: TabItem<T>[];
  value: T;
  onChange: (next: T) => void;
  className?: string;
}) {
  const pillId = useId();
  return (
    <div
      className={cn("flex items-center gap-5 border-b border-border overflow-x-auto", className)}
      role="tablist"
    >
      {items.map((item) => {
        const active = item.value === value;
        return (
          <button
            key={item.value}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(item.value)}
            className={cn(
              "relative py-2.5 text-[13px] font-medium whitespace-nowrap transition-colors pressable cursor-pointer",
              active ? "text-ink" : "text-muted hover:text-ink",
            )}
          >
            <span>{item.label}</span>
            {active && (
              <SlidingPill
                layoutId={`utab-${pillId}`}
                className="inset-x-0 bottom-0 h-[2px] bg-brand rounded-full"
              />
            )}
          </button>
        );
      })}
    </div>
  );
}

export function Segmented<T extends string = string>({
  items,
  value,
  onChange,
  className = "",
}: {
  items: TabItem<T>[];
  value: T;
  onChange: (next: T) => void;
  className?: string;
}) {
  const pillId = useId();
  return (
    <div
      className={cn(
        "inline-flex items-center gap-0.5 p-1 bg-raised border border-border rounded-control",
        className,
      )}
    >
      {items.map((item) => {
        const active = item.value === value;
        return (
          <button
            key={item.value}
            type="button"
            aria-pressed={active}
            onClick={() => onChange(item.value)}
            className={cn(
              "relative h-7 px-3 rounded-[6px] text-xs font-medium whitespace-nowrap transition-colors pressable cursor-pointer",
              active ? "text-ink" : "text-muted hover:text-ink",
            )}
          >
            {active && (
              <SlidingPill
                layoutId={`seg-${pillId}`}
                className="inset-0 rounded-[6px] bg-surface border border-border shadow-card"
              />
            )}
            <span className="relative z-[1]">{item.label}</span>
          </button>
        );
      })}
    </div>
  );
}

export function CategoryPath({
  value,
  translate,
  className = "",
}: {
  value?: string;
  translate?: (part: string) => string;
  className?: string;
}) {
  const parts = splitCategoryParts(value);
  if (!parts.length) return <span className="text-faint">—</span>;
  return (
    <span className={cn("inline-flex flex-wrap items-center gap-1", className)}>
      {parts.map((part, idx) => (
        <span key={idx} className="inline-flex items-center gap-1">
          {idx > 0 && (
            <span className="text-faint inline-block rtl:rotate-180" aria-hidden="true">
              ›
            </span>
          )}
          <bdi>{translate ? translate(part) : part}</bdi>
        </span>
      ))}
    </span>
  );
}

export function EmptyState({ message, action }: { message: ReactNode; action?: ReactNode }) {
  return (
    <div className="border border-dashed border-control rounded-panel px-4 py-7 text-center">
      <p className="text-sm text-muted max-w-[44ch] mx-auto">{message}</p>
      {action && <div className="mt-3 flex justify-center">{action}</div>}
    </div>
  );
}

export function ErrorBlock({ message, onRetry }: { message?: ReactNode; onRetry?: () => void }) {
  const { t } = useLanguage();
  return (
    <Panel className="border-negative/40">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-negative">{message || t.loadFailed}</p>
        {onRetry && (
          <Button size="sm" onClick={onRetry}>
            {t.retry}
          </Button>
        )}
      </div>
    </Panel>
  );
}

export function SkeletonRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3 py-1" aria-busy="true">
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="flex items-center justify-between gap-4 py-2 border-b border-rule last:border-b-0"
        >
          <div className="space-y-2 flex-1">
            <div className="h-3.5 w-2/5 rounded skeleton-shimmer" />
            <div className="h-2.5 w-1/4 rounded skeleton-shimmer" />
          </div>
          <div className="h-4 w-20 rounded skeleton-shimmer" />
        </div>
      ))}
    </div>
  );
}

export function ScreenSkeleton() {
  return (
    <div className="space-y-5 fade-in" aria-busy="true">
      <div className="space-y-2 mb-5">
        <div className="h-7 w-40 rounded-control skeleton-shimmer" />
        <div className="h-3.5 w-64 max-w-full rounded skeleton-shimmer" />
      </div>
      <div className="bg-rule border border-border rounded-panel shadow-card grid grid-cols-2 lg:grid-cols-4 gap-px overflow-hidden">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="bg-surface px-4 py-3.5 space-y-2.5">
            <div className="h-3 w-20 rounded skeleton-shimmer" />
            <div className="h-6 w-28 rounded skeleton-shimmer" />
          </div>
        ))}
      </div>
      <Panel>
        <SkeletonRows rows={5} />
      </Panel>
    </div>
  );
}

export function ProgressBar({
  value = 0,
  max = 100,
  tone = "brand",
  className = "",
}: {
  value?: number;
  max?: number;
  tone?: ProgressTone | string;
  className?: string;
}) {
  const safeTone = (
    ["brand", "positive", "warning", "negative"].includes(tone) ? tone : "brand"
  ) as ProgressTone;
  return <Progress value={value} max={max} tone={safeTone} className={className} />;
}

export type { ReactElement };
