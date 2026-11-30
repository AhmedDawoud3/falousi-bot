import "@xyflow/react/dist/style.css";
import { Background, Controls, MarkerType, ReactFlow } from "@xyflow/react";
import { useMemo } from "react";
import { useLanguage } from "../i18n/index.jsx";

const CATEGORIZE_NODE_POSITIONS = {
  __start__: { x: 250, y: 20 },
  extract_context: { x: 230, y: 110 },
  match_rules: { x: 230, y: 205 },
  retrieve_evidence: { x: 60, y: 315 },
  decide_action: { x: 60, y: 420 },
  verify_guardrails: { x: 60, y: 525 },
  queue_review: { x: 60, y: 635 },
  commit: { x: 400, y: 525 },
  __end__: { x: 250, y: 730 },
};

const AGENT_NODE_POSITIONS = {
  __start__: { x: 220, y: 20 },
  call_model: { x: 200, y: 120 },
  execute_tools: { x: 40, y: 240 },
  finalize: { x: 350, y: 240 },
  __end__: { x: 370, y: 350 },
};

function findNodeSpanId(flatSpans, nodeId) {
  const match = (flatSpans || []).find(
    ({ span }) =>
      span.kind === "graph_node" && (span.name === `node:${nodeId}` || span.name === nodeId),
  );
  return match?.path || null;
}

export function TraceGraphView({ graphSpan, flatSpans = [], selectedPath = "", onSelectSpanPath }) {
  const { t } = useLanguage();
  const graphData = graphSpan?.fields?.graph || {};
  const execution = graphData.execution || [];
  const execSet = useMemo(() => new Set(["__start__", ...execution, "__end__"]), [execution]);

  const errorNodes = useMemo(() => {
    const out = new Set();
    for (const { span } of flatSpans) {
      if (span.kind === "graph_node" && span.error) {
        out.add(String(span.name || "").replace(/^node:/, ""));
      }
    }
    return out;
  }, [flatSpans]);

  const activeNodeId = useMemo(() => {
    const found = flatSpans.find((s) => s.path === selectedPath);
    if (found?.span?.kind === "graph_node")
      return String(found.span.name || "").replace(/^node:/, "");
    return "";
  }, [flatSpans, selectedPath]);

  const positions = useMemo(() => {
    const ids = new Set((graphData.nodes || []).map((n) => n.id));
    return ids.has("call_model") ? AGENT_NODE_POSITIONS : CATEGORIZE_NODE_POSITIONS;
  }, [graphData.nodes]);

  const nodes = useMemo(
    () =>
      (graphData.nodes || []).map((n, idx) => {
        const executed = execSet.has(n.id);
        const hasError = errorNodes.has(n.id);
        const isActive = activeNodeId === n.id;
        const pos = positions[n.id] || { x: 220 + (idx % 3) * 180, y: 120 + idx * 90 };
        const spanPath = findNodeSpanId(flatSpans, n.id);
        return {
          id: n.id,
          position: pos,
          data: { label: n.label || n.id, spanPath },
          style: {
            borderRadius: n.type === "boundary" ? 999 : 8,
            padding: "8px 14px",
            fontSize: 12,
            fontWeight: executed ? 600 : 400,
            background: hasError
              ? "var(--negative-soft)"
              : executed
                ? "var(--brand-soft)"
                : "var(--surface)",
            color: hasError
              ? "var(--negative-ink)"
              : executed
                ? "var(--brand-ink)"
                : "var(--muted)",
            border: isActive
              ? "2px solid var(--brand)"
              : hasError
                ? "1.5px solid var(--negative)"
                : executed
                  ? "1.5px solid var(--brand)"
                  : "1px dashed var(--border)",
            cursor: spanPath ? "pointer" : "default",
          },
        };
      }),
    [graphData.nodes, positions, execSet, errorNodes, activeNodeId, flatSpans],
  );

  const edges = useMemo(() => {
    const traversedPairs = new Set();
    for (let i = 1; i < execution.length; i++) {
      traversedPairs.add(`${execution[i - 1]}->${execution[i]}`);
    }
    if (execution.length) {
      traversedPairs.add(`__start__->${execution[0]}`);
      traversedPairs.add(`${execution[execution.length - 1]}->__end__`);
    }
    return (graphData.edges || []).map((e, idx) => {
      const hit = traversedPairs.has(`${e.source}->${e.target}`);
      const isRetry =
        (e.source === "verify_guardrails" && e.target === "decide_action") ||
        (e.source === "execute_tools" && e.target === "call_model");
      return {
        id: `${e.source}-${e.target}-${idx}`,
        source: e.source,
        target: e.target,
        label: e.label || undefined,
        animated: hit,
        markerEnd: {
          type: MarkerType.ArrowClosed,
          color: hit ? "var(--brand)" : "var(--faint)",
        },
        style: {
          stroke: hit ? "var(--brand)" : "var(--border)",
          strokeWidth: hit ? 2.2 : 1.2,
          strokeDasharray: e.conditional && !hit ? "4 4" : isRetry ? "5 3" : undefined,
        },
        labelStyle: { fill: "var(--muted)", fontSize: 10 },
      };
    });
  }, [graphData.edges, execution]);

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-brand inline-block" />
            <span>{t.tracesUi.graphLegendExecuted}</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full border border-dashed border-border inline-block" />
            <span>{t.tracesUi.graphLegendIdle}</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-negative inline-block" />
            <span>{t.tracesUi.graphLegendError}</span>
          </span>
        </div>
        <span className="text-[11px] text-faint">{t.tracesUi.graphClickHint}</span>
      </div>

      <div
        className="h-[460px] w-full rounded-control border border-border bg-ground overflow-hidden"
        dir="ltr"
      >
        <ReactFlow
          nodes={nodes}
          edges={edges}
          fitView
          nodesDraggable={false}
          nodesConnectable={false}
          onNodeClick={(_ev, node) => {
            if (node?.data?.spanPath) onSelectSpanPath?.(node.data.spanPath);
          }}
        >
          <Background gap={16} color="var(--grid)" />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
    </div>
  );
}
