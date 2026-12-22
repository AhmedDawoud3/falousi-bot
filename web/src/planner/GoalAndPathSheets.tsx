import { type FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";
import { api } from "@/api/api";
import { useLanguage } from "@/i18n";
import type { Goal } from "@/types/domain";
import { fromEgpInput } from "@/ui/money";
import { Button, Field, Input, Sheet, Textarea } from "@/ui/ui";

export interface PlannerPathItem {
  id: string;
  name: string;
  income_end_date?: string;
  salaries_left?: number;
  salaries_total_pt?: number;
  monthly_cost_pt?: number;
  upfront_cost_pt?: number;
  months?: number;
  needed_pt?: number;
  investments_down_pt?: number;
  notes?: string;
  normal?: PlannerPathScenario;
  investments_down?: PlannerPathScenario;
}

export interface PlannerPathScenario {
  available_pt?: number;
  left_after_path_pt?: number;
  left_after_goals_pt?: number;
  runway_months?: number | string | null;
}

export interface GoalSheetProps {
  open: boolean;
  goal?: Goal | null;
  onClose?: () => void;
  onSaved?: () => void;
}

export function GoalSheet({ open, goal, onClose, onSaved }: GoalSheetProps) {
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

  async function save(e?: FormEvent) {
    e?.preventDefault();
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
          <Button
            variant="primary"
            disabled={busy || !name.trim() || !(Number(price) > 0)}
            onClick={() => save()}
          >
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
            <Input
              type="number"
              step="0.01"
              inputMode="decimal"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
              className="num"
            />
          </Field>
          <Field label={t.plannerUi.priority}>
            <Input
              type="number"
              min="0"
              inputMode="numeric"
              value={priority}
              onChange={(e) => setPriority(e.target.value)}
              className="num"
            />
          </Field>
        </div>
      </form>
    </Sheet>
  );
}

export interface PathSheetProps {
  open: boolean;
  pathItem?: PlannerPathItem | null;
  onClose?: () => void;
  onSaved?: () => void;
}

export function PathSheet({ open, pathItem, onClose, onSaved }: PathSheetProps) {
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

  async function save(e?: FormEvent) {
    e?.preventDefault();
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
          <Button
            variant="primary"
            disabled={busy || !name.trim() || !incomeEndDate}
            onClick={() => save()}
          >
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
            <Input
              type="date"
              value={incomeEndDate}
              onChange={(e) => setIncomeEndDate(e.target.value)}
              className="num"
              dir="ltr"
            />
          </Field>
          <Field label={t.plannerUi.months}>
            <Input
              type="number"
              min="1"
              max="120"
              inputMode="numeric"
              value={months}
              onChange={(e) => setMonths(e.target.value)}
              className="num"
            />
          </Field>
          <Field label={`${t.plannerUi.monthlyCost} (${t.egp})`}>
            <Input
              type="number"
              step="0.01"
              inputMode="decimal"
              value={monthlyCost}
              onChange={(e) => setMonthlyCost(e.target.value)}
              className="num"
            />
          </Field>
          <Field label={`${t.plannerUi.upfrontCost} (${t.egp})`}>
            <Input
              type="number"
              step="0.01"
              inputMode="decimal"
              value={upfrontCost}
              onChange={(e) => setUpfrontCost(e.target.value)}
              className="num"
            />
          </Field>
        </div>
        <Field label={t.plannerUi.notes}>
          <Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
      </form>
    </Sheet>
  );
}
