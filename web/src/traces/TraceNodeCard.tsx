import { Handle, Position } from "@xyflow/react";
import { cn } from "@/lib/utils";
import { formatNumber } from "@/ui/money";
import type { TraceAny } from "./traceFormatters";

const KIND_STYLE: Record<string, string> = {
  model: "bg-brand-soft text-brand-ink",
  graph: "bg-brand-soft text-brand-ink",
  decision: "bg-warning-soft text-warning-ink",
  child: "bg-warning-soft text-warning-ink",
  write: "bg-positive-soft text-positive-ink",
};

const DECISION_STYLE: Record<string, string> = {
  matched: "bg-positive-soft text-positive-ink",
  executed: "bg-brand-soft text-brand-ink",
  skipped: "bg-raised text-faint",
  error: "bg-negative-soft text-negative-ink",
};

export function TraceNodeCard({ data = {} }: { data?: TraceAny }) {
  const { label = "", kind = "graph_node", boundary = false, executed = false } = data;
  const { hasError = false, active = false, clickable = false, ms = null, usd = 0 } = data;
  const { tokensIn = 0, tokensOut = 0, decision = "", count = 1, activeIter = 0 } = data;
  const { isStart = false, isEnd = false } = data;
  const dotCls = hasError
    ? "bg-negative"
    : kind === "write" && executed
      ? "bg-positive"
      : kind === "child"
        ? "bg-warning"
        : executed
          ? "bg-brand"
          : "bg-control";
  const surfaceCls = hasError
    ? "bg-negative-soft border-negative text-negative-ink"
    : active
      ? "bg-brand-soft border-brand text-ink ring-1 ring-brand"
      : executed
        ? "bg-surface border-brand/70 text-ink"
        : "bg-surface border-dashed border-border text-muted";
  const hs = {
    width: 7,
    height: 7,
    background: hasError ? "var(--negative)" : executed ? "var(--brand)" : "var(--control)",
    border: "1.5px solid var(--surface)",
  };
  if (boundary) {
    return (
      <div
        className={cn(
          "px-3.5 py-1.5 rounded-full border text-[11px] font-semibold num flex items-center gap-1.5",
          surfaceCls,
        )}
      >
        {!isStart && <Handle type="target" position={Position.Left} style={hs} />}
        <span className={cn("w-2 h-2 rounded-full shrink-0", dotCls)} />
        <bdi>{label}</bdi>
        {!isEnd && <Handle type="source" position={Position.Right} style={hs} />}
      </div>
    );
  }
  const hasTokens = tokensIn > 0 || tokensOut > 0;
  return (
    <div
      className={cn(
        "w-[216px] rounded-control border px-2.5 py-2 transition-colors select-none",
        surfaceCls,
        clickable ? "cursor-pointer hover:border-brand" : "cursor-default",
      )}
    >
      <Handle type="target" position={Position.Left} style={hs} />
      <div className="flex items-center justify-between gap-1.5 min-w-0">
        <div className="flex items-center gap-1.5 min-w-0">
          <span className={cn("w-2 h-2 rounded-full shrink-0", dotCls)} />
          <bdi className="text-xs font-semibold text-ink truncate leading-tight">{label}</bdi>
        </div>
        {count > 1 && (
          <span className="shrink-0 rounded-full bg-warning-soft text-warning-ink px-1.5 py-0.5 text-[10px] font-semibold num">
            {activeIter > 0 ? `${activeIter}/${count}` : `×${count}`}
          </span>
        )}
      </div>
      <div className="mt-1.5 flex flex-wrap items-center gap-1">
        <span
          className={cn(
            "rounded px-1.5 py-0.5 text-[10px] font-medium leading-none",
            KIND_STYLE[kind] || "bg-raised text-muted",
          )}
        >
          {kind}
        </span>
        {decision && (
          <span
            className={cn(
              "rounded px-1.5 py-0.5 text-[10px] font-medium leading-none",
              DECISION_STYLE[decision] || "bg-raised text-muted",
            )}
          >
            {decision}
          </span>
        )}
      </div>
      {(ms !== null || usd > 0 || hasTokens) && (
        <div
          className="mt-1.5 pt-1 border-t border-rule/70 flex flex-wrap items-center gap-x-2.5 text-[10px] text-faint num"
          dir="ltr"
        >
          {ms !== null && <span>{formatNumber(ms)}ms</span>}
          {usd > 0 && <span>${Number(usd).toFixed(4)}</span>}
          {hasTokens && (
            <span>
              {formatNumber(tokensIn)}/{formatNumber(tokensOut)}t
            </span>
          )}
        </div>
      )}
      <Handle type="source" position={Position.Right} style={hs} />
    </div>
  );
}
