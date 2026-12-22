import { type Dispatch, type SetStateAction, useMemo, useState } from "react";
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import {
  CategoryTreemap,
  CategoryTrendsChart,
  rollupOtherItems,
  VarianceBridgeChart,
} from "@/categories/CategoryVisualizations";
import { useLanguage } from "@/i18n";
import type { CategoryNode } from "@/types/domain";
import { egp, egpNumber } from "@/ui/money";
import { Badge, EmptyState, MoneyValue, Panel, PanelHeader, ProgressBar } from "@/ui/ui";
import { ChartTooltipBox } from "./ChartWidgets";
import type { ChartFilters, ChartModes, DrillTarget } from "./chartsPrefs";
import { findCategoryNode, ModePills, PIE_COLORS } from "./WidgetControls";

interface CategoryWidgetNode extends CategoryNode {
  key?: string;
  category?: string;
  limit_pt?: number;
  canonical?: string;
  canonical_en?: string;
  children?: CategoryWidgetNode[];
}

interface CategoryAnalyticsProfile {
  id: string;
  anomaly?: string;
}

interface CategoryAnalyticsPayload {
  profiles?: CategoryAnalyticsProfile[];
  hierarchy?: CategoryWidgetNode[];
  variance_bridge?: Record<string, unknown>;
  trends?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface CategoriesWidgetProps {
  data?: {
    categories?: CategoryWidgetNode[];
    category_analytics?: CategoryAnalyticsPayload;
    [key: string]: unknown;
  } | null;
  modes: ChartModes;
  filters: ChartFilters;
  catPath: string[];
  setCatPath: Dispatch<SetStateAction<string[]>>;
  onFilterChange: (patch: Partial<ChartFilters>) => void;
  onModeChange: (patch: Partial<ChartModes>) => void;
  onDrillDown?: (target: DrillTarget) => void;
}

export function CategoriesWidget({
  data,
  modes,
  filters,
  catPath,
  setCatPath,
  onFilterChange,
  onModeChange,
  onDrillDown,
}: CategoriesWidgetProps) {
  const { lang, t, tr } = useLanguage();
  const [treemapZoom, setTreemapZoom] = useState("");
  const catAnalytics = data?.category_analytics;

  const anomalyMap = useMemo(() => {
    const out: Record<string, string | undefined> = {};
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
    () =>
      rollupOtherItems(
        activeCategories,
        modes.catLimit || 8,
        t.categoriesUi?.otherLabel || "Other",
      ),
    [activeCategories, modes.catLimit, t.categoriesUi],
  );

  const totalSum = useMemo(
    () => activeCategories.reduce((acc, c) => acc + (c.total_pt || 0), 0),
    [activeCategories],
  );
  const topCatMax = useMemo(
    () => Math.max(1, ...rolledCategories.map((c) => c.total_pt || 0)),
    [rolledCategories],
  );

  const pieData = useMemo(
    () =>
      rollupOtherItems(activeCategories, 6, t.categoriesUi?.otherLabel || "Other").visible.map(
        (c, idx) => ({
          name: c.isOther ? c.name_en : tr(c.name || t.uncategorized),
          value: egpNumber(c.total_pt || 0),
          pt: c.total_pt || 0,
          pct: totalSum > 0 ? Math.round(((c.total_pt || 0) / totalSum) * 100) : 0,
          color: c.isOther ? "var(--cat-other)" : PIE_COLORS[idx % PIE_COLORS.length],
        }),
      ),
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
              <span className="inline-block rtl:rotate-180" aria-hidden="true">
                ←
              </span>{" "}
              {tr(catPath[catPath.length - 1])}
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
              label: String(
                lang === "en" ? node.canonical_en || node.name_en : node.canonical || node.name_ar,
              ),
            })
          }
        />
      ) : view === "variance" ? (
        <VarianceBridgeChart
          compact
          bridge={catAnalytics?.variance_bridge}
          baseline="prev"
          onSelectCategory={(node) =>
            onDrillDown?.({
              type: "category_id",
              key: String(node.id || ""),
              label: String(node.name || ""),
            })
          }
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
                  <Tooltip
                    content={
                      <ChartTooltipBox
                        formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`}
                      />
                    }
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>
            <div className="flex-1 w-full divide-y divide-rule text-xs min-w-0">
              {pieData.map((item, idx) => (
                <div key={idx} className="py-2 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className="w-2.5 h-2.5 rounded-[2px] shrink-0"
                      style={{ backgroundColor: item.color }}
                    />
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
                  const catKey = String(cat.category || cat.key || "");
                  return (
                    <tr key={cat.key || cat.id}>
                      <td className="py-2 font-medium text-ink">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate">{tr(cat.name || t.uncategorized)}</span>
                          {(cat.children?.length || 0) > 0 && (
                            <button
                              type="button"
                              onClick={() => setCatPath((prev) => [...prev, catKey])}
                              className="text-xs text-brand hover:underline shrink-0"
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
              const limit = Number(cat.limit_pt) || 0;
              const used = cat.total_pt || 0;
              const over = limit > 0 && used > limit;
              const hasChildren =
                !cat.isOther && Array.isArray(cat.children) && cat.children.length > 0;
              const share = totalSum > 0 ? Math.round((used / totalSum) * 100) : 0;
              const isAnom = !cat.isOther && anomalyMap[cat.id] === "high";
              const catKey = String(cat.category || cat.key || "");
              return (
                <div key={String(cat.key || cat.id)} className="space-y-1.5">
                  <div className="flex items-center justify-between gap-3 text-sm">
                    <div className="flex items-center gap-2 min-w-0">
                      <button
                        type="button"
                        onClick={() =>
                          !cat.isOther &&
                          onDrillDown?.({
                            type: "category",
                            key: catKey,
                            label: tr(cat.name || t.uncategorized),
                          })
                        }
                        className="font-medium text-ink truncate hover:text-brand text-start"
                      >
                        {cat.isOther ? cat.name_en : tr(cat.name || t.uncategorized)}
                      </button>
                      <span className="text-xs text-faint num shrink-0">{share}%</span>
                      {isAnom && (
                        <Badge tone="negative">
                          {t.categoriesUi?.analytics?.anomalyBadge || "!"}
                        </Badge>
                      )}
                      {hasChildren && (
                        <button
                          type="button"
                          onClick={() => setCatPath((prev) => [...prev, catKey])}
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
                    tone={
                      over ? "negative" : limit > 0 && used / limit > 0.85 ? "warning" : "brand"
                    }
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
