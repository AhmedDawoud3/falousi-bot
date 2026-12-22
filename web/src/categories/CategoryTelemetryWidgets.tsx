import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AXIS_PROPS, ChartLegend, ChartTooltipBox, GRID_PROPS } from "@/charts/ChartWidgets";
import { catLabel, useLanguage } from "@/i18n";
import type { CategoryNode } from "@/types/domain";
import { egp, formatNumber } from "@/ui/money";
import { EmptyState, Panel, PanelHeader } from "@/ui/ui";
import {
  type CategoryProfile,
  CategoryStatsTable,
  CategoryTrendsChart,
  type CategoryTrendsData,
  FrequencyTicketScatter,
  ParetoCard,
  type ParetoData,
  type QuadrantData,
} from "./CategoryStatsWidgets";
import { CategoryTreemap, type TreemapNode } from "./CategoryTreemap";
import { type MerchantLabelLike, merchantName } from "./merchantLabel";
import { VarianceBridgeChart, type VarianceBridgeData } from "./VarianceBridgeChart";

interface HeatmapColumn extends MerchantLabelLike {
  key: string;
  label?: string;
}

interface HeatmapCell {
  col: string;
  pt: number;
}

interface HeatmapRow extends CategoryNode {
  cells: HeatmapCell[];
}

export interface CategoryHeatmapData {
  columns?: Array<string | HeatmapColumn>;
  rows?: HeatmapRow[];
  max_pt?: number;
}

export function CategoryHeatmap({
  heatmap,
  isWeekday = false,
}: {
  heatmap?: CategoryHeatmapData | null;
  isWeekday?: boolean;
}) {
  const { lang, t } = useLanguage();
  const cols = heatmap?.columns || [];
  const rows = heatmap?.rows || [];
  const maxPt = heatmap?.max_pt || 0;
  if (!rows.length || !cols.length) return <EmptyState message={t.noData} />;

  return (
    <div className="overflow-x-auto text-xs">
      <table className="w-full border-collapse num">
        <thead>
          <tr className="text-faint border-b border-rule">
            <th className="py-1.5 px-2 text-start font-medium">
              {t.categoriesUi.analytics.colCategory}
            </th>
            {cols.map((c) => {
              const key = typeof c === "string" ? c : c.key;
              const label =
                typeof c === "string"
                  ? isWeekday
                    ? c.toUpperCase()
                    : c
                  : isWeekday
                    ? c.label
                    : merchantName(c, lang);
              return (
                <th
                  key={key}
                  className="py-1.5 px-1.5 text-center font-medium truncate max-w-[78px]"
                >
                  <bdi>{label}</bdi>
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className="border-b border-rule last:border-b-0">
              <td className="py-1.5 px-2 text-start font-medium text-ink truncate max-w-[130px]">
                {catLabel(r, lang)}
              </td>
              {r.cells.map((cell) => {
                const ratio = maxPt > 0 ? cell.pt / maxPt : 0;
                const alpha = ratio > 0 ? Math.min(0.88, 0.14 + ratio * 0.74) : 0;
                return (
                  <td key={cell.col} className="p-0.5 text-center">
                    <div
                      title={egp(cell.pt)}
                      className="rounded px-1 py-1.5 text-xs"
                      style={{
                        backgroundColor: alpha
                          ? `color-mix(in oklch, var(--brand) ${Math.round(alpha * 100)}%, transparent)`
                          : "transparent",
                        color: ratio > 0.55 ? "var(--on-brand)" : "var(--ink)",
                      }}
                    >
                      {cell.pt > 0 ? formatNumber(Math.round(cell.pt / 100)) : "—"}
                    </div>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export interface TelemetryData {
  source_mix?: {
    rule?: number;
    ai?: number;
    owner?: number;
    uncategorized?: number;
  };
  total_categorizable?: number;
  coverage_pct?: number;
  rule_hit_rate_pct?: number;
  ai_override_rate_pct?: number;
  needs_review_count?: number;
  confidence_histogram?: Array<{ bucket: string; count: number }>;
}

export function ModelTelemetryPanel({ telemetry }: { telemetry?: TelemetryData | null }) {
  const { t } = useLanguage();
  if (!telemetry) return <EmptyState message={t.noData} />;
  const mix = telemetry.source_mix || {};
  const total = Math.max(1, telemetry.total_categorizable || 0);
  const segs = [
    {
      key: "rule",
      label: t.categoriesUi.analytics.ruleShare,
      val: mix.rule || 0,
      color: "var(--cat-1)",
    },
    {
      key: "ai",
      label: t.categoriesUi.analytics.aiShare,
      val: mix.ai || 0,
      color: "var(--cat-3)",
    },
    {
      key: "owner",
      label: t.categoriesUi.analytics.ownerShare,
      val: mix.owner || 0,
      color: "var(--cat-2)",
    },
    {
      key: "uncategorized",
      label: t.categoriesUi.analytics.uncatShare,
      val: mix.uncategorized || 0,
      color: "var(--cat-other)",
    },
  ];

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
        <div className="rounded-control bg-ground border border-border p-3">
          <div className="text-faint">{t.categoriesUi.analytics.coverage}</div>
          <div className="text-lg font-semibold text-ink num mt-0.5">{telemetry.coverage_pct}%</div>
        </div>
        <div className="rounded-control bg-ground border border-border p-3">
          <div className="text-faint">{t.categoriesUi.analytics.ruleShare}</div>
          <div className="text-lg font-semibold text-ink num mt-0.5">
            {telemetry.rule_hit_rate_pct}%
          </div>
        </div>
        <div className="rounded-control bg-ground border border-border p-3">
          <div className="text-faint">{t.categoriesUi.analytics.overrideRate}</div>
          <div className="text-lg font-semibold text-ink num mt-0.5">
            {telemetry.ai_override_rate_pct}%
          </div>
        </div>
        <div className="rounded-control bg-ground border border-border p-3">
          <div className="text-faint">{t.entriesUi.quick.needsReview}</div>
          <div className="text-lg font-semibold text-ink num mt-0.5">
            {telemetry.needs_review_count}
          </div>
        </div>
      </div>

      <div className="space-y-1.5">
        <div className="h-3 w-full rounded-full overflow-hidden flex bg-ground border border-border">
          {segs.map((s) =>
            s.val > 0 ? (
              <div
                key={s.key}
                title={`${s.label}: ${s.val}`}
                style={{ width: `${(s.val / total) * 100}%`, backgroundColor: s.color }}
              />
            ) : null,
          )}
        </div>
        <ChartLegend
          items={segs.map((s) => ({ label: `${s.label} (${s.val})`, color: s.color }))}
        />
      </div>

      {(telemetry.confidence_histogram?.length || 0) > 0 && (
        <div>
          <div className="text-xs font-medium text-muted mb-1.5">
            {t.categoriesUi.analytics.confHist}
          </div>
          <div className="h-36" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={telemetry.confidence_histogram}>
                <CartesianGrid {...GRID_PROPS} />
                <XAxis dataKey="bucket" {...AXIS_PROPS} />
                <YAxis {...AXIS_PROPS} width={30} />
                <Tooltip content={<ChartTooltipBox />} />
                <Bar dataKey="count" name="Entries" fill="var(--brand)" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </div>
  );
}

export interface CategoryAnalyticsData {
  month?: string;
  months?: string[];
  hierarchy?: TreemapNode[];
  variance_bridge?: VarianceBridgeData | null;
  trends?: CategoryTrendsData | null;
  profiles?: CategoryProfile[];
  quadrant?: QuadrantData | null;
  pareto?: ParetoData | null;
  heatmaps?: {
    weekday?: CategoryHeatmapData | null;
    merchant?: CategoryHeatmapData | null;
  };
  telemetry?: TelemetryData | null;
  [key: string]: unknown;
}

export function CategoryAnalyticsGrid({
  analytics,
  baseline,
  onBaselineChange,
  onSelectCategory,
}: {
  analytics?: CategoryAnalyticsData | null;
  baseline: string;
  onBaselineChange?: (next: string) => void;
  onSelectCategory?: (target: {
    id?: string;
    canonical?: string;
    label?: string;
    name?: string;
  }) => void;
}) {
  const { t } = useLanguage();
  const [zoomId, setZoomId] = useState("");
  const anomalyMap = useMemo(() => {
    const out: Record<string, string | undefined> = {};
    for (const p of analytics?.profiles || []) out[p.id] = p.anomaly;
    return out;
  }, [analytics]);

  if (!analytics) return <EmptyState message={t.noData} />;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Panel>
          <PanelHeader
            title={t.categoriesUi.analytics.treemapTitle}
            subtitle={t.categoriesUi.analytics.treemapDesc}
          />
          <CategoryTreemap
            hierarchy={analytics.hierarchy || []}
            anomalyMap={anomalyMap}
            zoomId={zoomId}
            onZoomChange={setZoomId}
            onSelectCategory={onSelectCategory}
          />
        </Panel>

        <Panel>
          <PanelHeader
            title={t.categoriesUi.analytics.varianceTitle}
            subtitle={t.categoriesUi.analytics.varianceDesc}
          />
          <VarianceBridgeChart
            bridge={analytics.variance_bridge}
            baseline={baseline}
            onBaselineChange={onBaselineChange}
            onSelectCategory={onSelectCategory}
          />
        </Panel>
      </div>

      <Panel>
        <PanelHeader title={t.categoriesUi.analytics.trendsTitle} />
        <CategoryTrendsChart trends={analytics.trends} />
      </Panel>

      <Panel>
        <PanelHeader title={t.categoriesUi.analytics.statsTitle} />
        <CategoryStatsTable
          profiles={analytics.profiles || []}
          onSelectCategory={onSelectCategory}
        />
      </Panel>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Panel>
          <PanelHeader
            title={t.categoriesUi.analytics.quadrantTitle}
            subtitle={t.categoriesUi.analytics.quadrantDesc}
          />
          <FrequencyTicketScatter
            quadrant={analytics.quadrant}
            onSelectCategory={onSelectCategory}
          />
        </Panel>
        <Panel>
          <PanelHeader title={t.categoriesUi.analytics.paretoTitle} />
          <ParetoCard pareto={analytics.pareto} />
        </Panel>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Panel>
          <PanelHeader title={t.categoriesUi.analytics.weekdayMap} />
          <CategoryHeatmap heatmap={analytics.heatmaps?.weekday} isWeekday />
        </Panel>
        <Panel>
          <PanelHeader title={t.categoriesUi.analytics.merchantMap} />
          <CategoryHeatmap heatmap={analytics.heatmaps?.merchant} />
        </Panel>
      </div>

      <Panel>
        <PanelHeader title={t.categoriesUi.analytics.telemetryTitle} />
        <ModelTelemetryPanel telemetry={analytics.telemetry} />
      </Panel>
    </div>
  );
}
