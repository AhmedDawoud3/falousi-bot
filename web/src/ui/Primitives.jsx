import clsx from "clsx";
import { useLanguage } from "../i18n/index.jsx";
import { egp, splitCategoryParts } from "./money.js";

export function Panel({ children, className = "", padding = "p-5", ...rest }) {
  return (
    <section
      className={clsx(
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

export function PanelHeader({ title, subtitle, action, help, className = "" }) {
  return (
    <header className={clsx("flex flex-wrap items-center justify-between gap-3 mb-4", className)}>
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

export function PageHeader({ title, subtitle, meta, actions }) {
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

const STRIP_COLS = {
  1: "grid-cols-1",
  2: "grid-cols-2",
  3: "grid-cols-2 lg:grid-cols-3",
  4: "grid-cols-2 lg:grid-cols-4",
  5: "grid-cols-2 md:grid-cols-3 lg:grid-cols-5",
  6: "grid-cols-2 md:grid-cols-3 lg:grid-cols-6",
};

const STRIP_TONES = {
  positive: "text-positive",
  negative: "text-negative",
  warning: "text-warning",
  brand: "text-brand",
  muted: "text-muted",
};

export function DividedStrip({ items, colsClass, className = "" }) {
  const cols = colsClass || STRIP_COLS[items?.length] || "grid-cols-2 lg:grid-cols-4";
  return (
    <div
      className={clsx(
        "bg-rule border border-border rounded-panel shadow-card grid gap-px overflow-hidden",
        cols,
        className,
      )}
    >
      {items.map((item, idx) => (
        <div
          key={item.key || idx}
          className={clsx(
            "bg-surface px-4 py-3.5 min-w-0",
            item.spanMobile && "col-span-2 lg:col-span-1",
          )}
        >
          <div className="text-xs text-muted flex items-center gap-1.5">
            <span className="truncate">{item.label}</span>
            {item.help}
          </div>
          <div
            className={clsx(
              "mt-1.5 text-[22px] leading-tight num font-semibold",
              item.toneClass || STRIP_TONES[item.tone] || "text-ink",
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

export function MoneyValue({
  pt = 0,
  showUnit = true,
  signed = false,
  className = "",
  unitClass = "",
}) {
  const { t } = useLanguage();
  const num = Number(pt) || 0;
  const formatted = signed && num > 0 ? `+${egp(num)}` : egp(num);
  return (
    <span className={clsx("num inline-flex items-baseline gap-1", className)} dir="ltr">
      <span>{formatted}</span>
      {showUnit && (
        <span className={clsx("text-xs font-normal text-muted", unitClass)}>{t.egp}</span>
      )}
    </span>
  );
}

const BADGE_TONES = {
  neutral: "bg-raised text-muted border-transparent",
  brand: "bg-brand-soft text-brand-ink border-transparent",
  positive: "bg-positive-soft text-positive-ink border-transparent",
  warning: "bg-warning-soft text-warning-ink border-transparent",
  negative: "bg-negative-soft text-negative-ink border-transparent",
};

export function Badge({ tone = "neutral", children, className = "" }) {
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-xs font-medium whitespace-nowrap leading-5 shrink-0",
        BADGE_TONES[tone] || BADGE_TONES.neutral,
        className,
      )}
    >
      {children}
    </span>
  );
}

const BUTTON_VARIANTS = {
  primary: "bg-primary text-on-primary border-transparent hover:bg-primary-hover",
  secondary: "bg-surface text-ink border-control hover:bg-raised",
  ghost: "bg-transparent text-muted border-transparent hover:bg-raised hover:text-ink",
  danger: "bg-negative-soft text-negative-ink border-transparent hover:bg-negative-soft-hover",
  brand: "bg-brand text-on-brand border-transparent hover:bg-brand-hover",
};

const BUTTON_SIZES = {
  xs: "h-7 px-2.5 text-xs gap-1.5",
  sm: "h-8 px-3 text-[13px] gap-1.5",
  md: "h-9 px-3.5 text-[13px] gap-2",
  lg: "h-10 px-4 text-sm gap-2",
};

export function Button({
  variant = "secondary",
  size = "md",
  type = "button",
  className = "",
  disabled = false,
  children,
  ...rest
}) {
  return (
    <button
      type={type}
      disabled={disabled}
      className={clsx(
        "inline-flex items-center justify-center rounded-control border font-medium pressable whitespace-nowrap cursor-pointer",
        "disabled:opacity-45 disabled:cursor-not-allowed",
        BUTTON_VARIANTS[variant] || BUTTON_VARIANTS.secondary,
        BUTTON_SIZES[size] || BUTTON_SIZES.md,
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}

const CONTROL_BASE =
  "block w-full shrink-0 rounded-control border border-control bg-surface text-ink placeholder:text-faint transition-colors focus:outline-none focus:border-brand disabled:opacity-50";

export function Field({ label, hint, error, className = "", children }) {
  return (
    <div className={clsx("flex flex-col gap-1.5", className)}>
      {label && (
        <label className="block text-[13px] font-medium text-muted leading-snug">{label}</label>
      )}
      {children}
      {error && <p className="text-xs text-negative">{error}</p>}
      {hint && !error && <p className="text-xs text-faint">{hint}</p>}
    </div>
  );
}

export function Input({ className = "", compact = false, ...rest }) {
  return (
    <input
      className={clsx(
        CONTROL_BASE,
        compact
          ? "h-8 min-h-8 px-2.5 py-1 text-[13px] leading-tight"
          : "h-10 min-h-10 px-3 py-1.5 text-sm leading-normal",
        className,
      )}
      {...rest}
    />
  );
}

export function Select({ className = "", compact = false, children, ...rest }) {
  return (
    <select
      className={clsx(
        CONTROL_BASE,
        compact
          ? "h-8 min-h-8 px-2.5 py-1 text-[13px] leading-tight"
          : "h-10 min-h-10 px-3 py-1.5 text-sm leading-normal",
        className,
      )}
      {...rest}
    >
      {children}
    </select>
  );
}

export function Textarea({ className = "", rows = 3, ...rest }) {
  return (
    <textarea
      rows={rows}
      className={clsx(CONTROL_BASE, "p-3 text-sm leading-relaxed resize-y", className)}
      {...rest}
    />
  );
}

export function UnderlineTabs({ items, value, onChange, className = "" }) {
  return (
    <div
      className={clsx("flex items-center gap-5 border-b border-border overflow-x-auto", className)}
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
            className={clsx(
              "relative py-2.5 text-[13px] font-medium whitespace-nowrap transition-colors pressable",
              active ? "text-ink" : "text-muted hover:text-ink",
            )}
          >
            <span>{item.label}</span>
            {active && <span className="absolute inset-x-0 bottom-0 h-[2px] bg-ink rounded-full" />}
          </button>
        );
      })}
    </div>
  );
}

export function Segmented({ items, value, onChange, className = "" }) {
  return (
    <div
      className={clsx(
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
            onClick={() => onChange(item.value)}
            className={clsx(
              "h-7 px-3 rounded-[4px] text-xs font-medium whitespace-nowrap transition-colors pressable",
              active
                ? "bg-surface text-ink border border-border"
                : "text-muted hover:text-ink border border-transparent",
            )}
          >
            {item.label}
          </button>
        );
      })}
    </div>
  );
}

export function CategoryPath({ value, translate, className = "" }) {
  const parts = splitCategoryParts(value);
  if (!parts.length) return <span className="text-faint">—</span>;
  return (
    <span className={clsx("inline-flex flex-wrap items-center gap-1", className)}>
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

export function EmptyState({ message, action }) {
  return (
    <div className="border border-dashed border-control rounded-panel px-4 py-7 text-center">
      <p className="text-sm text-muted max-w-[44ch] mx-auto">{message}</p>
      {action && <div className="mt-3 flex justify-center">{action}</div>}
    </div>
  );
}

export function ErrorBlock({ message, onRetry }) {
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

export function SkeletonRows({ rows = 4 }) {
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

export function ProgressBar({ value = 0, max = 100, tone = "brand", className = "" }) {
  const ratio = max > 0 ? Math.max(0, Math.min(1, value / max)) : 0;
  const fillColor =
    tone === "negative"
      ? "bg-negative"
      : tone === "warning"
        ? "bg-warning"
        : tone === "positive"
          ? "bg-positive"
          : "bg-brand";
  return (
    <div className={clsx("h-2 w-full rounded-full bg-raised overflow-hidden", className)}>
      {ratio > 0 && (
        <div
          className={clsx("h-full rounded-full transition-all duration-300", fillColor)}
          style={{ width: `${ratio * 100}%` }}
        />
      )}
    </div>
  );
}
