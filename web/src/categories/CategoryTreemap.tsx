import { useMemo, useState } from "react";
import { catLabel, catPathLabel, useLanguage } from "@/i18n";
import type { CategoryNode } from "@/types/domain";
import { egp } from "@/ui/money";
import { EmptyState } from "@/ui/ui";

export const CAT_PALETTE: readonly string[] = [
  "var(--cat-1)",
  "var(--cat-2)",
  "var(--cat-3)",
  "var(--cat-4)",
  "var(--cat-5)",
  "var(--cat-6)",
  "var(--cat-7)",
  "var(--cat-8)",
];

export const CAT_OTHER_COLOR = "var(--cat-other)";

export interface TreemapNode extends CategoryNode {
  canonical?: string;
  canonical_en?: string;
  own_pt?: number;
  prev_pt?: number;
  children?: TreemapNode[];
}

interface LayoutItem extends TreemapNode {
  value: number;
  colorIdx: number;
}

interface ScaledItem extends LayoutItem {
  area: number;
}

interface LayoutRect extends ScaledItem {
  x: number;
  y: number;
  w: number;
  h: number;
}

function squarifyLayout(items: LayoutItem[], width = 100, height = 100): LayoutRect[] {
  const positive = items.filter((d) => d.value > 0).sort((a, b) => b.value - a.value);
  const total = positive.reduce((s, d) => s + d.value, 0);
  if (!total || !positive.length) return [];
  const areaScale = (width * height) / total;
  const scaled: ScaledItem[] = positive.map((d) => ({ ...d, area: d.value * areaScale }));

  const rects: LayoutRect[] = [];
  let row: ScaledItem[] = [];
  let x = 0;
  let y = 0;
  let w = width;
  let h = height;

  const worst = (cand: ScaledItem[], side: number): number => {
    if (!cand.length || side <= 0) return Infinity;
    const sum = cand.reduce((s, d) => s + d.area, 0);
    const maxA = Math.max(...cand.map((d) => d.area));
    const minA = Math.min(...cand.map((d) => d.area));
    if (minA <= 0) return Infinity;
    const s2 = side * side;
    return Math.max((s2 * maxA) / (sum * sum), (sum * sum) / (s2 * minA));
  };

  const commitRow = (curRow: ScaledItem[]) => {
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

function findNodeInHierarchy(roots: TreemapNode[] | undefined, id: string): TreemapNode | null {
  if (!id) return null;
  for (const n of roots || []) {
    if (n.id === id) return n;
    const found = findNodeInHierarchy(n.children, id);
    if (found) return found;
  }
  return null;
}

function ancestorTrail(
  roots: TreemapNode[] | undefined,
  id: string,
  trail: TreemapNode[] = [],
): TreemapNode[] {
  for (const n of roots || []) {
    const next = [...trail, n];
    if (n.id === id) return next;
    const found = ancestorTrail(n.children, id, next);
    if (found.length) return found;
  }
  return [];
}

export function rollupOtherItems<T extends TreemapNode>(
  items: T[] | undefined,
  maxItems = 9,
  otherLabel = "Other",
): { visible: Array<T | TreemapNode>; otherMembers: T[] } {
  const positive = (items || []).filter((it) => (it.total_pt || 0) > 0);
  if (positive.length <= maxItems) return { visible: positive, otherMembers: [] };
  const head = positive.slice(0, maxItems - 1);
  const tail = positive.slice(maxItems - 1);
  const totalPt = tail.reduce((s, it) => s + (it.total_pt || 0), 0);
  const count = tail.reduce((s, it) => s + (it.count || 0), 0);
  const prevPt = tail.reduce((s, it) => s + (Number(it.prev_pt) || 0), 0);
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

export interface CategoryTreemapProps {
  hierarchy?: TreemapNode[];
  anomalyMap?: Record<string, string | undefined>;
  zoomId?: string;
  onZoomChange?: (id: string) => void;
  onSelectCategory?: (node: TreemapNode) => void;
  compact?: boolean;
}

export function CategoryTreemap({
  hierarchy = [],
  anomalyMap = {},
  zoomId = "",
  onZoomChange,
  onSelectCategory,
  compact = false,
}: CategoryTreemapProps) {
  const { lang, t } = useLanguage();
  const [hovered, setHovered] = useState<LayoutRect | null>(null);
  const currentNode = useMemo(
    () => (zoomId ? findNodeInHierarchy(hierarchy, zoomId) : null),
    [hierarchy, zoomId],
  );
  const trail = useMemo(
    () => (zoomId ? ancestorTrail(hierarchy, zoomId) : []),
    [hierarchy, zoomId],
  );

  const rawItems = useMemo<TreemapNode[]>(() => {
    if (!currentNode) return hierarchy;
    const kids = (currentNode.children || []).filter((c) => (c.total_pt || 0) > 0);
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
    () =>
      squarifyLayout(
        visible.map((n, idx) => ({ ...n, value: Math.max(0, n.total_pt || 0), colorIdx: idx })),
        100,
        100,
      ),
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
            className={`px-2 py-0.5 rounded border ${!zoomId ? "bg-brand text-on-brand border-brand" : "border-border hover:text-ink"}`}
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
                  node.id === zoomId
                    ? "bg-brand text-on-brand border-brand"
                    : "border-border hover:text-ink"
                }`}
              >
                {catLabel(node, lang)}
              </button>
            </span>
          ))}
        </div>
        {hovered && (
          <div className="text-xs text-muted num" dir="ltr">
            {catPathLabel(hovered, lang)} · {egp(hovered.total_pt)} (
            {hovered.share_pct ?? hovered.parent_share_pct ?? 0}%)
          </div>
        )}
      </div>

      <div
        className={`relative w-full ${compact ? "h-56" : "h-72"} rounded-control overflow-hidden border border-border bg-ground`}
        dir="ltr"
      >
        {rects.map((r) => {
          const anom = anomalyMap[r.id];
          const color = r.isOther ? CAT_OTHER_COLOR : CAT_PALETTE[r.colorIdx % CAT_PALETTE.length];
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
              className="absolute p-2 text-start text-on-cat border border-surface/70 hover:brightness-110 transition-all overflow-hidden flex flex-col justify-between"
            >
              <div className="flex items-start justify-between gap-1 min-w-0">
                {showLabel && (
                  <span className="text-xs font-semibold leading-tight truncate">
                    {catLabel(r, lang)}
                  </span>
                )}
                {anom === "high" && (
                  <span className="w-2 h-2 rounded-full bg-negative ring-1 ring-surface shrink-0" />
                )}
              </div>
              {showSub && (
                <div className="text-xs opacity-90 num leading-tight">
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
