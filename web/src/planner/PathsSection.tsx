import { useLanguage } from "@/i18n";
import { IconPlus, IconTrash } from "@/ui/Icons";
import { egp } from "@/ui/money";
import { Button, EmptyState, HelpPopover, MoneyValue, Panel, PanelHeader } from "@/ui/ui";
import type { PlannerPathItem } from "./GoalAndPathSheets";

export interface PlannerMoneySummary {
  total_pt?: number;
  cash_pt?: number;
  people_pt?: number;
  investments_pt?: number;
}

export interface PathsSectionProps {
  paths: PlannerPathItem[];
  money: PlannerMoneySummary;
  planner: { monthly_saving_pt?: number };
  onOpenPath: (pathItem: PlannerPathItem | null) => void;
  onDeletePath: (pathItem: PlannerPathItem) => void;
}

export function PathsSection({
  paths,
  money,
  planner,
  onOpenPath,
  onDeletePath,
}: PathsSectionProps) {
  const { t, tr } = useLanguage();
  return (
    <Panel>
      <PanelHeader
        title={t.paths}
        subtitle={t.pathsDesc}
        action={
          <Button size="xs" variant="secondary" onClick={() => onOpenPath(null)}>
            <IconPlus className="w-3.5 h-3.5" />
            <span>{t.addPath}</span>
          </Button>
        }
      />
      {paths.length > 0 ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {paths.map((p) => {
            const norm = p.normal || {};
            const stress = p.investments_down || {};
            return (
              <div
                key={p.id}
                className="border border-border rounded-panel p-4 space-y-3 bg-ground/40"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-ink">{tr(p.name)}</div>
                    <div className="text-xs text-faint num mt-0.5" dir="ltr">
                      {t.plannerUi.incomeEnds}: {p.income_end_date} · {p.salaries_left ?? 0}{" "}
                      {t.plannerUi.salariesLeft}
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={() => onOpenPath(p)}
                      className="h-7 px-2 rounded-control border border-border text-xs text-muted hover:text-ink"
                    >
                      {t.edit}
                    </button>
                    <button
                      type="button"
                      onClick={() => onDeletePath(p)}
                      aria-label={t.delete}
                      className="h-7 px-2 rounded-control border border-border text-faint hover:text-negative"
                    >
                      <IconTrash className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                {p.notes && <p className="text-xs text-muted">{tr(p.notes)}</p>}

                <div className="grid grid-cols-2 gap-2 text-xs bg-surface border border-rule rounded-control p-2.5">
                  <div>
                    <span className="text-faint block">
                      {t.plannerUi.needed} ({p.months}m)
                    </span>
                    <MoneyValue pt={p.needed_pt || 0} className="font-semibold text-ink" />
                  </div>
                  <div>
                    <span className="text-faint block">{t.plannerUi.monthlyCost}</span>
                    <MoneyValue pt={p.monthly_cost_pt || 0} className="font-semibold text-ink" />
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2.5 text-xs">
                  {(
                    [
                      {
                        label: t.plannerUi.normal,
                        s: norm,
                        align: "start",
                        help: `${t.plannerUi.availableFormulaExplain({
                          cash: `${egp(money.cash_pt || 0)} ${t.egp}`,
                          people: `${egp(money.people_pt || 0)} ${t.egp}`,
                          investments: `${egp(money.investments_pt || 0)} ${t.egp}`,
                          salariesLeft: p.salaries_left ?? 0,
                          monthlySaving: `${egp(planner.monthly_saving_pt || 0)} ${t.egp}`,
                          salariesTotal: `${egp(p.salaries_total_pt || 0)} ${t.egp}`,
                          available: `${egp(norm.available_pt || 0)} ${t.egp}`,
                        })} ${t.plannerUi.afterPathFormulaExplain({
                          available: `${egp(norm.available_pt || 0)} ${t.egp}`,
                          upfront: `${egp(p.upfront_cost_pt || 0)} ${t.egp}`,
                          monthlyCost: `${egp(p.monthly_cost_pt || 0)} ${t.egp}`,
                          months: p.months ?? 0,
                          needed: `${egp(p.needed_pt || 0)} ${t.egp}`,
                          afterPath: `${egp(norm.left_after_path_pt || 0)} ${t.egp}`,
                          afterGoals: `${egp(norm.left_after_goals_pt || 0)} ${t.egp}`,
                          runway: norm.runway_months ?? "—",
                        })}`,
                      },
                      {
                        label: t.plannerUi.investmentsDown,
                        s: stress,
                        align: "end",
                        help: `${t.plannerUi.downFormulaExplain({
                          fullInv: `${egp(money.investments_pt || 0)} ${t.egp}`,
                          reducedInv: `${egp(p.investments_down_pt || 0)} ${t.egp}`,
                          availableDown: `${egp(stress.available_pt || 0)} ${t.egp}`,
                          afterPathDown: `${egp(stress.left_after_path_pt || 0)} ${t.egp}`,
                        })} ${t.plannerUi.afterPathFormulaExplain({
                          available: `${egp(stress.available_pt || 0)} ${t.egp}`,
                          upfront: `${egp(p.upfront_cost_pt || 0)} ${t.egp}`,
                          monthlyCost: `${egp(p.monthly_cost_pt || 0)} ${t.egp}`,
                          months: p.months ?? 0,
                          needed: `${egp(p.needed_pt || 0)} ${t.egp}`,
                          afterPath: `${egp(stress.left_after_path_pt || 0)} ${t.egp}`,
                          afterGoals: `${egp(stress.left_after_goals_pt || 0)} ${t.egp}`,
                          runway: stress.runway_months ?? "—",
                        })}`,
                      },
                    ] as const
                  ).map(({ label, s, align, help }) => (
                    <div
                      key={label}
                      className="border border-rule bg-surface rounded-control p-2.5 space-y-1"
                    >
                      <div className="flex items-center justify-between gap-1 font-medium text-ink">
                        <span>{label}</span>
                        <HelpPopover align={align} title={label} body={help} />
                      </div>
                      <div className="flex justify-between gap-2 text-muted">
                        <span>{t.plannerUi.afterPath}</span>
                        <MoneyValue
                          pt={s.left_after_path_pt || 0}
                          showUnit={false}
                          className={`font-semibold ${(s.left_after_path_pt || 0) < 0 ? "text-negative" : "text-ink"}`}
                        />
                      </div>
                      <div className="flex justify-between gap-2 text-muted">
                        <span>{t.plannerUi.afterGoals}</span>
                        <MoneyValue
                          pt={s.left_after_goals_pt || 0}
                          showUnit={false}
                          className={`font-semibold ${(s.left_after_goals_pt || 0) < 0 ? "text-negative" : "text-ink"}`}
                        />
                      </div>
                      <div className="flex justify-between gap-2 text-muted">
                        <span>{t.plannerUi.runway}</span>
                        <span className="num font-semibold text-ink">{s.runway_months ?? "—"}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <EmptyState
          message={t.noPaths}
          action={
            <Button size="sm" variant="primary" onClick={() => onOpenPath(null)}>
              {t.addPath}
            </Button>
          }
        />
      )}
    </Panel>
  );
}
