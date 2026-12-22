import {
  type Edge,
  Handle,
  type Node,
  type NodeProps,
  type NodeTypes,
  Position,
} from "@xyflow/react";
import clsx from "clsx";
import { type CSSProperties, useMemo } from "react";
import { useLanguage } from "@/i18n";
import type { CategoryNode, Dict, Language } from "@/types/domain";
import { FlowCanvas } from "@/ui/FlowCanvas";
import { layoutLayeredDag } from "@/ui/flowLayout";
import { egp } from "@/ui/money";
import { MoneyValue } from "@/ui/ui";

const LAYOUT_OPTIONS = {
  direction: "TB" as const,
  colGap: 230,
  rowGap: 125,
  nodeWidth: 210,
  nodeHeight: 88,
};

type DiffStatus = "added" | "modified" | "deleted";

interface DiffMetaEntry {
  card: string;
  badge: string;
  dot: string;
  edge: CSSProperties;
  label: [string, string, string];
}

const DIFF_META: Record<DiffStatus, DiffMetaEntry> = {
  added: {
    card: "border-positive bg-positive-soft",
    badge: "border-positive bg-surface text-positive-ink",
    dot: "bg-positive",
    edge: { stroke: "var(--positive)", strokeWidth: 1.75, strokeDasharray: "4 3" },
    label: ["diffAdded", "جديد", "Added"],
  },
  modified: {
    card: "border-warning bg-warning-soft",
    badge: "border-warning bg-surface text-warning-ink",
    dot: "bg-warning",
    edge: { stroke: "var(--warning)", strokeWidth: 1.75 },
    label: ["diffModified", "معدّل", "Modified"],
  },
  deleted: {
    card: "border-negative bg-negative-soft opacity-75 border-dashed",
    badge: "border-negative bg-surface text-negative-ink",
    dot: "bg-negative",
    edge: { stroke: "var(--negative)", strokeWidth: 1.5, strokeDasharray: "4 3", opacity: 0.7 },
    label: ["diffRemoved", "محذوف", "Removed"],
  },
};

const ADDED_KEYS = ["add", "added", "create", "created"];
const DELETED_KEYS = ["delete", "deleted", "merge", "merged", "remove", "removed"];
const MOD_KEYS = ["modified", "move", "moved", "pin", "promote", "rename", "renamed", "reparent"];
const STATUS_MAP: Record<string, DiffStatus> = Object.fromEntries([
  ...ADDED_KEYS.map((k) => [k, "added" as DiffStatus]),
  ...DELETED_KEYS.map((k) => [k, "deleted" as DiffStatus]),
  ...[...MOD_KEYS, "split", "update", "updated"].map((k) => [k, "modified" as DiffStatus]),
]);

const DEFAULT_EDGE_STYLE: CSSProperties = { stroke: "var(--control)", strokeWidth: 1.5 };
const HANDLE_CLASS = "!h-1.5 !w-1.5 !border-0 !bg-control";

export interface CategoryTreeNode extends CategoryNode {
  key?: string;
  canonical?: string;
  limit_pt?: number;
  pinned?: boolean;
  description?: string;
  depth?: number;
}

export interface CommandPreviewOp {
  op?: string;
  target_id?: string;
  name_en?: string;
  name_ar?: string;
  children?: Array<{ key: string; name_en?: string; name_ar?: string }>;
  [key: string]: unknown;
}

export interface CommandPreviewBeforeAfter {
  id: string;
  before?: string;
  after?: string;
  status?: string;
  change?: string;
  action?: string;
  op?: string;
}

export interface CommandPreviewData {
  summary?: string;
  affected_entries?: number;
  warnings?: string[];
  operations?: CommandPreviewOp[];
  before_after?: CommandPreviewBeforeAfter[];
}

interface DiffEntry {
  status: DiffStatus;
  after: string;
}

interface CategoryRfNodeData extends Record<string, unknown> {
  node: CategoryTreeNode;
  diff: DiffEntry | null;
}

type CategoryRfNode = Node<CategoryRfNodeData, "categoryNode">;

const nodeId = (node: Partial<CategoryTreeNode> | null | undefined): string =>
  String(node?.id || node?.key || "");

const syntheticNode = (
  id: string,
  nameEn: string,
  nameAr = nameEn,
  parentId = "",
): CategoryTreeNode => ({
  id,
  parent_id: parentId,
  name_en: nameEn,
  name_ar: nameAr,
  total_pt: 0,
  limit_pt: 0,
});

function LockIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      className="w-3 h-3 shrink-0 text-brand"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <rect x="5" y="11" width="14" height="10" rx="2" />
      <path d="M8 11V7a4 4 0 0 1 8 0v4" />
    </svg>
  );
}

function diffLabel(status: DiffStatus, lang: Language, t: Dict): string {
  const entry = DIFF_META[status]?.label;
  if (!entry) return "";
  return t.categoriesUi?.[entry[0]] || (lang === "ar" ? entry[1] : entry[2]);
}

function statusFromItem(item: CommandPreviewBeforeAfter): DiffStatus {
  const raw = String(item.status || item.change || item.action || item.op || "").toLowerCase();
  if (STATUS_MAP[raw]) return STATUS_MAP[raw];
  if (!item.before && item.after) return "added";
  return !item.after || item.after === "(uncategorized)" ? "deleted" : "modified";
}

function applyOpDiffs(
  ops: CommandPreviewOp[],
  diffMap: Map<string, DiffEntry>,
  synthetic: CategoryTreeNode[],
) {
  for (const op of ops) {
    if (!op?.target_id) continue;
    const status = STATUS_MAP[String(op.op || "").toLowerCase()];
    if (status) diffMap.set(op.target_id, { status, after: op.name_ar || op.name_en || "" });
    if (op.op !== "split" || !Array.isArray(op.children)) continue;
    for (const child of op.children) {
      const cid = `preview:${op.target_id}:${child.key}`;
      const nameEn = child.name_en || child.key;
      diffMap.set(cid, { status: "added", after: "" });
      synthetic.push(syntheticNode(cid, nameEn, child.name_ar || nameEn, op.target_id));
    }
  }
}

function buildDiffState(commandPreview?: CommandPreviewData | null) {
  const diffMap = new Map<string, DiffEntry>();
  const synthetic: CategoryTreeNode[] = [];
  if (!commandPreview) return { diffMap, synthetic, active: false };
  applyOpDiffs(commandPreview.operations || [], diffMap, synthetic);
  for (const item of commandPreview.before_after || []) {
    if (!item?.id) continue;
    const prev = diffMap.get(item.id);
    diffMap.set(item.id, {
      status: prev?.status || statusFromItem(item),
      after: item.after || prev?.after || "",
    });
  }
  return { diffMap, synthetic, active: diffMap.size > 0 };
}

function buildEdges(merged: CategoryTreeNode[], diffMap: Map<string, DiffEntry>): Edge[] {
  const allIds = new Set(merged.map(nodeId));
  return merged.flatMap((n) => {
    const id = nodeId(n);
    const parentId = String(n.parent_id || "");
    if (!parentId || !allIds.has(parentId) || parentId === id) return [];
    const status = diffMap.get(id)?.status;
    const style = (status ? DIFF_META[status]?.edge : undefined) || DEFAULT_EDGE_STYLE;
    return [{ id: `${parentId}->${id}`, source: parentId, target: id, type: "smoothstep", style }];
  });
}

function buildGraphData(
  tree: CategoryTreeNode[],
  commandPreview?: CommandPreviewData | null,
): { nodes: CategoryRfNode[]; edges: Edge[]; diffActive: boolean } {
  const base = Array.isArray(tree) ? tree.filter((n) => Boolean(nodeId(n))) : [];
  const { diffMap, synthetic, active } = buildDiffState(commandPreview);
  const seen = new Set(base.map(nodeId));
  const merged = [...base, ...synthetic.filter((n) => !seen.has(nodeId(n)))];
  for (const [id, info] of diffMap.entries()) {
    if (info.status === "added" && !seen.has(id) && !synthetic.some((n) => nodeId(n) === id)) {
      merged.push(syntheticNode(id, info.after || id));
    }
  }
  const edges = buildEdges(merged, diffMap);
  const rfNodes = merged.map((n) => ({
    id: nodeId(n),
    type: "categoryNode" as const,
    data: { node: n, diff: diffMap.get(nodeId(n)) || null },
  }));
  return {
    nodes: layoutLayeredDag(
      rfNodes,
      edges as Array<{ id: string; source: string; target: string }>,
      LAYOUT_OPTIONS,
    ),
    edges,
    diffActive: active,
  };
}

function barToneClass(ratio: number): string {
  if (ratio >= 1) return "bg-negative";
  return ratio >= 0.8 ? "bg-warning" : "bg-brand";
}

function nodeLabel(node: Partial<CategoryTreeNode>, lang: Language): string {
  const fallback = node.canonical || nodeId(node);
  return lang === "ar"
    ? node.name_ar || node.name_en || fallback
    : node.name_en || node.name_ar || fallback;
}

function CategoryNodeCard({ data }: NodeProps<CategoryRfNode>) {
  const { lang, t } = useLanguage();
  const node = data?.node || ({ id: "" } as CategoryTreeNode);
  const diff = data?.diff || null;
  const meta = diff ? DIFF_META[diff.status] : null;
  const used = Number(node.total_pt) || 0;
  const limit = Number(node.limit_pt) || 0;
  const ratio = limit > 0 ? used / limit : 0;
  const pct = limit > 0 ? Math.min(100, Math.round(ratio * 100)) : 0;
  return (
    <div
      dir={lang === "ar" ? "rtl" : "ltr"}
      className={clsx(
        "relative flex h-[88px] w-[210px] flex-col justify-between overflow-hidden rounded-panel border px-2.5 py-2 text-ink transition-colors",
        meta ? meta.card : "border-border bg-surface",
      )}
    >
      <Handle type="target" position={Position.Top} className={HANDLE_CLASS} />
      <div className="flex items-center gap-1.5 min-w-0">
        {node.pinned && (
          <span title={t.categoriesUi?.pinnedLabel} className="shrink-0">
            <LockIcon />
          </span>
        )}
        <span className="min-w-0 flex-1 truncate text-[13px] font-semibold leading-tight">
          <bdi>{nodeLabel(node, lang)}</bdi>
        </span>
        <span className="shrink-0 rounded-full bg-raised px-1.5 py-0.5 text-[10px] font-medium leading-none text-muted num">
          {Number(node.count) || 0}
        </span>
      </div>
      <div className="flex items-baseline justify-between gap-2 text-xs">
        <MoneyValue
          pt={used}
          showUnit={limit <= 0}
          className={clsx("font-semibold leading-none", ratio >= 1 ? "text-negative" : "text-ink")}
        />
        {limit > 0 && (
          <span className="num text-[10px] leading-none text-faint" dir="ltr">
            / {egp(limit)} ({Math.round(ratio * 100)}%)
          </span>
        )}
      </div>
      {limit > 0 && (
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-raised">
          <div
            className={clsx("h-full rounded-full", barToneClass(ratio))}
            style={{ width: `${pct}%` }}
          />
        </div>
      )}
      {meta && diff && (
        <div className="flex items-center gap-1.5 min-w-0">
          <span
            className={clsx(
              "shrink-0 rounded-full border px-1.5 py-0.5 text-[9px] font-semibold leading-none",
              meta.badge,
            )}
          >
            {diffLabel(diff.status, lang, t)}
          </span>
          {diff.after && (
            <span className="min-w-0 flex-1 truncate text-[10px] text-muted">
              <bdi>{diff.after}</bdi>
            </span>
          )}
        </div>
      )}
      <Handle type="source" position={Position.Bottom} className={HANDLE_CLASS} />
    </div>
  );
}

const NODE_TYPES: NodeTypes = { categoryNode: CategoryNodeCard };

function DiffLegend({ lang, t }: { lang: Language; t: Dict }) {
  return (
    <div className="flex flex-wrap items-center gap-3">
      {(["added", "modified", "deleted"] as const).map((status) => (
        <span key={status} className="inline-flex items-center gap-1.5">
          <span className={clsx("h-2 w-2 rounded-full", DIFF_META[status].dot)} />
          <span>{diffLabel(status, lang, t)}</span>
        </span>
      ))}
    </div>
  );
}

export interface CategoryTreeGraphProps {
  tree?: CategoryTreeNode[];
  commandPreview?: CommandPreviewData | null;
  onSelectCategory?: (node: CategoryTreeNode) => void;
  height?: number | string;
}

export function CategoryTreeGraph({
  tree = [],
  commandPreview = null,
  onSelectCategory,
  height = 520,
}: CategoryTreeGraphProps) {
  const { lang, t } = useLanguage();
  const { nodes, edges, diffActive } = useMemo(
    () => buildGraphData(tree, commandPreview),
    [tree, commandPreview],
  );
  const empty =
    t.categoriesUi?.empty || (lang === "ar" ? "لا توجد تصنيفات بعد." : "No categories yet.");
  return (
    <FlowCanvas
      nodes={nodes}
      edges={edges}
      nodeTypes={NODE_TYPES}
      height={height}
      onNodeClick={(_event, rfNode) => {
        const cat = (rfNode?.data as CategoryRfNodeData | undefined)?.node;
        if (cat) onSelectCategory?.(cat);
      }}
      emptyState={empty}
      legend={diffActive ? <DiffLegend lang={lang} t={t} /> : null}
    />
  );
}
