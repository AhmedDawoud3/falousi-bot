import { type FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";
import { api } from "@/api/api";
import { useLanguage } from "@/i18n";
import type { Goal, Language } from "@/types/domain";
import { egp, fromEgpInput } from "@/ui/money";
import { Button, Field, Input, Sheet } from "@/ui/ui";

export interface BudgetSuggestion {
  free_pt?: number;
  fixed_pt?: number;
  invest_pt?: number;
  safety_pt?: number;
  goal_allocations?: Record<string, number>;
  explanation?: string;
}

export interface UnsplitIncomeItem {
  id: string;
  note?: string;
  date?: string;
  amount_pt?: number;
  proposal?: boolean;
  prefill?: {
    free_pt?: number;
    fixed_pt?: number;
    invest_pt?: number;
    safety_pt?: number;
    goals?: Record<string, number>;
  };
}

export interface AiBudgetHelperProps {
  incomeEgp: number | string;
  mode: "monthly" | "income" | string;
  lang: Language;
  onApply?: (res: BudgetSuggestion) => void;
}

export function AiBudgetHelper({ incomeEgp, mode, lang, onApply }: AiBudgetHelperProps) {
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
      const res = await api<BudgetSuggestion>("planner/suggest", {
        method: "POST",
        body: { income: val, mode, note: note.trim(), lang },
      });
      onApply?.(res);
      if (res?.explanation) setExplanation(res.explanation);
    } catch (err) {
      const message = err instanceof Error ? err.message : "";
      toast.error(message === "ai_cap" ? t.plannerUi.aiCapReached : t.chatUi.failed);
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

export interface SplitIncomeSheetProps {
  open: boolean;
  incomeItem?: UnsplitIncomeItem | null;
  goals?: Goal[];
  onClose?: () => void;
  onSaved?: () => void;
}

export function SplitIncomeSheet({
  open,
  incomeItem,
  goals = [],
  onClose,
  onSaved,
}: SplitIncomeSheetProps) {
  const { lang, t, tr } = useLanguage();
  const [free, setFree] = useState("");
  const [fixed, setFixed] = useState("");
  const [invest, setInvest] = useState("");
  const [safety, setSafety] = useState("");
  const [goalAmounts, setGoalAmounts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open || !incomeItem) return;
    const pre = incomeItem.prefill || {};
    setFree(fromEgpInput(pre.free_pt));
    setFixed(fromEgpInput(pre.fixed_pt));
    setInvest(fromEgpInput(pre.invest_pt));
    setSafety(fromEgpInput(pre.safety_pt));
    const gMap: Record<string, string> = {};
    for (const g of goals) {
      gMap[g.id] = fromEgpInput(pre.goals?.[g.id] || 0);
    }
    setGoalAmounts(gMap);
  }, [open, incomeItem, goals]);

  if (!incomeItem) return null;
  const activeIncomeItem = incomeItem;

  const totalIncome = (activeIncomeItem.amount_pt || 0) / 100;
  const allocated =
    (Number(free) || 0) +
    (Number(fixed) || 0) +
    (Number(invest) || 0) +
    (Number(safety) || 0) +
    Object.values(goalAmounts).reduce((s, v) => s + (Number(v) || 0), 0);
  const diff = totalIncome - allocated;

  async function save(e?: FormEvent) {
    e?.preventDefault();
    if (diff < -0.01) return;
    setBusy(true);
    try {
      const cleanGoals: Record<string, number> = {};
      for (const [k, v] of Object.entries(goalAmounts)) {
        if (Number(v) > 0) cleanGoals[k] = Number(v);
      }
      await api(`income/${encodeURIComponent(activeIncomeItem.id)}/split`, {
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
      subtitle={`${activeIncomeItem.note || ""} · ${egp(activeIncomeItem.amount_pt)} ${t.egp}`}
      footer={
        <div className="flex items-center justify-between gap-3">
          <div
            className={`text-xs num ${diff < -0.01 ? "text-negative font-semibold" : "text-muted"}`}
          >
            {diff < -0.01
              ? `${t.incomeUi.overIncome} ${egp(Math.round(Math.abs(diff) * 100))} ${t.egp}`
              : `${t.incomeUi.unassigned}: ${egp(Math.round(Math.max(0, diff) * 100))} ${t.egp}`}
          </div>
          <div className="flex items-center gap-2">
            <Button variant="ghost" onClick={onClose}>
              {t.cancel}
            </Button>
            <Button variant="primary" disabled={busy || diff < -0.01} onClick={() => save()}>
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
            const nextGoals: Record<string, string> = {};
            for (const g of goals) {
              nextGoals[g.id] = fromEgpInput(res.goal_allocations?.[g.id] || 0);
            }
            setGoalAmounts(nextGoals);
          }}
        />
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <Field label={t.freeBudget}>
            <Input
              type="number"
              step="0.01"
              inputMode="decimal"
              value={free}
              onChange={(e) => setFree(e.target.value)}
              className="num"
            />
          </Field>
          <Field label={t.fixedBills}>
            <Input
              type="number"
              step="0.01"
              inputMode="decimal"
              value={fixed}
              onChange={(e) => setFixed(e.target.value)}
              className="num"
            />
          </Field>
          <Field label={t.plannerUi.invest}>
            <Input
              type="number"
              step="0.01"
              inputMode="decimal"
              value={invest}
              onChange={(e) => setInvest(e.target.value)}
              className="num"
            />
          </Field>
          <Field label={t.plannerUi.safety}>
            <Input
              type="number"
              step="0.01"
              inputMode="decimal"
              value={safety}
              onChange={(e) => setSafety(e.target.value)}
              className="num"
            />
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
                    onChange={(e) =>
                      setGoalAmounts((prev) => ({ ...prev, [g.id]: e.target.value }))
                    }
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
