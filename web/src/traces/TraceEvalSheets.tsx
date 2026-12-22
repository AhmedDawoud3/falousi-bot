import type { FormEvent } from "react";
import { useLanguage } from "@/i18n";
import { Badge, Button, EmptyState, Field, Input, Select, Sheet, SkeletonRows } from "@/ui/ui";
import { EVAL_INTENTS, FORM_KINDS, type TraceAny } from "./traceFormatters";

export function TraceEvalSheets({
  evalSheetOpen,
  setEvalSheetOpen,
  handleSaveEval,
  evalText,
  setEvalText,
  evalIntent,
  setEvalIntent,
  evalKind,
  setEvalKind,
  evalAmounts,
  setEvalAmounts,
  evalOffset,
  setEvalOffset,
  busyAction,
  casesOpen,
  setCasesOpen,
  casesLoading,
  cases,
  handleDeleteCase,
}: {
  evalSheetOpen: boolean;
  setEvalSheetOpen: (v: boolean) => void;
  handleSaveEval: (e: FormEvent) => void;
  evalText: string;
  setEvalText: (v: string) => void;
  evalIntent: string;
  setEvalIntent: (v: string) => void;
  evalKind: string;
  setEvalKind: (v: string) => void;
  evalAmounts: string;
  setEvalAmounts: (v: string) => void;
  evalOffset: string;
  setEvalOffset: (v: string) => void;
  busyAction: string;
  casesOpen: boolean;
  setCasesOpen: (v: boolean) => void;
  casesLoading: boolean;
  cases: TraceAny[];
  handleDeleteCase: (id: string) => void;
}) {
  const { t } = useLanguage();
  return (
    <>
      <Sheet
        open={evalSheetOpen}
        onClose={() => setEvalSheetOpen(false)}
        title={t.tracesUi.saveCase}
        subtitle={t.tracesUi.withAudio}
      >
        <form onSubmit={handleSaveEval} className="space-y-4">
          <Field label={t.tracesUi.caseText}>
            <Input required value={evalText} onChange={(e) => setEvalText(e.target.value)} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t.tracesUi.caseIntent}>
              <Select value={evalIntent} onChange={(e) => setEvalIntent(e.target.value)}>
                {EVAL_INTENTS.map((i) => (
                  <option key={i} value={i}>
                    {i}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={t.tracesUi.caseKind}>
              <Select value={evalKind} onChange={(e) => setEvalKind(e.target.value)}>
                <option value="">—</option>
                {FORM_KINDS.map((k) => (
                  <option key={k} value={k}>
                    {t.kinds[k] || k}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t.tracesUi.caseAmounts}>
              <Input
                dir="ltr"
                value={evalAmounts}
                onChange={(e) => setEvalAmounts(e.target.value)}
                placeholder="140, 25"
              />
            </Field>
            <Field label={t.tracesUi.caseOffset}>
              <Input
                dir="ltr"
                type="number"
                min="-7"
                max="0"
                value={evalOffset}
                onChange={(e) => setEvalOffset(e.target.value)}
              />
            </Field>
          </div>
          <p className="text-xs text-muted">{t.tracesUi.caseHint}</p>
          <div className="flex items-center justify-end gap-2 pt-2">
            <Button type="button" variant="ghost" onClick={() => setEvalSheetOpen(false)}>
              {t.cancel}
            </Button>
            <Button type="submit" variant="primary" disabled={busyAction === "eval"}>
              {t.save}
            </Button>
          </div>
        </form>
      </Sheet>

      <Sheet
        open={casesOpen}
        onClose={() => setCasesOpen(false)}
        title={t.tracesUi.flags.eval}
        subtitle={t.tracesUi.caseHint}
        size="lg"
      >
        {casesLoading ? (
          <SkeletonRows rows={4} />
        ) : cases.length === 0 ? (
          <EmptyState message={t.noData} />
        ) : (
          <div className="divide-y divide-rule">
            {cases.map((c) => (
              <div key={c.id} className="py-3 first:pt-0 last:pb-0 space-y-2">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1 min-w-0">
                    <div className="text-sm font-medium text-ink" dir="auto">
                      {c.text}
                    </div>
                    <div
                      className="flex flex-wrap items-center gap-2 text-xs text-muted num"
                      dir="ltr"
                    >
                      <Badge tone="brand">{c.intent}</Badge>
                      {c.kind && <Badge tone="neutral">{c.kind}</Badge>}
                      {(c.amounts || []).length > 0 && <span>[{c.amounts.join(", ")}]</span>}
                      {c.date_offset_days ? <span>offset: {c.date_offset_days}d</span> : null}
                    </div>
                  </div>
                  <Button
                    size="xs"
                    variant="ghost"
                    disabled={busyAction === `del-case-${c.id}`}
                    onClick={() => handleDeleteCase(c.id)}
                  >
                    {t.delete}
                  </Button>
                </div>
                {c.audio && (
                  <audio controls src={`/api/evalcases/${c.id}/audio`} className="w-full h-8" />
                )}
              </div>
            ))}
          </div>
        )}
      </Sheet>
    </>
  );
}
