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
import { catLabel, catPathLabel, useLanguage } from "../i18n/index.jsx";
import { egp, formatNumber } from "../ui/money.js";
import { AXIS_PROPS, ChartLegend, ChartTooltipBox, GRID_PROPS } from "../charts/ChartWidgets.jsx";
import { Badge, EmptyState, Panel, PanelHeader, Segmented, Select } from "../ui/ui.jsx";

const CAT_PALETTE = [
  "#0d6b62",
  "#48c9b8",
  "#2f855a",
  "#d97706",
  "#2563eb",
  "#7c3aed",
  "#db2777",
  "#0891b2",
  "#64748b",
];

function squarifyLayout(items, width = 100, height = 100) {
  const positive = items.filter((d) => d.value > 0).sort((a, b) => b.value - a.value);
  const total = positive.reduce((s, d) => s + d.value, 0);
  if (!total || !positive.length) return [];
  const areaScale = (width * height) / total;
  const scaled = positive.map((d) => ({ ...d, area: d.value * areaScale }));

  const rects = [];
  let row = [];
  let x = 0;
  let y = 0;
  let w = width;
  let h = height;

  const worst = (cand, side) => {
    if (!cand.length || side <= 0) return Infinity;
    const sum = cand.reduce((s, d) => s + d.area, 0);
    const maxA = Math.max(...cand.map((d) => d.area));
    const minA = Math.min(...cand.map((d) => d.area));
    if (minA <= 0) return Infinity;
    const s2 = side * side;
    return Math.max((s2 * maxA) / (sum * sum), (sum * sum) / (s2 * minA));
  };

  const commitRow = (curRow) => {
    const sum = curRow.reduce((s, d) => s + d.area, 0);
    if (w >= h) {
      const rw = sum / h;
      let cy = y;
      for (const item of curRow) {
        const rh = item.area / rw;
        rects.push({ ...item, x, y: cy, w: rw, h: rh });
        cy += rh;
      }
      x += rw;
      w -= rw;
    } else {
      const rh = sum / w;
      let cx = x;
      for (const item of curRow) {
        const rw = item.area / rh;
        rects.push({ ...item, x: cx, y, w: rw, h: rh });
        cx += rw;
      }
      y += rh;
      h -= rh;
    }
  };

  for (const item of scaled) {
    const shortSide = Math.min(w, h);
    if (!row.length || worst([...row, item], shortSide) <= worst(row, shortSide)) {
      row.push(item);
    } else {
      commitRow(row);
      row = [item];
    }
  }
  if (row.length) commitRow(row);
  return rects;
}

function findNodeInHierarchy(roots, id) {
  if (!id) return null;
  for (const n of roots || []) {
    if (n.id === id) return n;
    const found = findNodeInHierarchy(n.children, id);
    if (found) return found;
  }
  return null;
}

function ancestorTrail(roots, id, trail = []) {
  for (const n of roots || []) {
    const next = [...trail, n];
    if (n.id === id) return next;
    const found = ancestorTrail(n.children, id, next);
    if (found.length) return found;
  }
  return [];
}

export function rollupOtherItems(items, maxItems = 9, otherLabel = "Other") {
  const positive = (items || []).filter((it) => (it.total_pt || 0) > 0);
  if (positive.length <= maxItems) return { visible: positive, otherMembers: [] };
  const head = positive.slice(0, maxItems - 1);
  const tail = positive.slice(maxItems - 1);
  const totalPt = tail.reduce((s, it) => s + (it.total_pt || 0), 0);
  const count = tail.reduce((s, it) => s + (it.count || 0), 0);
  const prevPt = tail.reduce((s, it) => s + (it.prev_pt || 0), 0);
  const sharePct = Math.round(tail.reduce((s, it) => s + (it.share_pct || 0), 0) * 10) / 10;
  return {
    visible: [
      ...head,
      {
        id: "__other__",
        name_en: otherLabel,
        name_ar: otherLabel,
        canonical: otherLabel,
        canonical_en: otherLabel,
        total_pt: totalPt,
        prev_pt: prevPt,
        count,
        share_pct: sharePct,
        children: tail,
        isOther: true,
      },
    ],
    otherMembers: tail,
  };
}

export function CategoryTreemap({
  hierarchy = [],
  anomalyMap = {},
  zoomId = "",
  onZoomChange,
  onSelectCategory,
  compact = false,
}) {
  const { lang, t } = useLanguage();
  const [hovered, setHovered] = useState(null);
  const currentNode = useMemo(() => (zoomId ? findNodeInHierarchy(hierarchy, zoomId) : null), [hierarchy, zoomId]);
  const trail = useMemo(() => (zoomId ? ancestorTrail(hierarchy, zoomId) : []), [hierarchy, zoomId]);

  const rawItems = useMemo(() => {
    if (!currentNode) return hierarchy;
    const kids = (currentNode.children || []).filter((c) => c.total_pt > 0);
    if (!kids.length) return [currentNode];
    if ((currentNode.own_pt || 0) > 0) {
      return [
        ...kids,
        {
          ...currentNode,
          total_pt: currentNode.own_pt,
          children: [],
          isDirectSelf: true,
        },
      ];
    }
    return kids;
  }, [currentNode, hierarchy]);

  const { visible } = useMemo(
    () => rollupOtherItems(rawItems, compact ? 7 : 10, t.categoriesUi.otherLabel),
    [rawItems, compact, t.categoriesUi.otherLabel],
  );

  const rects = useMemo(
    () => squarifyLayout(visible.map((n, idx) => ({ ...n, value: Math.max(0, n.total_pt), colorIdx: idx })), 100, 100),
    [visible],
  );

  if (!rects.length) return <EmptyState message={t.noData} />;

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-1 text-muted">
          <button
            type="button"
            onClick={() => onZoomChange?.("")}
            className={`px-2 py-0.5 rounded border ${!zoomId ? "bg-brand text-brand-ink border-brand" : "border-border hover:text-ink"}`}
          >
            {t.allCategories}
          </button>
          {trail.map((node) => (
            <span key={node.id} className="inline-flex items-center gap-1">
              <span className="text-faint">/</span>
              <button
                type="button"
                onClick={() => onZoomChange?.(node.id)}
                className={`px-2 py-0.5 rounded border ${
                  node.id === zoomId ? "bg-brand text-brand-ink border-brand" : "border-border hover:text-ink"
                }`}
              >
                {catLabel(node, lang)}
              </button>
            </span>
          ))}
        </div>
        {hovered && (
          <div className="text-xs text-muted num" dir="ltr">
            {catPathLabel(hovered, lang)} · {egp(hovered.total_pt)} ({hovered.share_pct ?? hovered.parent_share_pct ?? 0}%)
          </div>
        )}
      </div>

      <div
        className={`relative w-full ${compact ? "h-56" : "h-72"} rounded-control overflow-hidden border border-border bg-ground`}
        dir="ltr"
      >
        {rects.map((r) => {
          const anom = anomalyMap[r.id];
          const color = r.isOther ? "#64748b" : CAT_PALETTE[r.colorIdx % CAT_PALETTE.length];
          const canZoom = (r.children || []).length > 0 && !r.isOther && r.id !== zoomId;
          const showLabel = r.w > 13 && r.h > 13;
          const showSub = r.w > 18 && r.h > 22;
          return (
            <button
              key={`${r.id}-${r.isDirectSelf ? "self" : "n"}`}
              type="button"
              onMouseEnter={() => setHovered(r)}
              onMouseLeave={() => setHovered(null)}
              onClick={() => {
                if (canZoom && !r.isDirectSelf) onZoomChange?.(r.id);
                else if (!r.isOther) onSelectCategory?.(r);
              }}
              style={{
                left: `${r.x}%`,
                top: `${r.y}%`,
                width: `${r.w}%`,
                height: `${r.h}%`,
                backgroundColor: color,
              }}
              className="absolute p-2 text-start text-white border border-surface/70 hover:brightness-110 transition-all overflow-hidden flex flex-col justify-between"
            >
              <div className="flex items-start justify-between gap-1 min-w-0">
                {showLabel && (
                  <span className="text-[11px] font-semibold leading-tight truncate drop-shadow-sm">
                    {catLabel(r, lang)}
                  </span>
                )}
                {anom === "high" && <span className="w-2 h-2 rounded-full bg-red-300 shrink-0" />}
              </div>
              {showSub && (
                <div className="text-[10px] opacity-90 num leading-tight">
                  <div>{egp(r.total_pt)}</div>
                  <div>{r.share_pct ?? r.parent_share_pct ?? 0}%</div>
                </div>
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}

export function VarianceBridgeChart({ bridge, baseline, onBaselineChange, onSelectCategory, compact = false }) {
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
            base: Math.max(0, Math.round(((bridge.current_total_pt || 0) - bridge.other_delta_pt) / 100)),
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
            {bridge.net_delta_pct != null ? ` (${bridge.net_delta_pct > 0 ? "+" : ""}${bridge.net_delta_pct}%)` : ""}
          </Badge>
        </div>
        {onBaselineChange && (
          <Select compact value={baseline} onChange={(e) => onBaselineChange(e.target.value)} className="w-40">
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

export function CategoryTrendsChart({ trends, compact = false }) {
  const { lang, t } = useLanguage();
  const [mode, setMode] = useState("egp");
  const series = trends?.series || [];
  const points = trends?.points || [];

  const rows = useMemo(
    () =>
      points.map((pt) => {
        const obj = { month: pt.month.slice(2) };
        for (const s of series) {
          obj[s.id] = mode === "share" ? pt.shares?.[s.id] || 0 : Math.round((pt.values?.[s.id] || 0) / 100);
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
            color: s.id === "__other__" ? "#64748b" : CAT_PALETTE[idx % CAT_PALETTE.length],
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
              <Tooltip content={<ChartTooltipBox formatter={(v) => `${formatNumber(v)} ${t.currency}`} />} />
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
              <YAxis {...AXIS_PROPS} width={44} domain={mode === "share" ? [0, 100] : ["auto", "auto"]} />
              <Tooltip
                content={
                  <ChartTooltipBox
                    formatter={(v) => (mode === "share" ? `${v}%` : `${formatNumber(v)} ${t.currency}`)}
                  />
                }
              />
              {series.map((s, idx) => (
                <Bar
                  key={s.id}
                  dataKey={s.id}
                  name={catLabel(s, lang)}
                  stackId="t"
                  fill={s.id === "__other__" ? "#64748b" : CAT_PALETTE[idx % CAT_PALETTE.length]}
                />
              ))}
            </BarChart>
          )}
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function MiniSparkline({ values = [], anomaly = "normal" }) {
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
    <svg width={w} height={h} className="inline-block overflow-visible">
      <polyline fill="none" stroke={stroke} strokeWidth="1.6" points={pts} />
    </svg>
  );
}

export function CategoryStatsTable({ profiles = [], onSelectCategory }) {
  const { lang, t } = useLanguage();
  const [sortKey, setSortKey] = useState("total_pt");
  const [desc, setDesc] = useState(true);

  const sorted = useMemo(() => {
    const arr = [...profiles];
    arr.sort((a, b) => {
      const av = a[sortKey] ?? 0;
      const bv = b[sortKey] ?? 0;
      return desc ? bv - av : av - bv;
    });
    return arr;
  }, [profiles, sortKey, desc]);

  if (!profiles.length) return <EmptyState message={t.noData} />;

  const toggleSort = (key) => {
    if (sortKey === key) setDesc((d) => !d);
    else {
      setSortKey(key);
      setDesc(true);
    }
  };

  const cols = [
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
            <th className="py-2 px-2 text-start font-medium">{t.categoriesUi.analytics.colCategory}</th>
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
                  <span className="font-medium truncate max-w-[160px]">{catPathLabel(p, lang)}</span>
                  {p.anomaly === "high" && (
                    <Badge tone="negative">
                      {t.categoriesUi.analytics.anomalyBadge} {p.robust_z > 0 ? `+${p.robust_z}σ` : ""}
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

export function FrequencyTicketScatter({ quadrant, onSelectCategory }) {
  const { lang, t } = useLanguage();
  const points = useMemo(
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
          <XAxis type="number" dataKey="count" name={t.categoriesUi.analytics.colCount} {...AXIS_PROPS} />
          <YAxis type="number" dataKey="ticketEgp" name={t.categoriesUi.analytics.colMedian} {...AXIS_PROPS} width={44} />
          <ZAxis type="number" dataKey="totalEgp" range={[60, 420]} />
          {quadrant?.median_count > 0 && <ReferenceLine x={quadrant.median_count} stroke="var(--grid)" strokeDasharray="4 4" />}
          {quadrant?.median_ticket_pt > 0 && (
            <ReferenceLine y={Math.round(quadrant.median_ticket_pt / 100)} stroke="var(--grid)" strokeDasharray="4 4" />
          )}
          <Tooltip
            content={({ active, payload }) => {
              const row = payload?.[0]?.payload;
              if (!active || !row) return null;
              return (
                <ChartTooltipBox
                  active={active}
                  label={row.label}
                  payload={[
                    { name: t.categoriesUi.analytics.colCount, value: row.count, color: row.color },
                    { name: t.categoriesUi.analytics.colMedian, value: egp(row.median_ticket_pt), color: row.color },
                    { name: t.categoriesUi.analytics.colTotal, value: egp(row.total_pt), color: row.color },
                  ]}
                />
              );
            }}
          />
          <Scatter data={points} onClick={(node) => node && onSelectCategory?.(node)}>
            {points.map((p) => (
              <Cell key={p.id} fill={p.color} fillOpacity={0.85} className="cursor-pointer" />
            ))}
          </Scatter>
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}

export function ParetoCard({ pareto }) {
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
          {t.categoriesUi.analytics.hhiLabel}: {pareto.hhi}
        </Badge>
        <Badge tone="neutral">
          {t.categoriesUi.analytics.top3Label}: {pareto.top3_share_pct}%
        </Badge>
      </div>
      <div className="h-56" dir="ltr">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={curve} margin={{ top: 8, right: 8, left: 0, bottom: 4 }}>
            <CartesianGrid {...GRID_PROPS} />
            <XAxis dataKey="name" {...AXIS_PROPS} />
            <YAxis yAxisId="left" {...AXIS_PROPS} width={44} />
            <YAxis yAxisId="right" orientation="right" domain={[0, 100]} {...AXIS_PROPS} width={34} />
            <Tooltip content={<ChartTooltipBox />} />
            <Bar yAxisId="left" dataKey="totalEgp" name={t.categoriesUi.analytics.colTotal} fill="var(--brand)" radius={[4, 4, 0, 0]} />
            <Line yAxisId="right" type="monotone" dataKey="cumulative_pct" name="Cumulative %" stroke="#d97706" strokeWidth={2} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export function CategoryHeatmap({ heatmap, isWeekday = false }) {
  const { lang, t } = useLanguage();
  const cols = heatmap?.columns || [];
  const rows = heatmap?.rows || [];
  const maxPt = heatmap?.max_pt || 0;
  if (!rows.length || !cols.length) return <EmptyState message={t.noData} />;

  return (
    <div className="overflow-x-auto text-[11px]">
      <table className="w-full border-collapse num">
        <thead>
          <tr className="text-faint border-b border-rule">
            <th className="py-1.5 px-2 text-start font-medium">{t.categoriesUi.analytics.colCategory}</th>
            {cols.map((c) => {
              const key = typeof c === "string" ? c : c.key;
              const label = typeof c === "string" ? (isWeekday ? c.toUpperCase() : c) : c.label;
              return (
                <th key={key} className="py-1.5 px-1.5 text-center font-medium truncate max-w-[78px]">
                  {label}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className="border-b border-rule last:border-b-0">
              <td className="py-1.5 px-2 text-start font-medium text-ink truncate max-w-[130px]">{catLabel(r, lang)}</td>
              {r.cells.map((cell) => {
                const ratio = maxPt > 0 ? cell.pt / maxPt : 0;
                const alpha = ratio > 0 ? Math.min(0.88, 0.14 + ratio * 0.74) : 0;
                return (
                  <td key={cell.col} className="p-0.5 text-center">
                    <div
                      title={egp(cell.pt)}
                      className="rounded px-1 py-1.5 text-[10px]"
                      style={{
                        backgroundColor: alpha ? `color-mix(in srgb, var(--brand) ${Math.round(alpha * 100)}%, transparent)` : "transparent",
                        color: ratio > 0.55 ? "#fff" : "var(--ink)",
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

export function ModelTelemetryPanel({ telemetry }) {
  const { t } = useLanguage();
  if (!telemetry) return <EmptyState message={t.noData} />;
  const mix = telemetry.source_mix || {};
  const total = Math.max(1, telemetry.total_categorizable || 0);
  const segs = [
    { key: "rule", label: t.categoriesUi.analytics.ruleShare, val: mix.rule || 0, color: "#0d6b62" },
    { key: "ai", label: t.categoriesUi.analytics.aiShare, val: mix.ai || 0, color: "#2563eb" },
    { key: "owner", label: t.categoriesUi.analytics.ownerShare, val: mix.owner || 0, color: "#d97706" },
    { key: "uncategorized", label: t.categoriesUi.analytics.uncatShare, val: mix.uncategorized || 0, color: "#64748b" },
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
          <div className="text-lg font-semibold text-ink num mt-0.5">{telemetry.rule_hit_rate_pct}%</div>
        </div>
        <div className="rounded-control bg-ground border border-border p-3">
          <div className="text-faint">{t.categoriesUi.analytics.overrideRate}</div>
          <div className="text-lg font-semibold text-ink num mt-0.5">{telemetry.ai_override_rate_pct}%</div>
        </div>
        <div className="rounded-control bg-ground border border-border p-3">
          <div className="text-faint">{t.entriesUi.quick.needsReview}</div>
          <div className="text-lg font-semibold text-ink num mt-0.5">{telemetry.needs_review_count}</div>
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
        <ChartLegend items={segs.map((s) => ({ label: `${s.label} (${s.val})`, color: s.color }))} />
      </div>

      {telemetry.confidence_histogram?.length > 0 && (
        <div>
          <div className="text-xs font-medium text-muted mb-1.5">{t.categoriesUi.analytics.confHist}</div>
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

export function CategoryAnalyticsGrid({ analytics, baseline, onBaselineChange, onSelectCategory }) {
  const { t } = useLanguage();
  const [zoomId, setZoomId] = useState("");
  const anomalyMap = useMemo(() => {
    const out = {};
    for (const p of analytics?.profiles || []) out[p.id] = p.anomaly;
    return out;
  }, [analytics]);

  if (!analytics) return <EmptyState message={t.noData} />;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Panel>
          <PanelHeader title={t.categoriesUi.analytics.treemapTitle} subtitle={t.categoriesUi.analytics.treemapDesc} />
          <CategoryTreemap
            hierarchy={analytics.hierarchy || []}
            anomalyMap={anomalyMap}
            zoomId={zoomId}
            onZoomChange={setZoomId}
            onSelectCategory={onSelectCategory}
          />
        </Panel>

        <Panel>
          <PanelHeader title={t.categoriesUi.analytics.varianceTitle} subtitle={t.categoriesUi.analytics.varianceDesc} />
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
        <CategoryStatsTable profiles={analytics.profiles || []} onSelectCategory={onSelectCategory} />
      </Panel>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Panel>
          <PanelHeader title={t.categoriesUi.analytics.quadrantTitle} subtitle={t.categoriesUi.analytics.quadrantDesc} />
          <FrequencyTicketScatter quadrant={analytics.quadrant} onSelectCategory={onSelectCategory} />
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
