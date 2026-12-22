import { lazy, Suspense, useState } from "react";
import { useLanguage } from "@/i18n";
import type { Dict, Entry } from "@/types/domain";
import { IconCheck, IconClose, IconTrash } from "@/ui/Icons";
import { egp } from "@/ui/money";
import { Button, Input, Panel } from "@/ui/ui";
import { entryCategorySlices, type ReceiptRecord } from "./entryCategories";
import type { ReceiptPayload } from "./receiptDraft";

const InlineSplitEditor = lazy(() =>
  import("./InlineSplitEditor").then((m) => ({ default: m.InlineSplitEditor })),
);

export interface BulkActionBarProps {
  selectedCount: number;
  categories?: string[];
  onBulkCategorize?: (category: string) => void;
  onBulkAiCategorize?: () => void;
  onBulkDelete?: () => void;
  onClearSelection?: () => void;
  busy?: boolean;
}

export function BulkActionBar({
  selectedCount,
  categories = [],
  onBulkCategorize,
  onBulkAiCategorize,
  onBulkDelete,
  onClearSelection,
  busy = false,
}: BulkActionBarProps) {
  const { t, tr } = useLanguage();
  const [cat, setCat] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);

  if (!selectedCount) return null;

  return (
    <Panel padding="p-3" className="sticky top-2 z-20 border-brand/40 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-ink">
            {t.entriesUi.selectedCount(selectedCount)}
          </span>
          <button
            type="button"
            onClick={onClearSelection}
            className="text-xs text-muted hover:text-ink underline-offset-2 hover:underline"
          >
            {t.entriesUi.cancelSelect}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5">
            <Input
              compact
              list="falousi-bulk-categories"
              value={cat}
              onChange={(e) => setCat(e.target.value)}
              placeholder={t.category}
              className="w-40 sm:w-48"
            />
            <datalist id="falousi-bulk-categories">
              {categories.map((c) => (
                <option key={c} value={c}>
                  {tr(c)}
                </option>
              ))}
            </datalist>
            <Button
              size="sm"
              variant="secondary"
              disabled={busy || !cat.trim()}
              onClick={() => {
                if (cat.trim()) onBulkCategorize?.(cat.trim());
              }}
            >
              {t.entriesUi.setCategory}
            </Button>
          </div>

          <Button
            size="sm"
            variant="secondary"
            disabled={busy}
            onClick={() => onBulkAiCategorize?.()}
          >
            {t.entriesUi.aiCategorize}
          </Button>

          <Button
            size="sm"
            variant={confirmDelete ? "danger" : "ghost"}
            disabled={busy}
            onClick={() => {
              if (!confirmDelete) {
                setConfirmDelete(true);
                return;
              }
              setConfirmDelete(false);
              onBulkDelete?.();
            }}
          >
            <IconTrash className="w-4 h-4" />
            <span>{confirmDelete ? t.confirmDelete : t.entriesUi.deleteSelected}</span>
          </Button>
        </div>
      </div>
    </Panel>
  );
}

export interface InlineCategoryPopoverProps {
  entry: Entry;
  categories?: string[];
  tr: (v: unknown) => string;
  t: Dict;
  onPick?: (cat: string) => void | Promise<void>;
  onSaveSplit?: (fallbackCategory: string, receipt: ReceiptPayload) => void | Promise<void>;
  onSuggest?: () => string | Promise<string>;
  onClose?: () => void;
}

export function InlineCategoryPopover({
  entry,
  categories = [],
  tr,
  t,
  onPick,
  onSaveSplit,
  onSuggest,
  onClose,
}: InlineCategoryPopoverProps) {
  const [mode, setMode] = useState<"single" | "split">(() =>
    entryCategorySlices(entry).hasSplit ? "split" : "single",
  );
  const [val, setVal] = useState(entry?.category || "");
  const [busy, setBusy] = useState(false);

  async function apply(nextCat: string) {
    setBusy(true);
    try {
      await onPick?.(nextCat);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="mt-2 rounded-control border border-border bg-ground/80 p-2.5 space-y-2"
      onClick={(ev) => ev.stopPropagation()}
      onKeyDown={(ev) => ev.stopPropagation()}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="inline-flex rounded-control border border-border bg-surface p-0.5 text-xs">
          <button
            type="button"
            onClick={() => setMode("single")}
            className={`px-2 py-0.5 rounded-[4px] ${mode === "single" ? "bg-raised text-ink font-medium" : "text-muted hover:text-ink"}`}
          >
            {t.entriesUi.singleBtn}
          </button>
          <button
            type="button"
            onClick={() => setMode("split")}
            className={`px-2 py-0.5 rounded-[4px] ${mode === "split" ? "bg-raised text-ink font-medium" : "text-muted hover:text-ink"}`}
          >
            {t.entriesUi.splitBtn}
          </button>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label={t.cancel}
          className="h-6 w-6 inline-flex items-center justify-center rounded-control text-faint hover:text-ink"
        >
          <IconClose className="w-3.5 h-3.5" />
        </button>
      </div>

      {mode === "split" ? (
        <Suspense fallback={null}>
          <InlineSplitEditor
            entry={entry}
            categories={categories}
            tr={tr}
            t={t}
            onSaveSplit={onSaveSplit}
            onClose={onClose}
          />
        </Suspense>
      ) : (
        <>
          <div className="flex items-center gap-1.5">
            <Input
              compact
              autoFocus
              list={`falousi-inline-cats-${entry.id}`}
              value={val}
              onChange={(e) => setVal(e.target.value)}
              placeholder={t.category}
              className="flex-1"
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  apply(val.trim());
                } else if (e.key === "Escape") {
                  e.preventDefault();
                  onClose?.();
                }
              }}
            />
            <datalist id={`falousi-inline-cats-${entry.id}`}>
              {categories.map((c) => (
                <option key={c} value={c} />
              ))}
            </datalist>
            <Button size="xs" variant="primary" disabled={busy} onClick={() => apply(val.trim())}>
              <IconCheck className="w-3.5 h-3.5" />
              <span>{t.entriesUi.apply}</span>
            </Button>
            <Button
              size="xs"
              variant="secondary"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  const suggested = await onSuggest?.();
                  if (suggested) setVal(suggested);
                } finally {
                  setBusy(false);
                }
              }}
            >
              {busy ? "…" : t.categorizeBtn}
            </Button>
          </div>
          {categories.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {categories.slice(0, 6).map((c) => (
                <button
                  key={c}
                  type="button"
                  disabled={busy}
                  onClick={() => apply(c)}
                  className="px-2 py-0.5 rounded-full text-xs border border-border bg-surface hover:border-brand hover:text-brand text-muted transition-colors"
                >
                  {tr(c)}
                </button>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}

export interface InlineReceiptPreviewProps {
  receipt?: ReceiptRecord | null;
  tr: (v: unknown) => string;
  t: Dict;
}

export function InlineReceiptPreview({ receipt, tr, t }: InlineReceiptPreviewProps) {
  const lines = receipt?.lines || [];
  if (!receipt || lines.length === 0) return null;

  const extras: Array<[string, number]> = (
    [
      [t.receiptUi.vat, Number(receipt.vat_pt) || 0],
      [t.receiptUi.service, Number(receipt.service_pt) || 0],
      [t.receiptUi.delivery, Number(receipt.delivery_pt) || 0],
      [t.receiptUi.discount, -(Number(receipt.discount_pt) || 0)],
    ] as Array<[string, number]>
  ).filter(([, pt]) => pt !== 0);

  return (
    <div
      className="mt-2 rounded-control border border-rule bg-ground/60 px-3 py-2 space-y-1 text-xs"
      onClick={(ev) => ev.stopPropagation()}
      onKeyDown={(ev) => ev.stopPropagation()}
    >
      {lines.map((ln, idx) => {
        const lineName = tr(ln.name || ln.original || "");
        const qty = Number(ln.qty) > 0 ? Number(ln.qty) : 1;
        const linePt =
          ln.pt != null
            ? Number(ln.pt)
            : ln.unit_pt != null
              ? Math.round(Number(ln.unit_pt) * qty)
              : null;
        return (
          <div key={ln.id || idx} className="flex items-center justify-between gap-2 text-muted">
            <div className="flex items-center gap-1.5 min-w-0">
              <span className="text-ink truncate">{lineName || "—"}</span>
              {qty !== 1 && (
                <span className="text-xs text-faint num" dir="ltr">
                  ×{qty}
                </span>
              )}
              {ln.category && (
                <span className="text-xs text-faint truncate">· {tr(ln.category)}</span>
              )}
            </div>
            <span className="num text-ink shrink-0" dir="ltr">
              {linePt != null ? `${egp(linePt)} ${t.egp}` : t.receiptUi.noPrice}
            </span>
          </div>
        );
      })}
      {extras.map(([label, pt]) => (
        <div
          key={label}
          className="flex items-center justify-between gap-2 text-xs text-faint pt-0.5 border-t border-rule/60"
        >
          <span>{label}</span>
          <span className="num" dir="ltr">
            {pt < 0 ? `-${egp(Math.abs(pt))}` : egp(pt)} {t.egp}
          </span>
        </div>
      ))}
    </div>
  );
}
