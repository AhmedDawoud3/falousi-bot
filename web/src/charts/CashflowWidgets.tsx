import { useMemo } from "react";
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useLanguage } from "@/i18n";
import { compactEgp, egp, egpNumber } from "@/ui/money";
import { EmptyState, HelpPopover, Panel, PanelHeader } from "@/ui/ui";
import {
  AXIS_PROPS,
  ChartLegend,
  ChartTableDisclosure,
  ChartTooltipBox,
  GRID_PROPS,
} from "./ChartWidgets";
import type { ChartModes } from "./chartsPrefs";
import { ModePills, ToggleChip } from "./WidgetControls";

interface SeriesPoint {
  label?: string;
  date?: string;
  spent_pt?: number;
  cumulative_pt?: number;
  pace_pt?: number | null;
  prev_spent_pt?: number | null;
  prev_cumulative_pt?: number | null;
}

interface HistoryRow {
  month?: string;
  used_pt?: number;
  fixed_pt?: number;
  goal_pt?: number;
  income_pt?: number;
}

interface CashflowFormula {
  month?: string;
  income_pt?: number;
  free_pt?: number;
  fixed_pt?: number;
  goal_pt?: number;
  spent_pt?: number;
  net_pt?: number;
}

export interface CashflowDashboardLike {
  budget_pt?: number;
  series?: {
    granularity?: string;
    points?: SeriesPoint[];
  };
  summary?: {
    spend_pt?: number;
    [key: string]: unknown;
  };
  on_track?: {
    pace_pt?: number;
    pace_sentence_ar?: string;
    pace_sentence_en?: string;
    [key: string]: unknown;
  };
  history?: HistoryRow[];
  cashflow_formula?: CashflowFormula;
  [key: string]: unknown;
}

export interface SpendPaceWidgetProps {
  data?: CashflowDashboardLike | null;
  modes: ChartModes;
  comparePrev?: boolean;
  onModeChange: (patch: Partial<ChartModes>) => void;
}

export function SpendPaceWidget({ data, modes, comparePrev, onModeChange }: SpendPaceWidgetProps) {
  const { lang, t } = useLanguage();
  const points = useMemo(
    () =>
      (data?.series?.points || []).map((d) => ({
        label: d.label,
        date: d.date,
        spent: egpNumber(d.spent_pt || 0),
        cumulative: egpNumber(d.cumulative_pt || 0),
        pace: d.pace_pt != null ? egpNumber(d.pace_pt) : null,
        prevSpent: d.prev_spent_pt != null ? egpNumber(d.prev_spent_pt) : null,
        prevCumulative: d.prev_cumulative_pt != null ? egpNumber(d.prev_cumulative_pt) : null,
      })),
    [data],
  );

  const hasPace = points.some((p) => p.pace != null);
  const hasPrev = Boolean(comparePrev && points.some((p) => p.prevCumulative != null));
  const isDaily = modes.paceMode === "daily";
  const granLabel = t.chartsUi.granularity[data?.series?.granularity || "day"] || "";
  const paceHelpBody = data?.summary
    ? t.chartsUi.paceFormulaExplain({
        spent: `${egp(data.summary.spend_pt || 0)} ${t.egp}`,
        budget: `${egp(data.budget_pt || 0)} ${t.egp}`,
        pace: `${egp(data.on_track?.pace_pt || 0)} ${t.egp}`,
        statusText:
          (lang === "ar" ? data.on_track?.pace_sentence_ar : data.on_track?.pace_sentence_en) ||
          t.onPace,
      })
    : "";

  return (
    <Panel className="flex flex-col h-full">
      <PanelHeader
        title={t.chartsUi.widgets.pace}
        subtitle={granLabel}
        help={
          paceHelpBody ? <HelpPopover title={t.chartsUi.widgets.pace} body={paceHelpBody} /> : null
        }
        action={
          <div className="flex flex-wrap items-center gap-1.5 justify-end">
            <ModePills
              value={modes.paceMode}
              onChange={(v) => onModeChange({ paceMode: v })}
              items={[
                { value: "cumulative", label: t.chartsUi.modes.cumulative },
                { value: "daily", label: t.chartsUi.modes.daily },
              ]}
            />
            {!isDaily && hasPace && (
              <ToggleChip
                active={modes.showPaceLine}
                onClick={() => onModeChange({ showPaceLine: !modes.showPaceLine })}
              >
                {t.chartsUi.modes.paceLine}
              </ToggleChip>
            )}
          </div>
        }
      />
      {points.length > 0 ? (
        <>
          <div className="flex flex-wrap items-center gap-3 mb-2">
            <ChartLegend
              items={[
                {
                  label: isDaily ? t.chartsUi.dailySpendTitle : t.actualCumulative,
                  color: "var(--chart-1)",
                },
                ...(!isDaily && hasPace && modes.showPaceLine
                  ? [{ label: t.budgetPaceLine, color: "var(--faint)", dashed: true }]
                  : []),
                ...(hasPrev
                  ? [{ label: t.chartsUi.prevPeriodLine, color: "var(--chart-2)", dashed: true }]
                  : []),
              ]}
            />
          </div>
          <div className="h-[220px] w-full min-w-0" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              {isDaily ? (
                <ComposedChart data={points} margin={{ top: 6, right: 8, left: 4, bottom: 0 }}>
                  <CartesianGrid {...GRID_PROPS} />
                  <XAxis dataKey="label" {...AXIS_PROPS} minTickGap={18} />
                  <YAxis {...AXIS_PROPS} tickFormatter={(v) => compactEgp(v * 100)} width={58} />
                  <Tooltip
                    content={
                      <ChartTooltipBox
                        formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`}
                      />
                    }
                  />
                  <Bar
                    isAnimationActive={false}
                    dataKey="spent"
                    name={t.chartsUi.dailySpendTitle}
                    fill="var(--chart-1)"
                    maxBarSize={22}
                    radius={[3, 3, 0, 0]}
                  />
                  {hasPrev && (
                    <Line
                      isAnimationActive={false}
                      type="monotone"
                      dataKey="prevSpent"
                      name={t.chartsUi.prevPeriodLine}
                      stroke="var(--chart-2)"
                      strokeDasharray="4 4"
                      strokeWidth={1.5}
                      dot={false}
                    />
                  )}
                </ComposedChart>
              ) : (
                <LineChart data={points} margin={{ top: 6, right: 8, left: 4, bottom: 0 }}>
                  <CartesianGrid {...GRID_PROPS} />
                  <XAxis dataKey="label" {...AXIS_PROPS} minTickGap={18} />
                  <YAxis {...AXIS_PROPS} tickFormatter={(v) => compactEgp(v * 100)} width={58} />
                  <Tooltip
                    content={
                      <ChartTooltipBox
                        formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`}
                      />
                    }
                  />
                  {hasPace && modes.showPaceLine && (
                    <Line
                      isAnimationActive={false}
                      type="linear"
                      dataKey="pace"
                      name={t.budgetPaceLine}
                      stroke="var(--faint)"
                      strokeDasharray="4 4"
                      strokeWidth={1.5}
                      dot={false}
                    />
                  )}
                  {hasPrev && (
                    <Line
                      isAnimationActive={false}
                      type="linear"
                      dataKey="prevCumulative"
                      name={t.chartsUi.prevPeriodLine}
                      stroke="var(--chart-2)"
                      strokeDasharray="3 3"
                      strokeWidth={1.5}
                      dot={false}
                    />
                  )}
                  <Line
                    isAnimationActive={false}
                    type="linear"
                    dataKey="cumulative"
                    name={t.actualCumulative}
                    stroke="var(--chart-1)"
                    strokeWidth={2}
                    dot={false}
                  />
                </LineChart>
              )}
            </ResponsiveContainer>
          </div>
          <ChartTableDisclosure
            rows={points}
            columns={[
              { key: "date", label: t.date },
              {
                key: "spent",
                label: t.chartsUi.dailySpendTitle,
                align: "right",
                render: (r) => r.spent.toLocaleString("en-US"),
              },
              {
                key: "cumulative",
                label: t.actualCumulative,
                align: "right",
                render: (r) => r.cumulative.toLocaleString("en-US"),
              },
            ]}
          />
        </>
      ) : (
        <EmptyState message={t.noEntries} />
      )}
    </Panel>
  );
}

export interface CashFlowWidgetProps {
  data?: CashflowDashboardLike | null;
  modes: ChartModes;
  onModeChange: (patch: Partial<ChartModes>) => void;
}

export function CashFlowWidget({ data, modes, onModeChange }: CashFlowWidgetProps) {
  const { t } = useLanguage();
  const historyData = useMemo(
    () =>
      (data?.history || []).map((h) => {
        const used = egpNumber(h.used_pt);
        const fixed = egpNumber(h.fixed_pt);
        const goal = egpNumber(h.goal_pt);
        const income = egpNumber(h.income_pt);
        return {
          month: h.month,
          used,
          fixed,
          goal,
          income,
          netSaved: Math.round((income - used - fixed - goal) * 100) / 100,
        };
      }),
    [data],
  );

  const grouped = modes.cashflowMode === "grouped";
  const showLines = modes.showIncomeNet !== false;

  return (
    <Panel className="flex flex-col h-full">
      <PanelHeader
        title={t.monthHistory}
        help={
          data?.cashflow_formula ? (
            <HelpPopover
              title={t.monthHistory}
              body={t.chartsUi.cashflowFormulaExplain({
                month: data.cashflow_formula.month || "",
                income: `${egp(data.cashflow_formula.income_pt || 0)} ${t.egp}`,
                free: `${egp(data.cashflow_formula.free_pt || 0)} ${t.egp}`,
                fixed: `${egp(data.cashflow_formula.fixed_pt || 0)} ${t.egp}`,
                goal: `${egp(data.cashflow_formula.goal_pt || 0)} ${t.egp}`,
                spent: `${egp(data.cashflow_formula.spent_pt || 0)} ${t.egp}`,
                net: `${egp(data.cashflow_formula.net_pt || 0)} ${t.egp}`,
              })}
            />
          ) : null
        }
        action={
          <div className="flex flex-wrap items-center gap-1.5 justify-end">
            <ModePills
              value={modes.cashflowMode || "stacked"}
              onChange={(v) => onModeChange({ cashflowMode: v })}
              items={[
                { value: "stacked", label: t.chartsUi.modes.stacked },
                { value: "grouped", label: t.chartsUi.modes.grouped },
              ]}
            />
            <ToggleChip
              active={showLines}
              onClick={() => onModeChange({ showIncomeNet: !showLines })}
            >
              {t.chartsUi.modes.showIncomeNet}
            </ToggleChip>
          </div>
        }
      />
      {historyData.length > 0 ? (
        <>
          <div className="mb-2">
            <ChartLegend
              items={[
                { label: t.kinds.free, color: "var(--chart-1)" },
                { label: t.kinds.fixed, color: "var(--chart-2)" },
                { label: t.kinds.goal, color: "var(--chart-3)" },
                ...(showLines
                  ? [
                      { label: t.kinds.income, color: "var(--faint)", dashed: true },
                      { label: t.chartsUi.modes.netSaved, color: "var(--positive)" },
                    ]
                  : []),
              ]}
            />
          </div>
          <div className="h-[240px] w-full min-w-0" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={historyData} margin={{ top: 8, right: 8, left: 4, bottom: 0 }}>
                <CartesianGrid {...GRID_PROPS} />
                <XAxis dataKey="month" {...AXIS_PROPS} tickFormatter={(m) => String(m).slice(5)} />
                <YAxis {...AXIS_PROPS} tickFormatter={(v) => compactEgp(v * 100)} width={58} />
                <Tooltip
                  content={
                    <ChartTooltipBox
                      formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`}
                    />
                  }
                />
                <Bar
                  isAnimationActive={false}
                  dataKey="used"
                  stackId={grouped ? undefined : "flow"}
                  name={t.kinds.free}
                  fill="var(--chart-1)"
                  maxBarSize={grouped ? 14 : 28}
                  radius={grouped ? [3, 3, 0, 0] : [0, 0, 0, 0]}
                />
                <Bar
                  isAnimationActive={false}
                  dataKey="fixed"
                  stackId={grouped ? undefined : "flow"}
                  name={t.kinds.fixed}
                  fill="var(--chart-2)"
                  maxBarSize={grouped ? 14 : 28}
                  radius={grouped ? [3, 3, 0, 0] : [0, 0, 0, 0]}
                />
                <Bar
                  isAnimationActive={false}
                  dataKey="goal"
                  stackId={grouped ? undefined : "flow"}
                  name={t.kinds.goal}
                  fill="var(--chart-3)"
                  maxBarSize={grouped ? 14 : 28}
                  radius={[3, 3, 0, 0]}
                />
                {showLines && (
                  <>
                    <Line
                      isAnimationActive={false}
                      type="linear"
                      dataKey="income"
                      name={t.kinds.income}
                      stroke="var(--faint)"
                      strokeDasharray="4 4"
                      strokeWidth={1.5}
                      dot={false}
                    />
                    <Line
                      isAnimationActive={false}
                      type="monotone"
                      dataKey="netSaved"
                      name={t.chartsUi.modes.netSaved}
                      stroke="var(--positive)"
                      strokeWidth={1.75}
                      dot={false}
                    />
                  </>
                )}
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          <ChartTableDisclosure
            rows={historyData}
            columns={[
              { key: "month", label: t.date },
              {
                key: "income",
                label: t.kinds.income,
                align: "right",
                render: (r) => r.income.toLocaleString("en-US"),
              },
              {
                key: "used",
                label: t.kinds.free,
                align: "right",
                render: (r) => r.used.toLocaleString("en-US"),
              },
              {
                key: "fixed",
                label: t.kinds.fixed,
                align: "right",
                render: (r) => r.fixed.toLocaleString("en-US"),
              },
              {
                key: "goal",
                label: t.kinds.goal,
                align: "right",
                render: (r) => r.goal.toLocaleString("en-US"),
              },
              {
                key: "netSaved",
                label: t.chartsUi.modes.netSaved,
                align: "right",
                render: (r) => r.netSaved.toLocaleString("en-US"),
              },
            ]}
          />
        </>
      ) : (
        <EmptyState message={t.noEntries} />
      )}
    </Panel>
  );
}
