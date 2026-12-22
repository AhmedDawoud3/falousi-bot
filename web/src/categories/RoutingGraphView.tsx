import {
  type Edge,
  Handle,
  type Node,
  type NodeProps,
  type NodeTypes,
  Position,
} from "@xyflow/react";
import clsx from "clsx";
import { type CSSProperties, useMemo, useState } from "react";
import { useLanguage } from "@/i18n";
import type { CategoryNode, Dict, Language, Merchant } from "@/types/domain";
import { FlowCanvas } from "@/ui/FlowCanvas";
import { connectedSubgraph, layoutLayeredDag } from "@/ui/flowLayout";
import { IconClose, IconSearch } from "@/ui/Icons";
import { egp } from "@/ui/money";
import { Badge, Button, Input, MoneyValue, Segmented } from "@/ui/ui";
import { merchantName } from "./merchantLabel";

const LAYOUT = {
  direction: "LR" as const,
  colGap: 260,
  rowGap: 92,
  nodeWidth: 215,
  nodeHeight: 72,
};
const HANDLE = "!h-1.5 !w-1.5 !border-0 !bg-control";
const EDGE_STYLE: CSSProperties = { stroke: "var(--control)", strokeWidth: 1.5 };
const LEGACY_STYLE: CSSProperties = {
  stroke: "var(--muted)",
  strokeWidth: 1.4,
  strokeDasharray: "4 3",
};
const ACTIVE_STYLE: CSSProperties = { stroke: "var(--brand)", strokeWidth: 2.2, opacity: 1 };
const SM = "!px-1.5 !py-0 !text-[10px] !leading-4";
const DIM = 0.22;

type RouteKind = "merchant" | "pattern" | "memory" | "catrule" | "category";

const TONE: Record<RouteKind, string> = {
  merchant: "border-border bg-surface",
  pattern: "border-dashed border-control bg-raised",
  memory: "border-brand/45 bg-surface",
  catrule: "border-positive/45 bg-surface",
  category: "border-border bg-surface",
};

export interface RoutingMerchant extends Merchant {
  key?: string;
  rule_mode?: string;
}

export interface RoutingCategory extends CategoryNode {
  key?: string;
  canonical?: string;
  canonical_en?: string;
}

export interface RoutingMemoryRule {
  id?: string;
  RowKey?: string;
  label?: string;
  enabled?: boolean;
  priority?: number;
  hits?: number;
  merchant_id?: string;
  raw_payee_pattern?: string;
  keyword?: string;
  min_amount_pt?: number | string | null;
  max_amount_pt?: number | string | null;
  time_window?: string;
  day_type?: string;
  account_id?: string;
  set_note?: string;
  set_merchant_id?: string;
  set_merchant_name?: string;
  set_category_id?: string;
  set_category_name?: string;
  set_kind?: string;
  [key: string]: unknown;
}

export interface RoutingCatRule {
  id?: string;
  RowKey?: string;
  name?: string;
  pattern?: string;
  match_type?: string;
  scope?: string;
  target_category_id?: string;
  target_path?: string;
  target_path_en?: string;
  min_amount_pt?: number | string | null;
  max_amount_pt?: number | string | null;
  enabled?: boolean;
  hits?: number;
  [key: string]: unknown;
}

type RoutePair = [string, string];

interface RouteNodeData extends Record<string, unknown> {
  kind: RouteKind;
  // biome-ignore lint/suspicious/noExplicitAny: heterogeneous node payload union (merchant/category/memory/catrule)
  item?: Record<string, any>;
  title?: string;
  label?: string;
  badges?: RoutePair[];
  conds?: RoutePair[];
  acts?: string[];
  range?: string;
  rule?: RoutingMemoryRule | RoutingCatRule;
  searchText: string;
}

interface RawRouteNode extends Record<string, unknown> {
  id: string;
  type: "route";
  column: number;
  data: RouteNodeData;
}

type RouteRfNode = Node<RouteNodeData, "route">;

const pick = (lang: Language, ar: string, en: string) => (lang === "ar" ? ar : en);
const norm = (v: unknown) =>
  String(v || "")
    .trim()
    .toLowerCase();
const idOf = (x?: { id?: string; key?: string } | null) => String(x?.id || x?.key || "");
const ruleId = (r: { id?: string; RowKey?: string } | null | undefined, i: number) =>
  String(r?.id || r?.RowKey || i);
const catName = (c: Partial<RoutingCategory> | undefined, lang: Language) =>
  lang === "ar"
    ? c?.name_ar || c?.name_en || c?.canonical || idOf(c)
    : c?.name_en || c?.name_ar || c?.canonical_en || c?.canonical || idOf(c);
const joinText = (...parts: unknown[]) => norm(parts.flat().filter(Boolean).join(" "));

function amtRange(lo: number | string | null | undefined, hi: number | string | null | undefined) {
  const hasLo = lo != null && lo !== "";
  const hasHi = hi != null && hi !== "";
  if (!hasLo && !hasHi) return "";
  if (hasLo && hasHi) return Number(lo) === Number(hi) ? egp(lo) : `${egp(lo)}–${egp(hi)}`;
  return hasLo ? `>=${egp(lo)}` : `<=${egp(hi ?? 0)}`;
}

function memMeta(r: RoutingMemoryRule): { conds: RoutePair[]; acts: string[] } {
  const rawConds: Array<[string, string | undefined]> = [
    ["payee", r.raw_payee_pattern],
    ["kw", r.keyword],
    ["amt", amtRange(r.min_amount_pt, r.max_amount_pt)],
    ["time", r.time_window],
    ["day", r.day_type],
    ["acct", r.account_id],
  ];
  const conds: RoutePair[] = rawConds.filter((entry): entry is RoutePair => Boolean(entry[1]));
  const m = r.set_merchant_name || r.set_merchant_id;
  const c = r.set_category_name || r.set_category_id;
  const acts = [
    r.set_note && `note:${r.set_note}`,
    m && `m:${m}`,
    c && `c:${c}`,
    r.set_kind,
  ].filter((v): v is string => Boolean(v));
  return { conds, acts };
}

function lookupMap<T extends { id?: string; key?: string }>(
  items: T[],
  keysFn: (item: T) => Array<string | undefined>,
  prefix: string,
): Map<string, string> {
  const map = new Map<string, string>();
  for (const item of items) {
    const nid = `${prefix}:${idOf(item)}`;
    for (const raw of keysFn(item)) {
      const k = norm(raw);
      if (k && !map.has(k)) map.set(k, nid);
    }
  }
  return map;
}

interface BuildContext {
  nodes: RawRouteNode[];
  edges: Edge[];
  seen: Set<string>;
  hasRule: Set<string>;
}

function pushEdge(
  ctx: BuildContext,
  src: string | undefined,
  dst: string | undefined,
  style: CSSProperties = EDGE_STYLE,
) {
  const id = `${src}->${dst}`;
  if (!src || !dst || ctx.seen.has(id)) return;
  ctx.seen.add(id);
  ctx.edges.push({ id, source: src, target: dst, type: "smoothstep", style });
}

function pushNode(ctx: BuildContext, id: string, column: number, data: RouteNodeData) {
  ctx.nodes.push({ id, type: "route", column, data });
}

function linkSource(
  ctx: BuildContext,
  rid: string,
  mNode: string | undefined,
  title: string,
  badges: RoutePair[],
  rule: RoutingMemoryRule | RoutingCatRule,
) {
  if (mNode) {
    ctx.hasRule.add(mNode);
    return pushEdge(ctx, mNode, rid);
  }
  if (!badges.length) return;
  const pid = `p:${rid}`;
  const searchText = joinText(
    title,
    badges.map(([, v]) => v),
  );
  pushNode(ctx, pid, 0, { kind: "pattern", title, badges, rule, searchText });
  pushEdge(ctx, pid, rid);
}

function buildGraph(
  merchants: RoutingMerchant[],
  memories: RoutingMemoryRule[],
  catrules: RoutingCatRule[],
  categories: RoutingCategory[],
) {
  const mKeys = (m: RoutingMerchant) => [
    idOf(m),
    m.name,
    m.name_en,
    m.name_ar,
    ...(m.aliases || []),
  ];
  const cKeys = (c: RoutingCategory) => [
    idOf(c),
    c.canonical,
    c.canonical_en,
    c.name_en,
    c.name_ar,
  ];
  const mMap = lookupMap(merchants, mKeys, "m");
  const cMap = lookupMap(categories, cKeys, "c");
  const ctx: BuildContext = { nodes: [], edges: [], seen: new Set(), hasRule: new Set() };
  const findCat = (...vals: Array<string | undefined>) =>
    vals.map((v) => cMap.get(norm(v))).find(Boolean);

  for (const m of merchants) {
    const id = idOf(m);
    if (!id) continue;
    const searchText = joinText(m.name, m.name_en, m.name_ar, m.category, m.aliases);
    pushNode(ctx, `m:${id}`, 0, { kind: "merchant", item: m, searchText });
  }
  memories.forEach((r, i) => {
    const rid = `mem:${ruleId(r, i)}`;
    const { conds, acts } = memMeta(r);
    const label = r.label || conds.map(([, v]) => v).join(" · ") || ruleId(r, i);
    const searchText = joinText(
      label,
      r.merchant_id,
      conds.map(([, v]) => v),
      acts,
    );
    pushNode(ctx, rid, 1, { kind: "memory", item: r, label, conds, acts, searchText });
    linkSource(ctx, rid, mMap.get(norm(r.merchant_id)), conds[0]?.[1] || label, conds, r);
    pushEdge(ctx, rid, findCat(r.set_category_id, r.set_category_name));
  });
  catrules.forEach((r, i) => {
    const rid = `cr:${ruleId(r, i)}`;
    const label = r.name || r.pattern || ruleId(r, i);
    const range = amtRange(r.min_amount_pt, r.max_amount_pt);
    const searchText = joinText(label, r.pattern, r.match_type, r.scope, r.target_path);
    pushNode(ctx, rid, 1, { kind: "catrule", item: r, label, range, searchText });
    const isM = r.match_type === "merchant" || r.match_type === "merchant_amount";
    const badges: RoutePair[] = [[r.match_type || "keyword", r.pattern || label]];
    if (range) badges.push(["amt", range]);
    linkSource(
      ctx,
      rid,
      isM ? mMap.get(norm(r.pattern)) : undefined,
      r.pattern || label,
      badges,
      r,
    );
    pushEdge(ctx, rid, findCat(r.target_category_id, r.target_path, r.target_path_en));
  });
  for (const c of categories) {
    const id = idOf(c);
    if (!id) continue;
    const searchText = joinText(c.name_en, c.name_ar, c.canonical, c.canonical_en);
    pushNode(ctx, `c:${id}`, 2, { kind: "category", item: c, searchText });
  }
  for (const m of merchants) {
    const mid = `m:${idOf(m)}`;
    if (m.rule_mode === "fixed" && m.category && !ctx.hasRule.has(mid)) {
      pushEdge(ctx, mid, findCat(m.category), LEGACY_STYLE);
    }
  }
  return { nodes: ctx.nodes, edges: ctx.edges };
}

function NodeContent({ data, lang, t }: { data: RouteNodeData; lang: Language; t: Dict }) {
  const { kind, item = {} } = data;
  if (kind === "pattern") {
    const chip =
      "max-w-[100px] truncate rounded border border-border bg-surface px-1.5 py-0.5 text-[10px] text-muted";
    return (
      <>
        <div className="truncate text-[11px] font-semibold">
          <bdi dir="ltr">{data.title}</bdi>
        </div>
        <div className="flex items-center gap-1 overflow-hidden">
          {(data.badges || []).slice(0, 2).map(([k, v], i) => (
            <span key={`${k}-${i}`} className={chip}>
              <bdi dir="ltr">{`${k}: ${v}`}</bdi>
            </span>
          ))}
        </div>
      </>
    );
  }
  if (kind === "merchant" || kind === "category") {
    const isM = kind === "merchant";
    const name = isM ? merchantName(item, lang) : catName(item, lang);
    const aliases = isM && Array.isArray(item.aliases) ? item.aliases.filter(Boolean).length : 0;
    return (
      <>
        <div className="flex min-w-0 items-center gap-1.5">
          <span className="min-w-0 flex-1 truncate text-[12px] font-semibold">
            <bdi>{name}</bdi>
          </span>
          {aliases > 0 && <Badge tone="neutral" className={`${SM} num`}>{`+${aliases}`}</Badge>}
          {!isM && (
            <span className="num shrink-0 rounded-full bg-raised px-1.5 py-0.5 text-[10px] text-muted">
              {Number(item.count) || 0}
            </span>
          )}
        </div>
        <div className="flex items-center justify-between gap-2 text-[11px] text-muted">
          <MoneyValue pt={Number(item.total_pt) || 0} className="font-medium text-ink" />
          {isM && <span className="num text-faint">{item.count || 0}</span>}
        </div>
      </>
    );
  }
  const isMem = kind === "memory";
  const hits = `${item.hits || 0} ${t.categoriesUi?.rulesUi?.hits || "hits"}`;
  const condStr = (data.conds || []).map(([, v]) => v).join(" · ") || "*";
  const sum = `${condStr} -> ${(data.acts || []).join(", ") || "—"}`;
  return (
    <>
      <div className="flex min-w-0 items-center gap-1.5">
        <span className="min-w-0 flex-1 truncate text-[12px] font-semibold">
          <bdi>{data.label}</bdi>
        </span>
        <Badge tone={isMem ? "brand" : "positive"} className={`${SM} num`}>
          {hits}
        </Badge>
      </div>
      {isMem ? (
        <div className="truncate text-[10px] text-muted">
          <bdi>{sum}</bdi>
        </div>
      ) : (
        <div className="flex items-center gap-1 overflow-hidden">
          <Badge tone="neutral" className={SM}>
            {item.match_type || "keyword"}
          </Badge>
          <Badge tone={item.scope === "exact" ? "positive" : "brand"} className={SM}>
            {item.scope || "exact"}
          </Badge>
        </div>
      )}
    </>
  );
}

function RouteCard({ data, selected }: NodeProps<RouteRfNode>) {
  const { lang, t } = useLanguage();
  const { kind, item } = data;
  const muted = (kind === "memory" || kind === "catrule") && item?.enabled === false;
  const shell = clsx(
    "relative flex h-[72px] w-[215px] flex-col justify-between overflow-hidden rounded-panel border px-2.5 py-1.5 text-ink",
    selected ? "border-brand ring-1 ring-brand" : TONE[kind] || TONE.merchant,
    muted && "border-dashed opacity-75",
  );
  return (
    <div dir={lang === "ar" ? "rtl" : "ltr"} className={shell}>
      {kind !== "merchant" && kind !== "pattern" && (
        <Handle type="target" position={Position.Left} className={HANDLE} />
      )}
      <NodeContent data={data} lang={lang} t={t} />
      {kind !== "category" && <Handle type="source" position={Position.Right} className={HANDLE} />}
    </div>
  );
}

const NODE_TYPES: NodeTypes = { route: RouteCard };

function detailsFor(data: RouteNodeData, lang: Language): Array<string | undefined | false> {
  const { kind, item = {} } = data;
  const kv = (pairs?: RoutePair[]) => (pairs || []).map(([k, v]) => `${k}: ${v}`).join(" · ");
  if (kind === "merchant") {
    return [item.rule_mode || "auto", item.aliases?.slice(0, 5).join(", ")];
  }
  if (kind === "memory") {
    return [kv(data.conds), Boolean(data.acts?.length) && `-> ${data.acts?.join(" · ")}`];
  }
  if (kind === "catrule") {
    return [
      `${item.match_type || "keyword"} · ${item.scope || "exact"} · "${item.pattern || ""}"`,
      data.range,
    ];
  }
  if (kind === "pattern") return [kv(data.badges)];
  return [
    lang === "ar" ? item.canonical || item.canonical_en : item.canonical_en || item.canonical,
  ];
}

function Inspector({
  node,
  lang,
  onClose,
  onSelectMerchant,
  onSelectRule,
  onSelectCategory,
}: {
  node: RouteRfNode | null;
  lang: Language;
  onClose: () => void;
  onSelectMerchant?: (m: RoutingMerchant) => void;
  onSelectRule?: (r: RoutingMemoryRule | RoutingCatRule) => void;
  onSelectCategory?: (c: RoutingCategory) => void;
}) {
  if (!node) return null;
  const { kind, item } = node.data;
  const tags: Record<RouteKind, string> = {
    merchant: pick(lang, "تاجر", "Merchant"),
    pattern: pick(lang, "نمط", "Pattern"),
    memory: pick(lang, "قاعدة ذاكرة", "Memory rule"),
    catrule: pick(lang, "قاعدة تصنيف", "Category rule"),
    category: pick(lang, "تصنيف", "Category"),
  };
  const title =
    kind === "merchant"
      ? merchantName(item, lang)
      : kind === "category"
        ? catName(item, lang)
        : node.data.label || node.data.title;
  const details = detailsFor(node.data, lang).filter((v): v is string => Boolean(v));
  const arg = kind === "pattern" ? node.data.rule : item;
  const tone = kind === "memory" ? "brand" : kind === "catrule" ? "positive" : "neutral";
  const canOpen =
    Boolean(arg) &&
    ((kind === "merchant" && Boolean(onSelectMerchant)) ||
      (kind === "category" && Boolean(onSelectCategory)) ||
      ((kind === "pattern" || kind === "memory" || kind === "catrule") && Boolean(onSelectRule)));
  const handleOpen = () => {
    if (!arg) return;
    if (kind === "merchant") onSelectMerchant?.(arg as RoutingMerchant);
    else if (kind === "category") onSelectCategory?.(arg as RoutingCategory);
    else onSelectRule?.(arg as RoutingMemoryRule | RoutingCatRule);
  };
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-border bg-surface px-3 py-2 text-xs">
      <div className="min-w-0 flex-1 space-y-0.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge tone={tone}>{tags[kind]}</Badge>
          <span className="truncate font-semibold text-ink">
            <bdi>{title}</bdi>
          </span>
        </div>
        {details.length > 0 && (
          <div className="truncate text-[11px] text-muted">
            <bdi>{details.join(" | ")}</bdi>
          </div>
        )}
      </div>
      <div className="flex shrink-0 items-center gap-1.5">
        {canOpen && (
          <Button size="xs" variant="secondary" onClick={handleOpen}>
            {pick(lang, "فتح", "Open")}
          </Button>
        )}
        <Button
          size="xs"
          variant="ghost"
          onClick={onClose}
          aria-label={pick(lang, "إغلاق", "Close")}
        >
          <IconClose className="w-3.5 h-3.5" />
        </Button>
      </div>
    </div>
  );
}

function filterGraph(
  raw: { nodes: RawRouteNode[]; edges: Edge[] },
  activeOnly: boolean,
  search: string,
): { nodes: RouteRfNode[]; edges: Edge[] } {
  const linked = new Set(raw.edges.flatMap((e) => [e.source, e.target]));
  const baseN = activeOnly ? raw.nodes.filter((n) => linked.has(n.id)) : raw.nodes;
  const baseIds = new Set(baseN.map((n) => n.id));
  const baseE = raw.edges.filter((e) => baseIds.has(e.source) && baseIds.has(e.target));
  const q = norm(search);
  const edgeLikes = baseE as Array<{ id: string; source: string; target: string }>;
  if (!q) return { nodes: layoutLayeredDag(baseN, edgeLikes, LAYOUT), edges: baseE };
  const keepN = new Set<string>();
  const keepE = new Set<string>();
  for (const n of baseN) {
    if (!n.data.searchText.includes(q)) continue;
    const sub = connectedSubgraph(n.id, edgeLikes);
    for (const id of sub.nodeIds) keepN.add(id);
    for (const id of sub.edgeIds) keepE.add(id);
  }
  const edges = baseE.filter((e) => keepE.has(e.id));
  return {
    nodes: layoutLayeredDag(
      baseN.filter((n) => keepN.has(n.id)),
      edges as Array<{ id: string; source: string; target: string }>,
      LAYOUT,
    ),
    edges,
  };
}

export interface RoutingGraphViewProps {
  merchants?: RoutingMerchant[];
  memories?: RoutingMemoryRule[];
  catrules?: RoutingCatRule[];
  categories?: RoutingCategory[];
  onSelectMerchant?: (m: RoutingMerchant) => void;
  onSelectRule?: (r: RoutingMemoryRule | RoutingCatRule) => void;
  onSelectCategory?: (c: RoutingCategory) => void;
  height?: number | string;
}

export function RoutingGraphView({
  merchants = [],
  memories = [],
  catrules = [],
  categories = [],
  onSelectMerchant,
  onSelectRule,
  onSelectCategory,
  height = 540,
}: RoutingGraphViewProps) {
  const { lang, t } = useLanguage();
  const [search, setSearch] = useState("");
  const [activeOnly, setActiveOnly] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const raw = useMemo(
    () => buildGraph(merchants, memories, catrules, categories),
    [merchants, memories, catrules, categories],
  );
  const filtered = useMemo(() => filterGraph(raw, activeOnly, search), [raw, activeOnly, search]);
  const activeNode = filtered.nodes.find((n) => n.id === selectedId) || null;
  const hi = useMemo(
    () =>
      activeNode
        ? connectedSubgraph(
            activeNode.id,
            filtered.edges as Array<{ id: string; source: string; target: string }>,
          )
        : null,
    [activeNode, filtered.edges],
  );
  const nodes = useMemo<RouteRfNode[]>(
    () =>
      filtered.nodes.map((n) => ({
        ...n,
        selected: n.id === activeNode?.id,
        style: { opacity: hi && !hi.nodeIds.has(n.id) ? DIM : 1 },
      })),
    [filtered.nodes, activeNode, hi],
  );
  const edges = useMemo<Edge[]>(
    () =>
      filtered.edges.map((e) =>
        !hi
          ? e
          : hi.edgeIds.has(e.id)
            ? { ...e, style: { ...e.style, ...ACTIVE_STYLE }, zIndex: 10 }
            : { ...e, style: { ...e.style, opacity: DIM } },
      ),
    [filtered.edges, hi],
  );
  const ph = pick(
    lang,
    "ابحث في التجار أو القواعد أو التصنيفات...",
    "Search merchants, rules, or categories...",
  );
  const pills: Array<{ value: "all" | "active"; label: string }> = [
    { value: "all", label: pick(lang, "الكل", "All") },
    { value: "active", label: pick(lang, "النشطة فقط", "Active only") },
  ];
  const toolbar = (
    <div className="flex w-full flex-wrap items-center justify-between gap-2">
      <div className="relative min-w-[200px] max-w-xs flex-1">
        <IconSearch className="pointer-events-none absolute start-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-faint" />
        <Input
          compact
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={ph}
          className="h-8 min-h-8 ps-8"
        />
      </div>
      <Segmented
        value={activeOnly ? "active" : "all"}
        onChange={(v) => setActiveOnly(v === "active")}
        items={pills}
      />
    </div>
  );
  return (
    <div className="space-y-2">
      <FlowCanvas
        nodes={nodes}
        edges={edges}
        nodeTypes={NODE_TYPES}
        height={height}
        toolbar={toolbar}
        onNodeClick={(_e, n) => setSelectedId((p) => (p === n.id ? null : n.id))}
        onPaneClick={() => setSelectedId(null)}
        emptyState={t.noData || pick(lang, "لا توجد عناصر مطابقة.", "No matching items.")}
      />
      <Inspector
        node={activeNode}
        lang={lang}
        onClose={() => setSelectedId(null)}
        onSelectMerchant={onSelectMerchant}
        onSelectRule={onSelectRule}
        onSelectCategory={onSelectCategory}
      />
    </div>
  );
}
