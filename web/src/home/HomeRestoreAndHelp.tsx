import type { ChangeEvent } from "react";
import { useLanguage } from "@/i18n";
import type { HomeData } from "@/types/api";
import type { Account, Dict } from "@/types/domain";
import { egp } from "@/ui/money";
import { Badge, Panel, PanelHeader } from "@/ui/ui";

export interface BuildHomeHelpParams {
  t: Dict;
  tr: (v: unknown) => string;
  data: HomeData;
  isIncomeMode: boolean;
  isEmptyPool: boolean;
  // biome-ignore lint/suspicious/noExplicitAny: dynamic backend formula payload
  formula: Record<string, any>;
  // biome-ignore lint/suspicious/noExplicitAny: dynamic backend guidance payload
  guidance: Record<string, any>;
  budgetPt: number;
  usedPt: number;
  remainingPt: number;
}

export function buildHomeHelpTexts({
  t,
  tr,
  data,
  isIncomeMode,
  isEmptyPool,
  formula,
  guidance,
  budgetPt,
  usedPt,
  remainingPt,
}: BuildHomeHelpParams) {
  const formulaHelpText: string = isIncomeMode
    ? t.incomeUi.formulaExplain({
        opening: `${egp(formula.pool_opening_pt ?? data.pool_opening_pt ?? 0)} ${t.egp}`,
        splitIn: `${egp(formula.split_in_pt ?? data.split_in_pt ?? 0)} ${t.egp}`,
        spent: `${egp(formula.spent_pt ?? usedPt)} ${t.egp}`,
        remaining: `${egp(formula.remaining_pt ?? remainingPt)} ${t.egp}`,
      })
    : t.monthlyFormulaExplain({
        budget: `${egp(formula.budget_pt ?? budgetPt)} ${t.egp}`,
        spent: `${egp(formula.spent_pt ?? usedPt)} ${t.egp}`,
        remaining: `${egp(formula.remaining_pt ?? remainingPt)} ${t.egp}`,
      });
  const onTrack = (data.on_track || {}) as Record<string, unknown>;
  const paceHelpText: string = !isEmptyPool
    ? t.paceFormulaExplain({
        budget: `${egp(Number(onTrack.budget_pt ?? formula.budget_pt ?? budgetPt))} ${t.egp}`,
        days: Number(
          onTrack.days_in_period ?? formula.days_in_period ?? onTrack.days_in_month ?? 30,
        ),
      })
    : "";
  const lastsHelpText: string =
    isIncomeMode && (guidance.pace_per_day_pt || 0) > 0 && guidance.runway_days != null
      ? t.incomeUi.lastsFormulaExplain({
          remaining: `${egp(guidance.remaining_pt ?? remainingPt)} ${t.egp}`,
          dailyPace: `${egp(guidance.pace_per_day_pt || 0)} ${t.egp}`,
          days: guidance.runway_days,
        })
      : "";
  const insightHelpText: string = t.homeInsightFormulaExplain({
    spent: `${egp(formula.spent_pt ?? usedPt)} ${t.egp}`,
    budget: `${egp(formula.budget_pt ?? budgetPt)} ${t.egp}`,
    remaining: `${egp(formula.remaining_pt ?? remainingPt)} ${t.egp}`,
    days: Number(formula.days_in_period ?? onTrack.days_in_period ?? onTrack.days_in_month ?? 30),
  });

  const accounts: Account[] = (data.accounts || []).filter((a) => !a.archived);
  const liquidAccounts = accounts.filter((a) => a.liquid !== false && a.type !== "investment");
  const investmentAccounts = accounts.filter((a) => a.type === "investment");
  const totalLiquidPt =
    data.liquid_pt != null
      ? data.liquid_pt
      : liquidAccounts.reduce((sum, a) => sum + (a.balance_pt || 0), 0);
  const liquidHelpText: string =
    liquidAccounts.length > 0
      ? t.homeAccountsFormulaExplain({
          breakdown: liquidAccounts
            .map((a) => `${tr(a.name)} (${egp(a.balance_pt || 0)})`)
            .join(" + "),
          total: `${egp(totalLiquidPt)} ${t.egp}`,
        })
      : "";
  return {
    formulaHelpText,
    paceHelpText,
    lastsHelpText,
    insightHelpText,
    liquidHelpText,
    liquidAccounts,
    investmentAccounts,
    totalLiquidPt,
  };
}

export interface RestoreResult {
  counts?: Record<string, number>;
  diff_settings?: Array<{ key: string; backup: string; current?: string }>;
}

export function HomeRestorePanel({
  data,
  restoreResult,
  restoring,
  handleRestoreFile,
}: {
  data: HomeData;
  restoreResult: RestoreResult | null;
  restoring: boolean;
  handleRestoreFile: (e: ChangeEvent<HTMLInputElement>) => void;
}) {
  const { t } = useLanguage();
  if (!data.empty && !restoreResult) return null;
  return (
    <Panel>
      <PanelHeader title={t.restoreUi.title} subtitle={t.restoreUi.desc} />
      <div className="space-y-3">
        {Boolean(data.empty) && (
          <label className="inline-flex items-center justify-center gap-2 h-9 px-3.5 rounded-control border border-control bg-surface text-xs font-medium text-ink hover:bg-raised cursor-pointer pressable">
            <input
              type="file"
              accept=".json,.gz,.json.gz,application/json,application/gzip"
              className="sr-only"
              disabled={restoring}
              onChange={handleRestoreFile}
            />
            <span>{restoring ? t.restoreUi.restoring : t.restoreUi.chooseFile}</span>
          </label>
        )}
        {restoreResult && (
          <div className="space-y-2 text-xs">
            <div className="flex flex-wrap gap-2">
              {Object.entries(restoreResult.counts || {})
                .filter(([, n]) => n > 0)
                .map(([table, count]) => (
                  <Badge key={table} tone="neutral">
                    {table}: {count}
                  </Badge>
                ))}
            </div>
            {(restoreResult.diff_settings || []).length > 0 && (
              <div className="rounded-control border border-border bg-raised/50 p-3 space-y-1.5">
                <div className="font-medium text-ink">{t.restoreUi.diffTitle}</div>
                <ul className="space-y-1 font-mono text-xs text-muted" dir="ltr">
                  {(restoreResult.diff_settings || []).map((item) => (
                    <li key={item.key}>
                      <span className="text-ink">{item.key}</span>: {t.restoreUi.diffBackup}=
                      {item.backup} · {t.restoreUi.diffCurrent}={item.current || "—"}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
    </Panel>
  );
}
