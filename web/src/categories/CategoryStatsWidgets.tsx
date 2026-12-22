import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import { AXIS_PROPS, ChartLegend, ChartTooltipBox, GRID_PROPS } from "@/charts/ChartWidgets";
import { catLabel, catPathLabel, useLanguage } from "@/i18n";
import type { CategoryNode } from "@/types/domain";
import { egp, formatNumber } from "@/ui/money";
import { Badge, EmptyState, Segmented } from "@/ui/ui";
import { CAT_OTHER_COLOR, CAT_PALETTE } from "./CategoryTreemap";

export interface TrendSeriesItem extends CategoryNode {
  share_drift_pct?: number;
}

export interface TrendPoint {
  month: string;
  shares?: Record<string, number>;
  values?: Record<string, number>;
}

export interface CategoryTrendsData {
  series?: TrendSeriesItem[];
  points?: TrendPoint[];
}

export function CategoryTrendsChart({
  trends,
  compact = false,
}: {
  trends?: CategoryTrendsData | null;
  compact?: boolean;
}) {
  const { lang, t } = useLanguage();
  const [mode, setMode] = useState<"egp" | "share" | "topk">("egp");
  const series = trends?.series || [];
  const points = trends?.points || [];

  const rows = useMemo(
    () =>
      points.map((pt) => {
        const obj: Record<string, string | number> = { month: pt.month.slice(2) };
        for (const s of series) {
          obj[s.id] =
            mode === "share" ? pt.shares?.[s.id] || 0 : Math.round((pt.values?.[s.id] || 0) / 100);
        }
        return obj;
      }),
    [points, series, mode],
  );

  if (!points.length || !series.length) return <EmptyState message={t.noData} />;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Segmented
          value={mode}
          onChange={setMode}
          items={[
            { value: "egp", label: t.categoriesUi.analytics.trendModes.egp },
            { value: "share", label: t.categoriesUi.analytics.trendModes.share },
            { value: "topk", label: t.categoriesUi.analytics.trendModes.topk },
          ]}
        />
        <ChartLegend
          items={series.slice(0, 6).map((s, idx) => ({
            label: `${catLabel(s, lang)}${s.share_drift_pct ? ` (${s.share_drift_pct > 0 ? "+" : ""}${s.share_drift_pct}%)` : ""}`,
            color: s.id === "__other__" ? CAT_OTHER_COLOR : CAT_PALETTE[idx % CAT_PALETTE.length],
          }))}
        />
      </div>

      <div className={compact ? "h-56" : "h-64"} dir="ltr">
        <ResponsiveContainer width="100%" height="100%">
          {mode === "topk" ? (
            <ComposedChart data={rows} margin={{ top: 6, right: 8, left: 0, bottom: 4 }}>
              <CartesianGrid {...GRID_PROPS} />
              <XAxis dataKey="month" {...AXIS_PROPS} />
              <YAxis {...AXIS_PROPS} width={44} />
              <Tooltip
                content={
                  <ChartTooltipBox
                    formatter={(v) => `${formatNumber(Array.isArray(v) ? v[0] : v)} ${t.egp}`}
                  />
                }
              />
              {series.slice(0, 5).map((s, idx) => (
                <Line
                  key={s.id}
                  type="monotone"
                  dataKey={s.id}
                  name={catLabel(s, lang)}
                  stroke={CAT_PALETTE[idx % CAT_PALETTE.length]}
                  strokeWidth={2}
                  dot={false}
                />
              ))}
            </ComposedChart>
          ) : (
            <BarChart data={rows} margin={{ top: 6, right: 8, left: 0, bottom: 4 }}>
              <CartesianGrid {...GRID_PROPS} />
              <XAxis dataKey="month" {...AXIS_PROPS} />
              <YAxis
                {...AXIS_PROPS}
                width={44}
                domain={mode === "share" ? [0, 100] : ["auto", "auto"]}
              />
              <Tooltip
                content={
                  <ChartTooltipBox
                    formatter={(v) =>
                      mode === "share"
                        ? `${Array.isArray(v) ? v[0] : v}%`
                        : `${formatNumber(Array.isArray(v) ? v[0] : v)} ${t.egp}`
                    }
                  />
                }
              />
              {series.map((s, idx) => (
                <Bar
                  key={s.id}
                  dataKey={s.id}
                  name={catLabel(s, lang)}
                  stackId="t"
                  fill={
                    s.id === "__other__" ? CAT_OTHER_COLOR : CAT_PALETTE[idx % CAT_PALETTE.length]
                  }
                />
              ))}
            </BarChart>
          )}
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function MiniSparkline({
  values = [],
  anomaly = "normal",
}: {
  values?: number[];
  anomaly?: string;
}) {
  if (!values.length) return null;
  const max = Math.max(...values, 1);
  const w = 56;
  const h = 18;
  const pts = values
    .map((v, i) => {
      const x = values.length === 1 ? w / 2 : (i / (values.length - 1)) * w;
      const y = h - 2 - (Math.max(0, v) / max) * (h - 4);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  const stroke = anomaly === "high" ? "var(--negative)" : "var(--brand)";
  return (
    <svg width={w} height={h} className="inline-block overflow-visible" aria-hidden="true">
      <polyline fill="none" stroke={stroke} strokeWidth="1.6" points={pts} />
    </svg>
  );
}

export interface CategoryProfile extends CategoryNode {
  anomaly?: string;
  robust_z?: number;
  median_pt?: number;
  mean_pt?: number;
  p90_pt?: number;
  max_pt?: number;
  iqr_pt?: number;
  sparkline?: number[];
}

type SortKey =
  | "total_pt"
  | "share_pct"
  | "count"
  | "median_pt"
  | "mean_pt"
  | "p90_pt"
  | "max_pt"
  | "iqr_pt";

export function CategoryStatsTable({
  profiles = [],
  onSelectCategory,
}: {
  profiles?: CategoryProfile[];
  onSelectCategory?: (profile: CategoryProfile) => void;
}) {
  const { lang, t } = useLanguage();
  const [sortKey, setSortKey] = useState<SortKey>("total_pt");
  const [desc, setDesc] = useState(true);

  const sorted = useMemo(() => {
    const arr = [...profiles];
    arr.sort((a, b) => {
      const av = Number(a[sortKey] ?? 0);
      const bv = Number(b[sortKey] ?? 0);
      return desc ? bv - av : av - bv;
    });
    return arr;
  }, [profiles, sortKey, desc]);

  if (!profiles.length) return <EmptyState message={t.noData} />;

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) setDesc((d) => !d);
    else {
      setSortKey(key);
      setDesc(true);
    }
  };

  const cols: Array<[SortKey, string]> = [
    ["total_pt", t.categoriesUi.analytics.colTotal],
    ["share_pct", t.categoriesUi.analytics.colShare],
    ["count", t.categoriesUi.analytics.colCount],
    ["median_pt", t.categoriesUi.analytics.colMedian],
    ["mean_pt", t.categoriesUi.analytics.colMean],
    ["p90_pt", t.categoriesUi.analytics.colP90],
    ["max_pt", t.categoriesUi.analytics.colMax],
    ["iqr_pt", t.categoriesUi.analytics.colIqr],
  ];

  return (
    <div className="overflow-x-auto text-xs">
      <table className="w-full border-collapse num">
        <thead>
          <tr className="border-b border-border text-faint">
            <th className="py-2 px-2 text-start font-medium">
              {t.categoriesUi.analytics.colCategory}
            </th>
            {cols.map(([k, label]) => (
              <th key={k} className="py-2 px-2 text-end font-medium">
                <button type="button" onClick={() => toggleSort(k)} className="hover:text-ink">
                  {label}
                  {sortKey === k ? (desc ? " ↓" : " ↑") : ""}
                </button>
              </th>
            ))}
            <th className="py-2 px-2 text-end font-medium">{t.categoriesUi.analytics.colSpark}</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((p) => (
            <tr
              key={p.id}
              onClick={() => onSelectCategory?.(p)}
              className="border-b border-rule last:border-b-0 hover:bg-raised/60 cursor-pointer"
            >
              <td className="py-2 px-2 text-start text-ink">
                <div className="flex items-center gap-1.5">
                  <span className="font-medium truncate max-w-[160px]">
                    {catPathLabel(p, lang)}
                  </span>
                  {p.anomaly === "high" && (
                    <Badge tone="negative">
                      {t.categoriesUi.analytics.anomalyBadge}{" "}
                      {(p.robust_z || 0) > 0 ? `+${p.robust_z}σ` : ""}
                    </Badge>
                  )}
                </div>
              </td>
              <td className="py-2 px-2 text-end font-semibold text-ink">{egp(p.total_pt)}</td>
              <td className="py-2 px-2 text-end text-muted">{p.share_pct}%</td>
              <td className="py-2 px-2 text-end text-muted">{p.count}</td>
              <td className="py-2 px-2 text-end text-muted">{egp(p.median_pt)}</td>
              <td className="py-2 px-2 text-end text-muted">{egp(p.mean_pt)}</td>
              <td className="py-2 px-2 text-end text-muted">{egp(p.p90_pt)}</td>
              <td className="py-2 px-2 text-end text-muted">{egp(p.max_pt)}</td>
              <td className="py-2 px-2 text-end text-muted">{egp(p.iqr_pt)}</td>
              <td className="py-2 px-2 text-end">
                <MiniSparkline values={p.sparkline} anomaly={p.anomaly} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export interface QuadrantPoint extends CategoryNode {
  median_ticket_pt?: number;
}

export interface QuadrantData {
  points?: QuadrantPoint[];
  median_count?: number;
  median_ticket_pt?: number;
}

interface ScatterPoint extends QuadrantPoint {
  label: string;
  ticketEgp: number;
  totalEgp: number;
  color: string;
}

export function FrequencyTicketScatter({
  quadrant,
  onSelectCategory,
}: {
  quadrant?: QuadrantData | null;
  onSelectCategory?: (node: QuadrantPoint) => void;
}) {
  const { lang, t } = useLanguage();
  const points = useMemo<ScatterPoint[]>(
    () =>
      (quadrant?.points || []).map((p, idx) => ({
        ...p,
        label: catLabel(p, lang),
        ticketEgp: Math.round((p.median_ticket_pt || 0) / 100),
        totalEgp: Math.round((p.total_pt || 0) / 100),
        color: CAT_PALETTE[idx % CAT_PALETTE.length],
      })),
    [quadrant, lang],
  );
  if (!points.length) return <EmptyState message={t.noData} />;
  return (
    <div className="h-64" dir="ltr">
      <ResponsiveContainer width="100%" height="100%">
        <ScatterChart margin={{ top: 10, right: 14, bottom: 10, left: 4 }}>
          <CartesianGrid {...GRID_PROPS} />
          <XAxis
            type="number"
            dataKey="count"
            name={t.categoriesUi.analytics.colCount}
            {...AXIS_PROPS}
          />
          <YAxis
            type="number"
            dataKey="ticketEgp"
            name={t.categoriesUi.analytics.colMedian}
            {...AXIS_PROPS}
            width={44}
          />
          <ZAxis type="number" dataKey="totalEgp" range={[60, 420]} />
          {(quadrant?.median_count || 0) > 0 && (
            <ReferenceLine x={quadrant?.median_count} stroke="var(--grid)" strokeDasharray="4 4" />
          )}
          {(quadrant?.median_ticket_pt || 0) > 0 && (
            <ReferenceLine
              y={Math.round((quadrant?.median_ticket_pt || 0) / 100)}
              stroke="var(--grid)"
              strokeDasharray="4 4"
            />
          )}
          <Tooltip
            content={({ active, payload }) => {
              const row = payload?.[0]?.payload as ScatterPoint | undefined;
              if (!active || !row) return null;
              return (
                <ChartTooltipBox
                  active={active}
                  label={row.label}
                  payload={[
                    { name: t.categoriesUi.analytics.colCount, value: row.count, color: row.color },
                    {
                      name: t.categoriesUi.analytics.colMedian,
                      value: egp(row.median_ticket_pt),
                      color: row.color,
                    },
                    {
                      name: t.categoriesUi.analytics.colTotal,
                      value: egp(row.total_pt),
                      color: row.color,
                    },
                  ]}
                />
              );
            }}
          />
          <Scatter
            data={points}
            onClick={(node) => {
              const pt = node as unknown as ScatterPoint | undefined;
              if (pt) onSelectCategory?.(pt);
            }}
          >
            {points.map((p) => (
              <Cell key={p.id} fill={p.color} fillOpacity={0.85} className="cursor-pointer" />
            ))}
          </Scatter>
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}

export interface ParetoCurveItem extends CategoryNode {
  cumulative_pct?: number;
}

export interface ParetoData {
  curve?: ParetoCurveItem[];
  hhi?: number;
  top3_share_pct?: number;
}

export function ParetoCard({ pareto }: { pareto?: ParetoData | null }) {
  const { lang, t } = useLanguage();
  const curve = useMemo(
    () =>
      (pareto?.curve || []).slice(0, 12).map((c) => ({
        ...c,
        name: catLabel(c, lang),
        totalEgp: Math.round((c.total_pt || 0) / 100),
      })),
    [pareto, lang],
  );
  if (!curve.length) return <EmptyState message={t.noData} />;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <Badge tone="brand">
          {t.categoriesUi.analytics.hhiLabel}: {pareto?.hhi}
        </Badge>
        <Badge tone="neutral">
          {t.categoriesUi.analytics.top3Label}: {pareto?.top3_share_pct}%
        </Badge>
      </div>
      <div className="h-56" dir="ltr">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={curve} margin={{ top: 8, right: 8, left: 0, bottom: 4 }}>
            <CartesianGrid {...GRID_PROPS} />
            <XAxis dataKey="name" {...AXIS_PROPS} />
            <YAxis yAxisId="left" {...AXIS_PROPS} width={44} />
            <YAxis
              yAxisId="right"
              orientation="right"
              domain={[0, 100]}
              {...AXIS_PROPS}
              width={34}
            />
            <Tooltip content={<ChartTooltipBox />} />
            <Bar
              yAxisId="left"
              dataKey="totalEgp"
              name={t.categoriesUi.analytics.colTotal}
              fill="var(--brand)"
              radius={[4, 4, 0, 0]}
            />
            <Line
              yAxisId="right"
              type="monotone"
              dataKey="cumulative_pct"
              name="Cumulative %"
              stroke="var(--chart-3)"
              strokeWidth={2}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
