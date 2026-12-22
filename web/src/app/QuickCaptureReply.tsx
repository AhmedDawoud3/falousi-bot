import { openTrace } from "@/api/api";
import { useCurrentUser } from "@/auth/AuthContext";
import { useLanguage } from "@/i18n";
import type { Entry } from "@/types/domain";
import { IconClose } from "@/ui/Icons";
import { egp } from "@/ui/money";
import { Badge, Button, CategoryPath } from "@/ui/ui";
import { QuestionControls } from "./QuestionControls";
import type { QuestionInfo, ReplyBoxState } from "./QuickCapture";

export interface QuickCaptureReplyProps {
  replyBox: ReplyBoxState;
  understood: Record<string, unknown> | null;
  busy: boolean;
  missingAmount: string;
  setMissingAmount: (val: string) => void;
  onSubmitText: (raw: string) => void;
  onSubmitMissingAmount: (info?: QuestionInfo | null) => void;
  onOpenForm?: () => void;
  onEditEntry?: (entry: Entry, field?: string) => void;
  onUndo: (runId?: string, entryId?: string) => void;
  onDismiss: () => void;
}

export function QuickCaptureReply({
  replyBox,
  understood,
  busy,
  missingAmount,
  setMissingAmount,
  onSubmitText,
  onSubmitMissingAmount,
  onOpenForm,
  onEditEntry,
  onUndo,
  onDismiss,
}: QuickCaptureReplyProps) {
  const { t, tr } = useLanguage();
  const { currentUser } = useCurrentUser();
  const isSuperAdmin = !currentUser || currentUser.role === "super_admin";
  const appliedCategory = String(understood?.category || replyBox?.entry?.category || "");
  const isRuleApplied =
    understood?.memory_source === "rule" ||
    understood?.category_source === "rule" ||
    replyBox?.entry?.memory_source === "rule" ||
    replyBox?.entry?.category_source === "rule";
  const ruleReason = String(
    understood?.memory_reason ||
      understood?.category_reason ||
      replyBox?.entry?.memory_reason ||
      replyBox?.entry?.category_reason ||
      "",
  );
  const traceId = String(replyBox?.entry?.trace || "");
  const items = Array.isArray(understood?.items) ? (understood.items as string[]) : [];
  const entry = replyBox.entry;

  return (
    <div className="flex items-start justify-between gap-3 px-4 py-2.5 rounded-panel border border-border bg-surface text-sm fade-in">
      <div className="min-w-0 flex-1 space-y-2">
        {replyBox.heard && <div className="text-xs text-faint">«{replyBox.heard}»</div>}
        {entry && understood && !replyBox.undone ? (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
              <span className="font-medium text-ink">{t.understoodLabel}</span>
              <span>·</span>
              <span>{t.tapToEdit}</span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => onEditEntry?.(entry, "amount")}
                className="inline-flex items-center h-7 px-2.5 rounded-control border border-border bg-raised hover:bg-active text-xs font-semibold text-ink num pressable cursor-pointer"
                dir="ltr"
              >
                {egp(Number(understood.amount_pt) || 0)} {t.egp}
              </button>
              {Boolean(understood.merchant || understood.note) && (
                <button
                  type="button"
                  onClick={() => onEditEntry?.(entry, understood.merchant ? "merchant" : "amount")}
                  className="inline-flex items-center h-7 px-2.5 rounded-control border border-border bg-surface hover:bg-raised text-xs font-medium text-ink pressable cursor-pointer"
                >
                  {tr(understood.merchant || understood.note)}
                </button>
              )}
              {items.map((itemName, idx) => (
                <button
                  key={`${itemName}-${idx}`}
                  type="button"
                  onClick={() => onEditEntry?.(entry, "receipt")}
                  className="inline-flex items-center h-7 px-2.5 rounded-control border border-rule bg-ground hover:bg-raised text-xs text-muted pressable cursor-pointer"
                >
                  {tr(itemName)}
                </button>
              ))}
              {Boolean(understood.time) && (
                <button
                  type="button"
                  onClick={() => onEditEntry?.(entry, "time")}
                  className="inline-flex items-center h-7 px-2.5 rounded-control border border-rule bg-ground hover:bg-raised text-xs text-muted num pressable cursor-pointer"
                  dir="ltr"
                >
                  {String(understood.time)}
                </button>
              )}
              {Boolean(understood.account_name || understood.account) && (
                <button
                  type="button"
                  onClick={() => onEditEntry?.(entry, "account")}
                  className="inline-flex items-center h-7 px-2.5 rounded-control border border-rule bg-ground hover:bg-raised text-xs text-muted pressable cursor-pointer"
                >
                  {tr(understood.account_name || understood.account)}
                </button>
              )}
              {appliedCategory && (
                <button
                  type="button"
                  onClick={() => onEditEntry?.(entry, "category")}
                  className="inline-flex items-center h-7 px-2.5 rounded-control border border-rule bg-ground hover:bg-raised text-xs text-ink pressable cursor-pointer"
                >
                  <CategoryPath value={appliedCategory} translate={tr} />
                </button>
              )}
              {isRuleApplied && (
                <Badge tone="brand">
                  <bdi>
                    {ruleReason ? `${t.rememberedBadge} · ${ruleReason}` : t.rememberedBadge}
                  </bdi>
                </Badge>
              )}
              {isSuperAdmin && traceId && (
                <button
                  type="button"
                  onClick={() => openTrace(traceId)}
                  className="text-xs text-brand hover:underline font-medium ms-1 cursor-pointer"
                >
                  {t.tracesUi.open}{" "}
                  <span className="inline-block rtl:rotate-180" aria-hidden="true">
                    ↗
                  </span>
                </button>
              )}
            </div>
          </div>
        ) : (
          <div className="space-y-2">
            {replyBox.text && <p className="text-ink whitespace-pre-line">{replyBox.text}</p>}
            {replyBox.question && (
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <QuestionControls
                  questionType={replyBox.question.type}
                  choices={replyBox.choices || []}
                  questionInfo={replyBox.question}
                  busy={busy}
                  missingAmount={missingAmount}
                  setMissingAmount={setMissingAmount}
                  onSubmitText={onSubmitText}
                  onSubmitMissingAmount={onSubmitMissingAmount}
                  onOpenForm={onOpenForm}
                />
              </div>
            )}
          </div>
        )}
      </div>
      <div className="flex items-center gap-2 shrink-0">
        {replyBox.undo?.run_id && (
          <Button
            variant="secondary"
            size="xs"
            onClick={() => onUndo(replyBox.undo?.run_id, entry?.id)}
          >
            {t.undo}
          </Button>
        )}
        {replyBox.undone && <span className="text-xs text-muted">{t.undone}</span>}
        <button
          type="button"
          onClick={onDismiss}
          aria-label={t.close}
          className="p-1 text-faint hover:text-ink pressable cursor-pointer"
        >
          <IconClose />
        </button>
      </div>
    </div>
  );
}
