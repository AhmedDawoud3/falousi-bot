import { useMemo, useState } from "react";
import { useLanguage } from "../i18n/index.jsx";
import { IconPlus, IconTrash } from "../ui/Icons.jsx";
import { egp } from "../ui/money.js";
import { Button, Field, Input } from "../ui/ui.jsx";
import { computeReceiptTotalPt, parseUnitPt, receiptHasPricedOrFees } from "./receiptDraft.js";

export function ReceiptEditor({
  entry,
  value,
  onChange,
  entryAmountPt = 0,
  onSyncAmount,
  categories = [],
}) {
  const { t } = useLanguage();
  const draft = useMemo(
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

  const computedTotalPt = useMemo(() => computeReceiptTotalPt(draft), [draft]);
  const hasPriced = useMemo(() => receiptHasPricedOrFees(draft), [draft]);

  const isSms = entry?.source === "sms";
  const bankTotalPt = isSms ? entry.amount_pt : null;
  const mismatch =
    !isSms && hasPriced && draft.statedTotalPt != null && computedTotalPt !== draft.statedTotalPt;
  const bankMismatch = isSms && bankTotalPt != null && hasPriced && computedTotalPt !== bankTotalPt;
  const amountMismatch = hasPriced && computedTotalPt > 0 && computedTotalPt !== entryAmountPt;

  function patchDraft(patch) {
    onChange?.({ ...draft, ...patch });
  }

  function updateLine(idx, patch) {
    const next = (draft.lines || []).map((line, i) => (i === idx ? { ...line, ...patch } : line));
    patchDraft({ lines: next });
  }

  function stepQty(idx, delta) {
    const next = (draft.lines || []).map((line, i) => {
      if (i !== idx) return line;
      const cur = Number(line.qty) || 1;
      const updated = Math.max(1, Math.round((cur + delta) * 100) / 100);
      return { ...line, qty: String(updated) };
    });
    patchDraft({ lines: next });
  }

  function addLine() {
    const next = [
      ...(draft.lines || []),
      {
        id: `l${(draft.lines || []).length + 1}`,
        name: "",
        original: "",
        item_key: "",
        qty: "1",
        unitInput: "",
        category: "",
      },
    ];
    patchDraft({ lines: next });
  }

  function removeLine(idx) {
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
            const missingPrice = unitPt == null && Boolean(line.name?.trim());
            const computedLine = unitPt != null && qty > 0 ? Math.round(unitPt * qty) : null;
            return (
              <div
                key={line.id || idx}
                className="rounded-panel border border-border bg-ground/60 p-3 space-y-2.5"
              >
                <div className="flex flex-wrap sm:flex-nowrap items-start gap-2">
                  <div className="flex-1 min-w-[160px] space-y-1">
                    <Input
                      compact
                      data-receipt-line-name={idx === 0 ? "first" : undefined}
                      value={line.name}
                      onChange={(e) => updateLine(idx, { name: e.target.value })}
                      placeholder={t.receiptUi.lineName}
                    />
                    {line.original && line.original !== line.name && (
                      <div className="text-[11px] text-faint truncate px-1">{line.original}</div>
                    )}
                  </div>
                  <div className="w-full sm:w-40 shrink-0">
                    <Input
                      compact
                      list="falousi-receipt-categories"
                      value={line.category}
                      onChange={(e) => updateLine(idx, { category: e.target.value })}
                      placeholder={t.category}
                    />
                  </div>
                  <button
                    type="button"
                    onClick={() => removeLine(idx)}
                    aria-label={t.delete}
                    className="h-9 w-9 inline-flex items-center justify-center rounded-control text-faint hover:text-negative hover:bg-raised shrink-0"
                  >
                    <IconTrash className="w-4 h-4" />
                  </button>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2">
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
                      onChange={(e) => updateLine(idx, { qty: e.target.value })}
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
                      onChange={(e) => updateLine(idx, { unitInput: e.target.value })}
                      placeholder={t.receiptUi.unitPrice}
                      className="num w-28"
                      dir="ltr"
                    />
                    <span
                      className={`num text-xs min-w-[72px] text-end ${
                        missingPrice ? "text-faint" : "text-ink font-medium"
                      }`}
                      dir="ltr"
                    >
                      {computedLine != null ? `${egp(computedLine)} ${t.egp}` : t.receiptUi.noPrice}
                    </span>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button type="button" size="xs" variant="secondary" onClick={addLine}>
          <IconPlus className="w-3.5 h-3.5" />
          <span>{t.receiptUi.addLine}</span>
        </Button>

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
            ) : (
              mismatch && (
                <span className="text-warning font-medium">
                  {t.receiptUi.receiptSaid(egp(draft.statedTotalPt))}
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
