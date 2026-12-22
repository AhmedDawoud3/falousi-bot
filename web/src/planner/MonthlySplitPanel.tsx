import type { Dispatch, FormEvent, SetStateAction } from "react";
import { useLanguage } from "@/i18n";
import type { Goal } from "@/types/domain";
import { egp, fromEgpInput } from "@/ui/money";
import { Button, Field, Input, Panel, PanelHeader } from "@/ui/ui";
import { AiBudgetHelper } from "./IncomeSplitSheets";

export interface PlanFormState {
  income: string;
  free: string;
  fixed: string;
  invest: string;
  safety: string;
  goal_allocations: Record<string, string>;
}

export interface MonthlySplitPanelProps {
  activeGoals: Goal[];
  planForm: PlanFormState;
  setPlanForm: Dispatch<SetStateAction<PlanFormState>>;
  planDiff: number;
  savingPlan: boolean;
  onSavePlan: (e: FormEvent) => void;
}

export function MonthlySplitPanel({
  activeGoals,
  planForm,
  setPlanForm,
  planDiff,
  savingPlan,
  onSavePlan,
}: MonthlySplitPanelProps) {
  const { lang, t, tr } = useLanguage();
  return (
    <Panel className="lg:col-span-5">
      <PanelHeader title={t.monthlySplit} subtitle={t.monthlySplitDesc} />
      <form onSubmit={onSavePlan} className="space-y-3.5">
        <Field label={`${t.expectedIncome} (${t.egp})`}>
          <Input
            compact
            type="number"
            step="0.01"
            inputMode="decimal"
            value={planForm.income}
            onChange={(e) => setPlanForm((f) => ({ ...f, income: e.target.value }))}
            className="num"
          />
        </Field>
        <AiBudgetHelper
          incomeEgp={Number(planForm.income) || 0}
          mode="monthly"
          lang={lang}
          onApply={(res) => {
            const nextAllocs: Record<string, string> = {};
            for (const g of activeGoals) {
              nextAllocs[g.id] = fromEgpInput(res.goal_allocations?.[g.id] || 0);
            }
            setPlanForm((f) => ({
              ...f,
              free: fromEgpInput(res.free_pt),
              fixed: fromEgpInput(res.fixed_pt),
              invest: fromEgpInput(res.invest_pt),
              safety: fromEgpInput(res.safety_pt),
              goal_allocations: nextAllocs,
            }));
          }}
        />
        <div className="grid grid-cols-2 gap-3">
          <Field label={t.freeBudget}>
            <Input
              compact
              type="number"
              step="0.01"
              inputMode="decimal"
              value={planForm.free}
              onChange={(e) => setPlanForm((f) => ({ ...f, free: e.target.value }))}
              className="num"
            />
          </Field>
          <Field label={t.fixedBills}>
            <Input
              compact
              type="number"
              step="0.01"
              inputMode="decimal"
              value={planForm.fixed}
              onChange={(e) => setPlanForm((f) => ({ ...f, fixed: e.target.value }))}
              className="num"
            />
          </Field>
          <Field label={t.investmentsPart}>
            <Input
              compact
              type="number"
              step="0.01"
              inputMode="decimal"
              value={planForm.invest}
              onChange={(e) => setPlanForm((f) => ({ ...f, invest: e.target.value }))}
              className="num"
            />
          </Field>
          <Field label={t.safetyPart}>
            <Input
              compact
              type="number"
              step="0.01"
              inputMode="decimal"
              value={planForm.safety}
              onChange={(e) => setPlanForm((f) => ({ ...f, safety: e.target.value }))}
              className="num"
            />
          </Field>
        </div>

        {activeGoals.length > 0 && (
          <div className="pt-2 border-t border-rule space-y-2">
            <div className="text-xs font-medium text-muted">{t.plannerUi.allocations}</div>
            {activeGoals.map((g) => (
              <div key={g.id} className="grid grid-cols-12 gap-2 items-center">
                <span className="col-span-7 text-xs text-ink truncate">{tr(g.name)}</span>
                <div className="col-span-5">
                  <Input
                    compact
                    type="number"
                    step="0.01"
                    inputMode="decimal"
                    value={planForm.goal_allocations[g.id] ?? ""}
                    onChange={(e) =>
                      setPlanForm((f) => ({
                        ...f,
                        goal_allocations: { ...f.goal_allocations, [g.id]: e.target.value },
                      }))
                    }
                    className="num"
                  />
                </div>
              </div>
            ))}
          </div>
        )}

        <div className="pt-3 border-t border-rule flex items-center justify-between gap-3">
          <span
            className={`text-xs num font-medium ${
              Math.abs(planDiff) < 0.01
                ? "text-positive"
                : planDiff < 0
                  ? "text-negative"
                  : "text-muted"
            }`}
          >
            {Math.abs(planDiff) < 0.01
              ? t.balancedSplit
              : planDiff < 0
                ? `${t.overAssigned}: ${egp(Math.round(Math.abs(planDiff) * 100))} ${t.egp}`
                : `${t.unassigned}: ${egp(Math.round(planDiff * 100))} ${t.egp}`}
          </span>
          <Button type="submit" size="sm" variant="primary" disabled={savingPlan}>
            {savingPlan ? t.saving : t.savePlan}
          </Button>
        </div>
      </form>
    </Panel>
  );
}
