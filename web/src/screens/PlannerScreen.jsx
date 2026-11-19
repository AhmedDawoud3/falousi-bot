import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { IconCheck, IconPlus, IconTrash } from "../components/Icons.jsx";
import {
  Badge,
  Button,
  DividedStrip,
  EmptyState,
  ErrorBlock,
  Field,
  HelpPopover,
  Input,
  MoneyValue,
  PageHeader,
  Panel,
  PanelHeader,
  ProgressBar,
  Sheet,
  SkeletonRows,
  Textarea,
} from "../components/ui.jsx";
import { api, onDataChanged } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { egp, fromEgpInput } from "../lib/money.js";

function GoalSheet({ open, goal, onClose, onSaved }) {
  const { t } = useLanguage();
  const [name, setName] = useState("");
  const [price, setPrice] = useState("");
  const [priority, setPriority] = useState("1");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setName(goal?.name || "");
    setPrice(goal ? fromEgpInput(goal.price_pt) : "");
    setPriority(String(goal?.priority ?? 1));
  }, [open, goal]);

  async function save(e) {
    e.preventDefault();
    if (!name.trim() || !(Number(price) > 0)) return;
    setBusy(true);
    try {
      const body = { name: name.trim(), price: Number(price), priority: Number(priority) || 0 };
      if (goal?.id) {
        await api(`goals/${encodeURIComponent(goal.id)}`, { method: "PATCH", body });
      } else {
        await api("goals", { method: "POST", body });
      }
      onSaved?.();
      onClose?.();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={goal ? t.edit : t.addGoal}
      footer={
        <div className="flex items-center justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            {t.cancel}
          </Button>
          <Button variant="primary" disabled={busy || !name.trim() || !(Number(price) > 0)} onClick={save}>
            {busy ? t.saving : t.save}
          </Button>
        </div>
      }
    >
      <form onSubmit={save} className="space-y-4">
        <Field label={t.goalName}>
          <Input value={name} onChange={(e) => setName(e.target.value)} autoFocus />
        </Field>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <Field label={`${t.plannerUi.price} (${t.egp})`}>
            <Input type="number" step="0.01" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} className="num" />
          </Field>
          <Field label={t.plannerUi.priority}>
            <Input type="number" min="0" inputMode="numeric" value={priority} onChange={(e) => setPriority(e.target.value)} className="num" />
          </Field>
        </div>
      </form>
    </Sheet>
  );
}

function PathSheet({ open, pathItem, onClose, onSaved }) {
  const { t } = useLanguage();
  const [name, setName] = useState("");
  const [incomeEndDate, setIncomeEndDate] = useState("");
  const [monthlyCost, setMonthlyCost] = useState("");
  const [upfrontCost, setUpfrontCost] = useState("0");
  const [months, setMonths] = useState("6");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setName(pathItem?.name || "");
    setIncomeEndDate(pathItem?.income_end_date || "");
    setMonthlyCost(pathItem ? fromEgpInput(pathItem.monthly_cost_pt) : "");
    setUpfrontCost(pathItem ? fromEgpInput(pathItem.upfront_cost_pt) : "0");
    setMonths(String(pathItem?.months ?? 6));
    setNotes(pathItem?.notes || "");
  }, [open, pathItem]);

  async function save(e) {
    e.preventDefault();
    if (!name.trim() || !incomeEndDate) return;
    setBusy(true);
    try {
      const body = {
        name: name.trim(),
        income_end_date: incomeEndDate,
        monthly_cost: Number(monthlyCost) || 0,
        upfront_cost: Number(upfrontCost) || 0,
        months: Number(months) || 1,
        notes: notes.trim(),
      };
      if (pathItem?.id) {
        await api(`paths/${encodeURIComponent(pathItem.id)}`, { method: "PATCH", body });
      } else {
        await api("paths", { method: "POST", body });
      }
      onSaved?.();
      onClose?.();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={pathItem ? t.edit : t.addPath}
      footer={
        <div className="flex items-center justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            {t.cancel}
          </Button>
          <Button variant="primary" disabled={busy || !name.trim() || !incomeEndDate} onClick={save}>
            {busy ? t.saving : t.save}
          </Button>
        </div>
      }
    >
      <form onSubmit={save} className="space-y-4">
        <Field label={t.pathName}>
          <Input value={name} onChange={(e) => setName(e.target.value)} autoFocus />
        </Field>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <Field label={t.plannerUi.incomeEnds}>
            <Input type="date" value={incomeEndDate} onChange={(e) => setIncomeEndDate(e.target.value)} className="num" dir="ltr" />
          </Field>
          <Field label={t.plannerUi.months}>
            <Input type="number" min="1" max="120" inputMode="numeric" value={months} onChange={(e) => setMonths(e.target.value)} className="num" />
          </Field>
          <Field label={`${t.plannerUi.monthlyCost} (${t.egp})`}>
            <Input type="number" step="0.01" inputMode="decimal" value={monthlyCost} onChange={(e) => setMonthlyCost(e.target.value)} className="num" />
          </Field>
          <Field label={`${t.plannerUi.upfrontCost} (${t.egp})`}>
            <Input type="number" step="0.01" inputMode="decimal" value={upfrontCost} onChange={(e) => setUpfrontCost(e.target.value)} className="num" />
          </Field>
        </div>
        <Field label={t.plannerUi.notes}>
          <Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
      </form>
    </Sheet>
  );
}

function AiBudgetHelper({ incomeEgp, mode, lang, onApply }) {
  const { t } = useLanguage();
  const [noteOpen, setNoteOpen] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [explanation, setExplanation] = useState("");

  async function calculate() {
    const val = Number(incomeEgp) || 0;
    if (val <= 0) {
      toast.message(t.plannerUi.enterIncomeFirst);
      return;
    }
    setBusy(true);
    try {
      const res = await api("planner/suggest", {
        method: "POST",
        body: { income: val, mode, note: note.trim(), lang },
      });
      onApply?.(res);
      if (res?.explanation) setExplanation(res.explanation);
    } catch (err) {
      toast.error(err?.message === "ai_cap" ? t.plannerUi.aiCapReached : t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button type="button" size="xs" variant="secondary" disabled={busy} onClick={calculate}>
          {busy ? t.plannerUi.calculating : t.plannerUi.calcWithAi}
        </Button>
        <button
          type="button"
          onClick={() => setNoteOpen((v) => !v)}
          className="text-xs text-muted hover:text-ink underline-offset-2 hover:underline"
        >
          + {t.plannerUi.notes}
        </button>
      </div>

      {noteOpen && (
        <Input
          compact
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder={t.plannerUi.calcNotePlaceholder}
        />
      )}

      {explanation && (
        <div className="rounded-control border border-brand/30 bg-brand/5 px-3 py-2 text-xs text-ink flex items-start justify-between gap-2">
          <div>
            <div className="font-medium text-brand mb-0.5">{t.plannerUi.aiExplanation}</div>
            <p className="text-muted leading-relaxed">{explanation}</p>
          </div>
          <button
            type="button"
            onClick={() => setExplanation("")}
            aria-label={t.cancel}
            className="text-faint hover:text-ink shrink-0"
          >
            ✕
          </button>
        </div>
      )}
    </div>
  );
}

function SplitIncomeSheet({ open, incomeItem, goals = [], onClose, onSaved }) {
  const { lang, t, tr } = useLanguage();
  const [free, setFree] = useState("");
  const [fixed, setFixed] = useState("");
  const [invest, setInvest] = useState("");
  const [safety, setSafety] = useState("");
  const [goalAmounts, setGoalAmounts] = useState({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open || !incomeItem) return;
    const pre = incomeItem.prefill || {};
    setFree(fromEgpInput(pre.free_pt));
    setFixed(fromEgpInput(pre.fixed_pt));
    setInvest(fromEgpInput(pre.invest_pt));
    setSafety(fromEgpInput(pre.safety_pt));
    const gMap = {};
    for (const g of goals) {
      gMap[g.id] = fromEgpInput(pre.goals?.[g.id] || 0);
    }
    setGoalAmounts(gMap);
  }, [open, incomeItem, goals]);

  if (!incomeItem) return null;

  const totalIncome = (incomeItem.amount_pt || 0) / 100;
  const allocated =
    (Number(free) || 0) +
    (Number(fixed) || 0) +
    (Number(invest) || 0) +
    (Number(safety) || 0) +
    Object.values(goalAmounts).reduce((s, v) => s + (Number(v) || 0), 0);
  const diff = totalIncome - allocated;

  async function save(e) {
    e.preventDefault();
    if (diff < -0.01) return;
    setBusy(true);
    try {
      const cleanGoals = {};
      for (const [k, v] of Object.entries(goalAmounts)) {
        if (Number(v) > 0) cleanGoals[k] = Number(v);
      }
      await api(`income/${encodeURIComponent(incomeItem.id)}/split`, {
        method: "POST",
        body: {
          free: Number(free) || 0,
          fixed: Number(fixed) || 0,
          invest: Number(invest) || 0,
          safety: Number(safety) || 0,
          goals: cleanGoals,
        },
      });
      onSaved?.();
      onClose?.();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={t.incomeUi.splitTitle}
      subtitle={`${incomeItem.note || ""} · ${egp(incomeItem.amount_pt)} ${t.egp}`}
      footer={
        <div className="flex items-center justify-between gap-3">
          <div className={`text-xs num ${diff < -0.01 ? "text-negative font-semibold" : "text-muted"}`}>
            {diff < -0.01
              ? `${t.incomeUi.overIncome} ${egp(Math.round(Math.abs(diff) * 100))} ${t.egp}`
              : `${t.incomeUi.unassigned}: ${egp(Math.round(Math.max(0, diff) * 100))} ${t.egp}`}
          </div>
          <div className="flex items-center gap-2">
            <Button variant="ghost" onClick={onClose}>
              {t.cancel}
            </Button>
            <Button variant="primary" disabled={busy || diff < -0.01} onClick={save}>
              {busy ? t.saving : t.incomeUi.saveSplit}
            </Button>
          </div>
        </div>
      }
    >
      <form onSubmit={save} className="space-y-4">
        <AiBudgetHelper
          incomeEgp={totalIncome}
          mode="income"
          lang={lang}
          onApply={(res) => {
            setFree(fromEgpInput(res.free_pt));
            setFixed(fromEgpInput(res.fixed_pt));
            setInvest(fromEgpInput(res.invest_pt));
            setSafety(fromEgpInput(res.safety_pt));
            const nextGoals = {};
            for (const g of goals) {
              nextGoals[g.id] = fromEgpInput(res.goal_allocations?.[g.id] || 0);
            }
            setGoalAmounts(nextGoals);
          }}
        />
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <Field label={t.freeBudget}>
            <Input type="number" step="0.01" inputMode="decimal" value={free} onChange={(e) => setFree(e.target.value)} className="num" />
          </Field>
          <Field label={t.fixedBills}>
            <Input type="number" step="0.01" inputMode="decimal" value={fixed} onChange={(e) => setFixed(e.target.value)} className="num" />
          </Field>
          <Field label={t.plannerUi.invest}>
            <Input type="number" step="0.01" inputMode="decimal" value={invest} onChange={(e) => setInvest(e.target.value)} className="num" />
          </Field>
          <Field label={t.plannerUi.safety}>
            <Input type="number" step="0.01" inputMode="decimal" value={safety} onChange={(e) => setSafety(e.target.value)} className="num" />
          </Field>
        </div>

        {goals.length > 0 && (
          <div className="pt-3 border-t border-rule space-y-2.5">
            <div className="text-xs font-medium text-muted">{t.plannerUi.allocations}</div>
            {goals.map((g) => (
              <div key={g.id} className="grid grid-cols-12 gap-2 items-center">
                <span className="col-span-7 text-sm text-ink truncate">{tr(g.name)}</span>
                <div className="col-span-5">
                  <Input
                    compact
                    type="number"
                    step="0.01"
                    inputMode="decimal"
                    value={goalAmounts[g.id] ?? ""}
                    onChange={(e) => setGoalAmounts((prev) => ({ ...prev, [g.id]: e.target.value }))}
                    className="num"
                  />
                </div>
              </div>
            ))}
          </div>
        )}
      </form>
    </Sheet>
  );
}

export function PlannerScreen() {
  const { lang, t, tr } = useLanguage();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [goalSheet, setGoalSheet] = useState({ open: false, goal: null });
  const [pathSheet, setPathSheet] = useState({ open: false, pathItem: null });
  const [splitTarget, setSplitTarget] = useState(null);

  // Plan editor state
  const [planForm, setPlanForm] = useState({
    income: "",
    free: "",
    fixed: "",
    invest: "",
    safety: "",
    goal_allocations: {},
  });
  const [savingPlan, setSavingPlan] = useState(false);

  const load = useCallback(async () => {
    try {
      setError("");
      const res = await api("planner");
      setData(res);
      const p = res?.plan || {};
      const gAllocs = {};
      for (const [gid, pt] of Object.entries(p.goal_allocations || {})) {
        gAllocs[gid] = fromEgpInput(pt);
      }
      setPlanForm({
        income: fromEgpInput(p.income_pt),
        free: fromEgpInput(p.free_pt),
        fixed: fromEgpInput(p.fixed_pt),
        invest: fromEgpInput(p.invest_pt),
        safety: fromEgpInput(p.safety_pt),
        goal_allocations: gAllocs,
      });
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [t.loadFailed]);

  useEffect(() => {
    load();
    return onDataChanged(load);
  }, [load]);

  async function savePlan(e) {
    e.preventDefault();
    if (!data?.month) return;
    setSavingPlan(true);
    try {
      const goalAllocs = {};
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
      load();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setSavingPlan(false);
    }
  }

  async function toggleGoalBought(goal) {
    try {
      await api(`goals/${encodeURIComponent(goal.id)}`, {
        method: "PATCH",
        body: { status: goal.status === "bought" ? "active" : "bought" },
      });
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function deleteGoal(goal) {
    try {
      await api(`goals/${encodeURIComponent(goal.id)}`, { method: "DELETE" });
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function deletePath(pathItem) {
    try {
      await api(`paths/${encodeURIComponent(pathItem.id)}`, { method: "DELETE" });
      load();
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

  const planner = data || {};
  const money = planner.money || {};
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
            <Button size="sm" variant="secondary" onClick={() => setPathSheet({ open: true, pathItem: null })}>
              <IconPlus className="w-4 h-4" />
              <span>{t.addPath}</span>
            </Button>
            <Button size="sm" variant="primary" onClick={() => setGoalSheet({ open: true, goal: null })}>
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
          { key: "inv", label: t.investmentsPart, value: egp(money.investments_pt || 0), unit: t.egp },
          { key: "save", label: t.savedSoFar + " / mo", value: egp(planner.monthly_saving_pt || 0), unit: t.egp },
        ]}
      />

      {/* Income Mode: Unsplit Queue */}
      {planner.budget_mode === "income" && (
        <Panel>
          <PanelHeader title={t.incomeUi.unsplitTitle} subtitle={t.incomeUi.unsplitDesc} />
          {unsplit.length > 0 ? (
            <div className="divide-y divide-rule">
              {unsplit.map((item) => (
                <div key={item.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-ink">{tr(item.note || t.kinds.income)}</span>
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
                  <div key={sp.id} className="py-2 flex flex-wrap items-center justify-between gap-2">
                    <span className="num text-muted" dir="ltr">
                      {sp.date} · {t.incomeUi.sources[sp.source] || sp.source}
                    </span>
                    <div className="flex flex-wrap items-center gap-3 text-ink num">
                      <span>{t.freeBudget}: {egp(sp.free_pt)}</span>
                      <span>{t.fixedBills}: {egp(sp.fixed_pt)}</span>
                      <span>{t.plannerUi.invest}: {egp(sp.invest_pt)}</span>
                      <span>{t.plannerUi.safety}: {egp(sp.safety_pt)}</span>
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
              <Button size="xs" variant="secondary" onClick={() => setGoalSheet({ open: true, goal: null })}>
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
                        <span className="text-sm font-semibold text-ink truncate">{tr(goal.name)}</span>
                        <Badge tone={goal.ready ? "positive" : "neutral"}>
                          {goal.ready ? t.plannerUi.ready : goal.ready_month ? `${t.plannerUi.readyBy} ${goal.ready_month}` : `${pct}%`}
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

                    <ProgressBar value={saved} max={Math.max(1, price)} tone={goal.ready ? "positive" : "brand"} />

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
                <Button size="sm" variant="primary" onClick={() => setGoalSheet({ open: true, goal: null })}>
                  {t.addGoal}
                </Button>
              }
            />
          )}

          {boughtGoals.length > 0 && (
            <div className="mt-4 pt-3 border-t border-rule space-y-2">
              <div className="text-xs font-medium text-faint">{t.boughtGoals}</div>
              {boughtGoals.map((g) => (
                <div key={g.id} className="flex items-center justify-between text-xs text-muted py-1">
                  <span>{tr(g.name)}</span>
                  <div className="flex items-center gap-2">
                    <MoneyValue pt={g.price_pt} />
                    <button type="button" onClick={() => toggleGoalBought(g)} className="text-brand hover:underline">
                      ↩
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Panel>

        {planner.budget_mode !== "income" && (
        <Panel className="lg:col-span-5">
          <PanelHeader title={t.monthlySplit} subtitle={t.monthlySplitDesc} />
          <form onSubmit={savePlan} className="space-y-3.5">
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
                const nextAllocs = {};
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
        )}
      </div>

      {/* Income & Runway Stress Paths */}
      <Panel>
        <PanelHeader
          title={t.paths}
          subtitle={t.pathsDesc}
          action={
            <Button size="xs" variant="secondary" onClick={() => setPathSheet({ open: true, pathItem: null })}>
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
                <div key={p.id} className="border border-border rounded-panel p-4 space-y-3 bg-ground/40">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="text-sm font-semibold text-ink">{tr(p.name)}</div>
                      <div className="text-xs text-faint num mt-0.5" dir="ltr">
                        {t.plannerUi.incomeEnds}: {p.income_end_date} · {p.salaries_left ?? 0} {t.plannerUi.salariesLeft}
                      </div>
                    </div>
                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        onClick={() => setPathSheet({ open: true, pathItem: p })}
                        className="h-7 px-2 rounded-control border border-border text-xs text-muted hover:text-ink"
                      >
                        {t.edit}
                      </button>
                      <button
                        type="button"
                        onClick={() => deletePath(p)}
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
                      <span className="text-faint block">{t.plannerUi.needed} ({p.months}m)</span>
                      <MoneyValue pt={p.needed_pt || 0} className="font-semibold text-ink" />
                    </div>
                    <div>
                      <span className="text-faint block">{t.plannerUi.monthlyCost}</span>
                      <MoneyValue pt={p.monthly_cost_pt || 0} className="font-semibold text-ink" />
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2.5 text-xs">
                    {[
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
                    ].map(({ label, s, align, help }) => (
                      <div key={label} className="border border-rule bg-surface rounded-control p-2.5 space-y-1">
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
              <Button size="sm" variant="primary" onClick={() => setPathSheet({ open: true, pathItem: null })}>
                {t.addPath}
              </Button>
            }
          />
        )}
      </Panel>

      <GoalSheet
        open={goalSheet.open}
        goal={goalSheet.goal}
        onClose={() => setGoalSheet({ open: false, goal: null })}
        onSaved={load}
      />

      <PathSheet
        open={pathSheet.open}
        pathItem={pathSheet.pathItem}
        onClose={() => setPathSheet({ open: false, pathItem: null })}
        onSaved={load}
      />

      <SplitIncomeSheet
        open={Boolean(splitTarget)}
        incomeItem={splitTarget}
        goals={activeGoals}
        onClose={() => setSplitTarget(null)}
        onSaved={load}
      />
    </div>
  );
}
