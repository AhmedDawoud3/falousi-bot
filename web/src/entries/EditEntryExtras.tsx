import {
  type ComponentType,
  type Dispatch,
  type RefObject,
  type SetStateAction,
  Suspense,
} from "react";
import { useLanguage } from "@/i18n";
import type { Entry } from "@/types/domain";
import { IconChevron } from "@/ui/Icons";
import { egp, fromEgpInput } from "@/ui/money";
import { Badge, Button } from "@/ui/ui";
import type { ReceiptEditorProps } from "./ReceiptEditor";
import type { ReceiptDraft } from "./receiptDraft";

export interface EditEntryExtrasProps {
  entry: Entry;
  canSpendMeta: boolean;
  categories: string[];
  receiptRef: RefObject<HTMLDivElement>;
  receiptOpen: boolean;
  setReceiptOpen: Dispatch<SetStateAction<boolean>>;
  lineCount: number;
  receiptHasPriced: boolean;
  receiptTotalPt: number;
  receiptDraft: ReceiptDraft;
  amount: string;
  entryCategory: string;
  catBusy: boolean;
  onCategorizeLines: () => void;
  onReceiptChange: (next: ReceiptDraft) => void;
  onAmountChange: (val: string) => void;
  ReceiptEditor: ComponentType<ReceiptEditorProps>;
  reimburseCands: Entry[];
  busy: boolean;
  onLinkReimburse: (cand: Entry) => void;
  smsTextOpen: boolean;
  setSmsTextOpen: Dispatch<SetStateAction<boolean>>;
}

export function EditEntryExtras({
  entry,
  canSpendMeta,
  categories,
  receiptRef,
  receiptOpen,
  setReceiptOpen,
  lineCount,
  receiptHasPriced,
  receiptTotalPt,
  receiptDraft,
  amount,
  entryCategory,
  catBusy,
  onCategorizeLines,
  onReceiptChange,
  onAmountChange,
  ReceiptEditor,
  reimburseCands,
  busy,
  onLinkReimburse,
  smsTextOpen,
  setSmsTextOpen,
}: EditEntryExtrasProps) {
  const { t, tr } = useLanguage();
  const smsText = typeof entry.sms_text === "string" ? entry.sms_text : "";

  return (
    <>
      {canSpendMeta && (
        <div ref={receiptRef} className="rounded-panel border border-border bg-ground/40">
          <button
            type="button"
            onClick={() => setReceiptOpen((v) => !v)}
            className="w-full px-3.5 py-2.5 flex items-center justify-between gap-2 text-start hover:bg-raised/50 rounded-panel"
          >
            <div className="flex items-center gap-2 min-w-0">
              <span className="text-sm font-medium text-ink">{t.receiptUi.title}</span>
              {lineCount > 0 ? (
                <Badge tone="neutral">{t.itemsCount(lineCount)}</Badge>
              ) : (
                <span className="text-xs text-faint">{t.receiptUi.toggleAdd}</span>
              )}
              {receiptHasPriced && (
                <span className="text-xs text-muted num" dir="ltr">
                  {egp(receiptTotalPt)} {t.egp}
                </span>
              )}
            </div>
            <IconChevron
              className={`w-4 h-4 text-muted transition-transform ${receiptOpen ? "rotate-180" : ""}`}
            />
          </button>
          {receiptOpen && (
            <div className="px-3.5 pb-3.5 pt-2 border-t border-border">
              <Suspense fallback={<div className="py-4 text-xs text-muted">…</div>}>
                <ReceiptEditor
                  entry={entry}
                  value={receiptDraft}
                  onChange={onReceiptChange}
                  entryAmountPt={Math.round((Number(amount) || 0) * 100)}
                  entryCategory={entryCategory}
                  catBusy={catBusy}
                  onCategorizeLines={onCategorizeLines}
                  onSyncAmount={(pt) => onAmountChange(fromEgpInput(pt))}
                  categories={categories}
                />
              </Suspense>
            </div>
          )}
        </div>
      )}

      {reimburseCands.length > 0 && !entry.reimbursed_by && !entry.reimbursed_of && (
        <div className="rounded-panel border border-positive/30 bg-positive/5 p-3 space-y-2 text-xs">
          <div className="font-medium text-ink">{t.smsUi.linkReimburse}</div>
          {reimburseCands.slice(0, 3).map((c) => (
            <div key={c.id} className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <span className="text-ink font-medium truncate block">
                  {tr(c.note || c.merchant || t.kinds[c.kind || ""])}
                </span>
                <span className="text-faint num" dir="ltr">
                  {c.date} · {egp(c.amount_pt)} {t.egp}
                </span>
              </div>
              <Button
                type="button"
                size="xs"
                variant="secondary"
                disabled={busy}
                onClick={() => onLinkReimburse(c)}
              >
                {t.smsUi.linkReimburse}
              </Button>
            </div>
          ))}
        </div>
      )}

      {smsText && (
        <div className="rounded-panel border border-border bg-ground/40">
          <button
            type="button"
            onClick={() => setSmsTextOpen((v) => !v)}
            className="w-full px-3.5 py-2 flex items-center justify-between text-xs text-muted hover:text-ink"
          >
            <span>{t.originalSms}</span>
            <IconChevron
              className={`w-3.5 h-3.5 transition-transform ${smsTextOpen ? "rotate-180" : ""}`}
            />
          </button>
          {smsTextOpen && (
            <div
              className="px-3.5 pb-3 pt-1 text-xs text-ink whitespace-pre-wrap break-words border-t border-border"
              dir="auto"
            >
              {smsText}
            </div>
          )}
        </div>
      )}
    </>
  );
}
