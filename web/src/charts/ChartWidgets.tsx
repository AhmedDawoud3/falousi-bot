import type { ReactNode } from "react";
import { useLanguage } from "@/i18n";

export const AXIS_PROPS = {
  tick: { fill: "var(--faint)", fontSize: 12, fontFamily: '"IBM Plex Mono", monospace' },
  axisLine: false,
  tickLine: false,
};

export const GRID_PROPS = {
  stroke: "var(--grid)",
  strokeDasharray: "3 3",
  vertical: false,
};

export interface TooltipPayloadItem {
  dataKey?: string | number;
  name?: string | number;
  value?: string | number | ReadonlyArray<string | number>;
  color?: string;
  stroke?: string;
  fill?: string;
}

export interface ChartTooltipBoxProps {
  active?: boolean;
  payload?: TooltipPayloadItem[];
  label?: string | number;
  formatter?: (
    value: string | number | ReadonlyArray<string | number> | undefined,
    name: string | number | undefined,
  ) => ReactNode;
}

export function ChartTooltipBox({ active, payload, label, formatter }: ChartTooltipBoxProps) {
  if (!active || !payload?.length) return null;
  return (
    <div
      className="bg-surface border border-border rounded-control px-3 py-2 text-xs text-ink"
      style={{ boxShadow: "var(--shadow-float)" }}
      dir="ltr"
    >
      {label !== undefined && label !== "" && (
        <div className="text-faint num mb-1 font-medium">{String(label)}</div>
      )}
      <div className="space-y-1">
        {payload.map((entry, idx) => (
          <div
            key={entry.dataKey !== undefined ? String(entry.dataKey) : idx}
            className="flex items-center justify-between gap-4"
          >
            <span className="inline-flex items-center gap-1.5 text-muted">
              <span
                className="w-2 h-2 rounded-full shrink-0"
                style={{ background: entry.color || entry.stroke || entry.fill || "var(--brand)" }}
              />
              <span>{entry.name}</span>
            </span>
            <span className="num font-semibold text-ink">
              {formatter ? formatter(entry.value, entry.name) : entry.value}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

export interface ChartLegendItem {
  label: string;
  color: string;
  dashed?: boolean;
}

export function ChartLegend({ items }: { items?: ChartLegendItem[] }) {
  if (!items?.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
      {items.map((item) => (
        <span key={item.label} className="inline-flex items-center gap-1.5">
          {item.dashed ? (
            <span
              className="w-3.5 border-t-2 border-dashed inline-block"
              style={{ borderColor: item.color }}
            />
          ) : (
            <span
              className="w-2.5 h-2.5 rounded-sm inline-block shrink-0"
              style={{ background: item.color }}
            />
          )}
          <span>{item.label}</span>
        </span>
      ))}
    </div>
  );
}

export interface ChartTableColumn<T extends object> {
  key: string;
  label: ReactNode;
  align?: "left" | "right";
  render?: (row: T) => ReactNode;
}

export function ChartTableDisclosure<T extends object>({
  rows,
  columns,
}: {
  rows?: T[];
  columns: ChartTableColumn<T>[];
}) {
  const { t } = useLanguage();
  if (!rows?.length) return null;
  return (
    <details className="mt-3 pt-2.5 border-t border-rule text-xs">
      <summary className="cursor-pointer text-muted hover:text-ink select-none w-fit">
        {t.tableToggle}
      </summary>
      <div className="overflow-x-auto mt-2.5" dir="ltr">
        <table className="w-full text-left border-collapse num">
          <thead>
            <tr className="border-b border-border text-faint">
              {columns.map((c) => (
                <th
                  key={c.key}
                  className={`py-1.5 px-2 font-medium ${c.align === "right" ? "text-right" : ""}`}
                >
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, rIdx) => (
              <tr key={rIdx} className="border-b border-rule last:border-b-0 text-ink">
                {columns.map((c) => {
                  const raw = (row as Record<string, unknown>)[c.key];
                  return (
                    <td
                      key={c.key}
                      className={`py-1.5 px-2 ${c.align === "right" ? "text-right" : ""}`}
                    >
                      {c.render ? c.render(row) : ((raw ?? "—") as ReactNode)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
