import { type Edge, MarkerType, type Node } from "@xyflow/react";
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { useLanguage } from "@/i18n";
import { cn } from "@/lib/utils";
import { FlowCanvas } from "@/ui/FlowCanvas";
import { layoutLayeredDag } from "@/ui/flowLayout";
import { TraceNodeCard } from "./TraceNodeCard";
import { type FlatSpanEntry, type TraceAny, traceText } from "./traceFormatters";

const NODE_TYPES = { traceNode: TraceNodeCard };
const ALL_MODE = "__all__";
const DAG_OPTS = {
  direction: "LR" as const,
  colGap: 268,
  rowGap: 112,
  nodeWidth: 216,
  nodeHeight: 78,
};

const cleanName = (name = "") => String(name || "").replace(/^node:/, "");
const extractChildId = (span: TraceAny) => {
  const f = span?.fields || {};
  return String(f.child_trace || f.child_id || (span?.kind === "child" ? f.trace_id || "" : ""));
};

function spanMetrics(entries: FlatSpanEntry[]) {
  let [ms, usd, tokensIn, tokensOut, hasError, decision] = [0, 0, 0, 0, false, ""];
  for (const { span } of entries) {
    const f = span?.fields || {};
    ms += Number(span?.ms) || 0;
    usd += Number(f.usd) || 0;
    tokensIn += Number(f.tokens_in ?? f.input_tokens) || 0;
    tokensOut += Number(f.tokens_out ?? f.output_tokens) || 0;
    if (span?.error) hasError = true;
    decision =
      decision || f.decision || (f.matched ? "matched" : "") || (f.skipped ? "skipped" : "");
  }
  const finalDecision = hasError ? "error" : decision || (entries.length ? "executed" : "");
  return { ms, usd, tokensIn, tokensOut, hasError, decision: finalDecision };
}

function makeEdge(
  source: string,
  target: string,
  hit: boolean,
  idx: number,
  label?: string,
  dashed = false,
): Edge {
  return {
    id: `${source}-${target}-${idx}`,
    source,
    target,
    label: label || undefined,
    animated: hit,
    markerEnd: { type: MarkerType.ArrowClosed, color: hit ? "var(--brand)" : "var(--faint)" },
    style: {
      stroke: hit ? "var(--brand)" : "var(--border)",
      strokeWidth: hit ? 2 : 1.2,
      strokeDasharray: dashed ? "4 4" : undefined,
    },
    labelStyle: { fill: "var(--muted)", fontSize: 10 },
  };
}

function collectEmbeddedGraphs(flatSpans: FlatSpanEntry[]) {
  return flatSpans.filter(
    ({ span }) => Array.isArray(span?.fields?.graph?.nodes) && span.fields.graph.nodes.length > 0,
  );
}

function nodeCard(
  id: string,
  overrides: Record<string, TraceAny>,
  entries: FlatSpanEntry[],
  selectedPath: string,
) {
  const spanPaths = entries.map((e) => e.path);
  const activeIdx = spanPaths.indexOf(selectedPath);
  const m = spanMetrics(entries);
  const data = {
    executed: true,
    hasError: m.hasError,
    active: activeIdx >= 0,
    clickable: spanPaths.length > 0,
    spanPaths,
    activeIter: activeIdx >= 0 ? activeIdx + 1 : 0,
    count: spanPaths.length,
    ms: entries.length ? m.ms : null,
    usd: m.usd,
    tokensIn: m.tokensIn,
    tokensOut: m.tokensOut,
    decision: m.decision,
    ...overrides,
  };
  return { id, type: "traceNode", data };
}

function buildEmbeddedGraph(
  graphEntry: { span: TraceAny; path: string },
  flatSpans: FlatSpanEntry[],
  traceStatus: string,
  selectedPath: string,
) {
  const graphSpan = graphEntry?.span || {};
  const graphData = graphSpan.fields?.graph || {};
  const execution: string[] = graphData.execution || [];
  const prefix = graphEntry?.path ? `${graphEntry.path}.` : "";
  const scoped = prefix
    ? flatSpans.filter((s) => s.path.startsWith(prefix) && s.span?.kind === "graph_node")
    : [];
  const candidates = scoped.length
    ? scoped
    : flatSpans.filter((s) => s.span?.kind === "graph_node");
  const spansByNode = new Map<string, FlatSpanEntry[]>();
  for (const entry of candidates) {
    const nid = cleanName(entry.span.name);
    if (!spansByNode.has(nid)) spansByNode.set(nid, []);
    spansByNode.get(nid)?.push(entry);
  }
  const hasNodeError = [...spansByNode.values()].some((list) => list.some((e) => e.span?.error));
  const endExecuted =
    execution.length > 0 &&
    !graphSpan.error &&
    !hasNodeError &&
    graphData.status !== "error" &&
    traceStatus !== "error";
  const execSet = new Set(["__start__", ...execution, ...(endExecuted ? ["__end__"] : [])]);
  const rawNodes = ((graphData.nodes || []) as TraceAny[]).map((n) => {
    const matches = spansByNode.get(n.id) || [];
    const executed = execSet.has(n.id);
    const boundary = n.type === "boundary";
    const m = spanMetrics(matches);
    return nodeCard(
      n.id,
      {
        label: n.label || n.id,
        kind: boundary ? "boundary" : "graph_node",
        boundary,
        isStart: n.id === "__start__",
        isEnd: n.id === "__end__",
        executed,
        decision: boundary ? "" : executed ? m.decision : "skipped",
      },
      matches,
      selectedPath,
    );
  });
  const traversed = new Set<string>();
  for (let i = 1; i < execution.length; i += 1)
    traversed.add(`${execution[i - 1]}->${execution[i]}`);
  if (execution.length) {
    traversed.add(`__start__->${execution[0]}`);
    if (endExecuted) traversed.add(`${execution[execution.length - 1]}->__end__`);
  }
  const rawEdges = ((graphData.edges || []) as TraceAny[]).map((e, idx) => {
    const hit = traversed.has(`${e.source}->${e.target}`);
    const retry =
      (e.source === "verify_guardrails" && e.target === "decide_action") ||
      (e.source === "execute_tools" && e.target === "call_model");
    return makeEdge(e.source, e.target, hit, idx, e.label, (e.conditional && !hit) || retry);
  });
  return { nodes: layoutLayeredDag(rawNodes, rawEdges, DAG_OPTS) as Node[], edges: rawEdges };
}

function groupChildren(children: FlatSpanEntry[]) {
  const groups: Array<{ id: string; entries: FlatSpanEntry[] }> = [];
  const byKey = new Map<string, { id: string; entries: FlatSpanEntry[] }>();
  for (const item of children) {
    const key = `${item.span.kind}:${cleanName(item.span.name)}`;
    const existing = byKey.get(key);
    if (existing) existing.entries.push(item);
    else {
      const group = { id: `g-${item.path}`, entries: [item] };
      byKey.set(key, group);
      groups.push(group);
    }
  }
  return groups;
}

function buildUniversalDag(
  flatSpans: FlatSpanEntry[],
  childrenTraces: TraceAny[],
  selectedPath: string,
) {
  const byParent = new Map<string, FlatSpanEntry[]>();
  for (const entry of flatSpans) {
    const parts = entry.path.split(".");
    const parent = parts.length > 1 ? parts.slice(0, -1).join(".") : "";
    if (!byParent.has(parent)) byParent.set(parent, []);
    byParent.get(parent)?.push(entry);
  }
  const rawNodes: ReturnType<typeof nodeCard>[] = [];
  const rawEdges: Edge[] = [];
  const seenChildIds = new Set<string>();
  let edgeIdx = 0;
  const visit = (parentPath: string, anchorId: string | null): string | null => {
    let prevId = anchorId;
    for (const g of groupChildren(byParent.get(parentPath) || [])) {
      const head = g.entries[0].span;
      const childTraceId = extractChildId(head);
      if (childTraceId) seenChildIds.add(childTraceId);
      const node = nodeCard(
        g.id,
        { label: cleanName(head.name) || head.kind, kind: head.kind || "graph_node", childTraceId },
        g.entries,
        selectedPath,
      );
      rawNodes.push(node);
      if (prevId) rawEdges.push(makeEdge(prevId, g.id, !node.data.hasError, edgeIdx++, ""));
      prevId = (byParent.get(g.entries[0].path) || []).length
        ? visit(g.entries[0].path, g.id)
        : g.id;
    }
    return prevId;
  };
  const tail = visit("", null);
  for (const child of childrenTraces || []) {
    const id = typeof child === "string" ? child : child?.id;
    if (!id || seenChildIds.has(id)) continue;
    const nodeId = `child-${id}`;
    rawNodes.push(
      nodeCard(
        nodeId,
        {
          label: typeof child === "string" ? id.slice(-8) : child.name || id.slice(-8),
          kind: "child",
          hasError: child?.status === "error",
          clickable: true,
          childTraceId: id,
          ms: typeof child?.ms === "number" ? child.ms : null,
          decision: child?.status === "error" ? "error" : "executed",
        },
        [],
        selectedPath,
      ),
    );
    if (tail) rawEdges.push(makeEdge(tail, nodeId, true, edgeIdx++, "", true));
  }
  return { nodes: layoutLayeredDag(rawNodes, rawEdges, DAG_OPTS) as Node[], edges: rawEdges };
}

function ModePill({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "px-2.5 py-1 rounded-control border transition-colors cursor-pointer",
        active
          ? "bg-brand-soft border-brand text-brand-ink font-medium"
          : "bg-surface border-border text-muted hover:text-ink",
      )}
    >
      {children}
    </button>
  );
}

export function TraceGraphView({
  graphSpan,
  flatSpans = [],
  selectedPath = "",
  onSelectSpanPath,
  onOpenTrace,
  traceStatus = "ok",
  childrenTraces = [],
  hideModeSelector = false,
  height = 460,
}: {
  graphSpan?: TraceAny;
  flatSpans?: FlatSpanEntry[];
  selectedPath?: string;
  onSelectSpanPath?: (p: string) => void;
  onOpenTrace?: (id: string) => void;
  traceStatus?: string;
  childrenTraces?: TraceAny[];
  hideModeSelector?: boolean;
  height?: number;
}) {
  const { t, lang } = useLanguage();
  const txt = traceText(lang);
  const embeddedGraphs = useMemo(() => collectEmbeddedGraphs(flatSpans), [flatSpans]);
  const [mode, setMode] = useState(graphSpan && hideModeSelector ? "fixed" : ALL_MODE);

  useEffect(() => {
    if (hideModeSelector && graphSpan) setMode("fixed");
    else if (mode !== ALL_MODE && !embeddedGraphs.some((g) => g.path === mode)) setMode(ALL_MODE);
  }, [hideModeSelector, graphSpan, embeddedGraphs, mode]);

  const { nodes, edges } = useMemo(() => {
    if (mode === "fixed" && graphSpan) {
      return buildEmbeddedGraph(
        { span: graphSpan, path: "" },
        flatSpans,
        traceStatus,
        selectedPath,
      );
    }
    const target = embeddedGraphs.find((g) => g.path === mode);
    if (target) return buildEmbeddedGraph(target, flatSpans, traceStatus, selectedPath);
    return buildUniversalDag(flatSpans, childrenTraces, selectedPath);
  }, [mode, graphSpan, embeddedGraphs, flatSpans, traceStatus, childrenTraces, selectedPath]);

  const activePaths = (nodes.find((n) => n.data?.active)?.data?.spanPaths as string[]) || [];
  const handleNodeClick = (_ev: unknown, node: Node) => {
    const data = node?.data as TraceAny;
    if (data?.childTraceId && onOpenTrace) return onOpenTrace(data.childTraceId);
    const paths: string[] = data?.spanPaths || [];
    if (paths.length && onSelectSpanPath) {
      onSelectSpanPath(paths[(paths.indexOf(selectedPath) + 1) % paths.length]);
    }
  };

  const toolbar = !hideModeSelector && embeddedGraphs.length > 0 && (
    <div className="flex flex-wrap items-center gap-1.5 text-xs">
      <ModePill active={mode === ALL_MODE} onClick={() => setMode(ALL_MODE)}>
        {txt.allSpanFlow}
      </ModePill>
      {embeddedGraphs.map((g, idx) => (
        <ModePill key={g.path} active={mode === g.path} onClick={() => setMode(g.path)}>
          <bdi>{g.span.name}</bdi>
          {embeddedGraphs.length > 1 ? ` #${idx + 1}` : ""}
        </ModePill>
      ))}
    </div>
  );

  const legend = (
    <>
      <div className="flex flex-wrap items-center gap-3">
        {[
          ["bg-brand", t.tracesUi.graphLegendExecuted],
          ["border border-dashed border-border", t.tracesUi.graphLegendIdle],
          ["bg-negative", t.tracesUi.graphLegendError],
        ].map(([cls, label]) => (
          <span key={label} className="inline-flex items-center gap-1.5">
            <span className={cn("w-2.5 h-2.5 rounded-full inline-block", cls)} />
            <span>{label}</span>
          </span>
        ))}
      </div>
      {activePaths.length > 1 ? (
        <div className="flex items-center gap-1.5 num" dir="ltr">
          <span className="text-xs text-faint">{txt.iteration}:</span>
          {activePaths.map((p, idx) => (
            <button
              key={p}
              type="button"
              onClick={() => onSelectSpanPath?.(p)}
              className={cn(
                "px-1.5 py-0.5 rounded border text-xs cursor-pointer",
                p === selectedPath
                  ? "bg-brand-soft border-brand text-brand-ink font-semibold"
                  : "bg-surface border-border text-muted hover:text-ink",
              )}
            >
              {idx + 1}/{activePaths.length}
            </button>
          ))}
        </div>
      ) : (
        <span className="text-xs text-faint">{t.tracesUi.graphClickHint}</span>
      )}
    </>
  );

  return (
    <FlowCanvas
      nodes={nodes}
      edges={edges}
      nodeTypes={NODE_TYPES}
      onNodeClick={handleNodeClick}
      height={height}
      showMinimap={nodes.length > 8}
      toolbar={toolbar}
      legend={legend}
      emptyState={t.tracesUi.none}
    />
  );
}
