import clsx from "clsx";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useLanguage } from "../i18n/index.jsx";
import { IconClose } from "./Icons.jsx";
import { egpNumber, formatNumber } from "./money.js";
import { Badge, MoneyValue } from "./Primitives.jsx";

const FOCUSABLE_SELECTOR =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function HelpPopover({ open: controlledOpen, onToggle, title, body, align = "start" }) {
  const [innerOpen, setInnerOpen] = useState(false);
  const rootRef = useRef(null);
  const isControlled = controlledOpen !== undefined && typeof onToggle === "function";
  const open = isControlled ? controlledOpen : innerOpen;
  const close = () => {
    if (isControlled) onToggle();
    else setInnerOpen(false);
  };

  useEffect(() => {
    if (!open || !body) return;
    const onPointerDown = (e) => {
      if (rootRef.current && !rootRef.current.contains(e.target)) close();
    };
    const onKeyDown = (e) => {
      if (e.key === "Escape") close();
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  });

  if (!body) return null;
  const toggle = isControlled ? onToggle : () => setInnerOpen((v) => !v);
  const posClass = align === "end" ? "end-0" : "start-0";
  return (
    <span ref={rootRef} className="relative inline-flex items-center shrink-0">
      <button
        type="button"
        onClick={toggle}
        aria-label={title}
        aria-expanded={open}
        className="relative w-5 h-5 rounded-full border border-border bg-raised text-[11px] font-semibold text-muted hover:text-ink inline-flex items-center justify-center pressable cursor-pointer after:content-[''] after:absolute after:-inset-2.5"
      >
        i
      </button>
      {open && (
        <div
          role="dialog"
          className={clsx(
            "absolute top-7 z-30 w-64 sm:w-72 rounded-control border border-border bg-surface p-2.5 text-xs text-ink font-normal leading-relaxed whitespace-normal text-start",
            posClass,
          )}
          style={{ boxShadow: "var(--shadow-float)" }}
        >
          {body}
        </div>
      )}
    </span>
  );
}

export function Sheet({
  open,
  onClose,
  title,
  subtitle,
  footer,
  children,
  size = "md",
  variant = "modal",
}) {
  const { t } = useLanguage();
  const dialogRef = useRef(null);
  const prevFocusRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    prevFocusRef.current = document.activeElement;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const panel = dialogRef.current;
    const initialFocusable = panel?.querySelector(FOCUSABLE_SELECTOR);
    if (initialFocusable) initialFocusable.focus();
    else panel?.focus();

    const onKey = (e) => {
      if (e.key === "Escape") {
        onClose?.();
        return;
      }
      if (e.key !== "Tab" || !dialogRef.current) return;
      const focusables = Array.from(dialogRef.current.querySelectorAll(FOCUSABLE_SELECTOR));
      if (!focusables.length) {
        e.preventDefault();
        return;
      }
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (
        e.shiftKey &&
        (document.activeElement === first || !dialogRef.current.contains(document.activeElement))
      ) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
      const prev = prevFocusRef.current;
      if (prev && typeof prev.focus === "function") prev.focus();
    };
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

  const sheetNode = (
    <div
      className={clsx(
        "fixed inset-0 z-50 mt-0 flex bg-black/55",
        isDrawer
          ? "items-end sm:items-stretch sm:justify-end p-0"
          : "items-end sm:items-center justify-center p-0 sm:p-4",
      )}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose?.();
      }}
      role="dialog"
      aria-modal="true"
    >
      <div
        ref={dialogRef}
        tabIndex={-1}
        className={clsx(
          "w-full bg-surface border border-border flex flex-col sheet-enter focus:outline-none",
          isDrawer
            ? "rounded-t-[14px] sm:rounded-none sm:border-s sm:border-t-0 sm:border-b-0 sm:border-e-0 max-h-[92dvh] sm:max-h-full sm:h-full"
            : "rounded-t-[14px] sm:rounded-panel max-h-[90dvh]",
          widthClass,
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
            aria-label={t.close || "Close"}
            className="w-8 h-8 inline-flex items-center justify-center rounded-control text-muted hover:text-ink hover:bg-raised pressable shrink-0"
          >
            <IconClose />
          </button>
        </div>
        <div className="p-5 overflow-y-auto scroll-contain min-h-0 flex-1">{children}</div>
        {footer && (
          <div
            className={clsx(
              "px-5 py-3.5 border-t border-border bg-ground/60 pb-safe shrink-0",
              !isDrawer && "rounded-b-panel",
            )}
          >
            {footer}
          </div>
        )}
      </div>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(sheetNode, document.body) : sheetNode;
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
              <span className="text-muted">
                {egpNumber(trItem.price_pt || 0 || (trItem.price || 0) * 100)}
              </span>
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
          <span className="text-ink font-medium">
            {tr(payload.sms?.merchant || payload.sms?.note || "—")}
          </span>
          <MoneyValue
            pt={payload.sms_amt_pt || payload.sms?.amount_pt || 0}
            className="block text-brand font-medium"
          />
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
          <span className="text-faint block">
            {tr(payload.person || payload.transfer_note || t.kinds.income)}
          </span>
          <MoneyValue
            pt={payload.transfer_pt || payload.amount_pt || 0}
            className="text-positive font-medium"
          />
        </div>
      </div>
    );
  }

  if (type === "sms_confirm") {
    return (
      <div className="text-xs bg-raised/70 border border-rule rounded-control p-2.5 flex items-center justify-between gap-2">
        <span className="text-ink font-medium">
          {tr(payload.entry?.items?.[0]?.merchant || "—")}
        </span>
        <span className="num font-semibold text-brand" dir="ltr">
          {payload.amount} {payload.currency}
        </span>
      </div>
    );
  }

  if (type === "friend_split") {
    const payer = payload.from_handle ? `@${payload.from_handle}` : payload.from_name || "—";
    return (
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs bg-raised/70 border border-rule rounded-control p-2.5">
        <div>
          <span className="text-faint block">{t.friendsUi.paidByLabel}</span>
          <span className="text-ink font-medium">
            {payload.from_name ? `${payload.from_name} (${payer})` : payer}
          </span>
          {payload.date && (
            <span className="block text-faint num mt-0.5" dir="ltr">
              {payload.date}
            </span>
          )}
        </div>
        <div>
          <span className="text-faint block">{t.friendsUi.totalBill}</span>
          <MoneyValue pt={payload.total_pt || 0} className="text-ink font-medium" />
        </div>
        <div>
          <span className="text-faint block">{t.friendsUi.yourShare}</span>
          <MoneyValue pt={payload.share_pt || 0} className="text-brand font-semibold" />
        </div>
      </div>
    );
  }

  if (type === "friend_request") {
    return (
      <div className="text-xs bg-raised/70 border border-rule rounded-control p-2.5 flex flex-wrap items-center justify-between gap-2">
        <span className="text-ink font-medium">{payload.from_display_name || "—"}</span>
        {payload.from_handle && (
          <Badge tone="brand">
            <span dir="ltr">@{payload.from_handle}</span>
          </Badge>
        )}
      </div>
    );
  }

  return null;
}
