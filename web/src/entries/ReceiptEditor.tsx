import { useMemo, useState } from "react";
import { useLanguage } from "@/i18n";
import type { Entry } from "@/types/domain";
import { IconPlus, IconTrash } from "@/ui/Icons";
import { egp } from "@/ui/money";
import { Button, Field, Input } from "@/ui/ui";
import {
  computeReceiptTotalPt,
  parseUnitPt,
  type ReceiptDraft,
  type ReceiptLineDraft,
  receiptHasPricedOrFees,
} from "./receiptDraft";

export interface ReceiptEditorProps {
  entry?: Entry | null;
  value?: ReceiptDraft | null;
  onChange?: (next: ReceiptDraft) => void;
  entryAmountPt?: number;
  entryCategory?: string;
  catBusy?: boolean;
  onCategorizeLines?: () => void;
  onSyncAmount?: (pt: number) => void;
  categories?: string[];
}

export function ReceiptEditor({
  entry,
  value,
  onChange,
  entryAmountPt = 0,
  entryCategory = "",
  catBusy = false,
  onCategorizeLines,
  onSyncAmount,
  categories = [],
}: ReceiptEditorProps) {
  const { t } = useLanguage();
  const draft = useMemo<ReceiptDraft>(
    () =>
      value || {
        storeType: "",
        payment: "",
        vat: "",
        service: "",
        delivery: "",
        discount: "",
        statedTotalPt: null,
        lines: [],
      },
    [value],
  );

  const hasExtras = Boolean(
    draft.storeType ||
      draft.payment ||
      draft.vat ||
      draft.service ||
      draft.delivery ||
      draft.discount,
  );
  const [extrasOpen, setExtrasOpen] = useState(hasExtras);
  const [qtyOpen, setQtyOpen] = useState<Record<string | number, boolean>>({});

  const computedTotalPt = useMemo(() => computeReceiptTotalPt(draft), [draft]);
  const hasPriced = useMemo(() => receiptHasPricedOrFees(draft), [draft]);

  const isSms = entry?.source === "sms";
  const isScreenshot = entry?.source === "screenshot";
  const bankTotalPt = isSms ? (entry?.amount_pt ?? null) : null;
  const mismatch =
    !isSms &&
    hasPriced &&
    draft.statedTotalPt != null &&
    (isScreenshot
      ? computedTotalPt !== draft.statedTotalPt
      : computedTotalPt > draft.statedTotalPt);
  const bankMismatch = isSms && bankTotalPt != null && hasPriced && computedTotalPt > bankTotalPt;
  const exceedsEntry = entryAmountPt > 0 && hasPriced && computedTotalPt > entryAmountPt;
  const remainderPt =
    entryAmountPt > 0 && hasPriced && computedTotalPt < entryAmountPt
      ? entryAmountPt - computedTotalPt
      : 0;
  const amountMismatch =
    hasPriced &&
    computedTotalPt > 0 &&
    (isScreenshot ? computedTotalPt !== entryAmountPt : computedTotalPt > entryAmountPt);

  function patchDraft(patch: Partial<ReceiptDraft>) {
    onChange?.({ ...draft, ...patch });
  }

  function updateLine(idx: number, patch: Partial<ReceiptLineDraft>) {
    const next = (draft.lines || []).map((line, i) => (i === idx ? { ...line, ...patch } : line));
    patchDraft({ lines: next });
  }

  function updateLineAmount(idx: number, rawVal: string) {
    const line = (draft.lines || [])[idx];
    const amtPt = parseUnitPt(rawVal);
    const qty = Math.max(0.01, Number(line?.qty) || 1);
    const unitInput = amtPt == null ? "" : String(Math.round(amtPt / qty) / 100);
    updateLine(idx, { amountInput: rawVal, unitInput });
  }

  function updateLineQtyOrUnit(idx: number, patch: Partial<ReceiptLineDraft>) {
    const cur = (draft.lines || [])[idx] || {
      id: "",
      name: "",
      original: "",
      item_key: "",
      qty: "1",
      unitInput: "",
      category: "",
      category_id: "",
    };
    const merged = { ...cur, ...patch };
    const unitPt = parseUnitPt(merged.unitInput);
    const qty = Math.max(0, Number(merged.qty) || 0);
    const amountInput = unitPt != null && qty > 0 ? String(Math.round(unitPt * qty) / 100) : "";
    updateLine(idx, { ...patch, amountInput });
  }

  function stepQty(idx: number, delta: number) {
    const curLine = (draft.lines || [])[idx];
    const cur = Number(curLine?.qty) || 1;
    const updated = Math.max(1, Math.round((cur + delta) * 100) / 100);
    updateLineQtyOrUnit(idx, { qty: String(updated) });
  }

  function addLine() {
    const next: ReceiptLineDraft[] = [
      ...(draft.lines || []),
      {
        id: `l${(draft.lines || []).length + 1}`,
        name: "",
        original: "",
        item_key: "",
        qty: "1",
        unitInput: "",
        amountInput: "",
        category: "",
        category_id: "",
      },
    ];
    patchDraft({ lines: next });
  }

  function removeLine(idx: number) {
    patchDraft({ lines: (draft.lines || []).filter((_, i) => i !== idx) });
  }

  const lines = draft.lines || [];

  return (
    <div className="space-y-3 text-xs">
      <datalist id="falousi-receipt-categories">
        {categories.map((c) => (
          <option key={c} value={c} />
        ))}
      </datalist>

      {lines.length === 0 ? (
        <div className="text-xs text-faint py-2">{t.receiptUi.noLines}</div>
      ) : (
        <div className="space-y-2.5">
          {lines.map((line, idx) => {
            const unitPt = parseUnitPt(line.unitInput);
            const qty = Math.max(0, Number(line.qty) || 0);
            const computedLine = unitPt != null && qty > 0 ? Math.round(unitPt * qty) : null;
            const amtVal =
              line.amountInput !== undefined
                ? line.amountInput
                : computedLine != null
                  ? String(computedLine / 100)
                  : "";
            const lineKey = line.id || idx;
            const showQtyRow = qty !== 1 || Boolean(qtyOpen[lineKey]);
            return (
              <div
                key={lineKey}
                className="rounded-panel border border-border bg-ground/60 p-3 space-y-2"
              >
                <div className="flex flex-wrap sm:flex-nowrap items-start gap-2">
                  <div className="flex-1 min-w-[140px] space-y-1">
                    <Input
                      compact
                      data-receipt-line-name={idx === 0 ? "first" : undefined}
                      value={line.name}
                      onChange={(e) => updateLine(idx, { name: e.target.value })}
                      placeholder={t.receiptUi.lineName}
                    />
                    {line.original && line.original !== line.name && (
                      <div className="text-xs text-faint truncate px-1">{line.original}</div>
                    )}
                  </div>
                  <div className="w-full sm:w-36 shrink-0">
                    <Input
                      compact
                      list="falousi-receipt-categories"
                      value={line.category}
                      onChange={(e) =>
                        updateLine(idx, { category: e.target.value, category_id: "" })
                      }
                      placeholder={t.category}
                    />
                  </div>
                  <div className="w-24 shrink-0">
                    <Input
                      compact
                      type="number"
                      step="0.01"
                      min="0"
                      value={amtVal}
                      onChange={(e) => updateLineAmount(idx, e.target.value)}
                      placeholder={t.receiptUi.lineAmount}
                      className="num"
                      dir="ltr"
                    />
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      setQtyOpen((prev) => ({
                        ...prev,
                        [lineKey]: !prev[lineKey],
                      }))
                    }
                    className="h-9 px-2 rounded-control border border-border bg-surface text-xs text-muted hover:text-ink shrink-0"
                    title={t.receiptUi.qtyUnitToggle}
                  >
                    ×{qty || 1}
                  </button>
                  <button
                    type="button"
                    onClick={() => removeLine(idx)}
                    aria-label={t.delete}
                    className="h-9 w-9 inline-flex items-center justify-center rounded-control text-faint hover:text-negative hover:bg-raised shrink-0"
                  >
                    <IconTrash className="w-4 h-4" />
                  </button>
                </div>

                {showQtyRow && (
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-rule/50">
                    <div className="flex items-center gap-1" dir="ltr">
                      <button
                        type="button"
                        onClick={() => stepQty(idx, -1)}
                        className="h-8 w-8 rounded-control border border-border bg-surface text-sm font-medium hover:bg-raised"
                        aria-label="decrease qty"
                      >
                        −
                      </button>
                      <Input
                        compact
                        type="number"
                        step="any"
                        min="0.01"
                        value={line.qty}
                        onChange={(e) => updateLineQtyOrUnit(idx, { qty: e.target.value })}
                        className="num text-center w-16"
                      />
                      <button
                        type="button"
                        onClick={() => stepQty(idx, 1)}
                        className="h-8 w-8 rounded-control border border-border bg-surface text-sm font-medium hover:bg-raised"
                        aria-label="increase qty"
                      >
                        +
                      </button>
                    </div>

                    <div className="flex items-center gap-2.5 flex-1 justify-end min-w-[170px]">
                      <Input
                        compact
                        type="number"
                        step="0.01"
                        min="0"
                        value={line.unitInput}
                        onChange={(e) => updateLineQtyOrUnit(idx, { unitInput: e.target.value })}
                        placeholder={t.receiptUi.unitPrice}
                        className="num w-28"
                        dir="ltr"
                      />
                      <span
                        className="num text-xs min-w-[72px] text-end text-ink font-medium"
                        dir="ltr"
                      >
                        {computedLine != null
                          ? `${egp(computedLine)} ${t.egp}`
                          : t.receiptUi.noPrice}
                      </span>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" size="xs" variant="secondary" onClick={addLine}>
            <IconPlus className="w-3.5 h-3.5" />
            <span>{t.receiptUi.addLine}</span>
          </Button>
          {lines.length > 0 && onCategorizeLines && (
            <Button
              type="button"
              size="xs"
              variant="secondary"
              disabled={catBusy}
              onClick={onCategorizeLines}
            >
              {catBusy ? "…" : t.receiptUi.categorizeLines}
            </Button>
          )}
        </div>

        <button
          type="button"
          onClick={() => setExtrasOpen((v) => !v)}
          className="text-xs text-muted hover:text-ink underline-offset-2 hover:underline"
        >
          {t.receiptUi.extraDetails}
        </button>
      </div>

      {extrasOpen && (
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 pt-2 border-t border-rule">
          <Field label={t.receiptUi.storeType}>
            <Input
              compact
              value={draft.storeType}
              onChange={(e) => patchDraft({ storeType: e.target.value })}
            />
          </Field>
          <Field label={t.receiptUi.payment}>
            <Input
              compact
              value={draft.payment}
              onChange={(e) => patchDraft({ payment: e.target.value })}
            />
          </Field>
          <Field label={t.receiptUi.vat}>
            <Input
              compact
              type="number"
              step="0.01"
              min="0"
              value={draft.vat}
              onChange={(e) => patchDraft({ vat: e.target.value })}
              className="num"
              dir="ltr"
            />
          </Field>
          <Field label={t.receiptUi.service}>
            <Input
              compact
              type="number"
              step="0.01"
              min="0"
              value={draft.service}
              onChange={(e) => patchDraft({ service: e.target.value })}
              className="num"
              dir="ltr"
            />
          </Field>
          <Field label={t.receiptUi.delivery}>
            <Input
              compact
              type="number"
              step="0.01"
              min="0"
              value={draft.delivery}
              onChange={(e) => patchDraft({ delivery: e.target.value })}
              className="num"
              dir="ltr"
            />
          </Field>
          <Field label={t.receiptUi.discount}>
            <Input
              compact
              type="number"
              step="0.01"
              min="0"
              value={draft.discount}
              onChange={(e) => patchDraft({ discount: e.target.value })}
              className="num"
              dir="ltr"
            />
          </Field>
        </div>
      )}

      {hasPriced && (
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2.5 border-t border-rule">
          <span className="text-muted font-medium">{t.receiptUi.totalFromLines}</span>
          <div className="flex flex-wrap items-center gap-2">
            {bankMismatch ? (
              <span className="text-warning font-medium">
                {t.receiptUi.bankMismatch(egp(computedTotalPt), egp(bankTotalPt))}
              </span>
            ) : mismatch ? (
              <span className="text-warning font-medium">
                {t.receiptUi.receiptSaid(egp(draft.statedTotalPt ?? 0))}
              </span>
            ) : exceedsEntry ? (
              <span className="text-negative font-medium">
                {t.receiptUi.exceedsTotal(egp(computedTotalPt - entryAmountPt))}
              </span>
            ) : (
              remainderPt > 0 && (
                <span className="text-muted">
                  {t.receiptUi.remainderTo(`${egp(remainderPt)} ${t.egp}`)}{" "}
                  <span className="text-ink font-medium">{entryCategory || t.uncategorized}</span>
                </span>
              )
            )}
            <span className="num font-semibold text-ink" dir="ltr">
              {egp(computedTotalPt)} {t.egp}
            </span>
            {amountMismatch && onSyncAmount && (
              <Button
                type="button"
                size="xs"
                variant="secondary"
                onClick={() => onSyncAmount(computedTotalPt)}
              >
                {t.receiptUi.syncAmount}
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
