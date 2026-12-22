import { useLanguage } from "../i18n/index.jsx";
import { egp } from "../ui/money.js";
import { Badge, Button, HelpPopover, Input, MoneyValue, Panel, ProgressBar } from "../ui/ui.jsx";

export function HomeHeroCard({
  data,
  guidance,
  isIncomeMode,
  isEmptyPool,
  remainingPt,
  budgetPt,
  usedPt,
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
}) {
  const { t, tr } = useLanguage();
  return (
    <Panel>
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className={`${isEmptyPool ? "lg:col-span-12" : "lg:col-span-7"} space-y-3`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-[13px] font-medium text-muted">
              <span>{isIncomeMode ? t.incomeUi.freeLeft : t.freeLeft}</span>
              <HelpPopover
                open={openHelp === "left"}
                onToggle={() => setOpenHelp((prev) => (prev === "left" ? "" : "left"))}
                title={t.leftFormulaHelpTitle}
                body={formulaHelpText}
              />
            </span>
            {isIncomeMode ? (
              data.pool_start && (
                <Badge tone="neutral">{t.incomeUi.poolSince(data.pool_start)}</Badge>
              )
            ) : (
              <Badge tone={overBudget ? "negative" : overProjected ? "warning" : "positive"}>
                {overBudget || overProjected ? t.overPace : t.onPace}
              </Badge>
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
            <>
              <div className="flex items-baseline gap-2.5 flex-wrap">
                <span
                  className={`text-[32px] font-bold num leading-none tracking-tight ${
                    overBudget ? "text-negative" : "text-ink"
                  }`}
                  dir="ltr"
                >
                  {egp(remainingPt)}
                </span>
                <span className="text-sm text-muted">{t.egp}</span>
              </div>

              <ProgressBar value={usedPt} max={Math.max(1, budgetPt)} tone={ratioTone} />

              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
                <span>
                  {(isIncomeMode ? t.incomeUi.usedOf : t.usedOf)(
                    `${egp(usedPt)} ${t.egp}`,
                    `${egp(budgetPt)} ${t.egp}`,
                  )}
                </span>
                <span className="num">
                  {budgetPt > 0 ? `${Math.round((usedPt / budgetPt) * 100)}%` : "0%"}
                </span>
              </div>

              <p className="text-[13px] text-ink pt-1">
                {isIncomeMode
                  ? (guidance.pace_per_day_pt || 0) > 0
                    ? t.incomeUi.lastsLine(
                        guidance.runway_days ?? "—",
                        `${egp(guidance.pace_per_day_pt)} ${t.egp}`,
                      )
                    : t.incomeUi.noPace
                  : overBudget
                    ? t.overBudgetBy(`${egp(Math.abs(remainingPt))} ${t.egp}`)
                    : t.safePerDay(
                        `${egp(guidance.safe_per_day_pt || 0)} ${t.egp}`,
                        guidance.days_left ?? 0,
                      )}
              </p>
            </>
          )}
        </div>

        {!isEmptyPool && (
          <div className="lg:col-span-5 grid grid-cols-1 divide-y divide-rule border border-rule rounded-control overflow-hidden bg-surface">
            {isIncomeMode ? (
              <>
                <div className="px-3.5 py-2.5 flex items-center justify-between gap-3">
                  <span className="text-xs text-muted inline-flex items-center gap-1.5">
                    <span>{t.incomeUi.lasts}</span>
                    {lastsHelpText && (
                      <HelpPopover
                        open={openHelp === "lasts"}
                        onToggle={() => setOpenHelp((prev) => (prev === "lasts" ? "" : "lasts"))}
                        title={t.incomeUi.lasts}
                        body={lastsHelpText}
                      />
                    )}
                  </span>
                  <span className="num text-sm font-semibold text-ink whitespace-nowrap">
                    {guidance.runway_days != null
                      ? t.incomeUi.lastsDays(guidance.runway_days)
                      : "—"}
                  </span>
                </div>
                <div className="px-3.5 py-2.5 flex items-center justify-between gap-3">
                  <span className="text-xs text-muted">{t.incomeUi.pace}</span>
                  <MoneyValue
                    pt={guidance.pace_per_day_pt || 0}
                    className="text-sm font-semibold text-ink whitespace-nowrap"
                  />
                </div>
                <div className="px-3.5 py-2.5 flex items-center justify-between gap-3">
                  <span className="text-xs text-muted">{t.incomeUi.until}</span>
                  <span className="num text-sm font-semibold text-ink whitespace-nowrap" dir="ltr">
                    {guidance.until || "—"}
                  </span>
                </div>
              </>
            ) : (
              <>
                <div className="px-3.5 py-2.5 flex items-center justify-between gap-3">
                  <span className="text-xs text-muted">{t.safePerDayShort}</span>
                  <MoneyValue
                    pt={guidance.safe_per_day_pt || 0}
                    className="text-sm font-semibold text-ink whitespace-nowrap"
                  />
                </div>
                <div className="px-3.5 py-2.5 flex items-center justify-between gap-3">
                  <span className="text-xs text-muted">{t.projectedEnd}</span>
                  <MoneyValue
                    pt={guidance.projected_pt || 0}
                    className={`text-sm font-semibold whitespace-nowrap ${overProjected ? "text-warning" : "text-ink"}`}
                  />
                </div>
                <div className="px-3.5 py-2.5 flex items-center justify-between gap-3">
                  <span className="text-xs text-muted">
                    {guidance.run_out_date ? t.runOutOn : t.daysLeft}
                  </span>
                  <span className="num text-sm font-semibold text-ink whitespace-nowrap" dir="ltr">
                    {guidance.run_out_date || `${guidance.days_left ?? 0}d`}
                  </span>
                </div>
              </>
            )}
          </div>
        )}
      </div>

      {data.insight && (
        <div className="mt-4 pt-3.5 border-t border-rule flex items-start justify-between gap-3 text-[13px]">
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
            className="text-xs text-muted hover:text-ink shrink-0 pressable"
          >
            {t.nav.inbox}{" "}
            <span className="inline-block rtl:rotate-180" aria-hidden="true">
              ↗
            </span>
          </button>
        </div>
      )}
    </Panel>
  );
}
