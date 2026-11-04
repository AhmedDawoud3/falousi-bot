import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { toast } from "sonner";
import clsx from "clsx";
import { useLanguage } from "../i18n.jsx";
import { api, formatNumber, fromEgp } from "../lib.js";
import {
  Badge,
  Button,
  EmptyState,
  Field,
  Icon,
  Input,
  Money,
  Panel,
  Section,
  Sheet,
  Skeleton,
} from "../ui.jsx";

function compoundSeries(monthlyEgp, annualPct, months = 36) {
  const r = annualPct / 100 / 12;
  let bal = 0;
  const out = [];
  for (let m = 1; m <= months; m++) {
    bal = (bal + monthlyEgp) * (1 + r);
    out.push(Math.round(bal));
  }
  return out;
}

export function Planner() {
  const { lang, t, tr } = useLanguage();
  const [data, setData] = useState(null);
  const [selectedPathId, setSelectedPathId] = useState("all");

  const load = useCallback(() => {
    api("planner").then(setData).catch(() => {});
  }, []);

  useEffect(() => {
    load();
    const handler = () => load();
    window.addEventListener("falousi:data-changed", handler);
    return () => window.removeEventListener("falousi:data-changed", handler);
  }, [load]);

  const fanSeries = useMemo(() => {
    const paths = data?.paths || [];
    if (!paths.length) return [];
    const active =
      selectedPathId === "all"
        ? paths
        : paths.filter((p) => String(p.id) === String(selectedPathId));
    const list = active.length ? active : paths;

    const rows = Array.from({ length: 36 }, (_, idx) => ({
      month: `M${idx + 1}`,
      m: idx + 1,
      bullEgp: 0,
      normalEgp: 0,
      stressEgp: 0,
      principalEgp: 0,
    }));

    for (const p of list) {
      const mEgp = (p.monthly_pt || 0) / 100;
      const baseRate = Number(p.annual_return_pct || 0);
      const bull = compoundSeries(mEgp, baseRate * 1.25, 36);
      const normal = compoundSeries(mEgp, baseRate, 36);
      const stress = compoundSeries(mEgp, baseRate * 0.75, 36);
      for (let i = 0; i < 36; i++) {
        rows[i].bullEgp += bull[i];
        rows[i].normalEgp += normal[i];
        rows[i].stressEgp += stress[i];
        rows[i].principalEgp += Math.round(mEgp * (i + 1));
      }
    }
    return rows;
  }, [data, selectedPathId]);

  if (!data) {
    return (
      <div className="space-y-4">
        <Panel><Skeleton rows={3} /></Panel>
        <Panel><Skeleton rows={4} /></Panel>
      </div>
    );
  }

  const paths = data.paths || [];
  const lastRow = fanSeries[fanSeries.length - 1];

  return (
    <div className="space-y-4">
      {/* 36-Month Scenario Fan Chart */}
      {fanSeries.length > 0 && (
        <Section
          title={t.pathsFanTitle}
          description={t.pathsFanDesc}
          action={
            <div className="inline-flex flex-wrap rounded-md bg-raised border border-line p-0.5 gap-0.5">
              <button
                type="button"
                onClick={() => setSelectedPathId("all")}
                className={clsx(
                  "px-2.5 py-1 rounded text-xs font-medium transition-colors",
                  selectedPathId === "all"
                    ? "bg-surface text-ink border border-line"
                    : "text-muted hover:text-ink"
                )}
              >
                {t.all} ({paths.length})
              </button>
              {paths.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => setSelectedPathId(String(p.id))}
                  className={clsx(
                    "px-2.5 py-1 rounded text-xs font-medium transition-colors truncate max-w-[150px]",
                    String(selectedPathId) === String(p.id)
                      ? "bg-surface text-ink border border-line"
                      : "text-muted hover:text-ink"
                  )}
                >
                  {tr(p.name)}
                </button>
              ))}
            </div>
          }
        >
          <div className="space-y-3">
            {lastRow && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                <div className="p-2.5 rounded-md bg-raised border border-rule">
                  <div className="text-xs text-muted">{t.principalOnly} (36m)</div>
                  <div className="text-sm font-bold text-ink num mt-0.5">
                    {formatNumber(lastRow.principalEgp, lang)} {t.currency}
                  </div>
                </div>
                <div className="p-2.5 rounded-md bg-raised border border-rule">
                  <div className="text-xs text-muted">{t.carefulPath} (P10 · 36m)</div>
                  <div className="text-sm font-bold text-wait num mt-0.5">
                    {formatNumber(lastRow.stressEgp, lang)} {t.currency}
                  </div>
                </div>
                <div className="p-2.5 rounded-md bg-raised border border-rule">
                  <div className="text-xs text-muted">{t.normalPath} (P50 · 36m)</div>
                  <div className="text-sm font-bold text-brand num mt-0.5">
                    {formatNumber(lastRow.normalEgp, lang)} {t.currency}
                  </div>
                </div>
                <div className="p-2.5 rounded-md bg-raised border border-rule">
                  <div className="text-xs text-muted">{t.bullPath} (P90 · 36m)</div>
                  <div className="text-sm font-bold text-ink num mt-0.5">
                    {formatNumber(lastRow.bullEgp, lang)} {t.currency}
                  </div>
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-4 text-xs text-muted">
              <span className="inline-flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-sm bg-chart-2" />
                {t.bullPath}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-sm bg-chart-1" />
                {t.normalPath}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-sm bg-chart-3" />
                {t.carefulPath}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-3 h-0.5 bg-chart-compare" />
                {t.principalOnly}
              </span>
            </div>

            <div className="h-64 w-full" dir="ltr">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={fanSeries} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                  <defs>
                    <linearGradient id="fanBullFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="var(--chart-2)" stopOpacity={0.22} />
                      <stop offset="100%" stopColor="var(--chart-2)" stopOpacity={0.02} />
                    </linearGradient>
                    <linearGradient id="fanNormalFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="var(--chart-1)" stopOpacity={0.25} />
                      <stop offset="100%" stopColor="var(--chart-1)" stopOpacity={0.03} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="var(--rule)" strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="month"
                    tick={{ fill: "var(--muted)", fontSize: 12 }}
                    axisLine={{ stroke: "var(--border)" }}
                    tickLine={false}
                    interval={2}
                  />
                  <YAxis
                    tick={{ fill: "var(--muted)", fontSize: 12 }}
                    axisLine={false}
                    tickLine={false}
                    width={56}
                    tickFormatter={(v) => `${Math.round(v / 1000)}k`}
                  />
                  <Tooltip
                    contentStyle={{
                      background: "var(--surface)",
                      border: "1px solid var(--border)",
                      borderRadius: "8px",
                      fontSize: "12px",
                    }}
                    formatter={(val, name) => [`${formatNumber(val, lang)} ${t.currency}`, name]}
                  />
                  <Area
                    type="monotone"
                    dataKey="bullEgp"
                    name={t.bullPath}
                    stroke="var(--chart-2)"
                    strokeWidth={1.75}
                    fill="url(#fanBullFill)"
                  />
                  <Area
                    type="monotone"
                    dataKey="normalEgp"
                    name={t.normalPath}
                    stroke="var(--chart-1)"
                    strokeWidth={2.25}
                    fill="url(#fanNormalFill)"
                  />
                  <Line
                    type="monotone"
                    dataKey="stressEgp"
                    name={t.carefulPath}
                    stroke="var(--chart-3)"
                    strokeWidth={1.75}
                    dot={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="principalEgp"
                    name={t.principalOnly}
                    stroke="var(--chart-compare)"
                    strokeDasharray="4 4"
                    strokeWidth={1.5}
                    dot={false}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>
        </Section>
      )}

      <Goals goals={data.goals || []} onChanged={load} />
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        <div className="lg:col-span-6 flex">
          <MonthlySplit month={data.month} plan={data.plan} onChanged={load} />
        </div>
        <div className="lg:col-span-6 flex">
          <Paths paths={data.paths || []} onChanged={load} />
        </div>
      </div>
    </div>
  );
}

function Goals({ goals, onChanged }) {
  const { t, tr } = useLanguage();
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(null);
  const [name, setName] = useState("");
  const [target, setTarget] = useState("");
  const [saved, setSaved] = useState("");
  const [targetDate, setTargetDate] = useState("");
  const [busy, setBusy] = useState(false);

  function openNew() {
    setEditing(null);
    setName("");
    setTarget("");
    setSaved("");
    setTargetDate("");
    setAdding(true);
  }

  function openEdit(goal) {
    setEditing(goal);
    setName(goal.name);
    setTarget(fromEgp(goal.target_pt));
    setSaved(fromEgp(goal.saved_pt));
    setTargetDate(goal.target_date || "");
    setAdding(true);
  }

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    try {
      if (editing) {
        await api(`goals/${editing.id}`, {
          method: "PATCH",
          body: { name, target, saved, target_date: targetDate },
        });
      } else {
        await api("goals", {
          method: "POST",
          body: { name, target, saved: saved || 0, target_date: targetDate },
        });
      }
      toast.success(t.saved);
      setAdding(false);
      onChanged();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setBusy(false);
    }
  }

  async function remove(id) {
    setBusy(true);
    try {
      await api(`goals/${id}`, { method: "DELETE" });
      toast.success(t.delete);
      setAdding(false);
      onChanged();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section
      title={t.goals}
      action={
        <Button size="sm" onClick={openNew}>
          <Icon name="plus" className="w-3.5 h-3.5" />
          {t.addGoal}
        </Button>
      }
    >
      {goals.length === 0 ? (
        <EmptyState
          message={t.noGoals}
          action={
            <Button variant="secondary" size="sm" onClick={openNew}>
              <Icon name="plus" className="w-3.5 h-3.5" />
              {t.addGoal}
            </Button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {goals.map((goal) => {
            const pct = goal.target_pt
              ? Math.min(100, Math.round((goal.saved_pt / goal.target_pt) * 100))
              : 0;
            return (
              <div
                key={goal.id}
                className="p-3.5 rounded-md bg-raised border border-rule flex flex-col justify-between gap-2.5"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="text-[13px] font-semibold text-ink">{tr(goal.name)}</div>
                    {goal.target_date && (
                      <div className="text-xs text-faint num mt-0.5">
                        {t.targetDate}: {goal.target_date}
                      </div>
                    )}
                  </div>
                  <Button variant="ghost" size="xs" onClick={() => openEdit(goal)}>
                    <Icon name="edit" className="w-3.5 h-3.5" />
                    {t.edit}
                  </Button>
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs num">
                    <span className="font-semibold text-ink">
                      <Money pt={goal.saved_pt} />
                    </span>
                    <span className="text-muted">
                      / <Money pt={goal.target_pt} /> ({pct}%)
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-surface border border-line overflow-hidden">
                    <div className="h-full bg-brand" style={{ width: `${pct}%` }} />
                  </div>
                </div>

                <div className="flex items-center justify-between text-xs text-muted pt-1 border-t border-line">
                  <span>{t.monthlyNeed}</span>
                  <Money pt={goal.monthly_needed_pt} className="font-semibold text-ink" />
                </div>
              </div>
            );
          })}
        </div>
      )}

      <Sheet
        open={adding}
        onClose={() => setAdding(false)}
        title={editing ? t.edit : t.addGoal}
      >
        <form onSubmit={submit} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t.goalName} className="sm:col-span-2">
              <Input value={name} onChange={(e) => setName(e.target.value)} required />
            </Field>
            <Field label={t.target}>
              <Input
                type="number"
                step="0.01"
                min="0.01"
                numeric
                required
                value={target}
                onChange={(e) => setTarget(e.target.value)}
              />
            </Field>
            <Field label={t.savedSoFar}>
              <Input
                type="number"
                step="0.01"
                min="0"
                numeric
                value={saved}
                onChange={(e) => setSaved(e.target.value)}
              />
            </Field>
            <Field label={t.targetDate} className="sm:col-span-2">
              <Input
                type="date"
                numeric
                value={targetDate}
                onChange={(e) => setTargetDate(e.target.value)}
              />
            </Field>
          </div>
          <div className="flex items-center justify-between gap-2 pt-3 border-t border-line">
            {editing ? (
              <Button variant="danger" onClick={() => remove(editing.id)} disabled={busy}>
                <Icon name="trash" className="w-3.5 h-3.5" />
                {t.delete}
              </Button>
            ) : (
              <span />
            )}
            <div className="flex items-center gap-2">
              <Button variant="secondary" onClick={() => setAdding(false)}>
                {t.cancel}
              </Button>
              <Button type="submit" disabled={busy}>
                {busy ? t.saving : t.save}
              </Button>
            </div>
          </div>
        </form>
      </Sheet>
    </Section>
  );
}

function MonthlySplit({ month, plan, onChanged }) {
  const { t } = useLanguage();
  const [income, setIncome] = useState(() => fromEgp(plan.income_pt));
  const [free, setFree] = useState(() => fromEgp(plan.free_pt));
  const [fixed, setFixed] = useState(() => fromEgp(plan.fixed_pt));
  const [goals, setGoals] = useState(() => fromEgp(plan.goals_pt));
  const [investments, setInvestments] = useState(() => fromEgp(plan.investments_pt));
  const [saving, setSaving] = useState(false);

  const toPt = (val) => Math.round((Number(val) || 0) * 100);
  const incomePt = toPt(income);
  const freePt = toPt(free);
  const fixedPt = toPt(fixed);
  const goalsPt = toPt(goals);
  const invPt = toPt(investments);
  const assignedPt = freePt + fixedPt + goalsPt + invPt;
  const unassignedPt = incomePt - assignedPt;
  const denom = Math.max(incomePt, assignedPt, 1);

  async function save(e) {
    e.preventDefault();
    setSaving(true);
    try {
      await api(`plans/${month}`, {
        method: "PUT",
        body: {
          income: income || 0,
          free: free || 0,
          fixed: fixed || 0,
          goals: goals || 0,
          investments: investments || 0,
        },
      });
      toast.success(t.saved);
      onChanged();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Section
      title={`${t.monthlySplit} (${month})`}
      description={t.monthlySplitDesc}
      className="w-full flex flex-col justify-between"
    >
      <form onSubmit={save} className="space-y-4">
        {/* Stacked visual allocation bar */}
        <div className="p-3 rounded-md bg-raised border border-rule space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-muted">
              {unassignedPt === 0
                ? t.balancedSplit
                : unassignedPt > 0
                ? t.unassigned
                : t.overAssigned}
            </span>
            <span
              className={clsx(
                "font-semibold",
                unassignedPt < 0 ? "text-stop" : unassignedPt === 0 ? "text-brand" : "text-ink"
              )}
            >
              <Money pt={Math.abs(unassignedPt)} animate />
            </span>
          </div>
          <div className="h-2.5 rounded-full bg-surface border border-line overflow-hidden flex">
            <div
              className="bg-brand h-full transition-[width]"
              style={{ width: `${Math.round((freePt / denom) * 100)}%` }}
              title={t.freeBudget}
            />
            <div
              className="bg-ink/75 h-full transition-[width]"
              style={{ width: `${Math.round((fixedPt / denom) * 100)}%` }}
              title={t.fixedBills}
            />
            <div
              className="bg-ink/45 h-full transition-[width]"
              style={{ width: `${Math.round((goalsPt / denom) * 100)}%` }}
              title={t.goalsPart}
            />
            <div
              className="bg-ink/25 h-full transition-[width]"
              style={{ width: `${Math.round((invPt / denom) * 100)}%` }}
              title={t.investmentsPart}
            />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label={t.expectedIncome} className="sm:col-span-2">
            <Input
              type="number"
              step="0.01"
              min="0"
              numeric
              value={income}
              onChange={(e) => setIncome(e.target.value)}
            />
          </Field>
          <Field label={t.freeBudget}>
            <Input
              type="number"
              step="0.01"
              min="0"
              numeric
              value={free}
              onChange={(e) => setFree(e.target.value)}
            />
          </Field>
          <Field label={t.fixedBills}>
            <Input
              type="number"
              step="0.01"
              min="0"
              numeric
              value={fixed}
              onChange={(e) => setFixed(e.target.value)}
            />
          </Field>
          <Field label={t.goalsPart}>
            <Input
              type="number"
              step="0.01"
              min="0"
              numeric
              value={goals}
              onChange={(e) => setGoals(e.target.value)}
            />
          </Field>
          <Field label={t.investmentsPart}>
            <Input
              type="number"
              step="0.01"
              min="0"
              numeric
              value={investments}
              onChange={(e) => setInvestments(e.target.value)}
            />
          </Field>
        </div>

        <div className="flex justify-end pt-2 border-t border-rule">
          <Button type="submit" disabled={saving}>
            {saving ? t.saving : t.savePlan}
          </Button>
        </div>
      </form>
    </Section>
  );
}

function Paths({ paths, onChanged }) {
  const { t, tr } = useLanguage();
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [monthly, setMonthly] = useState("");
  const [annualReturn, setAnnualReturn] = useState("");
  const [busy, setBusy] = useState(false);

  async function add(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await api("paths", {
        method: "POST",
        body: {
          name,
          monthly: monthly || 0,
          annual_return_pct: Number(annualReturn || 0),
        },
      });
      toast.success(t.saved);
      setAdding(false);
      setName("");
      setMonthly("");
      setAnnualReturn("");
      onChanged();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setBusy(false);
    }
  }

  async function remove(id) {
    try {
      await api(`paths/${id}`, { method: "DELETE" });
      toast.success(t.delete);
      onChanged();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  return (
    <Section
      title={t.paths}
      description={t.pathsDesc}
      className="w-full flex flex-col justify-between"
      action={
        <Button variant="secondary" size="sm" onClick={() => setAdding(true)}>
          <Icon name="plus" className="w-3.5 h-3.5" />
          {t.addPath}
        </Button>
      }
    >
      {paths.length === 0 ? (
        <EmptyState
          message={t.noPaths}
          action={
            <Button variant="secondary" size="sm" onClick={() => setAdding(true)}>
              <Icon name="plus" className="w-3.5 h-3.5" />
              {t.addPath}
            </Button>
          }
        />
      ) : (
        <div className="space-y-3">
          {paths.map((path) => (
            <div
              key={path.id}
              className="rounded-md bg-raised border border-rule p-3.5 space-y-3"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-[13px] font-semibold text-ink">{tr(path.name)}</div>
                  <div className="text-xs text-muted num mt-0.5">
                    <Money pt={path.monthly_pt} /> / mo · {path.annual_return_pct}%
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => remove(path.id)}
                  className="text-muted hover:text-stop p-1 rounded"
                  aria-label={t.delete}
                >
                  <Icon name="trash" className="w-3.5 h-3.5" />
                </button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div className="p-2.5 rounded bg-surface border border-line space-y-1.5">
                  <Badge tone="brand">{t.normalPath}</Badge>
                  <div className="flex items-center justify-between text-xs pt-1">
                    <span className="text-muted">{t.afterOneYear}</span>
                    <Money pt={path.normal_1y_pt} className="font-semibold text-ink" />
                  </div>
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-muted">{t.afterThreeYears}</span>
                    <Money pt={path.normal_3y_pt} className="font-semibold text-brand" />
                  </div>
                </div>

                <div className="p-2.5 rounded bg-surface border border-line space-y-1.5">
                  <Badge tone="neutral">{t.carefulPath}</Badge>
                  <div className="flex items-center justify-between text-xs pt-1">
                    <span className="text-muted">{t.afterOneYear}</span>
                    <Money pt={path.careful_1y_pt} className="font-semibold text-ink" />
                  </div>
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-muted">{t.afterThreeYears}</span>
                    <Money pt={path.careful_3y_pt} className="font-semibold text-ink" />
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      <Sheet open={adding} onClose={() => setAdding(false)} title={t.addPath}>
        <form onSubmit={add} className="space-y-4">
          <Field label={t.pathName}>
            <Input value={name} onChange={(e) => setName(e.target.value)} required />
          </Field>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t.monthlyContribution}>
              <Input
                type="number"
                step="0.01"
                min="0"
                numeric
                required
                value={monthly}
                onChange={(e) => setMonthly(e.target.value)}
              />
            </Field>
            <Field label={t.expectedReturn}>
              <Input
                type="number"
                step="0.1"
                numeric
                required
                value={annualReturn}
                onChange={(e) => setAnnualReturn(e.target.value)}
              />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-line">
            <Button variant="secondary" onClick={() => setAdding(false)}>
              {t.cancel}
            </Button>
            <Button type="submit" disabled={busy}>
              {busy ? t.saving : t.save}
            </Button>
          </div>
        </form>
      </Sheet>
    </Section>
  );
}
