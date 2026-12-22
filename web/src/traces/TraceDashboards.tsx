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
import { api } from "@/api/api";
import {
  AXIS_PROPS,
  ChartLegend,
  ChartTableDisclosure,
  ChartTooltipBox,
  GRID_PROPS,
} from "@/charts/ChartWidgets";
import { useLanguage } from "@/i18n";
import type { Dict } from "@/types/domain";
import { formatNumber } from "@/ui/money";
import {
  DividedStrip,
  EmptyState,
  ErrorBlock,
  Panel,
  PanelHeader,
  Segmented,
  SkeletonRows,
} from "@/ui/ui";
import {
  COST_COLORS,
  foldCostRows,
  SOURCE_COLORS,
  sourceLabel,
  TRACE_SOURCES,
  type TraceAny,
} from "./traceFormatters";

const RANGE_OPTIONS = ["7", "30", "90"];
const VOLUME_KEYS = [...TRACE_SOURCES, "outsider"];

function shortDay(day?: string): string {
  return !day || day.length < 10 ? day || "" : day.slice(5);
}

function SpeedCard({ rows, t }: { rows: TraceAny[]; t: Dict }) {
  return (
    <Panel>
      <PanelHeader title={t.tracesUi.dash.speed} subtitle={t.tracesUi.dash.speedDesc} />
      {rows.length === 0 ? (
        <EmptyState message={t.noData} />
      ) : (
        <>
          <div className="h-[240px]" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={rows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid {...GRID_PROPS} />
                <XAxis dataKey="step" {...AXIS_PROPS} />
                <YAxis {...AXIS_PROPS} width={48} tickFormatter={(v) => `${v}`} />
                <Tooltip
                  content={
                    <ChartTooltipBox
                      formatter={(val: unknown) => `${formatNumber(val as number)} ms`}
                    />
                  }
                />
                <ReferenceLine
                  y={5000}
                  stroke="var(--negative)"
                  strokeDasharray="4 4"
                  strokeWidth={1.5}
                />
                <Bar dataKey="p50" name="p50 (ms)" fill="var(--chart-1)" radius={[3, 3, 0, 0]} />
                <Bar dataKey="p95" name="p95 (ms)" fill="var(--chart-4)" radius={[3, 3, 0, 0]} />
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
            <span className="text-xs text-faint">{t.tracesUi.dash.limitNote}</span>
          </div>
          <ChartTableDisclosure
            rows={rows}
            columns={[
              { key: "step", label: "Step" },
              {
                key: "count",
                label: "Count",
                align: "right",
                render: (r: TraceAny) => formatNumber(r.count),
              },
              {
                key: "p50",
                label: "p50 (ms)",
                align: "right",
                render: (r: TraceAny) => formatNumber(r.p50),
              },
              {
                key: "p95",
                label: "p95 (ms)",
                align: "right",
                render: (r: TraceAny) => formatNumber(r.p95),
              },
            ]}
          />
        </>
      )}
    </Panel>
  );
}

function CostCard({ rawRows, t }: { rawRows: TraceAny[]; t: Dict }) {
  const { rows, seriesKeys } = useMemo(() => foldCostRows(rawRows, 4), [rawRows]);
  const hasOther = useMemo(() => rows.some((r) => (Number(r.other) || 0) > 0), [rows]);
  const fmtUsd = (val: unknown) => `$${Number(val || 0).toFixed(4)}`;

  return (
    <Panel>
      <PanelHeader title={t.tracesUi.dash.cost} subtitle={t.tracesUi.dash.costDesc} />
      {rows.length === 0 ? (
        <EmptyState message={t.noData} />
      ) : (
        <>
          <div className="h-[240px]" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={rows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid {...GRID_PROPS} />
                <XAxis dataKey="day" {...AXIS_PROPS} tickFormatter={shortDay} />
                <YAxis {...AXIS_PROPS} width={48} tickFormatter={(v) => `$${v}`} />
                <Tooltip content={<ChartTooltipBox formatter={fmtUsd} />} />
                {seriesKeys.map((key, idx) => (
                  <Bar
                    key={key}
                    dataKey={key}
                    stackId="c"
                    name={key}
                    fill={COST_COLORS[idx % COST_COLORS.length]}
                    radius={!hasOther && idx === seriesKeys.length - 1 ? [3, 3, 0, 0] : undefined}
                  />
                ))}
                {hasOther && (
                  <Bar
                    dataKey="other"
                    stackId="c"
                    name="other"
                    fill="var(--control)"
                    radius={[3, 3, 0, 0]}
                  />
                )}
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-3">
            <ChartLegend
              items={[
                ...seriesKeys.map((key, idx) => ({
                  label: key,
                  color: COST_COLORS[idx % COST_COLORS.length],
                })),
                ...(hasOther ? [{ label: "other", color: "var(--control)" }] : []),
              ]}
            />
          </div>
          <ChartTableDisclosure
            rows={rows}
            columns={[
              { key: "day", label: "Day" },
              {
                key: "total",
                label: "Total",
                align: "right",
                render: (r: TraceAny) => fmtUsd(r.total),
              },
              ...seriesKeys.map((key) => ({
                key,
                label: key,
                align: "right" as const,
                render: (r: TraceAny) => fmtUsd(r[key]),
              })),
              ...(hasOther
                ? [
                    {
                      key: "other",
                      label: "other",
                      align: "right" as const,
                      render: (r: TraceAny) => fmtUsd(r.other),
                    },
                  ]
                : []),
            ]}
          />
        </>
      )}
    </Panel>
  );
}

function VolumeCard({ rows, t, lang }: { rows: TraceAny[]; t: Dict; lang: string }) {
  return (
    <Panel>
      <PanelHeader title={t.tracesUi.dash.volume} subtitle={t.tracesUi.dash.volumeDesc} />
      {rows.length === 0 ? (
        <EmptyState message={t.noData} />
      ) : (
        <>
          <div className="h-[240px]" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={rows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid {...GRID_PROPS} />
                <XAxis dataKey="day" {...AXIS_PROPS} tickFormatter={shortDay} />
                <YAxis {...AXIS_PROPS} width={36} allowDecimals={false} />
                <Tooltip
                  content={
                    <ChartTooltipBox formatter={(val: unknown) => formatNumber(val as number)} />
                  }
                />
                {VOLUME_KEYS.map((key, idx) => (
                  <Bar
                    key={key}
                    dataKey={key}
                    stackId="v"
                    name={sourceLabel(key, lang)}
                    fill={SOURCE_COLORS[key]}
                    radius={idx === VOLUME_KEYS.length - 1 ? [3, 3, 0, 0] : undefined}
                  />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-3">
            <ChartLegend
              items={VOLUME_KEYS.map((key) => ({
                label: sourceLabel(key, lang),
                color: SOURCE_COLORS[key],
              }))}
            />
          </div>
          <ChartTableDisclosure
            rows={rows}
            columns={[
              { key: "day", label: "Day" },
              ...VOLUME_KEYS.map((key) => ({
                key,
                label: sourceLabel(key, lang),
                align: "right" as const,
                render: (r: TraceAny) => formatNumber(r[key] || 0),
              })),
            ]}
          />
        </>
      )}
    </Panel>
  );
}

function QualityCard({ rows, t }: { rows: TraceAny[]; t: Dict }) {
  return (
    <Panel>
      <PanelHeader title={t.tracesUi.dash.quality} subtitle={t.tracesUi.dash.qualityDesc} />
      {rows.length === 0 ? (
        <EmptyState message={t.noData} />
      ) : (
        <>
          <div className="h-[240px]" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={rows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid {...GRID_PROPS} />
                <XAxis dataKey="day" {...AXIS_PROPS} tickFormatter={shortDay} />
                <YAxis {...AXIS_PROPS} width={36} allowDecimals={false} />
                <Tooltip
                  content={
                    <ChartTooltipBox formatter={(val: unknown) => formatNumber(val as number)} />
                  }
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
            rows={rows}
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
  );
}

export function TraceDashboards() {
  const { t, lang } = useLanguage();
  const [days, setDays] = useState("30");
  const [stats, setStats] = useState<TraceAny>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(
    async (d: string) => {
      setLoading(true);
      setError("");
      try {
        setStats(await api(`traces/stats?days=${d}`));
      } catch (err) {
        setError(err instanceof Error ? err.message : t.loadFailed);
      } finally {
        setLoading(false);
      }
    },
    [t.loadFailed],
  );

  useEffect(() => {
    void load(days);
  }, [days, load]);

  const summary = useMemo(() => {
    const cost: TraceAny[] = stats?.cost || [];
    const quality: TraceAny[] = stats?.quality || [];
    const volume: TraceAny[] = stats?.volume || [];
    const rangeUsd = cost.reduce((s, r) => s + (Number(r.total) || 0), 0);
    const totalFromQuality = quality.reduce((s, r) => s + (Number(r.traces) || 0), 0);
    const totalFromVolume = volume.reduce(
      (s, r) => s + VOLUME_KEYS.reduce((acc, k) => acc + (Number(r[k]) || 0), 0),
      0,
    );
    const totalTraces = totalFromQuality || totalFromVolume;
    const totalErrors = quality.reduce((s, r) => s + (Number(r.errors) || 0), 0);
    return {
      monthUsd: Number(stats?.month_usd) || 0,
      capUsd: Number(stats?.cap_usd) || 0,
      rangeUsd,
      totalTraces,
      totalErrors,
      errRate: totalTraces > 0 ? (totalErrors / totalTraces) * 100 : 0,
    };
  }, [stats]);

  if (loading && !stats) {
    return (
      <Panel>
        <SkeletonRows rows={6} />
      </Panel>
    );
  }
  if (error) return <ErrorBlock message={error} onRetry={() => void load(days)} />;

  const speedRows: TraceAny[] = stats?.speed || [];
  const costRows: TraceAny[] = stats?.cost || [];
  const volumeRows: TraceAny[] = stats?.volume || [];
  const qualityRows: TraceAny[] = stats?.quality || [];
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
          items={RANGE_OPTIONS.map((v) => ({ value: v, label: t.tracesUi.dash.lastDays(v) }))}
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
          <SpeedCard rows={speedRows} t={t} />
          <CostCard rawRows={costRows} t={t} />
          <VolumeCard rows={volumeRows} t={t} lang={lang} />
          <QualityCard rows={qualityRows} t={t} />
        </div>
      )}
    </div>
  );
}
