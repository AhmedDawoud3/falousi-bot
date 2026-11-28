import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AXIS_PROPS, ChartTooltipBox, GRID_PROPS } from "../charts/ChartWidgets.jsx";
import { catLabel, useLanguage } from "../i18n/index.jsx";
import { egp } from "../ui/money.js";
import { Badge, EmptyState, Select } from "../ui/ui.jsx";

export function VarianceBridgeChart({
  bridge,
  baseline,
  onBaselineChange,
  onSelectCategory,
  compact = false,
}) {
  const { lang, t } = useLanguage();
  if (!bridge) return <EmptyState message={t.noData} />;
  const data = [
    {
      name: t.categoriesUi.baselines[baseline] || "Baseline",
      base: 0,
      span: Math.round((bridge.baseline_total_pt || 0) / 100),
      delta: bridge.baseline_total_pt || 0,
      color: "var(--muted)",
    },
    ...(bridge.drivers || []).reduce(
      (acc, d) => {
        const deltaEgp = Math.round(d.delta_pt / 100);
        const top = acc.running + deltaEgp;
        const start = deltaEgp >= 0 ? acc.running : top;
        acc.rows.push({
          id: d.id,
          name: catLabel(d, lang),
          base: Math.max(0, start),
          span: Math.abs(deltaEgp),
          delta: d.delta_pt,
          color: deltaEgp >= 0 ? "var(--negative)" : "var(--positive)",
        });
        acc.running = top;
        return acc;
      },
      { running: Math.round((bridge.baseline_total_pt || 0) / 100), rows: [] },
    ).rows,
    ...(bridge.other_delta_pt
      ? [
          {
            name: t.categoriesUi.otherLabel,
            base: Math.max(
              0,
              Math.round(((bridge.current_total_pt || 0) - bridge.other_delta_pt) / 100),
            ),
            span: Math.abs(Math.round(bridge.other_delta_pt / 100)),
            delta: bridge.other_delta_pt,
            color: bridge.other_delta_pt >= 0 ? "var(--negative)" : "var(--positive)",
          },
        ]
      : []),
    {
      name: t.categoriesUi.analytics.colTotal,
      base: 0,
      span: Math.round((bridge.current_total_pt || 0) / 100),
      delta: bridge.current_total_pt || 0,
      color: "var(--brand)",
    },
  ];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs">
          <Badge tone={(bridge.net_delta_pt || 0) > 0 ? "negative" : "positive"}>
            {(bridge.net_delta_pt || 0) >= 0 ? "+" : ""}
            {egp(bridge.net_delta_pt || 0)}
            {bridge.net_delta_pct != null
              ? ` (${bridge.net_delta_pct > 0 ? "+" : ""}${bridge.net_delta_pct}%)`
              : ""}
          </Badge>
        </div>
        {onBaselineChange && (
          <Select
            compact
            value={baseline}
            onChange={(e) => onBaselineChange(e.target.value)}
            className="w-40"
          >
            <option value="prev">{t.categoriesUi.baselines.prev}</option>
            <option value="3m">{t.categoriesUi.baselines["3m"]}</option>
            <option value="6m">{t.categoriesUi.baselines["6m"]}</option>
          </Select>
        )}
      </div>

      <div className={compact ? "h-56" : "h-64"} dir="ltr">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 8 }}>
            <CartesianGrid {...GRID_PROPS} />
            <XAxis dataKey="name" {...AXIS_PROPS} />
            <YAxis {...AXIS_PROPS} width={44} />
            <Tooltip
              content={({ active, payload, label }) => {
                const row = payload?.[0]?.payload;
                if (!active || !row) return null;
                return (
                  <ChartTooltipBox
                    active={active}
                    label={label}
                    payload={[{ name: label, value: row.delta, color: row.color }]}
                    formatter={(v) => egp(v)}
                  />
                );
              }}
            />
            <Bar dataKey="base" stackId="bridge" fill="transparent" isAnimationActive={false} />
            <Bar
              dataKey="span"
              stackId="bridge"
              radius={[4, 4, 0, 0]}
              onClick={(entry) => entry?.id && onSelectCategory?.(entry)}
              className="cursor-pointer"
            >
              {data.map((entry, idx) => (
                <Cell key={idx} fill={entry.color} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
