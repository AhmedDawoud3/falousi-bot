import { useMemo, useState } from "react";
import clsx from "clsx";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { CategoryTreemap, CategoryTrendsChart, VarianceBridgeChart, rollupOtherItems } from "../categories/CategoryVisualizations.jsx";
import { AXIS_PROPS, ChartLegend, ChartTableDisclosure, ChartTooltipBox, GRID_PROPS } from "./ChartWidgets.jsx";
import { IconArrowDown, IconArrowUp, IconCheck, IconRotateCcw } from "../ui/Icons.jsx";
import { Badge, Button, EmptyState, HelpPopover, MoneyValue, Panel, PanelHeader, ProgressBar, Sheet } from "../ui/ui.jsx";
import { ALL_KPIS, ANALYTICS_PRESETS } from "./chartsPrefs.js";
import { useLanguage } from "../i18n/index.jsx";
import { compactEgp, egp, egpNumber } from "../ui/money.js";

const PIE_COLORS = [
  "var(--chart-1)",
  "var(--chart-2)",
  "var(--chart-3)",
  "var(--brand)",
  "var(--muted)",
  "var(--faint)",
];

function ModePills({ items, value, onChange }) {
  return (
    <div className="inline-flex flex-wrap items-center gap-0.5 p-0.5 bg-raised border border-border rounded-control">
      {items.map((item) => {
        const active = item.value === value;
        return (
          <button
            key={String(item.value)}
            type="button"
            onClick={() => onChange(item.value)}
            className={clsx(
              "h-6 px-2 rounded-[4px] text-[11px] font-medium whitespace-nowrap transition-colors pressable cursor-pointer",
              active ? "bg-surface text-ink border border-border" : "text-muted hover:text-ink border border-transparent"
            )}
          >
            {item.label}
          </button>
        );
      })}
    </div>
  );
}

function ToggleChip({ active, onClick, children }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={clsx(
        "h-6 px-2 rounded-control border text-[11px] font-medium whitespace-nowrap transition-colors pressable cursor-pointer",
        active ? "bg-brand-soft text-brand-ink border-brand/30" : "bg-surface text-muted border-border hover:text-ink"
      )}
    >
      {children}
    </button>
  );
}

export function SpendPaceWidget({ data, modes, comparePrev, onModeChange }) {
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
    [data]
  );

  const hasPace = points.some((p) => p.pace != null);
  const hasPrev = comparePrev && points.some((p) => p.prevCumulative != null);
  const isDaily = modes.paceMode === "daily";
  const granLabel = t.chartsUi.granularity[data?.series?.granularity || "day"] || "";
  const paceHelpBody = data?.summary
    ? t.chartsUi.paceFormulaExplain({
        spent: `${egp(data.summary.spend_pt || 0)} ${t.egp}`,
        budget: `${egp(data.budget_pt || 0)} ${t.egp}`,
        pace: `${egp(data.on_track?.pace_pt || 0)} ${t.egp}`,
        statusText: (lang === "ar" ? data.on_track?.pace_sentence_ar : data.on_track?.pace_sentence_en) || t.onPace,
      })
    : "";

  return (
    <Panel className="flex flex-col h-full">
      <PanelHeader
        title={t.chartsUi.widgets.pace}
        subtitle={granLabel}
        help={paceHelpBody ? <HelpPopover title={t.chartsUi.widgets.pace} body={paceHelpBody} /> : null}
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
                ...(hasPrev ? [{ label: t.chartsUi.prevPeriodLine, color: "var(--chart-2)", dashed: true }] : []),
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
                  <Tooltip content={<ChartTooltipBox formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`} />} />
                  <Bar isAnimationActive={false} dataKey="spent" name={t.chartsUi.dailySpendTitle} fill="var(--chart-1)" maxBarSize={22} radius={[3, 3, 0, 0]} />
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
                  <Tooltip content={<ChartTooltipBox formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`} />} />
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
              { key: "spent", label: t.chartsUi.dailySpendTitle, align: "right", render: (r) => r.spent.toLocaleString("en-US") },
              { key: "cumulative", label: t.actualCumulative, align: "right", render: (r) => r.cumulative.toLocaleString("en-US") },
            ]}
          />
        </>
      ) : (
        <EmptyState message={t.noEntries} />
      )}
    </Panel>
  );
}

export function NetWorthWidget({ data, modes, onModeChange }) {
  const { t } = useLanguage();
  const netWorthData = useMemo(() => {
    const raw = data?.net_worth || [];
    return raw.map((w, idx) => {
      const total = egpNumber(w.total_pt);
      const prev = idx > 0 ? egpNumber(raw[idx - 1].total_pt) : total;
      return {
        month: w.month,
        investments: egpNumber(w.investments_pt),
        cash: egpNumber(w.cash_pt),
        people: egpNumber(w.people_pt),
        total,
        delta: idx > 0 ? Math.round((total - prev) * 100) / 100 : 0,
      };
    });
  }, [data]);

  const mode = modes.netWorthMode || "area";

  return (
    <Panel className="flex flex-col h-full">
      <PanelHeader
        title={t.netWorthHistory}
        action={
          <ModePills
            value={mode}
            onChange={(v) => onModeChange({ netWorthMode: v })}
            items={[
              { value: "area", label: t.chartsUi.modes.area },
              { value: "line", label: t.chartsUi.modes.line },
              { value: "delta", label: t.chartsUi.modes.delta },
            ]}
          />
        }
      />
      {netWorthData.length > 0 ? (
        <>
          {mode === "area" && (
            <div className="mb-2">
              <ChartLegend
                items={[
                  { label: t.investmentsPart, color: "var(--chart-1)" },
                  { label: t.cashAndBank, color: "var(--chart-2)" },
                  { label: t.withPeople, color: "var(--chart-3)" },
                ]}
              />
            </div>
          )}
          <div className="h-[220px] w-full min-w-0" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              {mode === "line" ? (
                <LineChart data={netWorthData} margin={{ top: 6, right: 8, left: 4, bottom: 0 }}>
                  <CartesianGrid {...GRID_PROPS} />
                  <XAxis dataKey="month" {...AXIS_PROPS} tickFormatter={(m) => String(m).slice(5)} />
                  <YAxis {...AXIS_PROPS} tickFormatter={(v) => compactEgp(v * 100)} width={58} />
                  <Tooltip content={<ChartTooltipBox formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`} />} />
                  <Line isAnimationActive={false} type="monotone" dataKey="total" name={t.netWorth} stroke="var(--chart-1)" strokeWidth={2.2} dot={{ r: 2.5 }} />
                </LineChart>
              ) : mode === "delta" ? (
                <BarChart data={netWorthData} margin={{ top: 6, right: 8, left: 4, bottom: 0 }}>
                  <CartesianGrid {...GRID_PROPS} />
                  <XAxis dataKey="month" {...AXIS_PROPS} tickFormatter={(m) => String(m).slice(5)} />
                  <YAxis {...AXIS_PROPS} tickFormatter={(v) => compactEgp(v * 100)} width={58} />
                  <Tooltip content={<ChartTooltipBox formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`} />} />
                  <Bar isAnimationActive={false} dataKey="delta" name={t.chartsUi.modes.delta} maxBarSize={26} radius={[3, 3, 0, 0]}>
                    {netWorthData.map((entry, idx) => (
                      <Cell key={idx} fill={entry.delta >= 0 ? "var(--positive)" : "var(--negative)"} />
                    ))}
                  </Bar>
                </BarChart>
              ) : (
                <AreaChart data={netWorthData} margin={{ top: 6, right: 8, left: 4, bottom: 0 }}>
                  <CartesianGrid {...GRID_PROPS} />
                  <XAxis dataKey="month" {...AXIS_PROPS} tickFormatter={(m) => String(m).slice(5)} />
                  <YAxis {...AXIS_PROPS} tickFormatter={(v) => compactEgp(v * 100)} width={58} />
                  <Tooltip content={<ChartTooltipBox formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`} />} />
                  <Area isAnimationActive={false} type="linear" dataKey="investments" stackId="nw" name={t.investmentsPart} stroke="var(--chart-1)" fill="var(--chart-1)" fillOpacity={0.14} strokeWidth={2} />
                  <Area isAnimationActive={false} type="linear" dataKey="cash" stackId="nw" name={t.cashAndBank} stroke="var(--chart-2)" fill="var(--chart-2)" fillOpacity={0.1} strokeWidth={1.5} />
                  <Area isAnimationActive={false} type="linear" dataKey="people" stackId="nw" name={t.withPeople} stroke="var(--chart-3)" fill="var(--chart-3)" fillOpacity={0.1} strokeWidth={1.5} />
                </AreaChart>
              )}
            </ResponsiveContainer>
          </div>
          <ChartTableDisclosure
            rows={netWorthData}
            columns={[
              { key: "month", label: t.date },
              { key: "investments", label: t.investmentsPart, align: "right", render: (r) => r.investments.toLocaleString("en-US") },
              { key: "cash", label: t.cashAndBank, align: "right", render: (r) => r.cash.toLocaleString("en-US") },
              { key: "total", label: t.netWorth, align: "right", render: (r) => r.total.toLocaleString("en-US") },
            ]}
          />
        </>
      ) : (
        <EmptyState message={t.noEntries} />
      )}
    </Panel>
  );
}

export function CashFlowWidget({ data, modes, onModeChange }) {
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
    [data]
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
                <Tooltip content={<ChartTooltipBox formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`} />} />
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
                    <Line isAnimationActive={false} type="linear" dataKey="income" name={t.kinds.income} stroke="var(--faint)" strokeDasharray="4 4" strokeWidth={1.5} dot={false} />
                    <Line isAnimationActive={false} type="monotone" dataKey="netSaved" name={t.chartsUi.modes.netSaved} stroke="var(--positive)" strokeWidth={1.75} dot={false} />
                  </>
                )}
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          <ChartTableDisclosure
            rows={historyData}
            columns={[
              { key: "month", label: t.date },
              { key: "income", label: t.kinds.income, align: "right", render: (r) => r.income.toLocaleString("en-US") },
              { key: "used", label: t.kinds.free, align: "right", render: (r) => r.used.toLocaleString("en-US") },
              { key: "fixed", label: t.kinds.fixed, align: "right", render: (r) => r.fixed.toLocaleString("en-US") },
              { key: "goal", label: t.kinds.goal, align: "right", render: (r) => r.goal.toLocaleString("en-US") },
              { key: "netSaved", label: t.chartsUi.modes.netSaved, align: "right", render: (r) => r.netSaved.toLocaleString("en-US") },
            ]}
          />
        </>
      ) : (
        <EmptyState message={t.noEntries} />
      )}
    </Panel>
  );
}

function findCategoryNode(nodes, path) {
  for (const node of nodes || []) {
    if ((node.category || node.key) === path) return node;
    const hit = findCategoryNode(node.children, path);
    if (hit) return hit;
  }
  return null;
}

export function CategoriesWidget({ data, modes, filters, catPath, setCatPath, onFilterChange, onModeChange, onDrillDown }) {
  const { lang, t, tr } = useLanguage();
  const [treemapZoom, setTreemapZoom] = useState("");
  const catAnalytics = data?.category_analytics;

  const anomalyMap = useMemo(() => {
    const out = {};
    for (const p of catAnalytics?.profiles || []) out[p.id] = p.anomaly;
    return out;
  }, [catAnalytics]);

  const activeCategories = useMemo(() => {
    const roots = data?.categories || [];
    const level =
      catPath.length === 0
        ? roots
        : findCategoryNode(roots, catPath[catPath.length - 1])?.children || roots;
    const copy = [...level];
    if (modes.catSort === "count") {
      copy.sort((a, b) => (b.count || 0) - (a.count || 0) || (b.total_pt || 0) - (a.total_pt || 0));
    } else {
      copy.sort((a, b) => (b.total_pt || 0) - (a.total_pt || 0));
    }
    return copy;
  }, [data, catPath, modes.catSort]);

  const { visible: rolledCategories } = useMemo(
    () => rollupOtherItems(activeCategories, modes.catLimit || 8, t.categoriesUi?.otherLabel || "Other"),
    [activeCategories, modes.catLimit, t.categoriesUi],
  );

  const totalSum = useMemo(() => activeCategories.reduce((acc, c) => acc + (c.total_pt || 0), 0), [activeCategories]);
  const topCatMax = useMemo(() => Math.max(1, ...rolledCategories.map((c) => c.total_pt || 0)), [rolledCategories]);

  const pieData = useMemo(
    () =>
      rollupOtherItems(activeCategories, 6, t.categoriesUi?.otherLabel || "Other").visible.map((c, idx) => ({
        name: c.isOther ? c.name_en : tr(c.name || t.uncategorized),
        value: egpNumber(c.total_pt || 0),
        pt: c.total_pt || 0,
        pct: totalSum > 0 ? Math.round(((c.total_pt || 0) / totalSum) * 100) : 0,
        color: c.isOther ? "#64748b" : PIE_COLORS[idx % PIE_COLORS.length],
      })),
    [activeCategories, totalSum, tr, t.uncategorized, t.categoriesUi],
  );

  const view = modes.catView || "bars";

  return (
    <Panel className="flex flex-col h-full">
      <PanelHeader
        title={t.topCategories}
        subtitle={
          catPath.length > 0 ? (
            <button
              type="button"
              onClick={() => setCatPath((prev) => prev.slice(0, -1))}
              className="text-brand hover:underline font-medium"
            >
              ← {tr(catPath[catPath.length - 1])}
            </button>
          ) : filters.category ? (
            <button
              type="button"
              onClick={() => onFilterChange({ category: "" })}
              className="text-brand hover:underline font-medium"
            >
              {tr(filters.category)} ×
            </button>
          ) : null
        }
        action={
          <div className="flex flex-wrap items-center gap-1.5 justify-end">
            <ModePills
              value={view}
              onChange={(v) => onModeChange({ catView: v })}
              items={[
                { value: "treemap", label: t.chartsUi.modes.treemap },
                { value: "bars", label: t.chartsUi.modes.bars },
                { value: "variance", label: t.chartsUi.modes.variance },
                { value: "trend", label: t.chartsUi.modes.trend },
                { value: "table", label: t.chartsUi.modes.table },
              ]}
            />
            {(view === "bars" || view === "table") && (
              <ModePills
                value={modes.catSort || "amount"}
                onChange={(v) => onModeChange({ catSort: v })}
                items={[
                  { value: "amount", label: t.chartsUi.modes.sortAmount },
                  { value: "count", label: t.chartsUi.modes.sortCount },
                ]}
              />
            )}
          </div>
        }
      />

      {view === "treemap" ? (
        <CategoryTreemap
          compact
          hierarchy={catAnalytics?.hierarchy || []}
          anomalyMap={anomalyMap}
          zoomId={treemapZoom}
          onZoomChange={setTreemapZoom}
          onSelectCategory={(node) =>
            onDrillDown?.({
              type: "category_id",
              key: node.id,
              label: lang === "en" ? node.canonical_en || node.name_en : node.canonical || node.name_ar,
            })
          }
        />
      ) : view === "variance" ? (
        <VarianceBridgeChart
          compact
          bridge={catAnalytics?.variance_bridge}
          baseline="prev"
          onSelectCategory={(node) => onDrillDown?.({ type: "category_id", key: node.id, label: node.name })}
        />
      ) : view === "trend" ? (
        <CategoryTrendsChart compact trends={catAnalytics?.trends} />
      ) : activeCategories.length > 0 ? (
        view === "donut" ? (
          <div className="flex flex-col sm:flex-row items-center gap-5 flex-1">
            <div className="w-[190px] h-[190px] shrink-0" dir="ltr">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    isAnimationActive={false}
                    data={pieData}
                    dataKey="value"
                    nameKey="name"
                    innerRadius={52}
                    outerRadius={82}
                    paddingAngle={2}
                    stroke="var(--surface)"
                    strokeWidth={2}
                  >
                    {pieData.map((entry, idx) => (
                      <Cell key={idx} fill={entry.color} />
                    ))}
                  </Pie>
                  <Tooltip content={<ChartTooltipBox formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`} />} />
                </PieChart>
              </ResponsiveContainer>
            </div>
            <div className="flex-1 w-full divide-y divide-rule text-xs min-w-0">
              {pieData.map((item, idx) => (
                <div key={idx} className="py-2 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="w-2.5 h-2.5 rounded-[2px] shrink-0" style={{ backgroundColor: item.color }} />
                    <span className="font-medium text-ink truncate">{item.name}</span>
                    <span className="text-faint num">{item.pct}%</span>
                  </div>
                  <MoneyValue pt={item.pt} className="font-semibold text-ink shrink-0" />
                </div>
              ))}
            </div>
          </div>
        ) : view === "table" ? (
          <div className="overflow-x-auto flex-1">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-rule text-faint">
                  <th className="py-2 text-start font-medium">{t.category}</th>
                  <th className="py-2 text-end font-medium">{t.chartsUi.countCol}</th>
                  <th className="py-2 text-end font-medium">{t.chartsUi.spendCol}</th>
                  <th className="py-2 text-end font-medium">{t.chartsUi.sharePct("")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-rule">
                {activeCategories.map((cat) => {
                  const pct = totalSum > 0 ? Math.round(((cat.total_pt || 0) / totalSum) * 100) : 0;
                  return (
                    <tr key={cat.key}>
                      <td className="py-2 font-medium text-ink">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate">{tr(cat.name || t.uncategorized)}</span>
                          {cat.children?.length > 0 && (
                            <button
                              type="button"
                              onClick={() => setCatPath((prev) => [...prev, cat.category || cat.key])}
                              className="text-[11px] text-brand hover:underline shrink-0"
                            >
                              {t.openCategory}
                            </button>
                          )}
                        </div>
                      </td>
                      <td className="py-2 text-end text-muted num">{cat.count || 0}</td>
                      <td className="py-2 text-end num">
                        <MoneyValue pt={cat.total_pt || 0} className="font-semibold text-ink" />
                      </td>
                      <td className="py-2 text-end text-faint num">{pct}%</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="space-y-3.5 flex-1">
            {rolledCategories.map((cat) => {
              const limit = cat.limit_pt || 0;
              const used = cat.total_pt || 0;
              const over = limit > 0 && used > limit;
              const hasChildren = !cat.isOther && Array.isArray(cat.children) && cat.children.length > 0;
              const share = totalSum > 0 ? Math.round((used / totalSum) * 100) : 0;
              const isAnom = !cat.isOther && anomalyMap[cat.id] === "high";
              return (
                <div key={cat.key || cat.id} className="space-y-1.5">
                  <div className="flex items-center justify-between gap-3 text-sm">
                    <div className="flex items-center gap-2 min-w-0">
                      <button
                        type="button"
                        onClick={() => !cat.isOther && onDrillDown?.({ type: "category", key: cat.category || cat.key, label: tr(cat.name || t.uncategorized) })}
                        className="font-medium text-ink truncate hover:text-brand text-start"
                      >
                        {cat.isOther ? cat.name_en : tr(cat.name || t.uncategorized)}
                      </button>
                      <span className="text-[11px] text-faint num shrink-0">{share}%</span>
                      {isAnom && <Badge tone="negative">{t.categoriesUi?.analytics?.anomalyBadge || "!"}</Badge>}
                      {hasChildren && (
                        <button
                          type="button"
                          onClick={() => setCatPath((prev) => [...prev, cat.category || cat.key])}
                          className="text-xs text-brand hover:underline shrink-0"
                        >
                          {t.openCategory}
                        </button>
                      )}
                    </div>
                    <div className="text-end shrink-0 num">
                      <MoneyValue pt={used} className={`text-sm font-semibold ${over ? "text-negative" : "text-ink"}`} />
                      {limit > 0 && <span className="text-xs text-faint ms-1.5">/ {egp(limit)}</span>}
                    </div>
                  </div>
                  <ProgressBar
                    value={used}
                    max={limit > 0 ? limit : topCatMax}
                    tone={over ? "negative" : limit > 0 && used / limit > 0.85 ? "warning" : "brand"}
                  />
                </div>
              );
            })}
          </div>
        )
      ) : (
        <EmptyState message={t.noEntries} />
      )}
    </Panel>
  );
}

export function AccountsWidget({ data, modes, onModeChange }) {
  const { t, tr } = useLanguage();
  const mode = modes.accMode || "spend";
  const rows = useMemo(() => {
    const raw = [...(data?.by_account || [])];
    if (mode === "balance") raw.sort((a, b) => Math.abs(b.balance_pt) - Math.abs(a.balance_pt));
    else raw.sort((a, b) => b.spend_pt - a.spend_pt);
    return raw;
  }, [data, mode]);

  const maxVal = useMemo(
    () => Math.max(1, ...rows.map((r) => (mode === "balance" ? Math.max(0, r.balance_pt) : r.spend_pt))),
    [rows, mode]
  );
  const totalSpend = useMemo(() => rows.reduce((s, r) => s + (r.spend_pt || 0), 0), [rows]);

  return (
    <Panel className="flex flex-col h-full">
      <PanelHeader
        title={t.chartsUi.widgets.accounts}
        action={
          <ModePills
            value={mode}
            onChange={(v) => onModeChange({ accMode: v })}
            items={[
              { value: "spend", label: t.chartsUi.modes.accountSpend },
              { value: "balance", label: t.chartsUi.modes.accountBalance },
            ]}
          />
        }
      />
      {rows.length > 0 ? (
        <div className="space-y-3.5 flex-1">
          {rows.map((acc) => {
            const val = mode === "balance" ? acc.balance_pt : acc.spend_pt;
            const share = totalSpend > 0 && mode === "spend" ? Math.round((acc.spend_pt / totalSpend) * 100) : null;
            return (
              <div key={acc.id} className="space-y-1.5">
                <div className="flex items-center justify-between gap-2 text-sm">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="font-medium text-ink truncate">{tr(acc.name)}</span>
                    <Badge tone="neutral">{t.chatUi.accountTypes[acc.type] || acc.type}</Badge>
                    {share != null && <span className="text-[11px] text-faint num">{share}%</span>}
                  </div>
                  <div className="text-end shrink-0">
                    <MoneyValue
                      pt={val}
                      className={`text-sm font-semibold ${val < 0 ? "text-negative" : "text-ink"}`}
                    />
                  </div>
                </div>
                <ProgressBar value={Math.max(0, val)} max={maxVal} tone={val < 0 ? "negative" : "brand"} />
              </div>
            );
          })}
        </div>
      ) : (
        <EmptyState message={t.noEntries} />
      )}
    </Panel>
  );
}

export function WeekdayWidget({ data, modes, onModeChange }) {
  const { t } = useLanguage();
  const mode = modes.weekdayMode || "total";

  const chartData = useMemo(
    () =>
      (data?.by_weekday || []).map((d) => ({
        dayKey: d.day,
        day: t.chartsUi.weekdays[d.day] || d.day,
        total: egpNumber(d.total_pt || 0),
        avg: egpNumber(d.avg_pt || 0),
        totalPt: d.total_pt || 0,
        avgPt: d.avg_pt || 0,
        count: d.count || 0,
      })),
    [data, t.chartsUi.weekdays]
  );

  const peak = useMemo(() => {
    if (!chartData.length) return null;
    const key = mode === "avg" ? "avgPt" : "totalPt";
    const best = chartData.reduce((a, b) => (b[key] > a[key] ? b : a), chartData[0]);
    return best[key] > 0 ? best : null;
  }, [chartData, mode]);

  const dataKey = mode === "avg" ? "avg" : "total";

  return (
    <Panel className="flex flex-col h-full">
      <PanelHeader
        title={t.chartsUi.widgets.weekday}
        subtitle={peak ? t.chartsUi.peakDay(peak.day, `${egp(mode === "avg" ? peak.avgPt : peak.totalPt)} ${t.egp}`) : null}
        action={
          <ModePills
            value={mode}
            onChange={(v) => onModeChange({ weekdayMode: v })}
            items={[
              { value: "total", label: t.chartsUi.modes.weekdayTotal },
              { value: "avg", label: t.chartsUi.modes.weekdayAvg },
            ]}
          />
        }
      />
      {chartData.some((d) => d.totalPt > 0) ? (
        <>
          <div className="h-[220px] w-full min-w-0" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 6, right: 8, left: 4, bottom: 0 }}>
                <CartesianGrid {...GRID_PROPS} />
                <XAxis dataKey="day" {...AXIS_PROPS} />
                <YAxis {...AXIS_PROPS} tickFormatter={(v) => compactEgp(v * 100)} width={58} />
                <Tooltip content={<ChartTooltipBox formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`} />} />
                <Bar isAnimationActive={false} dataKey={dataKey} name={t.chartsUi.spendCol} maxBarSize={28} radius={[3, 3, 0, 0]}>
                  {chartData.map((d) => (
                    <Cell key={d.dayKey} fill={peak && peak.dayKey === d.dayKey ? "var(--chart-1)" : "var(--chart-2)"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <ChartTableDisclosure
            rows={chartData}
            columns={[
              { key: "day", label: t.date },
              { key: "count", label: t.chartsUi.countCol, align: "right" },
              { key: "total", label: t.chartsUi.modes.weekdayTotal, align: "right", render: (r) => r.total.toLocaleString("en-US") },
              { key: "avg", label: t.chartsUi.modes.weekdayAvg, align: "right", render: (r) => r.avg.toLocaleString("en-US") },
            ]}
          />
        </>
      ) : (
        <EmptyState message={t.noEntries} />
      )}
    </Panel>
  );
}

export function TopNotesWidget({ data, modes, onModeChange, onDrillDown }) {
  const { t, tr } = useLanguage();
  const tab = modes.notesTab === "merchants" ? "merchants" : "items";
  const rows =
    tab === "merchants"
      ? data?.top_merchants || []
      : data?.top_items || data?.top_notes || [];
  const maxPt = useMemo(() => Math.max(1, ...rows.map((n) => n.total_pt || 0)), [rows]);

  return (
    <Panel className="flex flex-col h-full">
      <PanelHeader
        title={t.chartsUi.widgets.top_notes || t.topNotes}
        action={
          <div className="flex flex-wrap items-center gap-1.5 justify-end">
            <ModePills
              value={tab}
              onChange={(v) => onModeChange({ notesTab: v })}
              items={[
                { value: "items", label: t.chartsUi.modes.itemsTab },
                { value: "merchants", label: t.chartsUi.modes.merchantsTab },
              ]}
            />
            <ModePills
              value={modes.notesLimit || 8}
              onChange={(v) => onModeChange({ notesLimit: v })}
              items={[
                { value: 5, label: t.chartsUi.modes.topN(5) },
                { value: 10, label: t.chartsUi.modes.topN(10) },
                { value: 20, label: t.chartsUi.modes.topN(20) },
              ]}
            />
            <ModePills
              value={modes.notesSort || "amount"}
              onChange={(v) => onModeChange({ notesSort: v })}
              items={[
                { value: "amount", label: t.chartsUi.modes.sortAmount },
                { value: "count", label: t.chartsUi.modes.sortCount },
              ]}
            />
          </div>
        }
      />
      {rows.length > 0 ? (
        <div className="divide-y divide-rule flex-1">
          {rows.map((item, idx) => {
            const label = item.name || item.note || "-";
            const key = item.key || label;
            return (
              <button
                key={key || idx}
                type="button"
                onClick={() =>
                  onDrillDown?.({
                    type: tab === "merchants" ? "merchant" : "item",
                    key,
                    label: tr(label),
                  })
                }
                className="w-full text-start py-2.5 px-1 -mx-1 rounded-control space-y-1.5 hover:bg-raised/60 transition-colors pressable cursor-pointer"
              >
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0 flex items-center gap-2">
                    <span className="text-sm font-medium text-ink truncate">{tr(label)}</span>
                    <span className="text-xs text-faint num shrink-0">×{item.count}</span>
                  </div>
                  <MoneyValue pt={item.total_pt || 0} className="text-sm font-semibold text-ink shrink-0" />
                </div>
                <ProgressBar value={item.total_pt || 0} max={maxPt} tone="brand" className="h-1" />
              </button>
            );
          })}
        </div>
      ) : (
        <EmptyState message={t.noEntries} />
      )}
    </Panel>
  );
}

export function AnalyticsCustomizeSheet({ open, onClose, prefs, onApplyPreset, onUpdatePrefs, onReset }) {
  const { t } = useLanguage();

  function toggleKpi(kpiId) {
    const has = prefs.kpis.includes(kpiId);
    if (has && prefs.kpis.length <= 1) return;
    const next = has ? prefs.kpis.filter((k) => k !== kpiId) : [...prefs.kpis, kpiId];
    onUpdatePrefs({ ...prefs, activePreset: "custom", kpis: next });
  }

  function updateWidget(id, patch) {
    const next = prefs.widgets.map((w) => (w.id === id ? { ...w, ...patch } : w));
    onUpdatePrefs({ ...prefs, activePreset: "custom", widgets: next });
  }

  function moveWidget(idx, dir) {
    const nextIdx = idx + dir;
    if (nextIdx < 0 || nextIdx >= prefs.widgets.length) return;
    const copy = [...prefs.widgets];
    const [item] = copy.splice(idx, 1);
    copy.splice(nextIdx, 0, item);
    onUpdatePrefs({ ...prefs, activePreset: "custom", widgets: copy });
  }

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={t.chartsUi.customizeTitle}
      subtitle={t.chartsUi.customizeDesc}
      size="lg"
      footer={
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Button variant="ghost" size="sm" onClick={onReset}>
            <IconRotateCcw className="w-3.5 h-3.5" />
            <span>{t.chartsUi.resetDefault}</span>
          </Button>
          <Button variant="primary" size="sm" onClick={onClose}>
            <IconCheck className="w-3.5 h-3.5" />
            <span>{t.save}</span>
          </Button>
        </div>
      }
    >
      <div className="space-y-6">
        <div className="space-y-2.5">
          <div className="text-xs font-medium text-muted">{t.chartsUi.presetsLabel}</div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {Object.keys(ANALYTICS_PRESETS).map((key) => {
              const active = prefs.activePreset === key;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => onApplyPreset(key)}
                  className={clsx(
                    "px-3 py-2.5 rounded-control border text-xs font-medium text-start transition-colors pressable cursor-pointer",
                    active
                      ? "bg-brand-soft text-brand-ink border-brand/40"
                      : "bg-raised/60 text-ink border-border hover:bg-raised"
                  )}
                >
                  {t.chartsUi.presets[key]}
                </button>
              );
            })}
          </div>
        </div>

        <div className="space-y-2.5 pt-4 border-t border-rule">
          <div className="text-xs font-medium text-muted">{t.chartsUi.kpisTitle}</div>
          <div className="flex flex-wrap gap-2">
            {ALL_KPIS.map((id) => {
              const active = prefs.kpis.includes(id);
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => toggleKpi(id)}
                  className={clsx(
                    "inline-flex items-center gap-1.5 h-8 px-3 rounded-control border text-xs font-medium transition-colors pressable cursor-pointer",
                    active ? "bg-brand-soft text-brand-ink border-brand/35" : "bg-surface text-muted border-border hover:text-ink"
                  )}
                >
                  {active && <IconCheck className="w-3.5 h-3.5" />}
                  <span>{t.chartsUi.kpis[id]}</span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="space-y-2.5 pt-4 border-t border-rule">
          <div className="text-xs font-medium text-muted">{t.chartsUi.widgetsTitle}</div>
          <div className="divide-y divide-rule border border-border rounded-control bg-ground/40">
            {prefs.widgets.map((w, idx) => (
              <div key={w.id} className="px-3 py-2.5 flex flex-wrap items-center justify-between gap-2.5">
                <label className="flex items-center gap-2.5 text-sm text-ink cursor-pointer min-w-0 flex-1">
                  <input
                    type="checkbox"
                    checked={w.visible}
                    onChange={(e) => updateWidget(w.id, { visible: e.target.checked })}
                    className="w-4 h-4 accent-[var(--brand)] rounded cursor-pointer"
                  />
                  <span className={clsx("truncate font-medium", !w.visible && "text-faint line-through")}>
                    {t.chartsUi.widgets[w.id]}
                  </span>
                </label>

                <div className="flex items-center gap-1.5 shrink-0">
                  <ModePills
                    value={w.span}
                    onChange={(span) => updateWidget(w.id, { span })}
                    items={[
                      { value: "half", label: t.chartsUi.halfWidth },
                      { value: "full", label: t.chartsUi.fullWidth },
                    ]}
                  />
                  <button
                    type="button"
                    disabled={idx === 0}
                    onClick={() => moveWidget(idx, -1)}
                    aria-label={t.chartsUi.moveUp}
                    className="w-7 h-7 inline-flex items-center justify-center rounded-control border border-border bg-surface text-muted hover:text-ink disabled:opacity-35 pressable cursor-pointer"
                  >
                    <IconArrowUp />
                  </button>
                  <button
                    type="button"
                    disabled={idx === prefs.widgets.length - 1}
                    onClick={() => moveWidget(idx, 1)}
                    aria-label={t.chartsUi.moveDown}
                    className="w-7 h-7 inline-flex items-center justify-center rounded-control border border-border bg-surface text-muted hover:text-ink disabled:opacity-35 pressable cursor-pointer"
                  >
                    <IconArrowDown />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </Sheet>
  );
}
