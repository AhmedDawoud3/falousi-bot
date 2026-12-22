import {
  type PointerEvent,
  type RefObject,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import type { Dict } from "@/types/domain";
import { compactEgp } from "@/ui/money";

export interface BurnPoint {
  day: string;
  actual: number | null;
  pacePast: number | null;
  paceFuture: number | null;
  [key: string]: string | number | null;
}

interface ChartPt {
  x: number;
  y: number;
}

interface Segment {
  pts: ChartPt[];
  d: string;
}

const HEIGHT = 220;
const PAD = { top: 22, right: 112, bottom: 26, left: 52 };
const TOOLTIP_W = 178;
const TICK_TEXT = { fontSize: 12, fill: "var(--faint)", fontVariantNumeric: "tabular-nums" };
const RING_DOT = { stroke: "var(--surface)", strokeWidth: 1.5 };
const PACE_PAST = {
  fill: "none",
  stroke: "var(--muted)",
  strokeWidth: 1.5,
  strokeDasharray: "4 4",
};
const PACE_FUT = {
  fill: "none",
  stroke: "var(--faint)",
  strokeWidth: 1.3,
  opacity: 0.5,
  strokeDasharray: "3 4",
};
const ACTUAL_LINE = {
  fill: "none",
  stroke: "var(--chart-1)",
  strokeWidth: 2.2,
  strokeLinejoin: "round" as const,
  strokeLinecap: "round" as const,
};
const END_TEXT = {
  fontSize: 12,
  fontWeight: 500,
  stroke: "var(--surface)",
  strokeWidth: 3,
  paintOrder: "stroke" as const,
};

function niceTicks(maxVal: number, count = 4): number[] {
  const safeMax = Number.isFinite(maxVal) && maxVal > 0 ? maxVal : 0;
  if (safeMax === 0) return [0, 50, 100];
  const rawStep = safeMax / count;
  const mag = 10 ** Math.floor(Math.log10(rawStep));
  const norm = rawStep / mag;
  const mult = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10;
  const step = mult * mag;
  const top = Math.ceil(safeMax / step) * step;
  const ticks: number[] = [];
  for (let v = 0; v <= top + step * 1e-6; v += step) ticks.push(Math.round(v * 100) / 100);
  return ticks;
}

const toPath = (pts: ChartPt[]) =>
  pts.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");

function buildSegments(
  series: BurnPoint[],
  key: "actual" | "pacePast" | "paceFuture",
  xFor: (i: number) => number,
  yFor: (v: number) => number,
): Segment[] {
  const runs: ChartPt[][] = [];
  let cur: ChartPt[] = [];
  for (let i = 0; i < series.length; i += 1) {
    const v = series[i][key];
    if (v == null || !Number.isFinite(v)) {
      if (cur.length) runs.push(cur);
      cur = [];
    } else cur.push({ x: xFor(i), y: yFor(v) });
  }
  if (cur.length) runs.push(cur);
  return runs.map((pts) => ({ pts, d: toPath(pts) }));
}

function areaPath(pts: ChartPt[], baseY: number): string {
  if (pts.length < 2) return "";
  const [first, last] = [pts[0], pts[pts.length - 1]];
  return `${toPath(pts)} L${last.x.toFixed(1)},${baseY.toFixed(1)} L${first.x.toFixed(1)},${baseY.toFixed(1)} Z`;
}

function pickXTickIndices(count: number, plotW: number): number[] {
  if (count <= 1) return count === 1 ? [0] : [];
  const maxLabels = Math.max(2, Math.floor(plotW / 56) + 1);
  if (count <= maxLabels) return Array.from({ length: count }, (_, i) => i);
  const step = Math.ceil((count - 1) / (maxLabels - 1));
  const indices: number[] = [];
  for (let i = 0; i < count; i += step) indices.push(i);
  const last = count - 1;
  if (indices[indices.length - 1] !== last) {
    const gap = (last - indices[indices.length - 1]) * (plotW / (count - 1));
    if (gap < 38) indices[indices.length - 1] = last;
    else indices.push(last);
  }
  return indices;
}

function lastValid(
  series: BurnPoint[],
  key: "actual" | "pacePast" | "paceFuture",
): { index: number; val: number } | null {
  for (let i = series.length - 1; i >= 0; i -= 1) {
    const val = series[i][key];
    if (val != null && Number.isFinite(val)) return { index: i, val };
  }
  return null;
}

function resolveLabels(
  series: BurnPoint[],
  {
    futureDays,
    isEmptyPool,
    xFor,
    yFor,
    minY,
    maxY,
    t,
  }: {
    futureDays: unknown[];
    isEmptyPool: boolean;
    xFor: (i: number) => number;
    yFor: (v: number) => number;
    minY: number;
    maxY: number;
    t: Dict;
  },
) {
  const labels: Array<{
    key: string;
    text: string;
    color: string;
    x: number;
    dotY: number;
    y: number;
  }> = [];
  const add = (
    key: string,
    text: string,
    color: string,
    pt: { index: number; val: number } | null,
  ) => {
    if (!pt) return;
    const dotY = yFor(pt.val);
    labels.push({ key, text, color, x: xFor(pt.index), dotY, y: dotY });
  };
  add("actual", t.actualLabel, "var(--chart-1)", lastValid(series, "actual"));
  if (!isEmptyPool) {
    const hasFut = futureDays.length > 0;
    add(
      "pace",
      t.budgetPaceLine,
      hasFut ? "var(--faint)" : "var(--muted)",
      lastValid(series, hasFut ? "paceFuture" : "pacePast"),
    );
  }
  if (labels.length === 2 && Math.abs(labels[0].y - labels[1].y) < 16) {
    const [up, lo] = labels[0].y <= labels[1].y ? labels : [labels[1], labels[0]];
    const mid = (up.y + lo.y) / 2;
    up.y = Math.max(minY, mid - 8);
    lo.y = Math.min(maxY, up.y + 16);
    up.y = Math.max(minY, lo.y - 16);
  }
  return labels;
}

function computeModel({
  series,
  todayKey,
  todayIdx,
  futureDays,
  isEmptyPool,
  plotW,
  plotH,
  t,
}: {
  series: BurnPoint[];
  todayKey: string | null;
  todayIdx: number;
  futureDays: unknown[];
  isEmptyPool: boolean;
  plotW: number;
  plotH: number;
  t: Dict;
}) {
  const baseY = PAD.top + plotH;
  let maxVal = 0;
  for (const d of series) {
    if (d.actual != null && d.actual > maxVal) maxVal = d.actual;
    if (!isEmptyPool && d.pacePast != null && d.pacePast > maxVal) maxVal = d.pacePast;
    if (!isEmptyPool && d.paceFuture != null && d.paceFuture > maxVal) maxVal = d.paceFuture;
  }
  const ticks = niceTicks(maxVal, 4);
  const yMax = ticks[ticks.length - 1] || 100;
  const n = series.length;
  const xFor = (i: number) => (n <= 1 ? PAD.left + plotW / 2 : PAD.left + (i / (n - 1)) * plotW);
  const yFor = (v: number) => baseY - (Math.max(0, v) / yMax) * plotH;
  const markerIdx =
    todayKey && todayIdx >= 0 && todayIdx < n
      ? todayIdx
      : todayKey
        ? series.findIndex((d) => d.day === todayKey)
        : -1;
  return {
    ticks,
    baseY,
    xFor,
    yFor,
    actualSegs: buildSegments(series, "actual", xFor, yFor),
    pacePastSegs: isEmptyPool ? [] : buildSegments(series, "pacePast", xFor, yFor),
    paceFutureSegs: isEmptyPool ? [] : buildSegments(series, "paceFuture", xFor, yFor),
    markerIdx,
    labels: resolveLabels(series, {
      futureDays: futureDays || [],
      isEmptyPool,
      xFor,
      yFor,
      minY: PAD.top + 8,
      maxY: baseY - 4,
      t,
    }),
  };
}

const fmt = (v: number) => Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 });

function BurnTooltip({
  item,
  hoverX,
  width,
  isEmptyPool,
  t,
}: {
  item: BurnPoint;
  hoverX: number;
  width: number;
  isEmptyPool: boolean;
  t: Dict;
}) {
  const paceVal = !isEmptyPool ? (item.pacePast ?? item.paceFuture) : null;
  const hasActual = item.actual != null && Number.isFinite(item.actual);
  const hasPace = paceVal != null && Number.isFinite(paceVal);
  const delta =
    hasActual && hasPace && item.actual != null && paceVal != null ? item.actual - paceVal : null;
  const left = Math.max(
    8,
    Math.min(width - TOOLTIP_W - 8, hoverX > width * 0.56 ? hoverX - TOOLTIP_W - 12 : hoverX + 12),
  );
  const deltaCls =
    delta != null && delta > 0
      ? "text-warning-ink"
      : delta != null && delta < 0
        ? "text-positive"
        : "text-muted";
  const sign = delta != null && delta > 0 ? "+" : delta != null && delta < 0 ? "-" : "";
  const row = (color: string, label: string, val: number) => (
    <div className="flex items-center justify-between gap-3">
      <span className="inline-flex items-center gap-1.5 text-muted">
        <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: color }} />
        <span className="truncate">{label}</span>
      </span>
      <span className="num font-semibold text-ink">{`${fmt(val)} ${t.egp}`}</span>
    </div>
  );
  return (
    <div
      className="pointer-events-none absolute top-3 z-10 rounded-control border border-border bg-elevated px-3 py-2 text-xs text-ink shadow-float"
      style={{ left, width: TOOLTIP_W }}
      dir="ltr"
    >
      <div className="num mb-1 font-medium text-faint">{item.day}</div>
      <div className="space-y-1">
        {hasActual && item.actual != null && row("var(--chart-1)", t.actualLabel, item.actual)}
        {hasPace && paceVal != null && row("var(--muted)", t.budgetPaceLine, paceVal)}
        {delta != null && (
          <div className="mt-1 flex items-center justify-between gap-3 border-t border-rule pt-1">
            <span className="text-faint">Δ</span>
            <span className={`num font-semibold ${deltaCls}`}>
              {`${sign}${fmt(Math.abs(delta))} ${t.egp}`}
            </span>
          </div>
        )}
      </div>
    </div>
  );
}

function useContainerWidth(ref: RefObject<HTMLDivElement | null>): number {
  const [width, setWidth] = useState(640);
  useEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    const measure = () => {
      const next = Math.round(el.getBoundingClientRect().width || el.clientWidth || 0);
      if (next > 0) setWidth(next);
    };
    measure();
    if (typeof ResizeObserver === "undefined") return undefined;
    const obs = new ResizeObserver(measure);
    obs.observe(el);
    return () => obs.disconnect();
  }, [ref]);
  return width;
}

export interface HomeBurnChartProps {
  burnSeries: BurnPoint[];
  todayKey: string | null;
  todayIdx: number;
  futureDays: unknown[];
  isEmptyPool: boolean;
  t: Dict;
}

export function HomeBurnChart({
  burnSeries,
  todayKey,
  todayIdx,
  futureDays,
  isEmptyPool,
  t,
}: HomeBurnChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const gradId = useId();
  const width = useContainerWidth(containerRef);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const series = burnSeries || [];
  const plotW = Math.max(40, width - PAD.left - PAD.right);
  const plotH = HEIGHT - PAD.top - PAD.bottom;
  const m = useMemo(
    () => computeModel({ series, todayKey, todayIdx, futureDays, isEmptyPool, plotW, plotH, t }),
    [series, todayKey, todayIdx, futureDays, isEmptyPool, plotW, plotH, t],
  );
  const onMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!series.length || !containerRef.current) return;
    if (series.length === 1) return setHoverIdx(0);
    const relX = e.clientX - containerRef.current.getBoundingClientRect().left;
    const idx = Math.round(((relX - PAD.left) / plotW) * (series.length - 1));
    setHoverIdx(Math.max(0, Math.min(series.length - 1, idx)));
  };
  if (!series.length) return <div ref={containerRef} className="h-[220px] w-full" dir="ltr" />;

  const [pL, pR, pT, bY] = [PAD.left, PAD.left + plotW, PAD.top, m.baseY];
  const xTicks = pickXTickIndices(series.length, plotW);
  const hi = hoverIdx != null ? series[hoverIdx] : null;
  const hx = hoverIdx != null ? m.xFor(hoverIdx) : 0;
  const hp = hi && !isEmptyPool ? (hi.pacePast ?? hi.paceFuture) : null;
  const mx = m.markerIdx >= 0 ? m.xFor(m.markerIdx) : null;
  const mAnchor =
    mx != null ? (mx < pL + 28 ? "start" : mx > pR - 28 ? "end" : "middle") : "middle";
  const xAnc = (i: number) =>
    series.length <= 1 ? "middle" : i === 0 ? "start" : i === series.length - 1 ? "end" : "middle";
  const clear = () => setHoverIdx(null);

  return (
    <div
      ref={containerRef}
      className="relative h-[220px] w-full select-none touch-pan-y"
      dir="ltr"
      onPointerMove={onMove}
      onPointerDown={onMove}
      onPointerLeave={clear}
      onPointerCancel={clear}
    >
      <svg
        width={width}
        height={HEIGHT}
        viewBox={`0 0 ${width} ${HEIGHT}`}
        role="img"
        aria-label={t.onTrack}
      >
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--chart-1)" stopOpacity="0.18" />
            <stop offset="100%" stopColor="var(--chart-1)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {m.ticks.map((tick) => {
          const y = m.yFor(tick);
          return (
            <g key={tick}>
              <line x1={pL} y1={y} x2={pR} y2={y} stroke="var(--grid)" strokeDasharray="3 3" />
              <text x={pL - 8} y={y + 4} textAnchor="end" {...TICK_TEXT}>
                {compactEgp(tick * 100)}
              </text>
            </g>
          );
        })}
        {xTicks.map((i) => (
          <text key={i} x={m.xFor(i)} y={HEIGHT - 7} textAnchor={xAnc(i)} {...TICK_TEXT}>
            {series[i].day}
          </text>
        ))}
        {mx != null && (
          <g>
            <line x1={mx} y1={pT} x2={mx} y2={bY} stroke="var(--faint)" strokeDasharray="3 3" />
            <text x={mx} y={pT - 7} textAnchor={mAnchor} fontSize="12" fill="var(--muted)">
              {t.todayMarker}
            </text>
          </g>
        )}
        {m.paceFutureSegs.map((s) => (
          <path key={s.d} d={s.d} {...PACE_FUT} />
        ))}
        {m.pacePastSegs.map((s) => (
          <path key={s.d} d={s.d} {...PACE_PAST} />
        ))}
        {m.actualSegs.map((s) => {
          const area = areaPath(s.pts, bY);
          return (
            <g key={s.d}>
              {area && <path d={area} fill={`url(#${gradId})`} />}
              {s.pts.length > 1 ? (
                <path d={s.d} {...ACTUAL_LINE} />
              ) : (
                <circle cx={s.pts[0].x} cy={s.pts[0].y} r="3.5" fill="var(--chart-1)" />
              )}
            </g>
          );
        })}
        {m.labels.map((l) => (
          <g key={l.key}>
            <circle cx={l.x} cy={l.dotY} r="2.4" fill={l.color} />
            <text x={l.x + 6} y={l.y + 3.5} fill={l.color} {...END_TEXT}>
              {l.text}
            </text>
          </g>
        ))}
        {hi && (
          <g>
            <line x1={hx} y1={pT} x2={hx} y2={bY} stroke="var(--faint)" strokeDasharray="3 3" />
            {hp != null && (
              <circle cx={hx} cy={m.yFor(hp)} r="3.5" fill="var(--muted)" {...RING_DOT} />
            )}
            {hi.actual != null && (
              <circle cx={hx} cy={m.yFor(hi.actual)} r="4.5" fill="var(--chart-1)" {...RING_DOT} />
            )}
          </g>
        )}
      </svg>
      {hi && <BurnTooltip item={hi} hoverX={hx} width={width} isEmptyPool={isEmptyPool} t={t} />}
    </div>
  );
}

export default HomeBurnChart;
