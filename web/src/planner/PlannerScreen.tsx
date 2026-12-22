import { type FormEvent, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { api, dataChangedMatches, getCached, onDataChanged } from "@/api/api";
import { useLanguage } from "@/i18n";
import type { Goal } from "@/types/domain";
import { IconCheck, IconPlus, IconTrash } from "@/ui/Icons";
import { egp, fromEgpInput } from "@/ui/money";
import {
  Badge,
  Button,
  DividedStrip,
  EmptyState,
  ErrorBlock,
  MoneyValue,
  PageHeader,
  Panel,
  PanelHeader,
  ProgressBar,
  SkeletonRows,
} from "@/ui/ui";

import { GoalSheet, PathSheet, type PlannerPathItem } from "./GoalAndPathSheets";
import { SplitIncomeSheet, type UnsplitIncomeItem } from "./IncomeSplitSheets";
import { MonthlySplitPanel, type PlanFormState } from "./MonthlySplitPanel";
import { PathsSection, type PlannerMoneySummary } from "./PathsSection";

const PLANNER_INVALIDATE_TAGS = ["planner", "home", "entries", "settings", "inbox", "restore"];

interface PlannerGoal extends Goal {
  ready?: boolean;
  ready_month?: string;
  monthly_pt?: number;
}

interface IncomeSplitRecord {
  id: string;
  date?: string;
  source?: string;
  free_pt?: number;
  fixed_pt?: number;
  invest_pt?: number;
  safety_pt?: number;
}

interface PlannerResponse {
  month?: string;
  budget_mode?: "monthly" | "income" | string;
  monthly_saving_pt?: number;
  money?: PlannerMoneySummary;
  plan?: {
    income_pt?: number;
    free_pt?: number;
    fixed_pt?: number;
    invest_pt?: number;
    safety_pt?: number;
    goal_allocations?: Record<string, number>;
  };
  goals?: PlannerGoal[];
  unsplit?: UnsplitIncomeItem[];
  splits?: IncomeSplitRecord[];
  paths?: PlannerPathItem[];
}

function planFormFromData(res?: PlannerResponse | null): PlanFormState {
  const p = res?.plan || {};
  const gAllocs: Record<string, string> = {};
  for (const [gid, pt] of Object.entries(p.goal_allocations || {})) {
    gAllocs[gid] = fromEgpInput(pt);
  }
  return {
    income: fromEgpInput(p.income_pt),
    free: fromEgpInput(p.free_pt),
    fixed: fromEgpInput(p.fixed_pt),
    invest: fromEgpInput(p.invest_pt),
    safety: fromEgpInput(p.safety_pt),
    goal_allocations: gAllocs,
  };
}

export function PlannerScreen() {
  const { t, tr } = useLanguage();
  const initialData = (getCached<PlannerResponse>("planner")?.data ||
    null) as PlannerResponse | null;
  const [data, setData] = useState<PlannerResponse | null>(() => initialData);
  const [loading, setLoading] = useState(() => !initialData);
  const [error, setError] = useState("");
  const [goalSheet, setGoalSheet] = useState<{ open: boolean; goal: PlannerGoal | null }>({
    open: false,
    goal: null,
  });
  const [pathSheet, setPathSheet] = useState<{ open: boolean; pathItem: PlannerPathItem | null }>({
    open: false,
    pathItem: null,
  });
  const [splitTarget, setSplitTarget] = useState<UnsplitIncomeItem | null>(null);

  // Plan editor state
  const [planForm, setPlanForm] = useState<PlanFormState>(() => planFormFromData(initialData));
  const [savingPlan, setSavingPlan] = useState(false);

  const load = useCallback(async () => {
    try {
      setError("");
      const res = await api<PlannerResponse>("planner");
      setData(res);
      setPlanForm(planFormFromData(res));
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [t.loadFailed]);

  useEffect(() => {
    load();
    return onDataChanged((e) => {
      if (dataChangedMatches(e, PLANNER_INVALIDATE_TAGS)) {
        load();
      }
    });
  }, [load]);

  async function savePlan(e: FormEvent) {
    e.preventDefault();
    if (!data?.month) return;
    setSavingPlan(true);
    try {
      const goalAllocs: Record<string, number> = {};
      for (const [gid, val] of Object.entries(planForm.goal_allocations)) {
        if (Number(val) > 0) goalAllocs[gid] = Number(val);
      }
      await api(`plans/${encodeURIComponent(data.month)}`, {
        method: "PUT",
        body: {
          income: Number(planForm.income) || 0,
          free: Number(planForm.free) || 0,
          fixed: Number(planForm.fixed) || 0,
          invest: Number(planForm.invest) || 0,
          safety: Number(planForm.safety) || 0,
          goal_allocations: goalAllocs,
        },
      });
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setSavingPlan(false);
    }
  }

  async function toggleGoalBought(goal: PlannerGoal) {
    try {
      await api(`goals/${encodeURIComponent(goal.id)}`, {
        method: "PATCH",
        body: { status: goal.status === "bought" ? "active" : "bought" },
      });
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function deleteGoal(goal: PlannerGoal) {
    try {
      await api(`goals/${encodeURIComponent(goal.id)}`, { method: "DELETE" });
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function deletePath(pathItem: PlannerPathItem) {
    try {
      await api(`paths/${encodeURIComponent(pathItem.id)}`, { method: "DELETE" });
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  if (loading && !data) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.planner} />
        <Panel>
          <SkeletonRows rows={6} />
        </Panel>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.planner} />
        <ErrorBlock message={error} onRetry={load} />
      </div>
    );
  }

  const planner: PlannerResponse = data || {};
  const money: PlannerMoneySummary = planner.money || {};
  const activeGoals = (planner.goals || []).filter((g) => g.status === "active");
  const boughtGoals = (planner.goals || []).filter((g) => g.status === "bought");
  const unsplit = planner.unsplit || [];
  const splits = planner.splits || [];
  const paths = planner.paths || [];

  const planTotalAllocated =
    (Number(planForm.free) || 0) +
    (Number(planForm.fixed) || 0) +
    (Number(planForm.invest) || 0) +
    (Number(planForm.safety) || 0) +
    Object.values(planForm.goal_allocations).reduce((s, v) => s + (Number(v) || 0), 0);
  const planIncome = Number(planForm.income) || 0;
  const planDiff = planIncome - planTotalAllocated;

  return (
    <div className="space-y-5">
      <PageHeader
        title={t.nav.planner}
        subtitle={t.navDesc.planner}
        meta={planner.month}
        actions={
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setPathSheet({ open: true, pathItem: null })}
            >
              <IconPlus className="w-4 h-4" />
              <span>{t.addPath}</span>
            </Button>
            <Button
              size="sm"
              variant="primary"
              onClick={() => setGoalSheet({ open: true, goal: null })}
            >
              <IconPlus className="w-4 h-4" />
              <span>{t.addGoal}</span>
            </Button>
          </div>
        }
      />

      <DividedStrip
        items={[
          { key: "nw", label: t.netWorth, value: egp(money.total_pt || 0), unit: t.egp },
          { key: "cash", label: t.cashAndBank, value: egp(money.cash_pt || 0), unit: t.egp },
          {
            key: "inv",
            label: t.investmentsPart,
            value: egp(money.investments_pt || 0),
            unit: t.egp,
          },
          {
            key: "save",
            label: `${t.savedSoFar} / mo`,
            value: egp(planner.monthly_saving_pt || 0),
            unit: t.egp,
          },
        ]}
      />

      {/* Income Mode: Unsplit Queue */}
      {planner.budget_mode === "income" && (
        <Panel>
          <PanelHeader title={t.incomeUi.unsplitTitle} subtitle={t.incomeUi.unsplitDesc} />
          {unsplit.length > 0 ? (
            <div className="divide-y divide-rule">
              {unsplit.map((item) => (
                <div
                  key={item.id}
                  className="py-3 flex flex-wrap items-center justify-between gap-3"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-ink">
                        {tr(item.note || t.kinds.income)}
                      </span>
                      {item.proposal && <Badge tone="brand">{t.incomeUi.proposalWaiting}</Badge>}
                    </div>
                    <div className="text-xs text-faint num mt-0.5" dir="ltr">
                      {item.date}
                    </div>
                  </div>
                  <div className="flex items-center gap-3 shrink-0">
                    <MoneyValue pt={item.amount_pt} className="text-sm font-semibold text-ink" />
                    <Button size="sm" variant="primary" onClick={() => setSplitTarget(item)}>
                      {t.incomeUi.split}
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState message={t.incomeUi.noUnsplit} />
          )}

          {splits.length > 0 && (
            <div className="mt-4 pt-4 border-t border-rule space-y-2">
              <div className="text-xs font-medium text-muted">{t.incomeUi.recentSplits}</div>
              <div className="divide-y divide-rule text-xs">
                {splits.map((sp) => (
                  <div
                    key={sp.id}
                    className="py-2 flex flex-wrap items-center justify-between gap-2"
                  >
                    <span className="num text-muted" dir="ltr">
                      {sp.date} · {(sp.source && t.incomeUi.sources[sp.source]) || sp.source}
                    </span>
                    <div className="flex flex-wrap items-center gap-3 text-ink num">
                      <span>
                        {t.freeBudget}: {egp(sp.free_pt)}
                      </span>
                      <span>
                        {t.fixedBills}: {egp(sp.fixed_pt)}
                      </span>
                      <span>
                        {t.plannerUi.invest}: {egp(sp.invest_pt)}
                      </span>
                      <span>
                        {t.plannerUi.safety}: {egp(sp.safety_pt)}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Panel>
      )}

      {/* Active Goals + Monthly Split Plan */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <Panel className={planner.budget_mode === "income" ? "lg:col-span-12" : "lg:col-span-7"}>
          <PanelHeader
            title={t.goals}
            action={
              <Button
                size="xs"
                variant="secondary"
                onClick={() => setGoalSheet({ open: true, goal: null })}
              >
                <IconPlus className="w-3.5 h-3.5" />
                <span>{t.addGoal}</span>
              </Button>
            }
          />
          {activeGoals.length > 0 ? (
            <div className="divide-y divide-rule">
              {activeGoals.map((goal) => {
                const price = goal.price_pt || 0;
                const saved = goal.saved_pt || 0;
                const pct = price > 0 ? Math.min(100, Math.round((saved / price) * 100)) : 0;
                return (
                  <div key={goal.id} className="py-3.5 first:pt-1 last:pb-1 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="text-sm font-semibold text-ink truncate">
                          {tr(goal.name)}
                        </span>
                        <Badge tone={goal.ready ? "positive" : "neutral"}>
                          {goal.ready
                            ? t.plannerUi.ready
                            : goal.ready_month
                              ? `${t.plannerUi.readyBy} ${goal.ready_month}`
                              : `${pct}%`}
                        </Badge>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={() => toggleGoalBought(goal)}
                          className="h-7 px-2 rounded-control border border-border text-xs text-muted hover:text-ink inline-flex items-center gap-1"
                        >
                          <IconCheck className="w-3.5 h-3.5" />
                          <span>{t.markBought}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setGoalSheet({ open: true, goal })}
                          className="h-7 px-2 rounded-control border border-border text-xs text-muted hover:text-ink"
                        >
                          {t.edit}
                        </button>
                        <button
                          type="button"
                          onClick={() => deleteGoal(goal)}
                          aria-label={t.delete}
                          className="h-7 px-2 rounded-control border border-border text-faint hover:text-negative"
                        >
                          <IconTrash className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>

                    <ProgressBar
                      value={saved}
                      max={Math.max(1, price)}
                      tone={goal.ready ? "positive" : "brand"}
                    />

                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted num">
                      <span>
                        {t.savedSoFar}: {egp(saved)} / {egp(price)} {t.egp}
                      </span>
                      <span>
                        {t.monthlyNeed}: {egp(goal.monthly_pt || 0)} {t.egp}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <EmptyState
              message={t.noGoals}
              action={
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => setGoalSheet({ open: true, goal: null })}
                >
                  {t.addGoal}
                </Button>
              }
            />
          )}

          {boughtGoals.length > 0 && (
            <div className="mt-4 pt-3 border-t border-rule space-y-2">
              <div className="text-xs font-medium text-faint">{t.boughtGoals}</div>
              {boughtGoals.map((g) => (
                <div
                  key={g.id}
                  className="flex items-center justify-between text-xs text-muted py-1"
                >
                  <span>{tr(g.name)}</span>
                  <div className="flex items-center gap-2">
                    <MoneyValue pt={g.price_pt} />
                    <button
                      type="button"
                      onClick={() => toggleGoalBought(g)}
                      className="text-brand hover:underline"
                    >
                      ↩
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Panel>

        {planner.budget_mode !== "income" && (
          <MonthlySplitPanel
            activeGoals={activeGoals}
            planForm={planForm}
            setPlanForm={setPlanForm}
            planDiff={planDiff}
            savingPlan={savingPlan}
            onSavePlan={savePlan}
          />
        )}
      </div>

      <PathsSection
        paths={paths}
        money={money}
        planner={planner}
        onOpenPath={(pathItem) => setPathSheet({ open: true, pathItem })}
        onDeletePath={deletePath}
      />

      <GoalSheet
        open={goalSheet.open}
        goal={goalSheet.goal}
        onClose={() => setGoalSheet({ open: false, goal: null })}
      />

      <PathSheet
        open={pathSheet.open}
        pathItem={pathSheet.pathItem}
        onClose={() => setPathSheet({ open: false, pathItem: null })}
      />

      <SplitIncomeSheet
        open={Boolean(splitTarget)}
        incomeItem={splitTarget}
        goals={activeGoals}
        onClose={() => setSplitTarget(null)}
      />
    </div>
  );
}
