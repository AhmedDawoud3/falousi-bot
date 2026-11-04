import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useLanguage } from "../i18n.jsx";
import { api } from "../lib.js";
import { EmptyState, KpiStrip, Panel, Section, Select, Skeleton } from "../ui.jsx";

// Every number comes from GET /api/traces/stats; this screen only draws. Colors are the validated --viz slots,
// fixed per entity, so a series keeps its color whatever else is shown.

const COST_SITES = [
  ["parse", "var(--viz-1)"],
  ["agent", "var(--viz-2)"],
  ["speech_to_text", "var(--viz-3)"],
  ["translate", "var(--viz-4)"],
  ["other", "var(--viz-5)"],
];
const QUALITY = [
  ["errors", "var(--viz-1)"],
  ["unknown", "var(--viz-2)"],
  ["corrected", "var(--viz-3)"],
  ["bad", "var(--viz-4)"],
];
const VOLUME = [
  ["telegram", "var(--viz-1)"],
  ["web", "var(--viz-2)"],
  ["email", "var(--viz-3)"],
  ["job", "var(--viz-4)"],
  ["outsider", "var(--viz-5)"],
];
const LIMIT_MS = 5000;

const tooltipStyle = {
  contentStyle: { background: "var(--surface)", border: "1px solid var(--border)", borderRadius: "8px", fontSize: "12px", color: "var(--ink)" },
  labelStyle: { color: "var(--muted)" },
};
const axis = { tick: { fill: "var(--muted)", fontSize: 11 }, axisLine: { stroke: "var(--border)" }, tickLine: false };

function shortDay(day) {
  return day.slice(5);
}

function Legend({ series, labels }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" dir="ltr">
      {series.map(([key, color]) => (
        <span key={key} className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-sm" style={{ background: color }} />
          {labels?.[key] || key}
        </span>
      ))}
    </div>
  );
}

function DataTable({ rows, columns, title }) {
  return (
    <details className="text-xs">
      <summary className="cursor-pointer text-muted select-none">{title}</summary>
      <div className="overflow-x-auto mt-2" dir="ltr">
        <table className="w-full num">
          <thead>
            <tr className="text-muted">
              {columns.map((column) => (
                <th key={column} className="text-start font-medium py-1 pe-3">{column}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index} className="border-t border-rule text-ink">
                {columns.map((column) => (
                  <td key={column} className="py-1 pe-3">{row[column] ?? 0}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function Stacked({ data, series, format }) {
  return (
    <div className="h-56 w-full" dir="ltr">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
          <CartesianGrid stroke="var(--rule)" strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="day" tickFormatter={shortDay} {...axis} minTickGap={12} />
          <YAxis {...axis} width={48} tickFormatter={format} allowDecimals={false} />
          <Tooltip {...tooltipStyle} formatter={(value, name) => [format ? format(value) : value, name]} cursor={{ fill: "var(--rule)", opacity: 0.4 }} />
          {series.map(([key, color], index) => (
            <Bar
              key={key}
              dataKey={key}
              stackId="one"
              fill={color}
              stroke="var(--surface)"
              strokeWidth={1}
              maxBarSize={28}
              radius={index === series.length - 1 ? [4, 4, 0, 0] : 0}
            />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function TraceDashboards() {
  const { t } = useLanguage();
  const d = t.tracesUi.dash;
  const [days, setDays] = useState("30");
  const [data, setData] = useState(null);

  useEffect(() => {
    setData(null);
    api(`traces/stats?days=${days}`)
      .then(setData)
      .catch(() => setData({ failed: true }));
  }, [days]);

  const picker = (
    <div className="w-40">
      <Select value={days} onChange={(e) => setDays(e.target.value)} aria-label={d.range}>
        {["7", "30", "90"].map((value) => (
          <option key={value} value={value}>{d.lastDays(value)}</option>
        ))}
      </Select>
    </div>
  );

  if (!data) return <div className="space-y-3">{picker}<Panel><Skeleton rows={8} /></Panel></div>;
  if (data.failed) return <div className="space-y-3">{picker}<Panel><EmptyState message={t.tracesUi.none} /></Panel></div>;

  // Fold call sites beyond the four named ones into "other", so no series ever needs a ninth generated color.
  const named = new Set(COST_SITES.map(([key]) => key));
  const cost = data.cost.map((row) => {
    const folded = { day: row.day, other: 0 };
    for (const [key, value] of Object.entries(row)) {
      if (key === "day" || key === "total") continue;
      if (named.has(key) && key !== "other") folded[key] = value;
      else folded.other += value;
    }
    return folded;
  });
  const totals = data.quality.reduce((sum, row) => ({ traces: sum.traces + row.traces, errors: sum.errors + row.errors }), { traces: 0, errors: 0 });
  const rangeUsd = data.cost.reduce((sum, row) => sum + row.total, 0);
  const slowest = Math.max(LIMIT_MS, ...data.speed.map((item) => item.p95));
  const money = (value) => `$${Number(value).toFixed(value && value < 0.1 ? 3 : 2)}`;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">{picker}</div>

      <KpiStrip
        items={[
          { label: d.monthSpend, value: <span className="num" dir="ltr">{money(data.month_usd)} / {money(data.cap_usd)}</span> },
          { label: d.rangeSpend, value: <span className="num" dir="ltr">{money(rangeUsd)}</span> },
          { label: d.traceCount, value: <span className="num">{totals.traces}</span> },
          { label: d.errorRate, value: <span className="num">{totals.traces ? Math.round((totals.errors / totals.traces) * 100) : 0}%</span> },
        ]}
      />

      <Section title={d.speed} description={d.speedDesc}>
        {data.speed.length === 0 ? (
          <EmptyState message={t.tracesUi.none} />
        ) : (
          <div className="space-y-3" dir="ltr">
            <Legend series={[["p50", "var(--viz-1)"], ["p95", "var(--viz-2)"]]} />
            {data.speed.map((item) => {
              const isRequest = item.step.startsWith("request");
              return (
                <div key={item.step} className="grid grid-cols-[9rem_minmax(0,1fr)_7.5rem] items-center gap-3 text-xs">
                  <span className="num text-ink truncate" title={item.step}>{item.step}</span>
                  <div className="relative h-4" title={`p50 ${item.p50} ms · p95 ${item.p95} ms · ${item.count}`}>
                    <div className="absolute inset-y-[5px] inset-x-0 rounded bg-raised" />
                    <div className="absolute top-[3px] h-[10px] left-0 rounded-e-[4px]" style={{ width: `${(item.p95 / slowest) * 100}%`, background: "var(--viz-2)" }} />
                    <div className="absolute top-[3px] h-[10px] left-0 rounded-e-[4px] border-e-2 border-[var(--surface)]" style={{ width: `${(item.p50 / slowest) * 100}%`, background: "var(--viz-1)" }} />
                    {isRequest && <div className="absolute inset-y-0 border-s border-dashed border-ink/60" style={{ left: `${(LIMIT_MS / slowest) * 100}%` }} title={d.limit} />}
                  </div>
                  <span className="num text-muted text-end">
                    {item.p50} / <span className="text-ink">{item.p95}</span> ms
                  </span>
                </div>
              );
            })}
            <p className="text-xs text-muted">{d.limitNote}</p>
            <DataTable title={d.table} rows={data.speed} columns={["step", "count", "p50", "p95"]} />
          </div>
        )}
      </Section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Section title={d.cost} description={d.costDesc}>
          <div className="space-y-2">
            <Legend series={COST_SITES} />
            <Stacked data={cost} series={COST_SITES} format={(value) => `$${Number(value).toFixed(2)}`} />
            <DataTable title={d.table} rows={cost} columns={["day", ...COST_SITES.map(([key]) => key)]} />
          </div>
        </Section>

        <Section title={d.volume} description={d.volumeDesc}>
          <div className="space-y-2">
            <Legend series={VOLUME} />
            <Stacked data={data.volume} series={VOLUME} />
            <DataTable title={d.table} rows={data.volume} columns={["day", ...VOLUME.map(([key]) => key)]} />
          </div>
        </Section>
      </div>

      <Section title={d.quality} description={d.qualityDesc}>
        <div className="space-y-2">
          <Legend series={QUALITY} labels={{ errors: d.errors, unknown: t.tracesUi.flags.unknown, corrected: t.tracesUi.flags.corrected, bad: t.tracesUi.flags.bad }} />
          <div className="h-56 w-full" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.quality} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid stroke="var(--rule)" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="day" tickFormatter={shortDay} {...axis} minTickGap={12} />
                <YAxis {...axis} width={36} allowDecimals={false} />
                <Tooltip {...tooltipStyle} />
                {QUALITY.map(([key, color]) => (
                  <Line key={key} type="monotone" dataKey={key} stroke={color} strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
          <DataTable title={d.table} rows={data.quality} columns={["day", "traces", ...QUALITY.map(([key]) => key)]} />
        </div>
      </Section>
    </div>
  );
}
