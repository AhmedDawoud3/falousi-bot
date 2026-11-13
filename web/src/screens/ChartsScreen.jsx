import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AXIS_PROPS, ChartLegend, ChartTableDisclosure, ChartTooltipBox, GRID_PROPS } from "../components/ChartWidgets.jsx";
import {
  DividedStrip,
  EmptyState,
  ErrorBlock,
  MoneyValue,
  PageHeader,
  Panel,
  PanelHeader,
  ProgressBar,
  Select,
  SkeletonRows,
} from "../components/ui.jsx";
import { api, onDataChanged } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { compactEgp, egp, egpNumber } from "../lib/money.js";

function findCategoryNode(nodes, path) {
  for (const node of nodes || []) {
    if ((node.category || node.key) === path) return node;
    const hit = findCategoryNode(node.children, path);
    if (hit) return hit;
  }
  return null;
}

export function ChartsScreen() {
  const { t, tr } = useLanguage();
  const [month, setMonth] = useState("");
  const [dash, setDash] = useState(null);
  const [catPath, setCatPath] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      const q = month ? `?month=${encodeURIComponent(month)}` : "";
      const res = await api(`dashboard${q}`);
      setDash(res);
      if (!month && res?.month) setMonth(res.month);
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [month, t.loadFailed]);

  useEffect(() => {
    load();
    return onDataChanged(load);
  }, [load]);

  const burnData = useMemo(
    () =>
      (dash?.on_track?.days || []).map((d) => ({
        day: d.day,
        actual: egpNumber(d.used_pt),
        pace: egpNumber(d.pace_pt),
      })),
    [dash]
  );

  const historyData = useMemo(
    () =>
      (dash?.history || []).map((h) => ({
        month: h.month,
        used: egpNumber(h.used_pt),
        fixed: egpNumber(h.fixed_pt),
        goal: egpNumber(h.goal_pt),
        income: egpNumber(h.income_pt),
      })),
    [dash]
  );

  const netWorthData = useMemo(
    () =>
      (dash?.net_worth || []).map((w) => ({
        month: w.month,
        investments: egpNumber(w.investments_pt),
        cash: egpNumber(w.cash_pt),
        people: egpNumber(w.people_pt),
        total: egpNumber(w.total_pt),
      })),
    [dash]
  );

  const activeCategories = useMemo(() => {
    const roots = dash?.categories || [];
    if (catPath.length === 0) return roots;
    const current = findCategoryNode(roots, catPath[catPath.length - 1]);
    return current?.children?.length ? current.children : roots;
  }, [dash, catPath]);

  const topCatMax = useMemo(
    () => Math.max(1, ...activeCategories.map((c) => c.total_pt || 0)),
    [activeCategories]
  );

  if (loading && !dash) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.charts} />
        <Panel>
          <SkeletonRows rows={6} />
        </Panel>
      </div>
    );
  }

  if (error && !dash) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.charts} />
        <ErrorBlock message={error} onRetry={load} />
      </div>
    );
  }

  const data = dash || {};
  const money = data.money || {};

  return (
    <div className="space-y-5">
      <PageHeader
        title={t.nav.charts}
        subtitle={t.navDesc.charts}
        actions={
          <Select
            compact
            value={month}
            onChange={(e) => {
              setCatPath([]);
              setMonth(e.target.value);
            }}
            className="w-36"
          >
            {(data.months || [data.month]).filter(Boolean).map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </Select>
        }
      />

      <DividedStrip
        items={[
          {
            key: "nw",
            label: t.netWorth,
            value: egp(money.total_pt || 0),
            unit: t.egp,
          },
          {
            key: "free",
            label: t.freeBudget,
            value: egp(data.used_pt || 0),
            unit: t.egp,
            sub: `${t.target}: ${egp(data.budget_pt || 0)}`,
          },
          {
            key: "fixed",
            label: t.fixedBills,
            value: egp(data.fixed_pt || 0),
            unit: t.egp,
          },
          {
            key: "goals",
            label: t.kinds.goal,
            value: egp(data.goal_pt || 0),
            unit: t.egp,
          },
        ]}
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
        <Panel className="flex flex-col">
          <PanelHeader
            title={t.onTrack}
            action={
              <ChartLegend
                items={[
                  { label: t.actualCumulative, color: "var(--chart-1)" },
                  { label: t.budgetPaceLine, color: "var(--faint)", dashed: true },
                ]}
              />
            }
          />
          {burnData.length > 0 ? (
            <>
              <div className="h-[220px] w-full" dir="ltr">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={burnData} margin={{ top: 6, right: 8, left: 4, bottom: 0 }}>
                    <CartesianGrid {...GRID_PROPS} />
                    <XAxis dataKey="day" {...AXIS_PROPS} minTickGap={16} />
                    <YAxis {...AXIS_PROPS} tickFormatter={(v) => compactEgp(v * 100)} width={58} />
                    <Tooltip
                      content={
                        <ChartTooltipBox
                          formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`}
                        />
                      }
                    />
                    <Line
                      type="linear"
                      dataKey="pace"
                      name={t.budgetPaceLine}
                      stroke="var(--faint)"
                      strokeDasharray="4 4"
                      strokeWidth={1.5}
                      dot={false}
                    />
                    <Line
                      type="linear"
                      dataKey="actual"
                      name={t.actualCumulative}
                      stroke="var(--chart-1)"
                      strokeWidth={2}
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <ChartTableDisclosure
                rows={burnData}
                columns={[
                  { key: "day", label: t.date },
                  { key: "actual", label: t.actualCumulative, align: "right", render: (r) => r.actual.toLocaleString("en-US") },
                  { key: "pace", label: t.budgetPaceLine, align: "right", render: (r) => r.pace.toLocaleString("en-US") },
                ]}
              />
            </>
          ) : (
            <EmptyState message={t.noEntries} />
          )}
        </Panel>

        <Panel className="flex flex-col">
          <PanelHeader
            title={t.netWorthHistory}
            action={
              <ChartLegend
                items={[
                  { label: t.investmentsPart, color: "var(--chart-1)" },
                  { label: t.cashAndBank, color: "var(--chart-2)" },
                  { label: t.withPeople, color: "var(--chart-3)" },
                ]}
              />
            }
          />
          {netWorthData.length > 0 ? (
            <>
              <div className="h-[220px] w-full" dir="ltr">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={netWorthData} margin={{ top: 6, right: 8, left: 4, bottom: 0 }}>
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
                    <Area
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
      </div>

      <Panel>
        <PanelHeader
          title={t.monthHistory}
          action={
            <ChartLegend
              items={[
                { label: t.kinds.free, color: "var(--chart-1)" },
                { label: t.kinds.fixed, color: "var(--chart-2)" },
                { label: t.kinds.goal, color: "var(--chart-3)" },
                { label: t.kinds.income, color: "var(--faint)", dashed: true },
              ]}
            />
          }
        />
        {historyData.length > 0 ? (
          <>
            <div className="h-[240px] w-full" dir="ltr">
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
                  <Bar dataKey="used" stackId="flow" name={t.kinds.free} fill="var(--chart-1)" maxBarSize={28} radius={[0, 0, 0, 0]} />
                  <Bar dataKey="fixed" stackId="flow" name={t.kinds.fixed} fill="var(--chart-2)" maxBarSize={28} />
                  <Bar dataKey="goal" stackId="flow" name={t.kinds.goal} fill="var(--chart-3)" maxBarSize={28} radius={[3, 3, 0, 0]} />
                  <Line type="linear" dataKey="income" name={t.kinds.income} stroke="var(--faint)" strokeDasharray="4 4" strokeWidth={1.5} dot={false} />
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
              ]}
            />
          </>
        ) : (
          <EmptyState message={t.noEntries} />
        )}
      </Panel>

      {/* Categories Breakdown + Top Notes */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        <Panel className="lg:col-span-7 flex flex-col">
          <PanelHeader
            title={t.topCategories}
            subtitle={
              catPath.length > 0 && (
                <button
                  type="button"
                  onClick={() => setCatPath((prev) => prev.slice(0, -1))}
                  className="text-brand hover:underline font-medium"
                >
                  ← {tr(catPath[catPath.length - 1])}
                </button>
              )
            }
          />
          {activeCategories.length > 0 ? (
            <div className="space-y-3.5 flex-1">
              {activeCategories.map((cat) => {
                const limit = cat.limit_pt || 0;
                const used = cat.total_pt || 0;
                const over = limit > 0 && used > limit;
                const hasChildren = Array.isArray(cat.children) && cat.children.length > 0;
                return (
                  <div key={cat.key} className="space-y-1.5">
                    <div className="flex items-center justify-between gap-3 text-sm">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="font-medium text-ink truncate">{tr(cat.name)}</span>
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
                        <MoneyValue
                          pt={used}
                          className={`text-sm font-semibold ${over ? "text-negative" : "text-ink"}`}
                        />
                        {limit > 0 && (
                          <span className="text-xs text-faint ms-1.5">/ {egp(limit)}</span>
                        )}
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
          ) : (
            <EmptyState message={t.noEntries} />
          )}
        </Panel>

        <Panel className="lg:col-span-5 flex flex-col">
          <PanelHeader title={t.topNotes} />
          {(data.top_notes || []).length > 0 ? (
            <div className="divide-y divide-rule flex-1">
              {data.top_notes.map((item, idx) => (
                <div key={idx} className="py-2.5 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-ink truncate">{tr(item.note)}</div>
                    <div className="text-xs text-faint num">×{item.count}</div>
                  </div>
                  <MoneyValue pt={item.total_pt || 0} className="text-sm font-semibold text-ink shrink-0" />
                </div>
              ))}
            </div>
          ) : (
            <EmptyState message={t.noEntries} />
          )}
        </Panel>
      </div>
    </div>
  );
}
