import type { ReactNode } from "react";
import {
  Dialog,
  DialogCloseButton,
  DialogContent,
  DialogDescription,
  DialogTitle,
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui";
import { useLanguage } from "@/i18n/index.jsx";
import { cn } from "@/lib/utils";
import type { Proposal } from "@/types/domain";
import { egpNumber, formatNumber } from "./money";
import { Badge, MoneyValue } from "./Primitives";

export interface HelpPopoverProps {
  open?: boolean;
  onToggle?: () => void;
  title?: string;
  body?: ReactNode;
  align?: "start" | "center" | "end";
}

/**
 * Floating-UI backed accessible help popover built on @base-ui/react/popover.
 * Auto-flips/shifts inside viewport in both RTL & LTR and closes on Escape / outside click.
 */
export function HelpPopover({
  open: controlledOpen,
  onToggle,
  title,
  body,
  align = "start",
}: HelpPopoverProps) {
  if (!body) return null;
  const isControlled = controlledOpen !== undefined && typeof onToggle === "function";

  return (
    <Popover
      open={isControlled ? controlledOpen : undefined}
      onOpenChange={
        isControlled
          ? (nextOpen) => {
              if (nextOpen !== controlledOpen) onToggle();
            }
          : undefined
      }
    >
      <PopoverTrigger
        aria-label={title}
        className="relative w-5 h-5 rounded-full border border-border bg-raised text-xs font-semibold text-muted hover:text-ink inline-flex items-center justify-center pressable cursor-pointer shrink-0 after:content-[''] after:absolute after:-inset-2.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/40"
      >
        i
      </PopoverTrigger>
      <PopoverContent align={align} className="whitespace-normal text-start font-normal">
        {body}
      </PopoverContent>
    </Popover>
  );
}

export interface SheetProps {
  open: boolean;
  onClose?: () => void;
  title?: ReactNode;
  subtitle?: ReactNode;
  footer?: ReactNode;
  children?: ReactNode;
  size?: "sm" | "md" | "lg";
  variant?: "modal" | "drawer";
}

/**
 * Accessible Sheet / Drawer built on @base-ui/react/dialog.
 * Portals to document.body, locks scroll, traps/restores focus, closes on Escape & backdrop.
 */
export function Sheet({
  open,
  onClose,
  title,
  subtitle,
  footer,
  children,
  size = "md",
  variant = "modal",
}: SheetProps) {
  const { t } = useLanguage();
  const isDrawer = variant === "drawer";

  return (
    <Dialog
      open={open}
      onOpenChange={(nextOpen) => {
        if (!nextOpen) onClose?.();
      }}
    >
      <DialogContent variant={variant} size={size}>
        <div className="flex items-start justify-between gap-3 px-5 py-4 border-b border-border shrink-0">
          <div className="min-w-0">
            <DialogTitle>{title}</DialogTitle>
            {subtitle && <DialogDescription>{subtitle}</DialogDescription>}
          </div>
          <DialogCloseButton label={t.close || "Close"} />
        </div>
        <div className="p-5 overflow-y-auto scroll-contain min-h-0 flex-1">{children}</div>
        {footer && (
          <div
            className={cn(
              "px-5 py-3.5 border-t border-border bg-ground/60 pb-safe shrink-0",
              !isDrawer && "rounded-b-panel",
            )}
          >
            {footer}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

/**
 * Renders structured backend proposals (falousi/proposals.py) as transparent, scannable fields
 * before the owner clicks Approve or Reject.
 */
export function ProposalDetails({ proposal }: { proposal?: Proposal | null }) {
  const { t, tr } = useLanguage();
  if (!proposal) return null;
  const { type } = proposal;
  // biome-ignore lint/suspicious/noExplicitAny: heterogeneous proposal payload union
  const payload = (proposal.payload || {}) as Record<string, any>;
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
            {payload.goals.map((g: { id: string; name: string; pt: number }) => (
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
          payload.trades.map(
            (
              trItem: {
                side?: string;
                quantity?: number;
                ticker?: string;
                price_pt?: number;
                price?: number;
              },
              i: number,
            ) => (
              <div key={i} className="flex items-center justify-between gap-2 num">
                <span className="text-ink font-medium">
                  {trItem.side?.toUpperCase()} {trItem.quantity} {trItem.ticker}
                </span>
                <span className="text-muted">
                  {egpNumber(trItem.price_pt || 0 || (trItem.price || 0) * 100)}
                </span>
              </div>
            ),
          )}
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
