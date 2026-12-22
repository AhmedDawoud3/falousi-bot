import type { FormEvent } from "react";
import { AnimatedNumber, BorderBeam, SpotlightCard } from "@/components/aceternity";
import { useLanguage } from "@/i18n";
import type { HomeData } from "@/types/api";
import type { TabId } from "@/types/domain";
import { egp } from "@/ui/money";
import { Badge, Button, HelpPopover, Input, MoneyValue, ProgressBar } from "@/ui/ui";

export interface HomeHeroCardProps {
  data: HomeData;
  // biome-ignore lint/suspicious/noExplicitAny: dynamic backend guidance payload
  guidance: Record<string, any>;
  isIncomeMode: boolean;
  isEmptyPool: boolean;
  remainingPt: number;
  budgetPt: number;
  usedPt: number;
  totalLiquidPt?: number;
  overBudget: boolean;
  overProjected: boolean;
  ratioTone: string;
  openHelp: string;
  setOpenHelp: (updater: (prev: string) => string) => void;
  formulaHelpText: string;
  lastsHelpText: string;
  insightHelpText: string;
  openingInput: string;
  setOpeningInput: (val: string) => void;
  savingOpening: boolean;
  handleStartingBalance: (e: FormEvent) => void;
  onOpenNewEntry: () => void;
  onNavigate: (tab: TabId) => void;
}

export function HomeHeroCard({
  data,
  guidance,
  isIncomeMode,
  isEmptyPool,
  remainingPt,
  budgetPt,
  usedPt,
  totalLiquidPt = 0,
  overBudget,
  overProjected,
  ratioTone,
  openHelp,
  setOpenHelp,
  formulaHelpText,
  lastsHelpText,
  insightHelpText,
  openingInput,
  setOpeningInput,
  savingOpening,
  handleStartingBalance,
  onOpenNewEntry,
  onNavigate,
}: HomeHeroCardProps) {
  const { t, tr } = useLanguage();
  const statusTone = overBudget ? "negative" : overProjected ? "warning" : "positive";
  const pctUsed = budgetPt > 0 ? Math.round((usedPt / budgetPt) * 100) : 0;
  const beamColor = overBudget
    ? "var(--negative)"
    : overProjected
      ? "var(--warning)"
      : "var(--brand)";
  const spotColor = overBudget
    ? "color-mix(in oklch, var(--negative) 10%, transparent)"
    : overProjected
      ? "color-mix(in oklch, var(--warning) 10%, transparent)"
      : "color-mix(in oklch, var(--brand) 12%, transparent)";

  return (
    <SpotlightCard spotlightColor={spotColor} className="overflow-hidden">
      <BorderBeam colorFrom={beamColor} duration={11} size={200} />
      <div className="p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-[13px] font-medium text-muted">
              <span>{isIncomeMode ? t.incomeUi.freeLeft : t.freeLeft}</span>
              <HelpPopover
                open={openHelp === "left"}
                onToggle={() => setOpenHelp((prev) => (prev === "left" ? "" : "left"))}
                title={t.leftFormulaHelpTitle}
                body={formulaHelpText}
              />
            </span>
            {isIncomeMode
              ? data.pool_start && (
                  <Badge tone="neutral">{t.incomeUi.poolSince(data.pool_start)}</Badge>
                )
              : data.month && (
                  <Badge tone="neutral" className="num">
                    <span dir="ltr">{data.month}</span>
                  </Badge>
                )}
          </div>
          {!isEmptyPool && (!isIncomeMode || overBudget) && (
            <Badge tone={statusTone}>{overBudget || overProjected ? t.overPace : t.onPace}</Badge>
          )}
        </div>

        {isEmptyPool ? (
          <div className="rounded-control border border-border bg-raised/50 p-4 space-y-3">
            <p className="text-sm text-ink">{t.incomeUi.emptyPoolDesc}</p>
            <form onSubmit={handleStartingBalance} className="flex flex-wrap items-end gap-2.5">
              <label className="block space-y-1 flex-1 min-w-[180px] max-w-xs">
                <span className="text-xs font-medium text-muted">
                  {t.incomeUi.startingBalance} ({t.egp})
                </span>
                <Input
                  type="number"
                  step="0.01"
                  min="0"
                  inputMode="decimal"
                  value={openingInput}
                  onChange={(e) => setOpeningInput(e.target.value)}
                  placeholder="0"
                  className="num"
                />
              </label>
              <Button
                type="submit"
                variant="primary"
                size="sm"
                disabled={savingOpening || openingInput === ""}
              >
                {savingOpening ? t.saving : t.incomeUi.saveStartingBalance}
              </Button>
              <Button type="button" variant="secondary" size="sm" onClick={onOpenNewEntry}>
                {t.incomeUi.addIncome}
              </Button>
            </form>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex items-baseline gap-2.5 flex-wrap pt-0.5">
              <AnimatedNumber
                value={remainingPt}
                format={(v) => egp(Math.round(v))}
                className={`text-4xl sm:text-[42px] font-bold tracking-tight leading-none ${
                  overBudget ? "text-negative" : "text-ink"
                }`}
              />
              <span className="text-sm font-medium text-muted">{t.egp}</span>
            </div>

            <div className="space-y-2">
              <ProgressBar
                value={usedPt}
                max={Math.max(1, budgetPt)}
                tone={ratioTone}
                className="h-2 rounded-full"
              />
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
                <span className="num">
                  {(isIncomeMode ? t.incomeUi.usedOf : t.usedOf)(
                    `${egp(usedPt)} ${t.egp}`,
                    `${egp(budgetPt)} ${t.egp}`,
                  )}
                </span>
                <span className="num font-medium text-ink">{pctUsed}%</span>
              </div>
            </div>
          </div>
        )}
      </div>

      {!isEmptyPool && (
        <div className="border-t border-rule bg-raised/30 grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 sm:divide-x rtl:sm:divide-x-reverse divide-rule">
          <div className="px-5 py-3 flex items-center justify-between sm:flex-col sm:items-start sm:justify-start sm:gap-1">
            <div className="text-xs text-muted">
              {isIncomeMode ? t.incomeUi.pace : t.safePerDayShort}
            </div>
            <MoneyValue
              pt={(isIncomeMode ? guidance.pace_per_day_pt : guidance.safe_per_day_pt) || 0}
              className="text-sm sm:text-[15px] font-semibold text-ink whitespace-nowrap"
            />
          </div>
          <div className="px-5 py-3 flex items-center justify-between sm:flex-col sm:items-start sm:justify-start sm:gap-1">
            <div className="text-xs text-muted inline-flex items-center gap-1.5">
              <span>
                {isIncomeMode ? t.incomeUi.lasts : guidance.run_out_date ? t.runOutOn : t.daysLeft}
              </span>
              {isIncomeMode && lastsHelpText && (
                <HelpPopover
                  open={openHelp === "lasts"}
                  onToggle={() => setOpenHelp((prev) => (prev === "lasts" ? "" : "lasts"))}
                  title={t.incomeUi.lasts}
                  body={lastsHelpText}
                />
              )}
            </div>
            <div className="num text-sm sm:text-[15px] font-semibold text-ink whitespace-nowrap">
              <bdi dir="ltr">
                {isIncomeMode
                  ? guidance.runway_days != null
                    ? t.incomeUi.lastsDays(guidance.runway_days)
                    : "—"
                  : guidance.run_out_date || `${guidance.days_left ?? 0}d`}
              </bdi>
            </div>
          </div>
          <div className="px-5 py-3 flex items-center justify-between sm:flex-col sm:items-start sm:justify-start sm:gap-1">
            <div className="text-xs text-muted">{t.totalLiquid}</div>
            <MoneyValue
              pt={totalLiquidPt}
              className="text-sm sm:text-[15px] font-semibold text-ink whitespace-nowrap"
            />
          </div>
        </div>
      )}

      {data.insight && (
        <div className="px-5 py-3 border-t border-rule flex items-start justify-between gap-3 text-[13px]">
          <div className="min-w-0 flex items-start gap-1.5 flex-wrap">
            <span className="font-medium text-brand inline-flex items-center gap-1.5 me-1">
              <span>{t.insight}:</span>
              <HelpPopover
                open={openHelp === "insight"}
                onToggle={() => setOpenHelp((prev) => (prev === "insight" ? "" : "insight"))}
                title={t.insight}
                body={insightHelpText}
              />
            </span>
            <span className="text-muted">{tr(data.insight)}</span>
          </div>
          <button
            type="button"
            onClick={() => onNavigate("inbox")}
            className="text-xs text-muted hover:text-ink shrink-0 pressable cursor-pointer"
          >
            {t.nav.inbox}{" "}
            <span className="inline-block rtl:rotate-180" aria-hidden="true">
              ↗
            </span>
          </button>
        </div>
      )}
    </SpotlightCard>
  );
}
