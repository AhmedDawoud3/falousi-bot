import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AXIS_PROPS, ChartLegend, ChartTooltipBox, GRID_PROPS } from "../components/ChartWidgets.jsx";
import { EditEntrySheet } from "../components/EntrySheet.jsx";
import { IconPlus } from "../components/Icons.jsx";
import { QuickCapture } from "../components/QuickCapture.jsx";
import {
  Badge,
  Button,
  CategoryPath,
  EmptyState,
  ErrorBlock,
  HelpPopover,
  Input,
  MoneyValue,
  PageHeader,
  Panel,
  PanelHeader,
  ProgressBar,
  SkeletonRows,
} from "../components/ui.jsx";
import { api, onDataChanged, onEntryEnriched, onEntryRemoved, onEntrySaved, uploadRestore } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { compactEgp, egp, egpNumber, entryWhen, kindTone } from "../lib/money.js";

function endPointLabel(text, targetIndex, color) {
  return (props) => {
    const { x, y, index, value } = props || {};
    if (index !== targetIndex || value == null || x == null || y == null) return null;
    return (
      <text x={x + 6} y={y + 3} fill={color} fontSize={10} fontWeight={500}>
        {text}
      </text>
    );
  };
}

export function HomeScreen({ onNavigate, onOpenNewEntry, onHomeLoaded }) {
  const { lang, t, tr } = useLanguage();
  const [home, setHome] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editingEntry, setEditingEntry] = useState(null);
  const [editFocus, setEditFocus] = useState("");
  const [enrichedIds, setEnrichedIds] = useState({});
  const [restoring, setRestoring] = useState(false);
  const [restoreResult, setRestoreResult] = useState(null);
  const [openingInput, setOpeningInput] = useState("");
  const [savingOpening, setSavingOpening] = useState(false);
  const [openHelp, setOpenHelp] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      const h = await api("home");
      setHome(h);
      onHomeLoaded?.(h);
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [onHomeLoaded, t.loadFailed]);

  useEffect(() => {
    load();
    return onDataChanged(load);
  }, [load]);

  useEffect(() => {
    const unsubSave = onEntrySaved((entry) => {
      setHome((prev) =>
        prev
          ? {
              ...prev,
              count: (prev.count || 0) + ((prev.recent || []).some((e) => e.id === entry.id) ? 0 : 1),
              recent: [entry, ...(prev.recent || []).filter((e) => e.id !== entry.id)],
            }
          : prev
      );
    });
    const unsubEnrich = onEntryEnriched((entry) => {
      setHome((prev) =>
        prev
          ? {
              ...prev,
              recent: (prev.recent || []).map((e) => (e.id === entry.id ? { ...e, ...entry } : e)),
            }
          : prev
      );
      setEnrichedIds((prev) => ({ ...prev, [entry.id]: true }));
      window.setTimeout(() => {
        setEnrichedIds((prev) => {
          const next = { ...prev };
          delete next[entry.id];
          return next;
        });
      }, 1800);
    });
    const unsubRemove = onEntryRemoved((id) => {
      setHome((prev) =>
        prev ? { ...prev, recent: (prev.recent || []).filter((e) => e.id !== id) } : prev
      );
    });
    return () => {
      unsubSave();
      unsubEnrich();
      unsubRemove();
    };
  }, []);

  async function handleRestoreFile(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || restoring) return;
    setRestoring(true);
    try {
      const res = await uploadRestore(file);
      setRestoreResult(res);
      const total = Object.values(res?.counts || {}).reduce((a, b) => a + b, 0);
      toast.success(t.restoreUi.done(total));
    } catch {
      toast.error(t.restoreUi.failed);
    } finally {
      setRestoring(false);
    }
  }

  if (loading && !home) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.home} />
        <Panel>
          <SkeletonRows rows={4} />
        </Panel>
      </div>
    );
  }

  if (error && !home) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.home} />
        <ErrorBlock message={error} onRetry={load} />
      </div>
    );
  }

  async function handleStartingBalance(e) {
    e.preventDefault();
    const parsed = Number(openingInput);
    if (openingInput === "" || Number.isNaN(parsed) || parsed < 0 || savingOpening) return;
    setSavingOpening(true);
    try {
      await api("pool/start", { method: "PUT", body: { amount: parsed } });
      toast.success(t.saved);
      setOpeningInput("");
      await load();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setSavingOpening(false);
    }
  }

  const data = home || {};
  const isIncomeMode = data.mode === "income";
  const isEmptyPool = isIncomeMode && data.pool_state === "empty";
  const guidance = data.guidance || {};
  const budgetPt = data.budget_pt || 0;
  const usedPt = data.used_pt || 0;
  const remainingPt = data.remaining_pt || 0;
  const overBudget = remainingPt < 0;
  const overProjected = !isIncomeMode && budgetPt > 0 && (guidance.projected_pt || 0) > budgetPt;

  const formula = data.formula || {};
  const formulaHelpText = isIncomeMode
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
  const paceHelpText = !isEmptyPool
    ? t.paceFormulaExplain({
        budget: `${egp(formula.budget_pt ?? budgetPt)} ${t.egp}`,
        days: formula.days_in_period ?? data.on_track?.days_in_period ?? data.on_track?.days_in_month ?? 30,
      })
    : "";
  const lastsHelpText =
    isIncomeMode && (guidance.pace_per_day_pt || 0) > 0 && guidance.runway_days != null
      ? t.incomeUi.lastsFormulaExplain({
          remaining: `${egp(guidance.remaining_pt ?? remainingPt)} ${t.egp}`,
          dailyPace: `${egp(guidance.pace_per_day_pt || 0)} ${t.egp}`,
          days: guidance.runway_days,
        })
      : "";
  const insightHelpText = t.homeInsightFormulaExplain({
    spent: `${egp(formula.spent_pt ?? usedPt)} ${t.egp}`,
    budget: `${egp(formula.budget_pt ?? budgetPt)} ${t.egp}`,
    remaining: `${egp(formula.remaining_pt ?? remainingPt)} ${t.egp}`,
    days: formula.days_in_period ?? data.on_track?.days_in_period ?? data.on_track?.days_in_month ?? 30,
  });

  const accounts = (data.accounts || []).filter((a) => !a.archived);
  const liquidAccounts = accounts.filter((a) => a.liquid !== false && a.type !== "investment");
  const investmentAccounts = accounts.filter((a) => a.type === "investment");
  const totalLiquidPt =
    data.liquid_pt != null
      ? data.liquid_pt
      : liquidAccounts.reduce((sum, a) => sum + (a.balance_pt || 0), 0);
  const liquidHelpText =
    liquidAccounts.length > 0
      ? t.homeAccountsFormulaExplain({
          breakdown: liquidAccounts.map((a) => `${tr(a.name)} (${egp(a.balance_pt || 0)})`).join(" + "),
          total: `${egp(totalLiquidPt)} ${t.egp}`,
        })
      : "";

  const activeGoals = (data.goals || []).filter((g) => g.status === "active").slice(0, 4);
  const recent = (data.recent || []).slice(0, 5);
  const pastDays = data.on_track?.days || [];
  const futureDays = !isEmptyPool ? (data.on_track?.future || []) : [];
  const todayIdx = pastDays.length - 1;
  const todayKey = pastDays.length > 0 ? pastDays[todayIdx].label || String(pastDays[todayIdx].day) : null;
  const burnSeries = [
    ...pastDays.map((d, idx) => ({
      day: d.label || String(d.day),
      actual: egpNumber(d.used_pt),
      pacePast: isEmptyPool ? null : egpNumber(d.pace_pt),
      paceFuture: !isEmptyPool && idx === todayIdx && futureDays.length > 0 ? egpNumber(d.pace_pt) : null,
    })),
    ...futureDays.map((f) => ({
      day: f.label || String(f.day),
      actual: null,
      pacePast: null,
      paceFuture: egpNumber(f.pace_pt),
    })),
  ];
  const paceSentence = !isEmptyPool
    ? (lang === "ar" ? data.on_track?.pace_sentence_ar : data.on_track?.pace_sentence_en) || ""
    : "";
  const paceStatus = data.on_track?.pace_status || "even";

  const ratioTone = overBudget ? "negative" : budgetPt > 0 && usedPt / budgetPt > 0.85 ? "warning" : "brand";

  return (
    <div className="space-y-5">
      <PageHeader
        title={t.nav.home}
        subtitle={t.navDesc.home}
        meta={data.month}
        actions={
          <Button variant="primary" size="sm" onClick={onOpenNewEntry} className="hidden sm:inline-flex">
            <IconPlus className="w-4 h-4" />
            <span>{t.addEntry}</span>
          </Button>
        }
      />

      <QuickCapture
        pending={data.pending || ""}
        pendingChoices={data.pending_choices || []}
        pendingType={data.pending_type || ""}
        readsScreenshots={Boolean(data.reads_screenshots)}
        onOpenForm={onOpenNewEntry}
        onEditEntry={(entry, field) => {
          setEditingEntry(entry);
          setEditFocus(field || "");
        }}
      />

      {(data.empty || restoreResult) && (
        <Panel>
          <PanelHeader title={t.restoreUi.title} subtitle={t.restoreUi.desc} />
          <div className="space-y-3">
            {data.empty && (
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
                    <ul className="space-y-1 font-mono text-[11px] text-muted" dir="ltr">
                      {restoreResult.diff_settings.map((item) => (
                        <li key={item.key}>
                          <span className="text-ink">{item.key}</span>: {t.restoreUi.diffBackup}={item.backup} ·{" "}
                          {t.restoreUi.diffCurrent}={item.current || "—"}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </div>
        </Panel>
      )}

      {isIncomeMode && (data.unsplit_count || 0) > 0 && (
        <div
          className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 rounded-panel border bg-warning-soft text-warning-ink text-sm"
          style={{ borderColor: "var(--warning-border)" }}
        >
          <span>{t.incomeUi.unsplitBanner(`${egp(data.unsplit_pt)} ${t.egp}`, data.unsplit_count)}</span>
          <Button size="xs" variant="secondary" onClick={() => onNavigate("planner")}>
            {t.incomeUi.split}
          </Button>
        </div>
      )}

      {/* Primary Free-to-Spend Position Hero */}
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
                data.pool_start && <Badge tone="neutral">{t.incomeUi.poolSince(data.pool_start)}</Badge>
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
                  <Button type="submit" variant="primary" size="sm" disabled={savingOpening || openingInput === ""}>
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
                      `${egp(budgetPt)} ${t.egp}`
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
                          `${egp(guidance.pace_per_day_pt)} ${t.egp}`
                        )
                      : t.incomeUi.noPace
                    : overBudget
                      ? t.overBudgetBy(`${egp(Math.abs(remainingPt))} ${t.egp}`)
                      : t.safePerDay(
                          `${egp(guidance.safe_per_day_pt || 0)} ${t.egp}`,
                          guidance.days_left ?? 0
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
                    {guidance.runway_days != null ? t.incomeUi.lastsDays(guidance.runway_days) : "—"}
                  </span>
                </div>
                <div className="px-3.5 py-2.5 flex items-center justify-between gap-3">
                  <span className="text-xs text-muted">{t.incomeUi.pace}</span>
                  <MoneyValue pt={guidance.pace_per_day_pt || 0} className="text-sm font-semibold text-ink whitespace-nowrap" />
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
                  <MoneyValue pt={guidance.safe_per_day_pt || 0} className="text-sm font-semibold text-ink whitespace-nowrap" />
                </div>
                <div className="px-3.5 py-2.5 flex items-center justify-between gap-3">
                  <span className="text-xs text-muted">{t.projectedEnd}</span>
                  <MoneyValue
                    pt={guidance.projected_pt || 0}
                    className={`text-sm font-semibold whitespace-nowrap ${overProjected ? "text-warning" : "text-ink"}`}
                  />
                </div>
                <div className="px-3.5 py-2.5 flex items-center justify-between gap-3">
                  <span className="text-xs text-muted">{guidance.run_out_date ? t.runOutOn : t.daysLeft}</span>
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
              {t.nav.inbox} ↗
            </button>
          </div>
        )}
      </Panel>

      {/* Burn Pace Plot + Accounts */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        <Panel className="lg:col-span-7 flex flex-col">
          <PanelHeader
            title={t.onTrack}
            action={
              <button
                type="button"
                onClick={() => onNavigate("charts")}
                className="text-xs text-muted hover:text-ink shrink-0"
              >
                {t.nav.charts}
              </button>
            }
          />
          {paceSentence && (
            <p
              className={`text-xs font-medium mb-2 ${
                paceStatus === "ahead"
                  ? "text-positive"
                  : paceStatus === "behind"
                    ? "text-warning-ink"
                    : "text-muted"
              }`}
            >
              {paceSentence}
            </p>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
            <ChartLegend
              items={[
                { label: t.actualCumulative, color: "var(--chart-1)" },
                ...(!isEmptyPool ? [{ label: t.budgetPaceLine, color: "var(--muted)", dashed: true }] : []),
              ]}
            />
            {!isEmptyPool && paceHelpText && (
              <HelpPopover
                open={openHelp === "pace"}
                onToggle={() => setOpenHelp((prev) => (prev === "pace" ? "" : "pace"))}
                title={t.budgetPaceLine}
                body={paceHelpText}
              />
            )}
          </div>
          {burnSeries.length > 0 ? (
            <div className="h-[220px] w-full" dir="ltr">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={burnSeries} margin={{ top: 18, right: 92, left: 4, bottom: 0 }}>
                  <CartesianGrid {...GRID_PROPS} />
                  <XAxis dataKey="day" {...AXIS_PROPS} minTickGap={16} />
                  <YAxis
                    {...AXIS_PROPS}
                    tickFormatter={(v) => compactEgp(v * 100)}
                    width={58}
                  />
                  <Tooltip
                    content={
                      <ChartTooltipBox
                        formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`}
                      />
                    }
                  />
                  {todayKey && (
                    <ReferenceLine
                      x={todayKey}
                      stroke="var(--faint)"
                      strokeDasharray="3 3"
                      label={{ value: t.todayMarker, position: "top", fill: "var(--muted)", fontSize: 10 }}
                    />
                  )}
                  {!isEmptyPool && (
                    <Line
                      type="linear"
                      dataKey="pacePast"
                      name={t.budgetPaceLine}
                      stroke="var(--muted)"
                      strokeDasharray="4 4"
                      strokeWidth={1.6}
                      dot={false}
                      connectNulls={false}
                      label={
                        futureDays.length === 0
                          ? endPointLabel(t.budgetPaceLine, burnSeries.length - 1, "var(--muted)")
                          : false
                      }
                    />
                  )}
                  {!isEmptyPool && futureDays.length > 0 && (
                    <Line
                      type="linear"
                      dataKey="paceFuture"
                      name={t.budgetPaceLine}
                      stroke="var(--faint)"
                      strokeOpacity={0.45}
                      strokeDasharray="3 4"
                      strokeWidth={1.3}
                      dot={false}
                      connectNulls={false}
                      label={endPointLabel(t.budgetPaceLine, burnSeries.length - 1, "var(--faint)")}
                    />
                  )}
                  <Line
                    type="linear"
                    dataKey="actual"
                    name={t.actualCumulative}
                    stroke="var(--chart-1)"
                    strokeWidth={2.2}
                    dot={false}
                    connectNulls={false}
                    activeDot={{ r: 4, fill: "var(--chart-1)" }}
                    label={endPointLabel(t.actualLabel, Math.max(0, todayIdx), "var(--chart-1)")}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyState message={t.noEntries} />
          )}
        </Panel>

        <Panel className="lg:col-span-5 flex flex-col">
          <PanelHeader
            title={t.accounts}
            help={
              liquidHelpText ? (
                <HelpPopover
                  open={openHelp === "accounts"}
                  onToggle={() => setOpenHelp((prev) => (prev === "accounts" ? "" : "accounts"))}
                  title={t.accounts}
                  body={liquidHelpText}
                />
              ) : null
            }
            action={
              <div className="flex items-center gap-1.5 text-xs text-muted">
                <span>{t.totalLiquid}:</span>
                <MoneyValue pt={totalLiquidPt} className="text-sm font-semibold text-ink" />
              </div>
            }
          />
          {liquidAccounts.length > 0 ? (
            <div className="divide-y divide-rule">
              {liquidAccounts.map((acc) => (
                <div key={acc.id} className="py-2.5 flex items-center justify-between gap-3">
                  <div className="min-w-0 flex items-center gap-2">
                    <span className="text-sm font-medium text-ink truncate">{tr(acc.name)}</span>
                    {acc.is_default && <Badge tone="neutral">{t.defaultAccount}</Badge>}
                  </div>
                  <MoneyValue pt={acc.balance_pt || 0} className="text-sm font-semibold text-ink shrink-0" />
                </div>
              ))}
            </div>
          ) : (
            <EmptyState message={t.noEntries} />
          )}
          {investmentAccounts.length > 0 && (
            <div className="mt-3 pt-3 border-t border-rule space-y-2">
              <div className="flex items-center justify-between text-[11px] font-medium text-faint">
                <span>{t.investmentsAccounts}</span>
                {data.investments_pt != null && (
                  <span className="inline-flex items-center gap-1.5">
                    {data.investments_at_cost && <Badge tone="neutral">{t.atCost}</Badge>}
                    <MoneyValue pt={data.investments_pt} className="text-xs font-semibold text-ink" />
                  </span>
                )}
              </div>
              <div className="divide-y divide-rule">
                {investmentAccounts.map((acc) => {
                  const hasVal = acc.has_valuation ?? acc.value_pt != null;
                  return (
                    <div key={acc.id} className="py-2 flex items-center justify-between gap-3">
                      <div className="min-w-0 flex items-center gap-2">
                        <span className="text-sm font-medium text-ink truncate">{tr(acc.name)}</span>
                        {acc.at_cost && <Badge tone="neutral">{t.atCost}</Badge>}
                        {hasVal && acc.as_of && (
                          <span className="text-[11px] text-faint num" dir="ltr">
                            {acc.as_of}
                          </span>
                        )}
                      </div>
                      {hasVal ? (
                        <MoneyValue pt={acc.value_pt ?? acc.balance_pt} className="text-sm font-semibold text-ink shrink-0" />
                      ) : (
                        <button
                          type="button"
                          onClick={() => onNavigate("investments")}
                          className="text-xs text-brand hover:underline text-end pressable cursor-pointer"
                        >
                          {t.noValuationYet}
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
          <div className="mt-auto pt-3 border-t border-rule flex items-center justify-between gap-3">
            {data.net_worth_pt != null ? (
              <div className="flex items-center gap-1.5 text-xs text-muted">
                <span>{t.netWorth}:</span>
                <MoneyValue pt={data.net_worth_pt} className="font-semibold text-ink" />
              </div>
            ) : (
              <span />
            )}
            <button
              type="button"
              onClick={() => onNavigate("settings")}
              className="text-xs text-muted hover:text-ink"
            >
              {t.nav.settings}
            </button>
          </div>
        </Panel>
      </div>

      {/* Recent Ledger + Active Goals */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <Panel className="lg:col-span-7 flex flex-col">
          <PanelHeader
            title={t.recentEntries}
            action={
              <button
                type="button"
                onClick={() => onNavigate("entries")}
                className="text-xs font-medium text-brand hover:underline"
              >
                {t.viewAllEntries} ({data.count ?? recent.length})
              </button>
            }
          />
          {recent.length > 0 ? (
            <div className="divide-y divide-rule flex-1">
              {recent.map((entry) => {
                const isInflow = entry.kind === "income" || entry.kind === "from_person";
                const myPt = entry.my_share_pt ?? entry.amount_pt;
                return (
                  <button
                    key={entry.id}
                    type="button"
                    onClick={() => setEditingEntry(entry)}
                    className="w-full py-2.5 px-1 -mx-1 rounded-control hover:bg-raised/70 text-start flex items-center justify-between gap-3 transition-colors pressable"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-medium text-ink truncate">
                          {entry.note ? tr(entry.note) : t.kinds[entry.kind] || entry.kind}
                        </span>
                        {entry.kind !== "free" && (
                          <Badge tone={kindTone(entry.kind)}>{t.kinds[entry.kind]}</Badge>
                        )}
                      </div>
                      <div className="text-xs text-faint mt-0.5 flex flex-wrap items-center gap-x-2">
                        <span>{entryWhen(entry)}</span>
                        {entry.category && (
                          <>
                            <span>·</span>
                            <CategoryPath
                              value={entry.category}
                              translate={tr}
                              className={enrichedIds[entry.id] ? "fade-in" : ""}
                            />
                          </>
                        )}
                      </div>
                    </div>
                    <div className="text-end shrink-0">
                      <div
                        className={`text-sm font-semibold num ${
                          isInflow ? "text-positive" : "text-ink"
                        }`}
                        dir="ltr"
                      >
                        {isInflow ? `+${egp(myPt)}` : egp(myPt)}
                      </div>
                      {myPt !== entry.amount_pt && (
                        <div className="text-[11px] text-faint num whitespace-nowrap" dir="ltr">
                          / {egp(entry.amount_pt)}
                        </div>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          ) : (
            <EmptyState
              message={t.noEntries}
              action={
                <Button size="sm" variant="primary" onClick={onOpenNewEntry}>
                  {t.addEntry}
                </Button>
              }
            />
          )}
        </Panel>

        <Panel className="lg:col-span-5 flex flex-col">
          <PanelHeader
            title={t.goals}
            action={
              <button
                type="button"
                onClick={() => onNavigate("planner")}
                className="text-xs text-muted hover:text-ink"
              >
                {t.nav.planner}
              </button>
            }
          />
          {activeGoals.length > 0 ? (
            <div className="space-y-4 flex-1">
              {activeGoals.map((goal) => {
                const price = goal.price_pt || 0;
                const saved = goal.saved_pt || 0;
                const pct = price > 0 ? Math.min(100, Math.round((saved / price) * 100)) : 0;
                return (
                  <div key={goal.id} className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2 text-sm">
                      <span className="font-medium text-ink truncate">{tr(goal.name)}</span>
                      <span className="num text-xs text-muted shrink-0">{pct}%</span>
                    </div>
                    <ProgressBar value={saved} max={Math.max(1, price)} tone={goal.ready ? "positive" : "brand"} />
                    <div className="flex items-center justify-between text-xs text-faint num">
                      <span>{egp(saved)} / {egp(price)} {t.egp}</span>
                      {goal.ready_month && <span dir="ltr">{goal.ready_month}</span>}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <EmptyState
              message={t.noGoals}
              action={
                <Button size="sm" onClick={() => onNavigate("planner")}>
                  {t.addGoal}
                </Button>
              }
            />
          )}
        </Panel>
      </div>

      <EditEntrySheet
        entry={editingEntry}
        focusField={editFocus}
        accounts={data.accounts || []}
        categories={data.categories || []}
        merchants={Array.from(new Set([...(data.merchants || []), ...(data.recent || []).map((e) => e.receipt?.merchant || e.merchant)].filter(Boolean)))}
        people={data.people || []}
        onClose={() => {
          setEditingEntry(null);
          setEditFocus("");
        }}
      />
    </div>
  );
}
