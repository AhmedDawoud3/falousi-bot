import { useMemo } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { merchantName } from "@/categories/merchantLabel";
import { useLanguage } from "@/i18n";
import { compactEgp, egp, egpNumber } from "@/ui/money";
import { Badge, EmptyState, MoneyValue, Panel, PanelHeader, ProgressBar } from "@/ui/ui";
import {
  AXIS_PROPS,
  ChartLegend,
  ChartTableDisclosure,
  ChartTooltipBox,
  GRID_PROPS,
} from "./ChartWidgets";
import type { ChartModes, DrillTarget } from "./chartsPrefs";
import { ModePills } from "./WidgetControls";

interface NetWorthRow {
  month?: string;
  investments_pt?: number;
  cash_pt?: number;
  people_pt?: number;
  total_pt?: number;
}

interface AccountSpendRow {
  id: string;
  name?: string;
  type?: string;
  balance_pt?: number;
  spend_pt?: number;
}

interface WeekdayRow {
  day: string;
  total_pt?: number;
  avg_pt?: number;
  count?: number;
}

interface TopNoteRow {
  id?: string;
  key?: string;
  name?: string;
  name_en?: string;
  name_ar?: string;
  note?: string;
  count?: number;
  total_pt?: number;
  [key: string]: unknown;
}

export interface WealthDashboardLike {
  net_worth?: NetWorthRow[];
  by_account?: AccountSpendRow[];
  by_weekday?: WeekdayRow[];
  top_merchants?: TopNoteRow[];
  top_items?: TopNoteRow[];
  top_notes?: TopNoteRow[];
  [key: string]: unknown;
}

export interface WealthWidgetProps {
  data?: WealthDashboardLike | null;
  modes: ChartModes;
  onModeChange: (patch: Partial<ChartModes>) => void;
}

export function NetWorthWidget({ data, modes, onModeChange }: WealthWidgetProps) {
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
                  <XAxis
                    dataKey="month"
                    {...AXIS_PROPS}
                    tickFormatter={(m) => String(m).slice(5)}
                  />
                  <YAxis {...AXIS_PROPS} tickFormatter={(v) => compactEgp(v * 100)} width={58} />
                  <Tooltip
                    content={
                      <ChartTooltipBox
                        formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`}
                      />
                    }
                  />
                  <Line
                    isAnimationActive={false}
                    type="monotone"
                    dataKey="total"
                    name={t.netWorth}
                    stroke="var(--chart-1)"
                    strokeWidth={2.2}
                    dot={{ r: 2.5 }}
                  />
                </LineChart>
              ) : mode === "delta" ? (
                <BarChart data={netWorthData} margin={{ top: 6, right: 8, left: 4, bottom: 0 }}>
                  <CartesianGrid {...GRID_PROPS} />
                  <XAxis
                    dataKey="month"
                    {...AXIS_PROPS}
                    tickFormatter={(m) => String(m).slice(5)}
                  />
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
                    dataKey="delta"
                    name={t.chartsUi.modes.delta}
                    maxBarSize={26}
                    radius={[3, 3, 0, 0]}
                  >
                    {netWorthData.map((entry, idx) => (
                      <Cell
                        key={idx}
                        fill={entry.delta >= 0 ? "var(--positive)" : "var(--negative)"}
                      />
                    ))}
                  </Bar>
                </BarChart>
              ) : (
                <AreaChart data={netWorthData} margin={{ top: 6, right: 8, left: 4, bottom: 0 }}>
                  <CartesianGrid {...GRID_PROPS} />
                  <XAxis
                    dataKey="month"
                    {...AXIS_PROPS}
                    tickFormatter={(m) => String(m).slice(5)}
                  />
                  <YAxis {...AXIS_PROPS} tickFormatter={(v) => compactEgp(v * 100)} width={58} />
                  <Tooltip
                    content={
                      <ChartTooltipBox
                        formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`}
                      />
                    }
                  />
                  <Area
                    isAnimationActive={false}
                    type="linear"
                    dataKey="investments"
                    stackId="nw"
                    name={t.investmentsPart}
                    stroke="var(--chart-1)"
                    fill="var(--chart-1)"
                    fillOpacity={0.14}
                    strokeWidth={2}
                  />
                  <Area
                    isAnimationActive={false}
                    type="linear"
                    dataKey="cash"
                    stackId="nw"
                    name={t.cashAndBank}
                    stroke="var(--chart-2)"
                    fill="var(--chart-2)"
                    fillOpacity={0.1}
                    strokeWidth={1.5}
                  />
                  <Area
                    isAnimationActive={false}
                    type="linear"
                    dataKey="people"
                    stackId="nw"
                    name={t.withPeople}
                    stroke="var(--chart-3)"
                    fill="var(--chart-3)"
                    fillOpacity={0.1}
                    strokeWidth={1.5}
                  />
                </AreaChart>
              )}
            </ResponsiveContainer>
          </div>
          <ChartTableDisclosure
            rows={netWorthData}
            columns={[
              { key: "month", label: t.date },
              {
                key: "investments",
                label: t.investmentsPart,
                align: "right",
                render: (r) => r.investments.toLocaleString("en-US"),
              },
              {
                key: "cash",
                label: t.cashAndBank,
                align: "right",
                render: (r) => r.cash.toLocaleString("en-US"),
              },
              {
                key: "total",
                label: t.netWorth,
                align: "right",
                render: (r) => r.total.toLocaleString("en-US"),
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

export function AccountsWidget({ data, modes, onModeChange }: WealthWidgetProps) {
  const { t, tr } = useLanguage();
  const mode = modes.accMode || "spend";
  const rows = useMemo(() => {
    const raw = [...(data?.by_account || [])];
    if (mode === "balance") {
      raw.sort((a, b) => Math.abs(b.balance_pt || 0) - Math.abs(a.balance_pt || 0));
    } else {
      raw.sort((a, b) => (b.spend_pt || 0) - (a.spend_pt || 0));
    }
    return raw;
  }, [data, mode]);

  const maxVal = useMemo(
    () =>
      Math.max(
        1,
        ...rows.map((r) => (mode === "balance" ? Math.max(0, r.balance_pt || 0) : r.spend_pt || 0)),
      ),
    [rows, mode],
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
            const val = mode === "balance" ? acc.balance_pt || 0 : acc.spend_pt || 0;
            const share =
              totalSpend > 0 && mode === "spend"
                ? Math.round(((acc.spend_pt || 0) / totalSpend) * 100)
                : null;
            return (
              <div key={acc.id} className="space-y-1.5">
                <div className="flex items-center justify-between gap-2 text-sm">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="font-medium text-ink truncate">{tr(acc.name)}</span>
                    <Badge tone="neutral">
                      {t.chatUi.accountTypes[acc.type || ""] || acc.type}
                    </Badge>
                    {share != null && <span className="text-xs text-faint num">{share}%</span>}
                  </div>
                  <div className="text-end shrink-0">
                    <MoneyValue
                      pt={val}
                      className={`text-sm font-semibold ${val < 0 ? "text-negative" : "text-ink"}`}
                    />
                  </div>
                </div>
                <ProgressBar
                  value={Math.max(0, val)}
                  max={maxVal}
                  tone={val < 0 ? "negative" : "brand"}
                />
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

export function WeekdayWidget({ data, modes, onModeChange }: WealthWidgetProps) {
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
    [data, t.chartsUi.weekdays],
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
        subtitle={
          peak
            ? t.chartsUi.peakDay(
                peak.day,
                `${egp(mode === "avg" ? peak.avgPt : peak.totalPt)} ${t.egp}`,
              )
            : null
        }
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
                <Tooltip
                  content={
                    <ChartTooltipBox
                      formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`}
                    />
                  }
                />
                <Bar
                  isAnimationActive={false}
                  dataKey={dataKey}
                  name={t.chartsUi.spendCol}
                  maxBarSize={28}
                  radius={[3, 3, 0, 0]}
                >
                  {chartData.map((d) => (
                    <Cell
                      key={d.dayKey}
                      fill={peak && peak.dayKey === d.dayKey ? "var(--chart-1)" : "var(--chart-2)"}
                    />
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
              {
                key: "total",
                label: t.chartsUi.modes.weekdayTotal,
                align: "right",
                render: (r) => r.total.toLocaleString("en-US"),
              },
              {
                key: "avg",
                label: t.chartsUi.modes.weekdayAvg,
                align: "right",
                render: (r) => r.avg.toLocaleString("en-US"),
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

export interface TopNotesWidgetProps extends WealthWidgetProps {
  onDrillDown?: (target: DrillTarget) => void;
}

export function TopNotesWidget({ data, modes, onModeChange, onDrillDown }: TopNotesWidgetProps) {
  const { lang, t, tr } = useLanguage();
  const tab = modes.notesTab === "merchants" ? "merchants" : "items";
  const rows =
    tab === "merchants" ? data?.top_merchants || [] : data?.top_items || data?.top_notes || [];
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
              onChange={(v) => onModeChange({ notesLimit: Number(v) })}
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
            const rawLabel = item.name || item.note || "-";
            const displayLabel =
              tab === "merchants"
                ? merchantName({ ...item, id: item.id || item.key || rawLabel }, lang) || rawLabel
                : tr(rawLabel);
            const key = item.id || item.key || rawLabel;
            return (
              <button
                key={key || idx}
                type="button"
                onClick={() =>
                  onDrillDown?.({
                    type: tab === "merchants" ? "merchant" : "item",
                    key,
                    label: displayLabel,
                  })
                }
                className="w-full text-start py-2.5 px-1 -mx-1 rounded-control space-y-1.5 hover:bg-raised/60 transition-colors pressable cursor-pointer"
              >
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0 flex items-center gap-2">
                    <span className="text-sm font-medium text-ink truncate">
                      <bdi>{displayLabel}</bdi>
                    </span>
                    <span className="text-xs text-faint num shrink-0">×{item.count}</span>
                  </div>
                  <MoneyValue
                    pt={item.total_pt || 0}
                    className="text-sm font-semibold text-ink shrink-0"
                  />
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
