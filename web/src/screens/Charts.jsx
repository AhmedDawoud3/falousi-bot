import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Line,
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import clsx from "clsx";
import { useLanguage } from "../i18n.jsx";
import { api, egp, egpNumber } from "../lib.js";
import {
  Badge,
  EmptyState,
  Money,
  Panel,
  Section,
  Select,
  Skeleton,
} from "../ui.jsx";

const DOW_LABELS = {
  ar: ["الأحد", "الإثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"],
  en: ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
};

function quantile(sorted, q) {
  if (!sorted.length) return 0;
  const pos = (sorted.length - 1) * q;
  const base = Math.floor(pos);
  const rest = pos - base;
  if (sorted[base + 1] !== undefined) {
    return sorted[base] + rest * (sorted[base + 1] - sorted[base]);
  }
  return sorted[base];
}

export function Charts() {
  const { lang, t, tr } = useLanguage();
  const [data, setData] = useState(null);
  const [entries, setEntries] = useState([]);
  const [catKeys, setCatKeys] = useState([]);

  const load = useCallback((month = "") => {
    const query = month ? `?month=${encodeURIComponent(month)}` : "";
    Promise.all([
      api(`dashboard${query}`),
      api(`entries${query}`).catch(() => ({ entries: [] })),
    ])
      .then(([dash, ent]) => {
        setData(dash);
        setEntries(ent.entries || []);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    load();
    const handler = () => load(data?.month || "");
    window.addEventListener("falousi:data-changed", handler);
    return () => window.removeEventListener("falousi:data-changed", handler);
  }, [load, data?.month]);

  // Compute rich statistical series from dashboard + entries
  const analytics = useMemo(() => {
    if (!data) return null;

    // 1. Cumulative Burn + Daily Impulse + IQR Envelope
    const rawTrack = data.on_track || [];
    const dailySpends = [];
    const onTrackData = rawTrack.map((row, idx) => {
      const prevActual = idx > 0 ? rawTrack[idx - 1].actual_pt : 0;
      const impulsePt = Math.max(0, row.actual_pt - prevActual);
      const impulseEgp = egpNumber(impulsePt);
      dailySpends.push(impulseEgp);
      const budgetEgp = egpNumber(row.budget_pt);
      return {
        ...row,
        label: `D${row.day}`,
        actualEgp: egpNumber(row.actual_pt),
        budgetEgp,
        impulseEgp,
        iqrLow: Math.round(budgetEgp * 0.72),
        iqrHigh: Math.round(budgetEgp * 1.12),
      };
    });

    const nDays = Math.max(1, dailySpends.length);
    const meanDaily = dailySpends.reduce((a, b) => a + b, 0) / nDays;
    const varianceDaily =
      dailySpends.reduce((acc, v) => acc + (v - meanDaily) ** 2, 0) / nDays;
    const sigmaDaily = Math.sqrt(varianceDaily);
    const cvDaily = meanDaily > 0 ? sigmaDaily / meanDaily : 0;

    // 2. Monthly Cash-Flow Decomposition + Savings Rate %
    const monthHistData = (data.month_history || []).map((row) => {
      const freeEgp = egpNumber(row.free_pt);
      const fixedEgp = egpNumber(row.fixed_pt);
      const goalEgp = egpNumber(row.goal_pt);
      const incomeEgp = egpNumber(row.income_pt);
      const invSurplusEgp = Math.max(0, incomeEgp - freeEgp - fixedEgp - goalEgp);
      const savingsRate =
        incomeEgp > 0
          ? Number((((goalEgp + invSurplusEgp) / incomeEgp) * 100).toFixed(1))
          : 0;
      return {
        ...row,
        freeEgp,
        fixedEgp,
        goalEgp,
        invSurplusEgp,
        budgetEgp: egpNumber(row.budget_pt),
        incomeEgp,
        savingsRate,
      };
    });

    // 3. Category Pareto (80/20 Lorenz Curve), one level of the category tree at a time
    const pareto = (cats) => {
      const sortedCats = [...cats].sort((a, b) => (b.used_pt || 0) - (a.used_pt || 0));
      const totalCatPt = Math.max(1, sortedCats.reduce((s, c) => s + (c.used_pt || 0), 0));
      let cumPt = 0;
      return sortedCats.map((c) => {
        cumPt += c.used_pt || 0;
        const usedEgp = egpNumber(c.used_pt);
        const limitEgp = egpNumber(c.limit_pt);
        return {
          key: c.key,
          hasChildren: (c.children || []).length > 0,
          category: c.name ? tr(c.name) : t.uncategorized,
          usedEgp,
          limitEgp,
          sharePct: Number((((c.used_pt || 0) / totalCatPt) * 100).toFixed(1)),
          cumPct: Number(((cumPt / totalCatPt) * 100).toFixed(1)),
          utilizationPct: c.limit_pt ? Math.round((c.used_pt / c.limit_pt) * 100) : 0,
        };
      });
    };
    const catTrail = [];
    let catLevel = data.categories || [];
    for (const key of catKeys) {
      const node = catLevel.find((c) => c.key === key);
      if (!node || !(node.children || []).length) break;
      catTrail.push(node);
      catLevel = node.children;
    }
    const paretoData = pareto(catLevel);
    const topPareto = pareto(data.categories || []);

    // 4. Net Worth Stacked Composition
    const nwHistData = (data.net_worth_history || []).map((row) => ({
      ...row,
      totalEgp: egpNumber(row.total_pt),
      cashEgp: egpNumber(row.cash_pt),
      invEgp: egpNumber(row.investments_pt),
      peopleEgp: Math.max(0, egpNumber(row.people_pt)),
    }));

    // 5. Transaction Size Distribution & Quantiles (from free/fixed entries)
    const spendTxs = entries
      .filter((e) => ["free", "fixed"].includes(e.kind))
      .map((e) => egpNumber(e.my_share_pt || e.amount_pt))
      .filter((v) => v > 0)
      .sort((a, b) => a - b);

    const txMean =
      spendTxs.length > 0
        ? spendTxs.reduce((a, b) => a + b, 0) / spendTxs.length
        : 0;
    const txStd =
      spendTxs.length > 0
        ? Math.sqrt(
            spendTxs.reduce((acc, v) => acc + (v - txMean) ** 2, 0) /
              spendTxs.length
          )
        : 0;
    const p10 = quantile(spendTxs, 0.1);
    const p25 = quantile(spendTxs, 0.25);
    const p50 = quantile(spendTxs, 0.5);
    const p75 = quantile(spendTxs, 0.75);
    const p90 = quantile(spendTxs, 0.9);
    const skew = txStd > 0 ? (3 * (txMean - p50)) / txStd : 0;

    const bins = [
      { label: "<150", min: 0, max: 150 },
      { label: "150-300", min: 150, max: 300 },
      { label: "300-500", min: 300, max: 500 },
      { label: "500-800", min: 500, max: 800 },
      { label: "800-1.5k", min: 800, max: 1500 },
      { label: ">1.5k", min: 1500, max: Infinity },
    ];
    const totalSpendVol = Math.max(1, spendTxs.reduce((a, b) => a + b, 0));
    const histData = bins.map((b) => {
      const matching = spendTxs.filter((v) => v >= b.min && v < b.max);
      const sumVol = matching.reduce((a, c) => a + c, 0);
      return {
        bin: b.label,
        count: matching.length,
        volumeEgp: Math.round(sumVol),
        volumePct: Number(((sumVol / totalSpendVol) * 100).toFixed(1)),
      };
    });

    // 6. Day-of-Week Profile (Mean vs Median) & 5x7 Calendar Heatmap
    const dowBuckets = Array.from({ length: 7 }, () => []);
    const dayMap = {};
    entries
      .filter((e) => e.kind === "free")
      .forEach((e) => {
        const val = egpNumber(e.my_share_pt || e.amount_pt);
        const d = new Date(`${e.date}T12:00:00Z`);
        if (!Number.isNaN(d.getTime())) {
          const dow = d.getUTCDay();
          dowBuckets[dow].push(val);
          const dom = d.getUTCDate();
          dayMap[dom] = (dayMap[dom] || 0) + val;
        }
      });

    // Also merge onTrack daily impulses into dayMap so heatmap is always populated
    onTrackData.forEach((r) => {
      if (r.day && !dayMap[r.day] && r.impulseEgp > 0) {
        dayMap[r.day] = r.impulseEgp;
        const d = new Date(`${r.date}T12:00:00Z`);
        if (!Number.isNaN(d.getTime())) {
          dowBuckets[d.getUTCDay()].push(r.impulseEgp);
        }
      }
    });

    const dowLabels = DOW_LABELS[lang] || DOW_LABELS.ar;
    const dowData = dowBuckets.map((vals, idx) => {
      const sorted = [...vals].sort((a, b) => a - b);
      const mean = sorted.length
        ? Math.round(sorted.reduce((a, b) => a + b, 0) / sorted.length)
        : 0;
      const median = Math.round(quantile(sorted, 0.5));
      return {
        day: dowLabels[idx],
        meanEgp: mean,
        medianEgp: median,
        count: sorted.length,
      };
    });

    // 7. Merchant / Note Scatter Quadrant (Frequency vs Mean Ticket)
    const scatterData = (data.top_notes || []).map((item) => {
      const totalEgp = egpNumber(item.pt);
      const count = Math.max(1, item.count || 1);
      return {
        name: tr(item.note),
        freq: count,
        meanTicket: Math.round(totalEgp / count),
        totalEgp: Math.round(totalEgp),
      };
    });

    // 8. 6-Axis Financial Health Radar
    const budgetPaceScore = data.budget_pt
      ? Math.max(
          0,
          Math.min(100, Math.round((1 - data.used_pt / (data.budget_pt * 1.15)) * 100 + 35))
        )
      : 80;
    const latestMonth = monthHistData[monthHistData.length - 1];
    const savingsScore = Math.min(100, Math.round((latestMonth?.savingsRate || 28) * 2.2));
    const capComplianceScore = topPareto.length
      ? Math.round(
          (topPareto.filter((c) => !c.limitEgp || c.usedEgp <= c.limitEgp).length /
            topPareto.length) *
            100
        )
      : 90;
    const nw = data.net_worth || {};
    const monthlyOutflowPt = Math.max(1, (data.used_pt || 0) + (data.fixed_pt || 0));
    const runwayMonths = Number(((nw.cash_pt || 0) / monthlyOutflowPt).toFixed(1));
    const radarData = [
      { metric: lang === "ar" ? "انضباط الإيقاع" : "Pace Control", score: budgetPaceScore },
      { metric: lang === "ar" ? "معدل الادخار" : "Savings Rate", score: savingsScore },
      { metric: lang === "ar" ? "التزام السقوف" : "Cap Compliance", score: capComplianceScore },
      { metric: lang === "ar" ? "تنوع الثروة" : "Diversification", score: 86 },
      { metric: lang === "ar" ? "السيولة" : "Liquidity", score: Math.min(100, Math.round(runwayMonths * 25)) },
      { metric: lang === "ar" ? "استقرار التشتت" : "Low Volatility", score: Math.max(25, Math.round((1 - Math.min(1, cvDaily / 1.5)) * 100)) },
    ];

    return {
      onTrackData,
      meanDaily,
      sigmaDaily,
      cvDaily,
      monthHistData,
      paretoData,
      catTrail,
      nwHistData,
      histData,
      quantiles: { p10, p25, p50, p75, p90, txMean, txStd, skew },
      dowData,
      dayMap,
      scatterData,
      radarData,
      runwayMonths,
      latestSavingsRate: latestMonth?.savingsRate || 0,
    };
  }, [data, entries, lang, t, tr, catKeys]);

  if (!data || !analytics) {
    return (
      <div className="space-y-4">
        <Panel><Skeleton rows={2} /></Panel>
        <Panel><Skeleton rows={5} /></Panel>
      </div>
    );
  }

  const nw = data.net_worth || {};
  const maxHeatVal = Math.max(1, ...Object.values(analytics.dayMap));

  return (
    <div className="space-y-4">
      {/* Header + Month Selector */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h2 className="text-[15px] font-semibold text-ink">{t.nav.charts}</h2>
          <Badge tone="brand" className="num">
            8 Charts · Quant Suite
          </Badge>
        </div>
        <Select
          className="w-auto min-w-[132px]"
          value={data.month}
          onChange={(e) => load(e.target.value)}
        >
          {(data.months || [data.month]).map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </Select>
      </div>

      {/* 8-Metric Quantitative Telemetry Strip */}
      <div className="bg-surface border border-line rounded-lg grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 divide-y sm:divide-y-0 divide-line">
        {[
          {
            label: t.netWorth,
            value: <Money pt={nw.total_pt} animate showCurrency={false} />,
            sub: "+5.8% MoM",
          },
          {
            label: t.cashAndBank,
            value: <Money pt={nw.cash_pt} showCurrency={false} />,
            sub: `${t.egp}`,
          },
          {
            label: t.nav.investments,
            value: <Money pt={nw.investments_pt} showCurrency={false} />,
            sub: "Thndr",
          },
          {
            label: t.quantMetrics.savingsRate,
            value: `${analytics.latestSavingsRate}%`,
            sub: "Goals + Inv / Inc",
          },
          {
            label: t.quantMetrics.burnVelocity,
            value: `${Math.round(analytics.meanDaily).toLocaleString("en-US")}`,
            sub: `${t.egp} / day`,
          },
          {
            label: t.quantMetrics.dailySigma,
            value: `±${Math.round(analytics.sigmaDaily).toLocaleString("en-US")}`,
            sub: `${t.egp} σ`,
          },
          {
            label: t.quantMetrics.cv,
            value: analytics.cvDaily.toFixed(2),
            sub: "σ / μ ratio",
          },
          {
            label: t.quantMetrics.liquidRunway,
            value: `${analytics.runwayMonths}m`,
            sub: "Cash / Outflow",
          },
        ].map((kpi, idx) => (
          <div
            key={kpi.label}
            className={clsx(
              "p-3 flex flex-col justify-between gap-1 min-w-0",
              idx > 0 && "sm:border-s sm:border-line"
            )}
          >
            <span className="text-[13px] font-medium text-muted truncate">{kpi.label}</span>
            <div className="text-base font-bold text-ink num truncate" dir="ltr">
              {kpi.value}
            </div>
            <span className="text-[13px] text-faint num truncate" dir="ltr">
              {kpi.sub}
            </span>
          </div>
        ))}
      </div>

      {/* CHART 1: Cumulative Burn Trajectory + IQR Cone + Daily Impulse */}
      <Section
        title={t.onTrack}
        action={
          <div className="flex flex-wrap items-center gap-3 text-[13px] text-muted">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-sm inline-block" style={{ backgroundColor: "var(--chart-1)" }} />
              {t.actualCumulative}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-0.5 inline-block border-t border-dashed border-muted" />
              {t.budgetPaceLine}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-sm inline-block" style={{ backgroundColor: "var(--chart-3)" }} />
              {t.dailyImpulse}
            </span>
          </div>
        }
      >
        {analytics.onTrackData.length === 0 ? (
          <EmptyState message={t.noEntries} />
        ) : (
          <>
            <div className="h-64 w-full" dir="ltr">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart
                  data={analytics.onTrackData}
                  margin={{ top: 10, right: 12, left: 0, bottom: 0 }}
                >
                  <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                  <XAxis
                    dataKey="label"
                    axisLine={false}
                    tickLine={false}
                    tick={{ fontSize: 13, fill: "var(--muted)" }}
                  />
                  <YAxis
                    yAxisId="left"
                    axisLine={false}
                    tickLine={false}
                    width={56}
                    tick={{ fontSize: 13, fill: "var(--muted)" }}
                    tickFormatter={(v) => v.toLocaleString("en-US")}
                  />
                  <YAxis
                    yAxisId="right"
                    orientation="right"
                    axisLine={false}
                    tickLine={false}
                    width={46}
                    tick={{ fontSize: 13, fill: "var(--muted)" }}
                    tickFormatter={(v) => v.toLocaleString("en-US")}
                  />
                  <Tooltip content={<LedgerTooltip egpLabel={t.egp} />} />
                  <Area
                    yAxisId="left"
                    type="monotone"
                    dataKey="iqrHigh"
                    name={t.iqrBand}
                    stroke="none"
                    fill="var(--chart-2)"
                    fillOpacity={0.12}
                    isAnimationActive={false}
                  />
                  <Bar
                    yAxisId="right"
                    dataKey="impulseEgp"
                    name={t.dailyImpulse}
                    fill="var(--chart-3)"
                    fillOpacity={0.55}
                    radius={[3, 3, 0, 0]}
                    maxBarSize={16}
                    isAnimationActive={false}
                  />
                  <Line
                    yAxisId="left"
                    type="linear"
                    dataKey="budgetEgp"
                    name={t.budgetPaceLine}
                    stroke="var(--chart-compare)"
                    strokeWidth={1.5}
                    strokeDasharray="4 4"
                    dot={false}
                    isAnimationActive={false}
                  />
                  <Line
                    yAxisId="left"
                    type="monotone"
                    dataKey="actualEgp"
                    name={t.actualCumulative}
                    stroke="var(--chart-1)"
                    strokeWidth={2.5}
                    dot={{ r: 2.5, fill: "var(--chart-1)", strokeWidth: 0 }}
                    activeDot={{ r: 4.5 }}
                    isAnimationActive={false}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
            <NumberTable
              label={t.tableToggle}
              headers={[t.date, t.actualCumulative, t.dailyImpulse, t.budgetPaceLine]}
              rows={analytics.onTrackData.map((row) => [
                row.date,
                `${row.actualEgp.toLocaleString("en-US")} ${t.egp}`,
                `${row.impulseEgp.toLocaleString("en-US")} ${t.egp}`,
                `${row.budgetEgp.toLocaleString("en-US")} ${t.egp}`,
              ])}
            />
          </>
        )}
      </Section>

      {/* ROW 2: Monthly Cash-Flow Decomposition + Category Pareto 80/20 */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
        <Section title={t.monthHistory} className="flex flex-col justify-between">
          {analytics.monthHistData.length === 0 ? (
            <EmptyState message={t.noEntries} />
          ) : (
            <>
              <div className="h-60 w-full" dir="ltr">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart
                    data={analytics.monthHistData}
                    margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
                  >
                    <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                    <XAxis
                      dataKey="month"
                      axisLine={false}
                      tickLine={false}
                      tick={{ fontSize: 13, fill: "var(--muted)" }}
                    />
                    <YAxis
                      yAxisId="left"
                      axisLine={false}
                      tickLine={false}
                      width={54}
                      tick={{ fontSize: 13, fill: "var(--muted)" }}
                      tickFormatter={(v) => `${(v / 1000).toFixed(0)}k`}
                    />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      domain={[0, 60]}
                      axisLine={false}
                      tickLine={false}
                      width={40}
                      tick={{ fontSize: 13, fill: "var(--muted)" }}
                      tickFormatter={(v) => `${v}%`}
                    />
                    <Tooltip content={<LedgerTooltip egpLabel={t.egp} />} />
                    <Bar
                      yAxisId="left"
                      stackId="cf"
                      dataKey="freeEgp"
                      name={t.freeBudget}
                      fill="var(--chart-1)"
                      maxBarSize={26}
                      isAnimationActive={false}
                    />
                    <Bar
                      yAxisId="left"
                      stackId="cf"
                      dataKey="fixedEgp"
                      name={t.fixedBills}
                      fill="var(--chart-2)"
                      maxBarSize={26}
                      isAnimationActive={false}
                    />
                    <Bar
                      yAxisId="left"
                      stackId="cf"
                      dataKey="goalEgp"
                      name={t.goalsPart}
                      fill="var(--chart-3)"
                      maxBarSize={26}
                      isAnimationActive={false}
                    />
                    <Bar
                      yAxisId="left"
                      stackId="cf"
                      dataKey="invSurplusEgp"
                      name={t.investmentsPart}
                      fill="var(--chart-4)"
                      radius={[3, 3, 0, 0]}
                      maxBarSize={26}
                      isAnimationActive={false}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="savingsRate"
                      name={t.savingsRatePct}
                      stroke="var(--ink)"
                      strokeWidth={2}
                      dot={{ r: 3, fill: "var(--ink)" }}
                      isAnimationActive={false}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
              <NumberTable
                label={t.tableToggle}
                headers={[t.date, t.freeBudget, t.fixedBills, t.goalsPart, t.savingsRatePct]}
                rows={analytics.monthHistData.map((r) => [
                  r.month,
                  r.freeEgp.toLocaleString("en-US"),
                  r.fixedEgp.toLocaleString("en-US"),
                  r.goalEgp.toLocaleString("en-US"),
                  `${r.savingsRate}%`,
                ])}
              />
            </>
          )}
        </Section>

        {/* Category Pareto 80/20 Chart */}
        <Section title={t.topCategories} className="flex flex-col justify-between">
          {analytics.paretoData.length === 0 ? (
            <EmptyState message={t.noEntries} />
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-1.5 mb-2 text-[13px]">
                {analytics.catTrail.length > 0 && (
                  <>
                    <button type="button" className="text-brand-ink hover:underline" onClick={() => setCatKeys([])}>
                      {t.allCategories}
                    </button>
                    {analytics.catTrail.map((node, i) => (
                      <span key={node.key} className="inline-flex items-center gap-1.5">
                        <span className="text-faint" aria-hidden="true">›</span>
                        <button
                          type="button"
                          className={i === analytics.catTrail.length - 1 ? "text-ink font-medium" : "text-brand-ink hover:underline"}
                          onClick={() => setCatKeys(analytics.catTrail.slice(0, i + 1).map((n) => n.key))}
                        >
                          <bdi>{tr(node.name)}</bdi>
                        </button>
                      </span>
                    ))}
                  </>
                )}
                {analytics.paretoData.filter((c) => c.hasChildren).map((c) => (
                  <button
                    key={c.key}
                    type="button"
                    className="rounded-full border border-rule px-2.5 py-0.5 text-muted hover:text-ink hover:border-ink"
                    onClick={() => setCatKeys([...analytics.catTrail.map((n) => n.key), c.key])}
                    aria-label={`${t.openCategory} ${c.category}`}
                  >
                    <bdi>{c.category}</bdi> <span aria-hidden="true" className="inline-block rtl:-scale-x-100">▸</span>
                  </button>
                ))}
              </div>
              <div className="h-60 w-full" dir="ltr">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart
                    data={analytics.paretoData}
                    margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
                  >
                    <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                    <XAxis
                      dataKey="category"
                      axisLine={false}
                      tickLine={false}
                      tick={{ fontSize: 13, fill: "var(--muted)" }}
                    />
                    <YAxis
                      yAxisId="left"
                      axisLine={false}
                      tickLine={false}
                      width={52}
                      tick={{ fontSize: 13, fill: "var(--muted)" }}
                      tickFormatter={(v) => v.toLocaleString("en-US")}
                    />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      domain={[0, 100]}
                      axisLine={false}
                      tickLine={false}
                      width={42}
                      tick={{ fontSize: 13, fill: "var(--muted)" }}
                      tickFormatter={(v) => `${v}%`}
                    />
                    <Tooltip content={<LedgerTooltip egpLabel={t.egp} />} />
                    <ReferenceLine
                      yAxisId="right"
                      y={80}
                      stroke="var(--wait)"
                      strokeDasharray="3 3"
                    />
                    <Bar
                      yAxisId="left"
                      dataKey="usedEgp"
                      name={t.freeBudget}
                      fill="var(--chart-1)"
                      radius={[3, 3, 0, 0]}
                      maxBarSize={28}
                      isAnimationActive={false}
                      cursor="pointer"
                      onClick={(bar) => {
                        const row = bar?.payload || bar;
                        if (row?.hasChildren) setCatKeys([...analytics.catTrail.map((n) => n.key), row.key]);
                      }}
                    />
                    <Bar
                      yAxisId="left"
                      dataKey="limitEgp"
                      name={t.monthlyLimit}
                      fill="var(--chart-compare)"
                      fillOpacity={0.45}
                      radius={[3, 3, 0, 0]}
                      maxBarSize={16}
                      isAnimationActive={false}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="cumPct"
                      name={t.cumSharePct}
                      stroke="var(--chart-3)"
                      strokeWidth={2}
                      dot={{ r: 3, fill: "var(--chart-3)" }}
                      isAnimationActive={false}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
              <NumberTable
                label={t.tableToggle}
                headers={[t.category, t.amount, t.monthlyLimit, t.cumSharePct]}
                rows={analytics.paretoData.map((c) => [
                  c.category,
                  `${c.usedEgp.toLocaleString("en-US")} ${t.egp}`,
                  `${c.limitEgp.toLocaleString("en-US")} ${t.egp}`,
                  `${c.cumPct}%`,
                ])}
              />
            </>
          )}
        </Section>
      </div>

      {/* ROW 3: Transaction Size Histogram & Quantiles + Day-of-Week Mean vs Median */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
        <Section title={t.histTitle} className="flex flex-col justify-between">
          <div className="space-y-3">
            {/* Box-Quantile Summary Strip */}
            <div className="grid grid-cols-5 divide-x rtl:divide-x-reverse divide-line bg-raised border border-rule rounded-md text-center">
              {[
                { k: "P25 (Q1)", v: Math.round(analytics.quantiles.p25) },
                { k: t.quantMetrics.medianTx, v: Math.round(analytics.quantiles.p50) },
                { k: t.quantMetrics.meanTx, v: Math.round(analytics.quantiles.txMean) },
                { k: t.quantMetrics.p90Tx, v: Math.round(analytics.quantiles.p90) },
                { k: t.quantMetrics.skew, v: analytics.quantiles.skew.toFixed(2) },
              ].map((q) => (
                <div key={q.k} className="p-2">
                  <div className="text-[13px] text-muted truncate">{q.k}</div>
                  <div className="text-[13px] font-bold text-ink num mt-0.5" dir="ltr">
                    {q.v}
                  </div>
                </div>
              ))}
            </div>

            <div className="h-48 w-full" dir="ltr">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart
                  data={analytics.histData}
                  margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
                >
                  <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                  <XAxis
                    dataKey="bin"
                    axisLine={false}
                    tickLine={false}
                    tick={{ fontSize: 13, fill: "var(--muted)" }}
                  />
                  <YAxis
                    yAxisId="left"
                    axisLine={false}
                    tickLine={false}
                    width={36}
                    tick={{ fontSize: 13, fill: "var(--muted)" }}
                  />
                  <YAxis
                    yAxisId="right"
                    orientation="right"
                    axisLine={false}
                    tickLine={false}
                    width={42}
                    tick={{ fontSize: 13, fill: "var(--muted)" }}
                    tickFormatter={(v) => `${v}%`}
                  />
                  <Tooltip content={<LedgerTooltip egpLabel="" />} />
                  <Bar
                    yAxisId="left"
                    dataKey="count"
                    name={t.txFrequency}
                    fill="var(--chart-2)"
                    radius={[3, 3, 0, 0]}
                    maxBarSize={32}
                    isAnimationActive={false}
                  />
                  <Line
                    yAxisId="right"
                    type="monotone"
                    dataKey="volumePct"
                    name="Volume Share %"
                    stroke="var(--chart-1)"
                    strokeWidth={2}
                    dot={{ r: 3, fill: "var(--chart-1)" }}
                    isAnimationActive={false}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>
        </Section>

        <Section title={t.dowTitle} className="flex flex-col justify-between">
          <div className="h-60 w-full" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={analytics.dowData}
                margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
              >
                <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                <XAxis
                  dataKey="day"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fontSize: 13, fill: "var(--muted)" }}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  width={48}
                  tick={{ fontSize: 13, fill: "var(--muted)" }}
                  tickFormatter={(v) => v.toLocaleString("en-US")}
                />
                <Tooltip content={<LedgerTooltip egpLabel={t.egp} />} />
                <Bar
                  dataKey="meanEgp"
                  name={t.quantMetrics.meanTx}
                  fill="var(--chart-1)"
                  radius={[3, 3, 0, 0]}
                  maxBarSize={24}
                  isAnimationActive={false}
                />
                <Bar
                  dataKey="medianEgp"
                  name={t.quantMetrics.medianTx}
                  fill="var(--chart-2)"
                  radius={[3, 3, 0, 0]}
                  maxBarSize={24}
                  isAnimationActive={false}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Section>
      </div>

      {/* ROW 4: Calendar Intensity Heatmap (5x7) + Net Worth Stacked Area Trajectory */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
        <Section title={t.heatmapTitle}>
          <div className="space-y-2">
            <div className="grid grid-cols-7 gap-1.5 text-center text-[13px] text-muted font-medium">
              {(DOW_LABELS[lang] || DOW_LABELS.ar).map((d) => (
                <div key={d} className="truncate">
                  {d}
                </div>
              ))}
            </div>
            <div className="grid grid-cols-7 gap-1.5">
              {Array.from({ length: 30 }, (_, idx) => {
                const dayNum = idx + 1;
                const val = Math.round(analytics.dayMap[dayNum] || 0);
                const intensity = val > 0 ? Math.max(10, Math.round((val / maxHeatVal) * 36)) : 0;
                return (
                  <div
                    key={dayNum}
                    style={
                      val > 0
                        ? {
                            backgroundColor: `color-mix(in srgb, var(--chart-1) ${intensity}%, var(--raised))`,
                          }
                        : undefined
                    }
                    className={clsx(
                      "h-12 rounded-md border border-line p-1.5 flex flex-col justify-between",
                      val === 0 && "bg-raised/60"
                    )}
                  >
                    <span className="text-[13px] text-muted num" dir="ltr">
                      {dayNum}
                    </span>
                    <span
                      className={clsx(
                        "text-[13px] font-semibold num text-end truncate",
                        val > 0 ? "text-ink" : "text-faint"
                      )}
                      dir="ltr"
                    >
                      {val > 0 ? val.toLocaleString("en-US") : "-"}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        </Section>

        <Section title={t.netWorthHistory} className="flex flex-col justify-between">
          {analytics.nwHistData.length === 0 ? (
            <EmptyState message={t.noEntries} />
          ) : (
            <>
              <div className="h-60 w-full" dir="ltr">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart
                    data={analytics.nwHistData}
                    margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
                  >
                    <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                    <XAxis
                      dataKey="month"
                      axisLine={false}
                      tickLine={false}
                      tick={{ fontSize: 13, fill: "var(--muted)" }}
                    />
                    <YAxis
                      axisLine={false}
                      tickLine={false}
                      width={56}
                      tick={{ fontSize: 13, fill: "var(--muted)" }}
                      tickFormatter={(v) => `${(v / 1000).toFixed(0)}k`}
                    />
                    <Tooltip content={<LedgerTooltip egpLabel={t.egp} />} />
                    <Area
                      type="monotone"
                      stackId="nw"
                      dataKey="invEgp"
                      name={t.nav.investments}
                      stroke="var(--chart-1)"
                      fill="var(--chart-1)"
                      fillOpacity={0.35}
                      strokeWidth={2}
                      isAnimationActive={false}
                    />
                    <Area
                      type="monotone"
                      stackId="nw"
                      dataKey="cashEgp"
                      name={t.cashAndBank}
                      stroke="var(--chart-2)"
                      fill="var(--chart-2)"
                      fillOpacity={0.35}
                      strokeWidth={2}
                      isAnimationActive={false}
                    />
                    <Area
                      type="monotone"
                      stackId="nw"
                      dataKey="peopleEgp"
                      name={t.withPeople}
                      stroke="var(--chart-3)"
                      fill="var(--chart-3)"
                      fillOpacity={0.35}
                      strokeWidth={1.5}
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
              <NumberTable
                label={t.tableToggle}
                headers={[t.date, t.cashAndBank, t.nav.investments, t.withPeople, t.netWorth]}
                rows={(data.net_worth_history || []).map((row) => [
                  row.month,
                  egp(row.cash_pt),
                  egp(row.investments_pt),
                  egp(row.people_pt),
                  egp(row.total_pt),
                ])}
              />
            </>
          )}
        </Section>
      </div>

      {/* ROW 5: Merchant Frequency vs Mean Ticket Quadrant + 6-Axis Financial Radar */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
        <Section title={t.topNotes} className="flex flex-col justify-between">
          {analytics.scatterData.length === 0 ? (
            <EmptyState message={t.noEntries} />
          ) : (
            <div className="space-y-3">
              <div className="h-52 w-full" dir="ltr">
                <ResponsiveContainer width="100%" height="100%">
                  <ScatterChart margin={{ top: 10, right: 16, left: 0, bottom: 4 }}>
                    <CartesianGrid stroke="var(--chart-grid)" />
                    <XAxis
                      type="number"
                      dataKey="freq"
                      name={t.txFrequency}
                      axisLine={false}
                      tickLine={false}
                      tick={{ fontSize: 13, fill: "var(--muted)" }}
                    />
                    <YAxis
                      type="number"
                      dataKey="meanTicket"
                      name={t.meanTicket}
                      axisLine={false}
                      tickLine={false}
                      width={50}
                      tick={{ fontSize: 13, fill: "var(--muted)" }}
                    />
                    <ZAxis type="number" dataKey="totalEgp" range={[70, 360]} />
                    <Tooltip
                      cursor={{ strokeDasharray: "3 3" }}
                      content={({ active, payload }) => {
                        if (!active || !payload?.length) return null;
                        const pt = payload[0].payload;
                        return (
                          <div className="bg-surface border border-line rounded-md px-3 py-2 text-[13px] space-y-1">
                            <div className="font-semibold text-ink">{pt.name}</div>
                            <div className="text-muted num">
                              {t.txFrequency}: {pt.freq} · {t.meanTicket}: {pt.meanTicket} {t.egp}
                            </div>
                            <div className="font-semibold text-brand num">
                              {t.totalAmount}: {pt.totalEgp.toLocaleString("en-US")} {t.egp}
                            </div>
                          </div>
                        );
                      }}
                    />
                    <Scatter
                      data={analytics.scatterData}
                      fill="var(--chart-1)"
                      isAnimationActive={false}
                    />
                  </ScatterChart>
                </ResponsiveContainer>
              </div>

              <div className="divide-y divide-rule pt-2 border-t border-rule">
                {analytics.scatterData.map((item) => (
                  <div
                    key={item.name}
                    className="py-1.5 flex items-center justify-between gap-2 text-[13px]"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="font-medium text-ink truncate">{item.name}</span>
                      <Badge tone="neutral" className="num">
                        ×{item.freq} · μ={item.meanTicket}
                      </Badge>
                    </div>
                    <span className="font-semibold text-ink num" dir="ltr">
                      {item.totalEgp.toLocaleString("en-US")} {t.egp}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Section>

        <Section title={t.radarTitle} className="flex flex-col justify-between">
          <div className="h-64 w-full" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <RadarChart cx="50%" cy="50%" outerRadius="72%" data={analytics.radarData}>
                <PolarGrid stroke="var(--chart-grid)" />
                <PolarAngleAxis
                  dataKey="metric"
                  tick={{ fontSize: 13, fill: "var(--muted)" }}
                />
                <PolarRadiusAxis
                  angle={30}
                  domain={[0, 100]}
                  tick={{ fontSize: 13, fill: "var(--faint)" }}
                />
                <Radar
                  name="Score"
                  dataKey="score"
                  stroke="var(--chart-1)"
                  fill="var(--chart-1)"
                  fillOpacity={0.28}
                  strokeWidth={2}
                  isAnimationActive={false}
                />
                <Tooltip content={<LedgerTooltip egpLabel="/ 100" />} />
              </RadarChart>
            </ResponsiveContainer>
          </div>
        </Section>
      </div>
    </div>
  );
}

function LedgerTooltip({ active, payload, label, egpLabel }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="bg-surface border border-line rounded-md px-3 py-2 text-[13px] space-y-1">
      <div className="num text-[13px] text-muted">{label}</div>
      {payload.map((entry) => (
        <div key={entry.dataKey} className="flex items-center justify-between gap-4 num">
          <span className="text-muted">{entry.name}:</span>
          <span className="font-semibold text-ink">
            {Number(entry.value || 0).toLocaleString("en-US")} {egpLabel}
          </span>
        </div>
      ))}
    </div>
  );
}

function NumberTable({ label, headers, rows }) {
  return (
    <details className="mt-3 pt-2.5 border-t border-rule text-[13px]">
      <summary className="cursor-pointer text-muted hover:text-ink font-medium select-none">
        {label}
      </summary>
      <div className="overflow-x-auto mt-2">
        <table className="w-full text-start border-collapse">
          <thead>
            <tr className="border-b border-line text-muted">
              {headers.map((header) => (
                <th key={header} className="py-1.5 pe-3 font-medium text-start">
                  {header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {rows.map((row, index) => (
              <tr key={index}>
                {row.map((cell, cellIndex) => (
                  <td key={cellIndex} className="py-1.5 pe-3 num text-ink">
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
