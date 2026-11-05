import { useEffect } from "react";
import NumberFlow from "@number-flow/react";
import { AnimatePresence, motion } from "motion/react";
import clsx from "clsx";
import { useLanguage } from "./i18n.jsx";
import { egp, egpNumber } from "./lib.js";

export function Panel({ children, className = "", noPad = false }) {
  return (
    <section
      className={clsx(
        "bg-surface border border-line rounded-lg",
        !noPad && "p-4 md:p-5",
        className
      )}
    >
      {children}
    </section>
  );
}

export function Section({ title, description, action, children, className = "", noPad = false }) {
  return (
    <Panel className={className} noPad={noPad}>
      {(title || action) && (
        <header
          className={clsx(
            "flex flex-wrap items-center justify-between gap-2",
            noPad ? "px-4 pt-4 pb-3 border-b border-line" : "mb-3.5 pb-2.5 border-b border-rule"
          )}
        >
          <div className="min-w-0">
            {title && <h2 className="text-[15px] font-semibold text-ink leading-snug">{title}</h2>}
            {description && <p className="text-xs text-muted mt-0.5 leading-relaxed">{description}</p>}
          </div>
          {action && <div className="flex items-center gap-2 shrink-0">{action}</div>}
        </header>
      )}
      {children}
    </Panel>
  );
}

export function KpiStrip({ items, className = "" }) {
  return (
    <div
      className={clsx(
        "bg-surface border border-line rounded-lg grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 divide-line",
        className
      )}
    >
      {items.map((item, idx) => (
        <div
          key={item.label || idx}
          className={clsx(
            "p-3.5 md:p-4 flex flex-col justify-between gap-1 min-w-0",
            idx > 0 && "lg:border-s lg:border-line"
          )}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-muted truncate">{item.label}</span>
            {item.badge}
          </div>
          <div className="text-lg md:text-xl font-semibold text-ink num truncate">{item.value}</div>
          {item.sub && <div className="text-xs text-faint truncate">{item.sub}</div>}
        </div>
      ))}
    </div>
  );
}

export function Money({ pt = 0, className = "", signed = false, animate = false, showCurrency = true }) {
  const { t } = useLanguage();
  const sign = signed && pt > 0 ? "+" : "";
  const val = egpNumber(pt);
  const hasCents = !Number.isInteger(Math.abs(pt) / 100);

  return (
    <span className={clsx("num inline-flex items-baseline gap-1", className)} dir="ltr">
      { animate ? (
        <span>
          {sign}
          <NumberFlow
            value={val}
            format={{
              minimumFractionDigits: hasCents ? 2 : 0,
              maximumFractionDigits: hasCents ? 2 : 0,
            }}
          />
        </span>
      ) : (
        <span>
          {sign}
          {egp(pt)}
        </span>
      )}
      {showCurrency && (
        <span className="font-normal text-muted" style={{ fontSize: "max(13px, 0.65em)" }}>
          {t.egp}
        </span>
      )}
    </span>
  );
}

export function Badge({ children, tone = "neutral", className = "" }) {
  const tones = {
    neutral: "bg-raised text-muted border border-line",
    brand: "bg-brand-soft text-brand-ink border border-brand/20",
    ok: "bg-brand-soft text-brand-ink border border-brand/20",
    wait: "bg-wait-soft text-wait border border-wait/25",
    stop: "bg-stop-soft text-stop border border-stop/25",
  };
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[13px] font-medium shrink-0 whitespace-nowrap leading-tight",
        tones[tone] || tones.neutral,
        className
      )}
    >
      {children}
    </span>
  );
}

export const CATEGORY_SEP = " › ";

// A category path «أكل › قهوة › بن»: the last part, with its parents muted before it. <bdi> keeps
// an English translation inside Arabic text (and the other way round) in its own direction.
export function CategoryPath({ path, className = "" }) {
  const { tr } = useLanguage();
  const parts = String(path || "").split(CATEGORY_SEP);
  const leaf = parts.pop();
  return (
    <bdi className={className} title={parts.length ? tr(path) : undefined}>
      {parts.map((part, i) => (
        <span key={i} className="text-faint">
          <bdi>{tr(part)}</bdi>
          {CATEGORY_SEP}
        </span>
      ))}
      <bdi>{tr(leaf)}</bdi>
    </bdi>
  );
}

export function inCategory(path, node) {
  return path === node || String(path || "").startsWith(node + CATEGORY_SEP);
}

export function Button({
  children,
  variant = "primary",
  size = "md",
  className = "",
  type = "button",
  ...props
}) {
  const variants = {
    primary: "bg-primary text-on-primary border border-primary hover:opacity-90",
    secondary: "bg-surface text-ink border border-control hover-surface",
    brand: "bg-brand text-white border border-brand hover:opacity-90",
    danger: "bg-stop-soft text-stop border border-stop/30 hover:opacity-90",
    ghost: "bg-transparent text-muted hover:text-ink hover-surface border border-transparent",
  };
  const sizes = {
    xs: "h-7 px-2.5 text-[13px] rounded",
    sm: "h-8 px-3 text-[13px] rounded",
    md: "h-9 px-3.5 text-[13px] rounded-md",
    lg: "h-10 px-4 text-sm rounded-md",
  };
  return (
    <button
      type={type}
      className={clsx(
        "pressable inline-flex items-center justify-center gap-1.5 font-medium disabled:opacity-45 disabled:pointer-events-none shrink-0 whitespace-nowrap",
        variants[variant] || variants.primary,
        sizes[size] || sizes.md,
        className
      )}
      {...props}
    >
      {children}
    </button>
  );
}

export function Field({ label, hint, children, className = "" }) {
  return (
    <label className={clsx("block space-y-1.5", className)}>
      {label && <span className="block text-xs font-medium text-muted">{label}</span>}
      {children}
      {hint && <span className="block text-xs text-faint">{hint}</span>}
    </label>
  );
}

export function Input({ className = "", numeric = false, ...props }) {
  return (
    <input
      className={clsx(
        "w-full h-9 md:h-9 px-3 rounded-md bg-raised border border-control text-ink text-[13px] placeholder:text-faint transition-colors focus:border-ink focus:bg-surface",
        numeric && "num",
        className
      )}
      {...props}
    />
  );
}

export function Select({ className = "", children, ...props }) {
  return (
    <select
      className={clsx(
        "w-full h-9 px-2.5 rounded-md bg-raised border border-control text-ink text-[13px] transition-colors focus:border-ink focus:bg-surface",
        className
      )}
      {...props}
    >
      {children}
    </select>
  );
}

export function EmptyState({ message, action, className = "" }) {
  return (
    <div
      className={clsx(
        "border border-dashed border-line rounded-md px-4 py-6 text-center flex flex-col items-center justify-center gap-2.5",
        className
      )}
    >
      <p className="text-xs text-muted max-w-[44ch]">{message}</p>
      {action}
    </div>
  );
}

export function Skeleton({ rows = 3, className = "" }) {
  return (
    <div className={clsx("space-y-2.5", className)} aria-busy="true">
      {Array.from({ length: rows }).map((_, idx) => (
        <div
          key={idx}
          className="h-10 rounded-md bg-raised border border-rule"
        />
      ))}
    </div>
  );
}

export function Sheet({ open, onClose, title, subtitle, children, maxWidth = "max-w-lg" }) {
  const { t } = useLanguage();

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => {
      if (e.key === "Escape") onClose?.();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50 flex items-end md:items-center justify-center p-0 md:p-4">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.16 }}
            className="fixed inset-0 bg-black/50"
            onClick={onClose}
          />
          <motion.div
            role="dialog"
            aria-modal="true"
            initial={{ opacity: 0, y: 28, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 20, scale: 0.98 }}
            transition={{ duration: 0.22, ease: [0.32, 0.72, 0, 1] }}
            className={clsx(
              "relative z-10 w-full bg-surface border-t md:border border-line rounded-t-xl md:rounded-lg max-h-[88dvh] flex flex-col overflow-hidden pb-safe",
              maxWidth
            )}
          >
            <div className="md:hidden w-9 h-1 rounded-full bg-control mx-auto mt-2.5 mb-1 shrink-0" />
            <header className="px-4 py-3 border-b border-line flex items-center justify-between gap-3 shrink-0">
              <div className="min-w-0">
                <h2 className="text-[15px] font-semibold text-ink truncate">{title}</h2>
                {subtitle && <p className="text-xs text-muted truncate">{subtitle}</p>}
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label={t.close}
                className="pressable w-8 h-8 rounded-md inline-flex items-center justify-center text-muted hover:text-ink hover-surface"
              >
                <Icon name="x" className="w-4 h-4" />
              </button>
            </header>
            <div className="p-4 md:p-5 overflow-y-auto flex-1">{children}</div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
}

export function Icon({ name, className = "w-4 h-4" }) {
  const paths = {
    chat: (
      <>
        <path d="M4.5 5.5h15v10h-9l-4 3.5v-3.5h-2z" />
        <path d="M8.5 9.5h7" />
        <path d="M8.5 12.5h4" />
      </>
    ),
    send: (
      <>
        <path d="M4 12h14" />
        <path d="m13 6 6 6-6 6" />
      </>
    ),
    check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
    home: (
      <>
        <path d="M3 10.5 12 3l9 7.5" />
        <path d="M5.5 9v10.5h13V9" />
      </>
    ),
    entries: (
      <>
        <path d="M4 6h16" />
        <path d="M4 12h16" />
        <path d="M4 18h10" />
      </>
    ),
    charts: (
      <>
        <path d="M4 19V5" />
        <path d="M4 19h16" />
        <path d="m7 14 4-4 3 3 5-6" />
      </>
    ),
    planner: (
      <>
        <circle cx="12" cy="12" r="8.5" />
        <circle cx="12" cy="12" r="4" />
        <path d="M12 3.5v2" />
      </>
    ),
    investments: (
      <>
        <path d="M3.5 16.5 9 11l3.5 3.5L20.5 6.5" />
        <path d="M15 6.5h5.5V12" />
      </>
    ),
    people: (
      <>
        <circle cx="9" cy="8" r="3" />
        <path d="M3.5 18.5c0-3 2.5-5 5.5-5s5.5 2 5.5 5" />
        <circle cx="16.5" cy="9.5" r="2.2" />
        <path d="M15.5 18.5c.3-2.1 1.8-3.7 4-4" />
      </>
    ),
    inbox: (
      <>
        <path d="M12 3v3" />
        <rect x="4" y="6" width="16" height="13" rx="2" />
        <path d="M8.5 11.5h.01" />
        <path d="M15.5 11.5h.01" />
        <path d="M9 15.5h6" />
      </>
    ),
    traces: (
      <>
        <path d="M5 5h6" />
        <path d="M8 5v14" />
        <path d="M8 12h5" />
        <path d="M8 19h8" />
        <circle cx="17" cy="12" r="2" />
      </>
    ),
    settings: (
      <>
        <path d="M4 7h10" />
        <path d="M18 7h2" />
        <circle cx="16" cy="7" r="2" />
        <path d="M4 17h4" />
        <path d="M12 17h8" />
        <circle cx="10" cy="17" r="2" />
      </>
    ),
    more: (
      <>
        <circle cx="5" cy="12" r="1.5" />
        <circle cx="12" cy="12" r="1.5" />
        <circle cx="19" cy="12" r="1.5" />
      </>
    ),
    mic: (
      <>
        <rect x="9" y="3" width="6" height="10" rx="3" />
        <path d="M5.5 10.5a6.5 6.5 0 0 0 13 0" />
        <path d="M12 17v3.5" />
      </>
    ),
    stop: <rect x="6.5" y="6.5" width="11" height="11" rx="1.5" />,
    camera: (
      <>
        <path d="M4 8.5h3l1.5-2h7l1.5 2h3v10H4z" />
        <circle cx="12" cy="13.5" r="3" />
      </>
    ),
    plus: (
      <>
        <path d="M12 5v14" />
        <path d="M5 12h14" />
      </>
    ),
    search: (
      <>
        <circle cx="10.5" cy="10.5" r="6" />
        <path d="m15 15 4.5 4.5" />
      </>
    ),
    import: (
      <>
        <path d="M12 15V4" />
        <path d="m7.5 8.5 4.5-4.5 4.5 4.5" />
        <path d="M4 19h16" />
      </>
    ),
    download: (
      <>
        <path d="M12 4v11" />
        <path d="m7.5 11 4.5 4.5 4.5-4.5" />
        <path d="M4 19h16" />
      </>
    ),
    check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
    x: (
      <>
        <path d="M6 6l12 12" />
        <path d="M18 6 6 18" />
      </>
    ),
    sparkles: (
      <>
        <path d="m12 3 1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8z" />
        <path d="M19 16v4" />
        <path d="M17 18h4" />
      </>
    ),
    sun: (
      <>
        <circle cx="12" cy="12" r="4" />
        <path d="M12 2.5v2" />
        <path d="M12 19.5v2" />
        <path d="m4.9 4.9 1.4 1.4" />
        <path d="m17.7 17.7 1.4 1.4" />
        <path d="M2.5 12h2" />
        <path d="M19.5 12h2" />
      </>
    ),
    moon: <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z" />,
    globe: (
      <>
        <circle cx="12" cy="12" r="8.5" />
        <path d="M3.6 12h16.8" />
        <path d="M12 3.5a13 13 0 0 1 0 17" />
        <path d="M12 3.5a13 13 0 0 0 0 17" />
      </>
    ),
    trash: (
      <>
        <path d="M4.5 6.5h15" />
        <path d="M9.5 6.5V4.5h5v2" />
        <path d="M6.5 6.5 7.3 19.5h9.4l.8-13" />
      </>
    ),
    edit: <path d="M4 20h4L18.5 9.5a2.1 2.1 0 0 0-3-3L5 17v3Z" />,
    command: (
      <>
        <path d="M18 3a3 3 0 0 0-3 3v12a3 3 0 0 0 3 3 3 3 0 0 0 3-3 3 3 0 0 0-3-3H6a3 3 0 0 0-3 3 3 3 0 0 0 3 3 3 3 0 0 0 3-3V6a3 3 0 0 0-3-3 3 3 0 0 0-3 3 3 3 0 0 0 3 3h12a3 3 0 0 0 3-3 3 3 0 0 0-3-3z" />
      </>
    ),
    studio: (
      <>
        <path d="M12 2.5a9.5 9.5 0 1 0 0 19c1.4 0 2.5-1.1 2.5-2.5 0-.6-.2-1.2-.6-1.6-.4-.4-.6-.9-.6-1.4 0-1.4 1.1-2.5 2.5-2.5h1.7a4 4 0 0 0 4-4c0-4.1-4.3-7-9.5-7Z" />
        <circle cx="7.5" cy="10.5" r="1" />
        <circle cx="10.5" cy="7.5" r="1" />
        <circle cx="14.5" cy="7.5" r="1" />
      </>
    ),
  };

  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.65"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      {paths[name] || paths.home}
    </svg>
  );
}
