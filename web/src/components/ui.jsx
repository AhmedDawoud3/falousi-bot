import { useEffect, useState } from "react";
import clsx from "clsx";
import { useLanguage } from "../lib/i18n.jsx";
import { egp, egpNumber, formatNumber, splitCategoryParts } from "../lib/money.js";
import { IconClose } from "./Icons.jsx";

export function HelpPopover({ open: controlledOpen, onToggle, title, body, align = "start" }) {
  const [innerOpen, setInnerOpen] = useState(false);
  if (!body) return null;
  const isControlled = controlledOpen !== undefined && typeof onToggle === "function";
  const open = isControlled ? controlledOpen : innerOpen;
  const toggle = isControlled ? onToggle : () => setInnerOpen((v) => !v);
  const posClass = align === "end" ? "end-0" : "start-0";
  return (
    <span className="relative inline-flex items-center shrink-0">
      <button
        type="button"
        onClick={toggle}
        aria-label={title}
        aria-expanded={open}
        className="w-4 h-4 rounded-full border border-border bg-raised text-[10px] font-semibold text-muted hover:text-ink inline-flex items-center justify-center pressable cursor-pointer"
      >
        i
      </button>
      {open && (
        <div
          role="dialog"
          className={clsx(
            "absolute top-6 z-30 w-64 sm:w-72 rounded-control border border-border bg-surface p-2.5 text-xs text-ink font-normal leading-relaxed whitespace-normal text-start",
            posClass
          )}
          style={{ boxShadow: "var(--shadow-float)" }}
        >
          {body}
        </div>
      )}
    </span>
  );
}

export function Panel({ children, className = "", padding = "p-5", ...rest }) {
  return (
    <section
      className={clsx(
        "bg-surface border border-border rounded-panel min-w-0",
        padding,
        className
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
        {subtitle && <p className="text-[13px] text-muted mt-1 leading-relaxed max-w-[68ch]">{subtitle}</p>}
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

export function DividedStrip({ items, colsClass, className = "" }) {
  const cols = colsClass || STRIP_COLS[items?.length] || "grid-cols-2 lg:grid-cols-4";
  return (
    <div
      className={clsx(
        "bg-surface border border-border rounded-panel grid divide-y lg:divide-y-0 lg:divide-x rtl:lg:divide-x-reverse divide-rule",
        cols,
        className
      )}
    >
      {items.map((item, idx) => (
        <div
          key={item.key || idx}
          className={clsx(
            "px-4 py-3.5 min-w-0",
            item.spanMobile && "col-span-2 lg:col-span-1"
          )}
        >
          <div className="text-xs text-muted flex items-center gap-1.5">
            <span className="truncate">{item.label}</span>
            {item.help}
          </div>
          <div className={clsx("mt-1.5 text-[22px] leading-tight num font-semibold", item.toneClass || "text-ink")}>
            <bdi dir="ltr">{item.value}</bdi>
            {item.unit && <span className="text-xs font-normal text-faint ms-1">{item.unit}</span>}
          </div>
          {item.sub && <div className="text-xs text-faint mt-1 leading-snug">{item.sub}</div>}
        </div>
      ))}
    </div>
  );
}

export function MoneyValue({ pt = 0, showUnit = true, signed = false, className = "", unitClass = "" }) {
  const { t } = useLanguage();
  const num = Number(pt) || 0;
  const formatted = signed && num > 0 ? `+${egp(num)}` : egp(num);
  return (
    <span className={clsx("num inline-flex items-baseline gap-1", className)} dir="ltr">
      <span>{formatted}</span>
      {showUnit && <span className={clsx("text-[11px] font-normal text-muted", unitClass)}>{t.egp}</span>}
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
        className
      )}
    >
      {children}
    </span>
  );
}

const BUTTON_VARIANTS = {
  primary: "bg-primary text-on-primary border-transparent hover:opacity-90",
  secondary: "bg-surface text-ink border-control hover:bg-raised",
  ghost: "bg-transparent text-muted border-transparent hover:bg-raised hover:text-ink",
  danger: "bg-negative-soft text-negative-ink border-transparent hover:opacity-90",
  brand: "bg-brand text-white border-transparent hover:opacity-90",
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
        className
      )}
      {...rest}
    >
      {children}
    </button>
  );
}

const CONTROL_BASE =
  "w-full rounded-control border border-control bg-surface text-ink placeholder:text-faint transition-colors focus:outline-none focus:border-brand disabled:opacity-50";

export function Field({ label, hint, error, className = "", children }) {
  return (
    <div className={clsx("space-y-1.5", className)}>
      {label && <label className="block text-[13px] font-medium text-muted leading-snug">{label}</label>}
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
        compact ? "h-8 px-2.5 text-[13px]" : "h-10 px-3 text-sm",
        className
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
        compact ? "h-8 px-2.5 text-[13px]" : "h-10 px-3 text-sm",
        className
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
    <div className={clsx("flex items-center gap-5 border-b border-border overflow-x-auto", className)} role="tablist">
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
              active ? "text-ink" : "text-muted hover:text-ink"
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
    <div className={clsx("inline-flex items-center gap-0.5 p-1 bg-raised border border-border rounded-control", className)}>
      {items.map((item) => {
        const active = item.value === value;
        return (
          <button
            key={item.value}
            type="button"
            onClick={() => onChange(item.value)}
            className={clsx(
              "h-7 px-3 rounded-[4px] text-xs font-medium whitespace-nowrap transition-colors pressable",
              active ? "bg-surface text-ink border border-border" : "text-muted hover:text-ink border border-transparent"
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
          {idx > 0 && <span className="text-faint" aria-hidden="true">›</span>}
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
        <div key={i} className="flex items-center justify-between gap-4 py-2 border-b border-rule last:border-b-0">
          <div className="space-y-2 flex-1">
            <div className="h-3.5 w-2/5 rounded bg-raised" />
            <div className="h-2.5 w-1/4 rounded bg-raised" />
          </div>
          <div className="h-4 w-20 rounded bg-raised" />
        </div>
      ))}
    </div>
  );
}

export function Sheet({ open, onClose, title, subtitle, footer, children, size = "md", variant = "modal" }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e) => {
      if (e.key === "Escape") onClose?.();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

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
    <div
      className={clsx(
        "fixed inset-0 z-50 flex bg-black/55",
        isDrawer ? "items-end sm:items-stretch sm:justify-end p-0" : "items-end sm:items-center justify-center p-0 sm:p-4"
      )}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose?.();
      }}
      role="dialog"
      aria-modal="true"
    >
      <div
        className={clsx(
          "w-full bg-surface border border-border flex flex-col",
          isDrawer
            ? "rounded-t-[14px] sm:rounded-none sm:border-s sm:border-t-0 sm:border-b-0 sm:border-e-0 max-h-[92dvh] sm:max-h-full sm:h-full"
            : "rounded-t-[14px] sm:rounded-panel max-h-[90dvh]",
          widthClass
        )}
        style={{ boxShadow: "var(--shadow-float)" }}
      >
        <div className="flex items-start justify-between gap-3 px-5 py-4 border-b border-border shrink-0">
          <div className="min-w-0">
            <h3 className="text-base font-semibold text-ink">{title}</h3>
            {subtitle && <p className="text-xs text-muted mt-0.5">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="w-8 h-8 inline-flex items-center justify-center rounded-control text-muted hover:text-ink hover:bg-raised pressable shrink-0"
          >
            <IconClose />
          </button>
        </div>
        <div className="p-5 overflow-y-auto scroll-contain flex-1">{children}</div>
        {footer && (
          <div
            className={clsx(
              "px-5 py-3.5 border-t border-border bg-ground/60 pb-safe shrink-0",
              !isDrawer && "rounded-b-panel"
            )}
          >
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}

export function ProgressBar({ value = 0, max = 100, tone = "brand", className = "" }) {
  const ratio = max > 0 ? Math.max(0, Math.min(1, value / max)) : 0;
  const fillColor =
    tone === "negative" ? "bg-negative" : tone === "warning" ? "bg-warning" : tone === "positive" ? "bg-positive" : "bg-brand";
  return (
    <div className={clsx("h-2 w-full rounded-full bg-raised overflow-hidden", className)}>
      {ratio > 0 && <div className={clsx("h-full rounded-full transition-all duration-300", fillColor)} style={{ width: `${ratio * 100}%` }} />}
    </div>
  );
}

/**
 * Renders structured backend proposals (falousi/proposals.py) as transparent, scannable fields
 * before the owner clicks Approve or Reject.
 */
export function ProposalDetails({ proposal }) {
  const { t, tr } = useLanguage();
  if (!proposal) return null;
  const { type, payload = {} } = proposal;
  const ui = t.chatUi;

  if (type === "account") {
    return (
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs bg-raised/70 border border-rule rounded-control p-2.5">
        <div>
          <span className="text-faint block">{t.accountName}</span>
          <span className="text-ink font-medium">{tr(payload.name)}</span>
        </div>
        <div>
          <span className="text-faint block">{t.accountType}</span>
          <span className="text-ink">{ui.accountTypes[payload.type] || payload.type}</span>
        </div>
        <div>
          <span className="text-faint block">{ui.fields.balance}</span>
          <MoneyValue pt={payload.opening_balance_pt || 0} className="text-ink font-medium" />
        </div>
      </div>
    );
  }

  if (type === "goal") {
    return (
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs bg-raised/70 border border-rule rounded-control p-2.5">
        <div>
          <span className="text-faint block">{t.goalName}</span>
          <span className="text-ink font-medium">{tr(payload.name)}</span>
        </div>
        <div>
          <span className="text-faint block">{ui.fields.price}</span>
          <MoneyValue pt={payload.price_pt || 0} className="text-ink font-medium" />
        </div>
        {payload.priority != null && (
          <div>
            <span className="text-faint block">{ui.fields.priority}</span>
            <span className="num text-ink">{formatNumber(payload.priority)}</span>
          </div>
        )}
      </div>
    );
  }

  if (type === "mode") {
    return (
      <div className="text-xs bg-raised/70 border border-rule rounded-control p-2.5 flex items-center justify-between">
        <span className="text-faint">{t.incomeUi.modeTitle}</span>
        <Badge tone="brand">{t.incomeUi[payload.mode] || payload.mode}</Badge>
      </div>
    );
  }

  if (type === "profile") {
    return (
      <p className="text-xs text-ink bg-raised/70 border border-rule rounded-control p-2.5 whitespace-pre-wrap">
        {payload.profile}
      </p>
    );
  }

  if (type === "budget" || type === "split" || type === "allocation") {
    const keys = ["income", "free", "fixed", "invest", "safety"].filter((k) => payload[k] != null);
    return (
      <div className="space-y-2 text-xs bg-raised/70 border border-rule rounded-control p-2.5">
        {payload.date && (
          <div className="text-faint num" dir="ltr">
            {payload.date}
          </div>
        )}
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
          {keys.map((k) => (
            <div key={k}>
              <span className="text-faint block">{ui.fields[k] || k}</span>
              <MoneyValue pt={payload[k]} className="text-ink font-medium" />
            </div>
          ))}
        </div>
        {Array.isArray(payload.goals) && payload.goals.length > 0 && (
          <div className="border-t border-rule pt-2 space-y-1">
            {payload.goals.map((g) => (
              <div key={g.id} className="flex items-center justify-between gap-2">
                <span className="text-muted">{tr(g.name)}</span>
                <MoneyValue pt={g.pt} className="text-ink font-medium" />
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  if (type === "email_review") {
    return (
      <div className="space-y-1.5 text-xs bg-raised/70 border border-rule rounded-control p-2.5">
        {payload.balance_pt != null && (
          <div className="flex items-center justify-between">
            <span className="text-faint">{t.portfolioValue}</span>
            <MoneyValue pt={payload.balance_pt} className="text-ink font-medium" />
          </div>
        )}
        {Array.isArray(payload.trades) &&
          payload.trades.map((trItem, i) => (
            <div key={i} className="flex items-center justify-between gap-2 num">
              <span className="text-ink font-medium">
                {trItem.side?.toUpperCase()} {trItem.quantity} {trItem.ticker}
              </span>
              <span className="text-muted">{egpNumber((trItem.price_pt || 0) || (trItem.price || 0) * 100)}</span>
            </div>
          ))}
      </div>
    );
  }

  if (type === "sms_match") {
    return (
      <div className="grid grid-cols-2 gap-2 text-xs bg-raised/70 border border-rule rounded-control p-2.5">
        <div>
          <span className="text-faint block">{t.smsUi.loggedAmount}</span>
          <span className="text-ink font-medium">{tr(payload.target_note || "—")}</span>
          <MoneyValue pt={payload.target_amt_pt || 0} className="block text-muted" />
        </div>
        <div>
          <span className="text-faint block">{t.smsUi.smsAmount}</span>
          <span className="text-ink font-medium">{tr(payload.sms?.merchant || payload.sms?.note || "—")}</span>
          <MoneyValue pt={payload.sms_amt_pt || payload.sms?.amount_pt || 0} className="block text-brand font-medium" />
        </div>
      </div>
    );
  }

  if (type === "sms_reimburse") {
    return (
      <div className="grid grid-cols-2 gap-2 text-xs bg-raised/70 border border-rule rounded-control p-2.5">
        <div>
          <span className="text-faint block">{tr(payload.expense_note || t.kinds.free)}</span>
          <MoneyValue pt={payload.amount_pt || 0} className="text-ink font-medium" />
        </div>
        <div>
          <span className="text-faint block">{tr(payload.person || payload.transfer_note || t.kinds.income)}</span>
          <MoneyValue pt={payload.transfer_pt || payload.amount_pt || 0} className="text-positive font-medium" />
        </div>
      </div>
    );
  }

  if (type === "sms_confirm") {
    return (
      <div className="text-xs bg-raised/70 border border-rule rounded-control p-2.5 flex items-center justify-between gap-2">
        <span className="text-ink font-medium">{tr(payload.entry?.items?.[0]?.merchant || "—")}</span>
        <span className="num font-semibold text-brand" dir="ltr">
          {payload.amount} {payload.currency}
        </span>
      </div>
    );
  }

  return null;
}
