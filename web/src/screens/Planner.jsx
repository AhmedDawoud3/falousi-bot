import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import clsx from "clsx";
import { useLanguage } from "../i18n.jsx";
import { api, fromEgp } from "../lib.js";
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

// Every figure here comes from the backend's planner (goal_view, path_figures). The screen only shows and edits.

export function Planner() {
  const [data, setData] = useState(null);

  const load = useCallback(() => {
    api("planner").then(setData).catch(() => {});
  }, []);

  useEffect(() => {
    load();
    const handler = () => load();
    window.addEventListener("falousi:data-changed", handler);
    return () => window.removeEventListener("falousi:data-changed", handler);
  }, [load]);

  if (!data) {
    return (
      <div className="space-y-4">
        <Panel><Skeleton rows={3} /></Panel>
        <Panel><Skeleton rows={4} /></Panel>
      </div>
    );
  }

  const activeGoals = (data.goals || []).filter((goal) => goal.status === "active");

  return (
    <div className="space-y-4">
      <Goals goals={data.goals || []} onChanged={load} />
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        <div className="lg:col-span-6 flex">
          <MonthlySplit key={data.month} month={data.month} plan={data.plan} goals={activeGoals} onChanged={load} />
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
  const p = t.plannerUi;
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(null);
  const [name, setName] = useState("");
  const [price, setPrice] = useState("");
  const [priority, setPriority] = useState("");
  const [busy, setBusy] = useState(false);

  function open(goal) {
    setEditing(goal);
    setName(goal?.name || "");
    setPrice(goal ? fromEgp(goal.price_pt) : "");
    setPriority(goal ? String(goal.priority ?? "") : "");
    setAdding(true);
  }

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    try {
      const body = { name, price, priority: Number(priority || 0) };
      await api(editing ? `goals/${editing.id}` : "goals", { method: editing ? "PATCH" : "POST", body });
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

  const shown = goals.filter((goal) => goal.status !== "dropped");

  return (
    <Section
      title={t.goals}
      action={
        <Button size="sm" onClick={() => open(null)}>
          <Icon name="plus" className="w-3.5 h-3.5" />
          {t.addGoal}
        </Button>
      }
    >
      {shown.length === 0 ? (
        <EmptyState
          message={t.noGoals}
          action={
            <Button variant="secondary" size="sm" onClick={() => open(null)}>
              <Icon name="plus" className="w-3.5 h-3.5" />
              {t.addGoal}
            </Button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {shown.map((goal) => {
            const pct = goal.price_pt ? Math.min(100, Math.round((goal.saved_pt / goal.price_pt) * 100)) : 0;
            return (
              <div key={goal.id} className="p-3.5 rounded-md bg-raised border border-rule flex flex-col justify-between gap-2.5">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="text-[13px] font-semibold text-ink">{tr(goal.name)}</div>
                    <div className="text-xs text-faint num mt-0.5">
                      {goal.ready ? (
                        <Badge tone="ok">{p.ready}</Badge>
                      ) : goal.ready_month ? (
                        `${p.readyBy}: ${goal.ready_month}`
                      ) : null}
                    </div>
                  </div>
                  <Button variant="ghost" size="xs" onClick={() => open(goal)}>
                    {t.edit}
                  </Button>
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs num">
                    <span className="font-semibold text-ink">
                      <Money pt={goal.saved_pt} />
                    </span>
                    <span className="text-muted">
                      / <Money pt={goal.price_pt} /> ({pct}%)
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-surface border border-line overflow-hidden">
                    <div className="h-full bg-brand" style={{ width: `${pct}%` }} />
                  </div>
                </div>

                <div className="flex items-center justify-between text-xs text-muted pt-1 border-t border-line">
                  <span>
                    {p.left} <Money pt={goal.left_pt} className="text-ink" />
                  </span>
                  <span>
                    <Money pt={goal.monthly_pt} className="font-semibold text-ink" /> {p.perMonth}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <Sheet open={adding} onClose={() => setAdding(false)} title={editing ? t.edit : t.addGoal}>
        <form onSubmit={submit} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t.goalName} className="sm:col-span-2">
              <Input value={name} onChange={(e) => setName(e.target.value)} required />
            </Field>
            <Field label={p.price}>
              <Input type="number" step="0.01" min="0.01" numeric required value={price} onChange={(e) => setPrice(e.target.value)} />
            </Field>
            <Field label={p.priority}>
              <Input type="number" step="1" numeric value={priority} onChange={(e) => setPriority(e.target.value)} />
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

function MonthlySplit({ month, plan, goals, onChanged }) {
  const { t, tr } = useLanguage();
  const p = t.plannerUi;
  const [values, setValues] = useState(() => ({
    income: fromEgp(plan.income_pt),
    free: fromEgp(plan.free_pt),
    fixed: fromEgp(plan.fixed_pt),
    invest: fromEgp(plan.invest_pt),
    safety: fromEgp(plan.safety_pt),
  }));
  const [allocations, setAllocations] = useState(() =>
    Object.fromEntries(goals.map((goal) => [goal.id, fromEgp(plan.goal_allocations?.[goal.id] || 0)]))
  );
  const [saving, setSaving] = useState(false);

  // Display only: the bar shows how much of the typed income the typed parts cover.
  const toPt = (val) => Math.round((Number(val) || 0) * 100);
  const goalsPt = Object.values(allocations).reduce((sum, val) => sum + toPt(val), 0);
  const parts = [
    ["free", toPt(values.free), "bg-brand", t.freeBudget],
    ["fixed", toPt(values.fixed), "bg-ink/75", t.fixedBills],
    ["goals", goalsPt, "bg-ink/50", t.goalsPart],
    ["invest", toPt(values.invest), "bg-ink/35", p.invest],
    ["safety", toPt(values.safety), "bg-ink/20", p.safety],
  ];
  const assignedPt = parts.reduce((sum, part) => sum + part[1], 0);
  const unassignedPt = toPt(values.income) - assignedPt;
  const denom = Math.max(toPt(values.income), assignedPt, 1);

  async function save(e) {
    e.preventDefault();
    setSaving(true);
    try {
      const body = Object.fromEntries(Object.entries(values).map(([key, val]) => [key, val || 0]));
      body.goal_allocations = Object.fromEntries(Object.entries(allocations).map(([id, val]) => [id, val || 0]));
      await api(`plans/${month}`, { method: "PUT", body });
      toast.success(t.saved);
      onChanged();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setSaving(false);
    }
  }

  const field = (key, label) => (
    <Field label={label} key={key}>
      <Input
        type="number"
        step="0.01"
        min="0"
        numeric
        value={values[key]}
        onChange={(e) => setValues((old) => ({ ...old, [key]: e.target.value }))}
      />
    </Field>
  );

  return (
    <Section title={`${t.monthlySplit} (${month})`} description={t.monthlySplitDesc} className="w-full flex flex-col justify-between">
      <form onSubmit={save} className="space-y-4">
        <div className="p-3 rounded-md bg-raised border border-rule space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-muted">
              {unassignedPt === 0 ? t.balancedSplit : unassignedPt > 0 ? t.unassigned : t.overAssigned}
            </span>
            <span className={clsx("font-semibold", unassignedPt < 0 ? "text-stop" : unassignedPt === 0 ? "text-brand" : "text-ink")}>
              <Money pt={Math.abs(unassignedPt)} animate />
            </span>
          </div>
          <div className="h-2.5 rounded-full bg-surface border border-line overflow-hidden flex">
            {parts.map(([key, pt, color, label]) => (
              <div key={key} className={clsx(color, "h-full transition-[width]")} style={{ width: `${Math.round((pt / denom) * 100)}%` }} title={label} />
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="sm:col-span-2">{field("income", t.expectedIncome)}</div>
          {field("free", t.freeBudget)}
          {field("fixed", t.fixedBills)}
          {field("invest", p.invest)}
          {field("safety", p.safety)}
        </div>

        {goals.length > 0 && (
          <div className="space-y-2">
            <div className="text-xs font-semibold text-muted">{p.allocations}</div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {goals.map((goal) => (
                <Field label={tr(goal.name)} key={goal.id}>
                  <Input
                    type="number"
                    step="0.01"
                    min="0"
                    numeric
                    value={allocations[goal.id] ?? ""}
                    onChange={(e) => setAllocations((old) => ({ ...old, [goal.id]: e.target.value }))}
                  />
                </Field>
              ))}
            </div>
          </div>
        )}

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
  const p = t.plannerUi;
  const empty = { name: "", income_end_date: "", monthly_cost: "", upfront_cost: "", months: "", notes: "" };
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState(empty);
  const [busy, setBusy] = useState(false);

  async function add(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await api("paths", {
        method: "POST",
        body: { ...form, monthly_cost: form.monthly_cost || 0, upfront_cost: form.upfront_cost || 0, months: Number(form.months || 0) },
      });
      toast.success(t.saved);
      setAdding(false);
      setForm(empty);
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

  const set = (key) => (e) => setForm((old) => ({ ...old, [key]: e.target.value }));

  const figures = (title, tone, f) => (
    <div className="p-2.5 rounded bg-surface border border-line space-y-1.5">
      <Badge tone={tone}>{title}</Badge>
      {[
        [p.available, f.available_pt],
        [p.afterPath, f.left_after_path_pt],
        [p.afterGoals, f.left_after_goals_pt],
      ].map(([label, pt]) => (
        <div key={label} className="flex items-center justify-between text-xs">
          <span className="text-muted">{label}</span>
          <Money pt={pt} signed={pt < 0} className={clsx("font-semibold", pt < 0 ? "text-stop" : "text-ink")} />
        </div>
      ))}
      {f.runway_months !== null && f.runway_months !== undefined && (
        <div className="flex items-center justify-between text-xs">
          <span className="text-muted">{p.runway}</span>
          <span className="num font-semibold text-ink">{f.runway_months}</span>
        </div>
      )}
    </div>
  );

  return (
    <Section
      title={t.paths}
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
            <div key={path.id} className="rounded-md bg-raised border border-rule p-3.5 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-[13px] font-semibold text-ink">{tr(path.name)}</div>
                  <div className="text-xs text-muted num mt-0.5 space-x-2 rtl:space-x-reverse">
                    {path.income_end_date && <span>{p.incomeEnds}: {path.income_end_date}</span>}
                    <span>{p.salariesLeft}: {path.salaries_left}</span>
                    <span>
                      {p.needed}: <Money pt={path.needed_pt} />
                    </span>
                  </div>
                  {path.notes && <p className="text-xs text-muted mt-1 whitespace-pre-line">{path.notes}</p>}
                </div>
                <button type="button" onClick={() => remove(path.id)} className="text-muted hover:text-stop p-1 rounded" aria-label={t.delete}>
                  <Icon name="trash" className="w-3.5 h-3.5" />
                </button>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {figures(p.normal, "brand", path.normal || {})}
                {figures(p.investmentsDown, "neutral", path.investments_down || {})}
              </div>
            </div>
          ))}
        </div>
      )}

      <Sheet open={adding} onClose={() => setAdding(false)} title={t.addPath}>
        <form onSubmit={add} className="space-y-4">
          <Field label={t.pathName}>
            <Input value={form.name} onChange={set("name")} required />
          </Field>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={p.incomeEnds}>
              <Input type="date" numeric value={form.income_end_date} onChange={set("income_end_date")} />
            </Field>
            <Field label={p.months}>
              <Input type="number" step="1" min="0" numeric value={form.months} onChange={set("months")} />
            </Field>
            <Field label={p.monthlyCost}>
              <Input type="number" step="0.01" min="0" numeric value={form.monthly_cost} onChange={set("monthly_cost")} />
            </Field>
            <Field label={p.upfrontCost}>
              <Input type="number" step="0.01" min="0" numeric value={form.upfront_cost} onChange={set("upfront_cost")} />
            </Field>
          </div>
          <Field label={p.notes}>
            <Input value={form.notes} onChange={set("notes")} />
          </Field>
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
