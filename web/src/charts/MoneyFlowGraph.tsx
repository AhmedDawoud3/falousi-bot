import {
  type Edge,
  Handle,
  MarkerType,
  type Node,
  type NodeProps,
  type NodeTypes,
  Position,
} from "@xyflow/react";
import { type CSSProperties, type MouseEvent, useCallback, useMemo, useState } from "react";
import { useLanguage } from "@/i18n";
import type { Dict } from "@/types/domain";
import { FlowCanvas } from "@/ui/FlowCanvas";
import { connectedSubgraph, layoutLayeredDag } from "@/ui/flowLayout";
import { egpNumber } from "@/ui/money";
import { ModePills } from "./WidgetControls";

type ToneKey = "brand" | "positive" | "warning" | "muted";

export interface MoneyFlowDrillItem {
  type: string;
  id: string;
  name: string;
}

interface MoneyNodePayload {
  tag: string;
  name: string;
  pt: number;
  tone: ToneKey;
  badge?: string;
  drill?: MoneyFlowDrillItem;
  hi?: boolean;
  dim?: boolean;
}

interface MoneyNodeData extends MoneyNodePayload, Record<string, unknown> {
  col: number;
}

interface RawMoneyNode extends Record<string, unknown> {
  id: string;
  column: number;
  type: "money";
  flowPt: number;
  isInv?: boolean;
  spendPt?: number;
  bKey?: string;
  data: MoneyNodeData;
}

type MoneyRfNode = Node<MoneyNodeData, "money">;

interface RawMoneyEdge {
  id: string;
  source: string;
  target: string;
  pt: number;
  tone: ToneKey;
  [key: string]: unknown;
}

interface FlowAccountRow {
  id: string;
  name?: string;
  type?: string;
  archived?: boolean;
  spend_pt?: number;
  income_pt?: number;
  balance_pt?: number;
}

interface FlowCategoryRow {
  id?: string;
  key?: string;
  category?: string;
  name?: string;
  total_pt?: number;
}

export interface MoneyFlowDashboardLike {
  by_account?: FlowAccountRow[];
  by_category?: FlowCategoryRow[];
  categories?: FlowCategoryRow[];
  summary?: {
    free_pt?: number;
    fixed_pt?: number;
    goal_pt?: number;
    income_pt?: number;
    [key: string]: unknown;
  };
  money?: { investments_pt?: number | null; [key: string]: unknown };
  used_pt?: number;
  fixed_pt?: number;
  goal_pt?: number;
  income_pt?: number;
  [key: string]: unknown;
}

export interface MoneyFlowPlannerLike {
  paths?: Array<{ investments_down_pt?: number | null; [key: string]: unknown }>;
  plan?: {
    invest_pt?: number;
    free_pt?: number;
    fixed_pt?: number;
    safety_pt?: number;
    income_pt?: number;
    [key: string]: unknown;
  };
  money?: { investments_pt?: number | null; [key: string]: unknown };
  goals_left_pt?: number;
  goals?: Array<{ status?: string; [key: string]: unknown }>;
  [key: string]: unknown;
}

const NW = 195;
const NH = 72;
const LAYOUT = {
  direction: "LR" as const,
  colGap: 260,
  rowGap: 96,
  nodeWidth: NW,
  nodeHeight: NH,
};
const H: CSSProperties = {
  width: 7,
  height: 7,
  background: "var(--control)",
  border: "1px solid var(--surface)",
};
const TONE: Record<ToneKey, [string, string, string]> = {
  brand: ["border-brand", "bg-brand-soft text-brand-ink", "var(--brand)"],
  positive: ["border-positive", "bg-positive-soft text-positive-ink", "var(--positive)"],
  warning: ["border-warning", "bg-warning-soft text-warning-ink", "var(--warning)"],
  muted: ["border-border", "bg-raised text-muted", "var(--control)"],
};
const fmt = (pt = 0) => {
  const n = egpNumber(pt);
  return n.toLocaleString("en-US", { maximumFractionDigits: Number.isInteger(n) ? 0 : 2 });
};
const eW = (a: number, tot: number) =>
  tot > 0 && a > 0
    ? Math.round((1.5 + Math.min(1, egpNumber(a) / egpNumber(tot)) * 5.5) * 10) / 10
    : 1.5;
const mk = (
  id: string,
  col: number,
  flowPt: number,
  data: MoneyNodePayload,
  extra?: Partial<Pick<RawMoneyNode, "isInv" | "spendPt" | "bKey">>,
): RawMoneyNode => ({
  id,
  column: col,
  type: "money",
  flowPt: Math.max(0, flowPt || 0),
  ...extra,
  data: { col, ...data },
});

function buildNodes(
  dash: MoneyFlowDashboardLike | null | undefined,
  planner: MoneyFlowPlannerLike | null | undefined,
  rawCats: FlowCategoryRow[],
  stress: boolean,
  t: Dict,
  tr: (val?: string) => string,
) {
  const hit = (planner?.paths || []).find((p) => p?.investments_down_pt != null);
  const invDown = hit ? Number(hit.investments_down_pt) : null;
  const rows = (dash?.by_account || []).filter(
    (a) => !a.archived || a.spend_pt || a.income_pt || a.balance_pt,
  );
  const oneInv = rows.filter((a) => a.type === "investment").length === 1;
  const accs = rows.map((a) => {
    const isInv = a.type === "investment";
    const base = a.balance_pt || a.spend_pt || 0;
    const pt = stress && isInv && oneInv && invDown != null ? invDown : base;
    const incomePt = a.income_pt || 0;
    const spendPt = a.spend_pt || 0;
    const flow = incomePt > 0 ? incomePt : spendPt > 0 ? spendPt : base;
    const name = tr(a.name || a.id);
    const badge = stress && isInv ? "-20%" : "";
    const data: MoneyNodePayload = {
      tag: t.chatUi.accountTypes[a.type || ""] || t.chartsUi.accountLabel,
      name,
      pt,
      tone: stress && isInv ? "warning" : "muted",
      badge,
      drill: { type: "account", id: a.id, name },
    };
    return mk(`acc:${a.id}`, 1, flow, data, { isInv, spendPt: Math.max(0, spendPt) });
  });
  const cats = [...rawCats]
    .filter((c) => (c?.total_pt || 0) > 0)
    .sort((a, b) => (b.total_pt || 0) - (a.total_pt || 0))
    .slice(0, 6)
    .map((c, i) => {
      const id = String(c.key || c.id || c.category || c.name || i);
      const name = tr(c.name || c.category || t.uncategorized);
      const totalPt = c.total_pt || 0;
      return mk(`cat:${id}`, 3, totalPt, {
        tag: t.chartsUi.categoryLabel,
        name,
        pt: totalPt,
        tone: "muted",
        drill: { type: "category", id, name },
      });
    });
  const p = planner?.plan || {};
  const s = dash?.summary || {};
  const planInvest = p.invest_pt || 0;
  const invRaw =
    planInvest > 0
      ? planInvest
      : (planner?.money?.investments_pt ?? dash?.money?.investments_pt ?? 0);
  const invPt = stress && !(planInvest > 0) && invDown != null ? invDown : invRaw;
  const buckets: RawMoneyNode[] = [];
  const push = (k: string, label: string, pt: number, tone: ToneKey, force = false, badge = "") => {
    if (pt > 0 || force) {
      buckets.push(
        mk(
          `b:${k}`,
          2,
          pt,
          {
            tag: label,
            name: label,
            pt,
            tone,
            badge,
            drill: { type: "bucket", id: k, name: label },
          },
          { bKey: k },
        ),
      );
    }
  };
  push(
    "free",
    t.freeBudget,
    s.free_pt ?? dash?.used_pt ?? p.free_pt ?? 0,
    "brand",
    cats.length > 0,
  );
  push("fixed", t.fixedBills, s.fixed_pt ?? dash?.fixed_pt ?? p.fixed_pt ?? 0, "warning");
  push(
    "invest",
    t.plannerUi.invest,
    invPt,
    stress ? "warning" : "positive",
    accs.some((a) => a.isInv),
    stress ? "-20%" : "",
  );
  push("safety", t.plannerUi.safety, p.safety_pt ?? 0, "positive");
  push(
    "goals",
    t.chartsUi.kpis.goals,
    s.goal_pt ?? dash?.goal_pt ?? planner?.goals_left_pt ?? 0,
    "brand",
    (planner?.goals || []).some((g) => g.status === "active"),
  );
  const incPt = s.income_pt ?? dash?.income_pt ?? p.income_pt ?? 0;
  if (!(incPt > 0 || accs.length || buckets.length || cats.length)) return null;
  const inc = mk("inc:0", 0, incPt, {
    tag: t.kinds.income,
    name: t.kinds.income,
    pt: incPt,
    tone: "brand",
  });
  return { inc, accs, buckets, cats, incPt };
}

function buildEdges({
  inc,
  accs,
  buckets,
  cats,
  incPt,
}: {
  inc: RawMoneyNode;
  accs: RawMoneyNode[];
  buckets: RawMoneyNode[];
  cats: RawMoneyNode[];
  incPt: number;
}) {
  const edges: RawMoneyEdge[] = [];
  const add = (s: string, g: string, pt: number, tone: ToneKey) =>
    edges.push({ id: `${s}->${g}`, source: s, target: g, pt: Math.max(0, pt || 0), tone });
  const bm: Record<string, RawMoneyNode> = {};
  for (const b of buckets) {
    if (b.bKey) bm[b.bKey] = b;
  }
  const nonInv = accs.filter((a) => !a.isInv);
  const inv = accs.filter((a) => a.isInv);
  const main =
    [...nonInv].sort((a, b) => (b.spendPt || 0) - (a.spendPt || 0) || b.flowPt - a.flowPt)[0] ||
    accs[0];
  for (const x of accs.length ? accs : buckets) add(inc.id, x.id, x.flowPt, x.data.tone);
  if (accs.length && buckets.length) {
    if (bm.invest) for (const a of inv) add(a.id, bm.invest.id, a.flowPt, bm.invest.data.tone);
    const fSrc = nonInv.filter((a) => (a.spendPt || 0) > 0);
    if (bm.free) {
      for (const a of fSrc.length ? fSrc : main ? [main] : []) {
        add(a.id, bm.free.id, a.spendPt || a.flowPt, "brand");
      }
    }
    for (const b of buckets) {
      if (b.bKey !== "free" && !(b.bKey === "invest" && inv.length) && main) {
        add(main.id, b.id, b.flowPt, b.data.tone);
      }
    }
  }
  const cSrc = bm.free || bm.fixed || main || inc;
  for (const c of cats) add(cSrc.id, c.id, c.flowPt, c.data.tone);
  const sum = (l: RawMoneyNode[]) => l.reduce((s, x) => s + x.flowPt, 0);
  const totalPt = Math.max(incPt, sum(accs), sum(buckets), sum(cats), 1);
  return {
    laid: layoutLayeredDag([inc, ...accs, ...buckets, ...cats], edges, LAYOUT) as MoneyRfNode[],
    rawEdges: edges,
    totalPt,
  };
}

function MoneyNodeCard({ data, selected }: NodeProps<MoneyRfNode>) {
  const { t } = useLanguage();
  const [border, pill] = TONE[data.tone] || TONE.muted;
  const hi = Boolean(selected || data.hi);
  const cls = `flex flex-col justify-between rounded-panel bg-surface px-3 py-2 text-start transition-opacity ${hi && data.tone === "muted" ? "border-brand" : border} ${hi ? "border-2" : "border-[1.5px]"} ${data.dim ? "opacity-30" : ""} ${data.drill ? "cursor-pointer" : ""}`;
  return (
    <div className={cls} style={{ width: NW, height: NH }}>
      <Handle
        type="target"
        position={Position.Left}
        style={{ ...H, opacity: data.col === 0 ? 0 : 1 }}
      />
      <div className="flex min-w-0 items-center justify-between gap-1.5">
        <span
          className={`truncate rounded px-1.5 py-0.5 text-[10px] font-medium leading-none ${pill}`}
        >
          {data.tag}
        </span>
        {data.badge && (
          <span className="num shrink-0 rounded border border-warning-border bg-warning-soft px-1.5 py-0.5 text-[10px] font-semibold leading-none text-warning-ink">
            {data.badge}
          </span>
        )}
      </div>
      <div className="truncate text-[13px] font-semibold leading-tight text-ink">
        <bdi>{data.name}</bdi>
      </div>
      <div className="num truncate text-[12px] leading-none text-muted" dir="ltr">
        {fmt(data.pt)} {t.egp}
      </div>
      <Handle
        type="source"
        position={Position.Right}
        style={{ ...H, opacity: data.col === 3 ? 0 : 1 }}
      />
    </div>
  );
}

const NODE_TYPES: NodeTypes = { money: MoneyNodeCard };

function styleGraph(
  { laid, rawEdges, totalPt }: { laid: MoneyRfNode[]; rawEdges: RawMoneyEdge[]; totalPt: number },
  selectedId: string | null,
  unit: string,
): { nodes: MoneyRfNode[]; edges: Edge[] } {
  const sub = selectedId ? connectedSubgraph(selectedId, rawEdges) : null;
  const nodes: MoneyRfNode[] = laid.map((n) => ({
    ...n,
    data: {
      ...n.data,
      hi: Boolean(sub?.nodeIds.has(n.id)),
      dim: Boolean(sub && !sub.nodeIds.has(n.id)),
    },
  }));
  const edges: Edge[] = rawEdges.map((e) => {
    const hit = Boolean(sub?.edgeIds.has(e.id));
    const stroke = hit ? "var(--brand)" : (TONE[e.tone] || TONE.muted)[2];
    const pct = totalPt > 0 ? Math.round((egpNumber(e.pt) / egpNumber(totalPt)) * 100) : 0;
    const style: CSSProperties = {
      stroke,
      strokeWidth: eW(e.pt, totalPt),
      opacity: sub && !hit ? 0.18 : hit ? 0.95 : 0.68,
    };
    const labelStyle: CSSProperties = {
      fill: hit ? "var(--brand-ink)" : "var(--muted)",
      fontSize: 10,
      fontWeight: hit ? 600 : 500,
    };
    const labelBgStyle: CSSProperties = {
      fill: hit ? "var(--brand-soft)" : "var(--surface)",
      stroke: hit ? "var(--brand)" : "var(--border)",
      strokeWidth: 1,
      fillOpacity: 0.95,
    };
    return {
      id: e.id,
      source: e.source,
      target: e.target,
      animated: hit,
      label: e.pt > 0 ? `${fmt(e.pt)} ${unit} · ${pct}%` : undefined,
      markerEnd: { type: MarkerType.ArrowClosed, width: 10, height: 10, color: stroke },
      style,
      labelStyle,
      labelBgStyle,
      labelBgPadding: [6, 3] as [number, number],
      labelBgBorderRadius: 999,
    };
  });
  return { nodes, edges };
}

export interface MoneyFlowGraphProps {
  dashboard?: MoneyFlowDashboardLike | null;
  planner?: MoneyFlowPlannerLike | null;
  categories?: FlowCategoryRow[];
  scenario?: "normal" | "stress" | string;
  onScenarioChange?: (scenario: string) => void;
  onDrill?: (item: MoneyFlowDrillItem) => void;
  height?: number | string;
}

export function MoneyFlowGraph({
  dashboard,
  planner,
  categories,
  scenario = "normal",
  onScenarioChange,
  onDrill,
  height = 500,
}: MoneyFlowGraphProps) {
  const { t, tr } = useLanguage();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const stress = scenario === "stress";
  const base = useMemo(() => {
    const built = buildNodes(
      dashboard,
      planner,
      categories || dashboard?.by_category || dashboard?.categories || [],
      stress,
      t,
      tr,
    );
    return built
      ? buildEdges(built)
      : { laid: [] as MoneyRfNode[], rawEdges: [] as RawMoneyEdge[], totalPt: 0 };
  }, [dashboard, planner, categories, stress, t, tr]);
  const { nodes, edges } = useMemo(
    () => styleGraph(base, selectedId, t.egp),
    [base, selectedId, t.egp],
  );
  const onNodeClick = useCallback(
    (_e: MouseEvent, n: Node) => {
      const node = n as MoneyRfNode;
      setSelectedId(node.id);
      if (node.data?.drill) onDrill?.(node.data.drill);
    },
    [onDrill],
  );
  const onPaneClick = useCallback(() => setSelectedId(null), []);
  const toolbar = onScenarioChange ? (
    <ModePills
      value={scenario}
      onChange={onScenarioChange}
      items={[
        { value: "normal", label: t.plannerUi.normal },
        { value: "stress", label: t.plannerUi.investmentsDown },
      ]}
    />
  ) : stress ? (
    <span className="rounded border border-warning-border bg-warning-soft px-2 py-0.5 text-xs font-medium text-warning-ink">
      {t.plannerUi.investmentsDown}
    </span>
  ) : null;
  const dots: Array<[string, string]> = [
    ["bg-brand", `${t.kinds.income} / ${t.freeBudget}`],
    ["bg-positive", `${t.plannerUi.invest} / ${t.plannerUi.safety}`],
    ["bg-warning", `${t.fixedBills} / -20%`],
    ["bg-control", `${t.chartsUi.accountLabel} / ${t.chartsUi.categoryLabel}`],
  ];
  const legend = (
    <div className="flex flex-wrap items-center gap-3">
      {dots.map(([d, l]) => (
        <span key={d} className="inline-flex items-center gap-1.5">
          <span className={`h-2 w-2 rounded-full ${d}`} />
          {l}
        </span>
      ))}
    </div>
  );
  return (
    <FlowCanvas
      nodes={nodes}
      edges={edges}
      nodeTypes={NODE_TYPES}
      onNodeClick={onNodeClick}
      onPaneClick={onPaneClick}
      height={height}
      toolbar={toolbar}
      legend={legend}
      emptyState={t.noEntries}
    />
  );
}
