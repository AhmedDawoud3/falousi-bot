import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api/api.js";
import {
  AXIS_PROPS,
  ChartLegend,
  ChartTableDisclosure,
  ChartTooltipBox,
  GRID_PROPS,
} from "../charts/ChartWidgets.jsx";
import { useLanguage } from "../i18n/index.jsx";
import { formatNumber } from "../ui/money.js";
import {
  DividedStrip,
  EmptyState,
  ErrorBlock,
  Panel,
  PanelHeader,
  Segmented,
  SkeletonRows,
} from "../ui/ui.jsx";

const RANGE_OPTIONS = ["7", "30", "90"];

function shortDay(day) {
  if (!day || day.length < 10) return day || "";
  return day.slice(5);
}

export function TraceDashboards() {
  const { t } = useLanguage();
  const [days, setDays] = useState("30");
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(
    async (d) => {
      setLoading(true);
      setError("");
      try {
        const res = await api(`traces/stats?days=${d}`);
        setStats(res);
      } catch (err) {
        setError(err.message || t.loadFailed);
      } finally {
        setLoading(false);
      }
    },
    [t.loadFailed],
  );

  useEffect(() => {
    load(days);
  }, [days, load]);

  const summary = useMemo(() => {
    const cost = stats?.cost || [];
    const quality = stats?.quality || [];
    const volume = stats?.volume || [];

    const rangeUsd = cost.reduce((s, r) => s + (Number(r.total) || 0), 0);
    const totalFromQuality = quality.reduce((s, r) => s + (Number(r.traces) || 0), 0);
    const totalFromVolume = volume.reduce(
      (s, r) =>
        s +
        (Number(r.telegram) || 0) +
        (Number(r.web) || 0) +
        (Number(r.email) || 0) +
        (Number(r.job) || 0) +
        (Number(r.outsider) || 0),
      0,
    );
    const totalTraces = totalFromQuality || totalFromVolume;
    const totalErrors = quality.reduce((s, r) => s + (Number(r.errors) || 0), 0);
    const errRate = totalTraces > 0 ? (totalErrors / totalTraces) * 100 : 0;

    return {
      monthUsd: Number(stats?.month_usd) || 0,
      capUsd: Number(stats?.cap_usd) || 0,
      rangeUsd,
      totalTraces,
      totalErrors,
      errRate,
    };
  }, [stats]);

  if (loading && !stats) {
    return (
      <Panel>
        <SkeletonRows rows={6} />
      </Panel>
    );
  }

  if (error) {
    return <ErrorBlock message={error} onRetry={() => load(days)} />;
  }

  const speedRows = stats?.speed || [];
  const costRows = stats?.cost || [];
  const volumeRows = stats?.volume || [];
  const qualityRows = stats?.quality || [];
  const hasAny =
    speedRows.length > 0 || costRows.length > 0 || volumeRows.length > 0 || qualityRows.length > 0;

  const capRatio = summary.capUsd > 0 ? summary.monthUsd / summary.capUsd : 0;
  const monthTone =
    capRatio >= 1 ? "text-negative" : capRatio >= 0.85 ? "text-warning" : "text-ink";

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-xs text-muted">{t.tracesUi.dash.range}</div>
        <Segmented
          value={days}
          onChange={setDays}
          items={RANGE_OPTIONS.map((v) => ({
            value: v,
            label: t.tracesUi.dash.lastDays(v),
          }))}
        />
      </div>

      <DividedStrip
        items={[
          {
            key: "monthSpend",
            label: t.tracesUi.dash.monthSpend,
            value: `$${summary.monthUsd.toFixed(2)}`,
            toneClass: monthTone,
            sub: summary.capUsd > 0 ? `/ $${summary.capUsd.toFixed(0)}` : undefined,
          },
          {
            key: "rangeSpend",
            label: t.tracesUi.dash.rangeSpend,
            value: `$${summary.rangeUsd.toFixed(3)}`,
          },
          {
            key: "traceCount",
            label: t.tracesUi.dash.traceCount,
            value: formatNumber(summary.totalTraces),
            sub: t.tracesUi.dash.lastDays(days),
          },
          {
            key: "errorRate",
            label: t.tracesUi.dash.errorRate,
            value: `${summary.errRate.toFixed(1)}%`,
            toneClass: summary.errRate >= 5 ? "text-negative" : "text-ink",
            sub: `${formatNumber(summary.totalErrors)} ${t.tracesUi.dash.errors}`,
          },
        ]}
      />

      {!hasAny ? (
        <Panel>
          <EmptyState message={t.tracesUi.none} />
        </Panel>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {/* Step latency */}
          <Panel>
            <PanelHeader title={t.tracesUi.dash.speed} subtitle={t.tracesUi.dash.speedDesc} />
            {speedRows.length === 0 ? (
              <EmptyState message={t.noData} />
            ) : (
              <>
                <div className="h-[240px]" dir="ltr">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={speedRows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                      <CartesianGrid {...GRID_PROPS} />
                      <XAxis dataKey="step" {...AXIS_PROPS} />
                      <YAxis {...AXIS_PROPS} width={48} tickFormatter={(v) => `${v}`} />
                      <Tooltip
                        content={<ChartTooltipBox formatter={(val) => `${formatNumber(val)} ms`} />}
                      />
                      <ReferenceLine
                        y={5000}
                        stroke="var(--negative)"
                        strokeDasharray="4 4"
                        strokeWidth={1.5}
                      />
                      <Bar
                        dataKey="p50"
                        name="p50 (ms)"
                        fill="var(--chart-1)"
                        radius={[3, 3, 0, 0]}
                      />
                      <Bar
                        dataKey="p95"
                        name="p95 (ms)"
                        fill="var(--chart-4)"
                        radius={[3, 3, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                  <ChartLegend
                    items={[
                      { label: "p50", color: "var(--chart-1)" },
                      { label: "p95", color: "var(--chart-4)" },
                      { label: t.tracesUi.dash.limit, color: "var(--negative)", dashed: true },
                    ]}
                  />
                  <span className="text-[11px] text-faint">{t.tracesUi.dash.limitNote}</span>
                </div>
                <ChartTableDisclosure
                  rows={speedRows}
                  columns={[
                    { key: "step", label: "Step" },
                    {
                      key: "count",
                      label: "Count",
                      align: "right",
                      render: (r) => formatNumber(r.count),
                    },
                    {
                      key: "p50",
                      label: "p50 (ms)",
                      align: "right",
                      render: (r) => formatNumber(r.p50),
                    },
                    {
                      key: "p95",
                      label: "p95 (ms)",
                      align: "right",
                      render: (r) => formatNumber(r.p95),
                    },
                  ]}
                />
              </>
            )}
          </Panel>

          {/* Daily USD cost */}
          <Panel>
            <PanelHeader title={t.tracesUi.dash.cost} subtitle={t.tracesUi.dash.costDesc} />
            {costRows.length === 0 ? (
              <EmptyState message={t.noData} />
            ) : (
              <>
                <div className="h-[240px]" dir="ltr">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={costRows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                      <CartesianGrid {...GRID_PROPS} />
                      <XAxis dataKey="day" {...AXIS_PROPS} tickFormatter={shortDay} />
                      <YAxis {...AXIS_PROPS} width={48} tickFormatter={(v) => `$${v}`} />
                      <Tooltip
                        content={
                          <ChartTooltipBox formatter={(val) => `$${Number(val || 0).toFixed(4)}`} />
                        }
                      />
                      <Bar dataKey="parse" stackId="c" name="parse" fill="var(--chart-1)" />
                      <Bar dataKey="agent" stackId="c" name="agent" fill="var(--chart-2)" />
                      <Bar
                        dataKey="speech_to_text"
                        stackId="c"
                        name="speech_to_text"
                        fill="var(--chart-3)"
                      />
                      <Bar dataKey="translate" stackId="c" name="translate" fill="var(--chart-4)" />
                      <Bar
                        dataKey="other"
                        stackId="c"
                        name="other"
                        fill="var(--chart-5)"
                        radius={[3, 3, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="mt-3">
                  <ChartLegend
                    items={[
                      { label: "parse", color: "var(--chart-1)" },
                      { label: "agent", color: "var(--chart-2)" },
                      { label: "speech_to_text", color: "var(--chart-3)" },
                      { label: "translate", color: "var(--chart-4)" },
                      { label: "other", color: "var(--chart-5)" },
                    ]}
                  />
                </div>
                <ChartTableDisclosure
                  rows={costRows}
                  columns={[
                    { key: "day", label: "Day" },
                    {
                      key: "total",
                      label: "Total",
                      align: "right",
                      render: (r) => `$${Number(r.total || 0).toFixed(4)}`,
                    },
                    {
                      key: "parse",
                      label: "parse",
                      align: "right",
                      render: (r) => `$${Number(r.parse || 0).toFixed(4)}`,
                    },
                    {
                      key: "agent",
                      label: "agent",
                      align: "right",
                      render: (r) => `$${Number(r.agent || 0).toFixed(4)}`,
                    },
                    {
                      key: "speech_to_text",
                      label: "STT",
                      align: "right",
                      render: (r) => `$${Number(r.speech_to_text || 0).toFixed(4)}`,
                    },
                  ]}
                />
              </>
            )}
          </Panel>

          {/* Daily request volume */}
          <Panel>
            <PanelHeader title={t.tracesUi.dash.volume} subtitle={t.tracesUi.dash.volumeDesc} />
            {volumeRows.length === 0 ? (
              <EmptyState message={t.noData} />
            ) : (
              <>
                <div className="h-[240px]" dir="ltr">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={volumeRows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                      <CartesianGrid {...GRID_PROPS} />
                      <XAxis dataKey="day" {...AXIS_PROPS} tickFormatter={shortDay} />
                      <YAxis {...AXIS_PROPS} width={36} allowDecimals={false} />
                      <Tooltip
                        content={<ChartTooltipBox formatter={(val) => formatNumber(val)} />}
                      />
                      <Bar dataKey="telegram" stackId="v" name="telegram" fill="var(--chart-1)" />
                      <Bar dataKey="web" stackId="v" name="web" fill="var(--chart-2)" />
                      <Bar dataKey="email" stackId="v" name="email" fill="var(--chart-3)" />
                      <Bar dataKey="job" stackId="v" name="job" fill="var(--chart-4)" />
                      <Bar
                        dataKey="outsider"
                        stackId="v"
                        name="outsider"
                        fill="var(--negative)"
                        radius={[3, 3, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="mt-3">
                  <ChartLegend
                    items={[
                      { label: "telegram", color: "var(--chart-1)" },
                      { label: "web", color: "var(--chart-2)" },
                      { label: "email", color: "var(--chart-3)" },
                      { label: "job", color: "var(--chart-4)" },
                      { label: "outsider", color: "var(--negative)" },
                    ]}
                  />
                </div>
                <ChartTableDisclosure
                  rows={volumeRows}
                  columns={[
                    { key: "day", label: "Day" },
                    { key: "telegram", label: "telegram", align: "right" },
                    { key: "web", label: "web", align: "right" },
                    { key: "email", label: "email", align: "right" },
                    { key: "job", label: "job", align: "right" },
                    { key: "outsider", label: "outsider", align: "right" },
                  ]}
                />
              </>
            )}
          </Panel>

          {/* Daily quality signals */}
          <Panel>
            <PanelHeader title={t.tracesUi.dash.quality} subtitle={t.tracesUi.dash.qualityDesc} />
            {qualityRows.length === 0 ? (
              <EmptyState message={t.noData} />
            ) : (
              <>
                <div className="h-[240px]" dir="ltr">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={qualityRows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                      <CartesianGrid {...GRID_PROPS} />
                      <XAxis dataKey="day" {...AXIS_PROPS} tickFormatter={shortDay} />
                      <YAxis {...AXIS_PROPS} width={36} allowDecimals={false} />
                      <Tooltip
                        content={<ChartTooltipBox formatter={(val) => formatNumber(val)} />}
                      />
                      <Bar
                        dataKey="errors"
                        stackId="q"
                        name={t.tracesUi.dash.errors}
                        fill="var(--negative)"
                      />
                      <Bar
                        dataKey="unknown"
                        stackId="q"
                        name={t.tracesUi.flags.unknown}
                        fill="var(--warning)"
                      />
                      <Bar
                        dataKey="corrected"
                        stackId="q"
                        name={t.tracesUi.flags.corrected}
                        fill="var(--chart-2)"
                      />
                      <Bar
                        dataKey="bad"
                        stackId="q"
                        name={t.tracesUi.flags.bad}
                        fill="var(--chart-4)"
                        radius={[3, 3, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="mt-3">
                  <ChartLegend
                    items={[
                      { label: t.tracesUi.dash.errors, color: "var(--negative)" },
                      { label: t.tracesUi.flags.unknown, color: "var(--warning)" },
                      { label: t.tracesUi.flags.corrected, color: "var(--chart-2)" },
                      { label: t.tracesUi.flags.bad, color: "var(--chart-4)" },
                    ]}
                  />
                </div>
                <ChartTableDisclosure
                  rows={qualityRows}
                  columns={[
                    { key: "day", label: "Day" },
                    { key: "traces", label: "Traces", align: "right" },
                    { key: "errors", label: "Errors", align: "right" },
                    { key: "unknown", label: "Unknown", align: "right" },
                    { key: "corrected", label: "Corrected", align: "right" },
                    { key: "bad", label: "Flagged", align: "right" },
                  ]}
                />
              </>
            )}
          </Panel>
        </div>
      )}
    </div>
  );
}
