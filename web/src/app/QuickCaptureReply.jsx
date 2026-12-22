import { openTrace } from "../api/api.js";
import { useCurrentUser } from "../auth/AuthContext.jsx";
import { useLanguage } from "../i18n/index.jsx";
import { IconClose } from "../ui/Icons.jsx";
import { egp } from "../ui/money.js";
import { Badge, Button, CategoryPath } from "../ui/ui.jsx";
import { QuestionControls } from "./QuestionControls.jsx";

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
}) {
  const { t, tr } = useLanguage();
  const { currentUser } = useCurrentUser();
  const isSuperAdmin = !currentUser || currentUser.role === "super_admin";
  const appliedCategory = understood?.category || replyBox?.entry?.category || "";
  const isRuleApplied =
    understood?.memory_source === "rule" ||
    understood?.category_source === "rule" ||
    replyBox?.entry?.memory_source === "rule" ||
    replyBox?.entry?.category_source === "rule";
  const ruleReason =
    understood?.memory_reason ||
    understood?.category_reason ||
    replyBox?.entry?.memory_reason ||
    replyBox?.entry?.category_reason ||
    "";
  const traceId = replyBox?.entry?.trace || "";
  return (
    <div className="flex items-start justify-between gap-3 px-4 py-2.5 rounded-panel border border-border bg-surface text-sm">
      <div className="min-w-0 flex-1 space-y-2">
        {replyBox.heard && <div className="text-xs text-faint">«{replyBox.heard}»</div>}
        {replyBox.entry && understood && !replyBox.undone ? (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
              <span className="font-medium text-ink">{t.understoodLabel}</span>
              <span>·</span>
              <span>{t.tapToEdit}</span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => onEditEntry?.(replyBox.entry, "amount")}
                className="inline-flex items-center h-7 px-2.5 rounded-control border border-border bg-raised hover:bg-active text-xs font-semibold text-ink num pressable"
                dir="ltr"
              >
                {egp(understood.amount_pt)} {t.egp}
              </button>
              {(understood.merchant || understood.note) && (
                <button
                  type="button"
                  onClick={() =>
                    onEditEntry?.(replyBox.entry, understood.merchant ? "merchant" : "amount")
                  }
                  className="inline-flex items-center h-7 px-2.5 rounded-control border border-border bg-surface hover:bg-raised text-xs font-medium text-ink pressable"
                >
                  {tr(understood.merchant || understood.note)}
                </button>
              )}
              {(understood.items || []).map((itemName, idx) => (
                <button
                  key={`${itemName}-${idx}`}
                  type="button"
                  onClick={() => onEditEntry?.(replyBox.entry, "receipt")}
                  className="inline-flex items-center h-7 px-2.5 rounded-control border border-rule bg-ground hover:bg-raised text-xs text-muted pressable"
                >
                  {tr(itemName)}
                </button>
              ))}
              {understood.time && (
                <button
                  type="button"
                  onClick={() => onEditEntry?.(replyBox.entry, "time")}
                  className="inline-flex items-center h-7 px-2.5 rounded-control border border-rule bg-ground hover:bg-raised text-xs text-muted num pressable"
                  dir="ltr"
                >
                  {understood.time}
                </button>
              )}
              {(understood.account_name || understood.account) && (
                <button
                  type="button"
                  onClick={() => onEditEntry?.(replyBox.entry, "account")}
                  className="inline-flex items-center h-7 px-2.5 rounded-control border border-rule bg-ground hover:bg-raised text-xs text-muted pressable"
                >
                  {tr(understood.account_name || understood.account)}
                </button>
              )}
              {appliedCategory && (
                <button
                  type="button"
                  onClick={() => onEditEntry?.(replyBox.entry, "category")}
                  className="inline-flex items-center h-7 px-2.5 rounded-control border border-rule bg-ground hover:bg-raised text-xs text-ink pressable"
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
                  className="text-xs text-brand hover:underline font-medium ms-1"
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
            onClick={() => onUndo(replyBox.undo.run_id, replyBox.entry?.id)}
          >
            {t.undo}
          </Button>
        )}
        {replyBox.undone && <span className="text-xs text-muted">{t.undone}</span>}
        <button
          type="button"
          onClick={() => onDismiss()}
          aria-label={t.close}
          className="p-1 text-faint hover:text-ink pressable"
        >
          <IconClose />
        </button>
      </div>
    </div>
  );
}
