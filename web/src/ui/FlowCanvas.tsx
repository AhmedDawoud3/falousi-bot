import "@xyflow/react/dist/style.css";
import {
  Background,
  Controls,
  type Edge,
  type EdgeTypes,
  MiniMap,
  type Node,
  type NodeMouseHandler,
  type NodeTypes,
  ReactFlow,
} from "@xyflow/react";
import type { CSSProperties, MouseEvent, ReactNode } from "react";

const FLOW_THEME_VARS: Record<string, string> = {
  "--xy-background-color": "var(--ground)",
  "--xy-background-pattern-dots-color": "var(--control)",
  "--xy-background-pattern-lines-color": "var(--grid)",
  "--xy-edge-stroke": "var(--control)",
  "--xy-edge-stroke-selected": "var(--brand)",
  "--xy-edge-label-background-color": "var(--surface)",
  "--xy-edge-label-color": "var(--muted)",
  "--xy-node-color": "var(--ink)",
  "--xy-node-border": "1px solid var(--border)",
  "--xy-node-background-color": "var(--surface)",
  "--xy-node-border-radius": "var(--radius-panel)",
  "--xy-node-boxshadow-hover": "0 2px 8px color-mix(in oklch, var(--ink) 10%, transparent)",
  "--xy-node-boxshadow-selected": "0 0 0 1.5px var(--brand)",
  "--xy-handle-background-color": "var(--control)",
  "--xy-handle-border-color": "var(--surface)",
  "--xy-controls-button-background-color": "var(--surface)",
  "--xy-controls-button-background-color-hover": "var(--raised)",
  "--xy-controls-button-color": "var(--ink)",
  "--xy-controls-button-color-hover": "var(--brand)",
  "--xy-controls-button-border-color": "var(--border)",
  "--xy-controls-box-shadow": "none",
  "--xy-minimap-background-color": "var(--surface)",
  "--xy-minimap-mask-background-color": "color-mix(in oklch, var(--ground) 72%, transparent)",
  "--xy-minimap-mask-stroke-color": "var(--border)",
  "--xy-minimap-node-background-color": "var(--raised)",
  "--xy-minimap-node-stroke-color": "var(--border)",
  "--xy-attribution-background-color": "color-mix(in oklch, var(--surface) 78%, transparent)",
  "--xy-selection-background-color": "color-mix(in oklch, var(--brand) 10%, transparent)",
  "--xy-selection-border": "1px dashed var(--brand)",
};

const CONTROLS_STYLE: CSSProperties = {
  border: "1px solid var(--border)",
  borderRadius: "var(--radius-control)",
  overflow: "hidden",
};

const MINIMAP_STYLE: CSSProperties = {
  border: "1px solid var(--border)",
  borderRadius: "var(--radius-control)",
};

export interface FlowCanvasProps {
  nodes?: Node[];
  edges?: Edge[];
  nodeTypes?: NodeTypes;
  edgeTypes?: EdgeTypes;
  onNodeClick?: NodeMouseHandler;
  onPaneClick?: (event: MouseEvent) => void;
  height?: number | string;
  showMinimap?: boolean;
  fitView?: boolean;
  className?: string;
  toolbar?: ReactNode;
  emptyState?: ReactNode;
  legend?: ReactNode;
}

export function FlowCanvas({
  nodes = [],
  edges = [],
  nodeTypes,
  edgeTypes,
  onNodeClick,
  onPaneClick,
  height = 460,
  showMinimap = false,
  fitView = true,
  className = "",
  toolbar = null,
  emptyState = null,
  legend = null,
}: FlowCanvasProps) {
  const frameHeight = typeof height === "number" ? `${height}px` : height;

  return (
    <div className={`space-y-2 ${className}`.trim()}>
      {toolbar ? (
        <div className="flex flex-wrap items-center justify-between gap-2">{toolbar}</div>
      ) : null}

      <div
        className="w-full overflow-hidden rounded-control border border-border bg-ground"
        style={{ ...FLOW_THEME_VARS, height: frameHeight } as CSSProperties}
      >
        {nodes.length === 0 ? (
          <div className="flex h-full w-full items-center justify-center p-6 text-sm text-muted">
            {emptyState}
          </div>
        ) : (
          <div className="h-full w-full" dir="ltr">
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              edgeTypes={edgeTypes}
              onNodeClick={onNodeClick}
              onPaneClick={onPaneClick}
              fitView={fitView}
              fitViewOptions={{ padding: 0.16 }}
              nodesDraggable={false}
              nodesConnectable={false}
            >
              <Background gap={18} size={1.2} color="var(--grid)" />
              <Controls showInteractive={false} style={CONTROLS_STYLE} />
              {showMinimap ? (
                <MiniMap
                  pannable
                  zoomable
                  nodeColor="var(--control)"
                  maskColor="color-mix(in oklch, var(--ground) 72%, transparent)"
                  style={MINIMAP_STYLE}
                />
              ) : null}
            </ReactFlow>
          </div>
        )}
      </div>

      {legend ? (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
          {legend}
        </div>
      ) : null}
    </div>
  );
}
