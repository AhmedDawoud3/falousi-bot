import { useLanguage } from "@/i18n";
import { Button } from "@/ui/ui";
import type { QuestionInfo } from "./QuickCapture";

export interface QuestionControlsProps {
  questionType?: string;
  choices: string[];
  questionInfo?: QuestionInfo | null;
  busy: boolean;
  missingAmount: string;
  setMissingAmount: (val: string) => void;
  onSubmitText: (raw: string) => void;
  onSubmitMissingAmount: (info?: QuestionInfo | null) => void;
  onOpenForm?: () => void;
}

export function QuestionControls({
  questionType,
  choices,
  questionInfo,
  busy,
  missingAmount,
  setMissingAmount,
  onSubmitText,
  onSubmitMissingAmount,
  onOpenForm,
}: QuestionControlsProps) {
  const { lang, t } = useLanguage();
  if (questionType === "merchant" || questionType === "friend" || choices.length > 0) {
    return (
      <>
        {choices.map((choice) => (
          <Button
            key={choice}
            variant="secondary"
            size="sm"
            disabled={busy}
            onClick={() => onSubmitText(choice)}
          >
            {choice}
          </Button>
        ))}
        <Button
          variant="ghost"
          size="sm"
          disabled={busy}
          onClick={() => onSubmitText(lang === "en" ? "no" : "لأ")}
        >
          {t.no}
        </Button>
      </>
    );
  }
  if (questionType === "amount") {
    return (
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSubmitMissingAmount(questionInfo);
        }}
        className="flex flex-wrap items-center gap-2"
      >
        <input
          type="number"
          step="0.01"
          min="0.01"
          inputMode="decimal"
          value={missingAmount}
          onChange={(e) => setMissingAmount(e.target.value)}
          placeholder={t.enterAmountPlaceholder}
          disabled={busy}
          className="w-28 h-8 px-2.5 rounded-control border border-control bg-surface text-sm text-ink num"
          dir="ltr"
        />
        <Button
          type="submit"
          variant="primary"
          size="sm"
          disabled={busy || !(Number(missingAmount) > 0)}
        >
          {t.saveAmount}
        </Button>
        {questionInfo?.has_pending !== false ? (
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            onClick={() => onSubmitText(lang === "en" ? "no" : "لأ")}
          >
            {t.no}
          </Button>
        ) : (
          onOpenForm && (
            <Button variant="secondary" size="sm" onClick={onOpenForm}>
              {t.addEntry}
            </Button>
          )
        )}
      </form>
    );
  }
  return (
    <>
      <Button
        variant="primary"
        size="sm"
        disabled={busy}
        onClick={() => onSubmitText(lang === "en" ? "yes" : "أيوه")}
      >
        {t.yes}
      </Button>
      <Button
        variant="secondary"
        size="sm"
        disabled={busy}
        onClick={() => onSubmitText(lang === "en" ? "no" : "لأ")}
      >
        {t.no}
      </Button>
    </>
  );
}
