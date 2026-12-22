import { type ComponentType, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/api/api";
import { useLanguage } from "@/i18n";
import { Badge, Button, EmptyState, ErrorBlock, Panel, PanelHeader, SkeletonRows } from "@/ui/ui";
import { flattenSpans, type TraceAny, traceText } from "./traceFormatters";

const DIFF_FIELDS = ["note", "merchant", "category", "kind", "memory_source", "category_reason"];

function formatField(val: TraceAny): string {
  if (val === null || val === undefined || val === "") return "—";
  return typeof val === "object" ? JSON.stringify(val) : String(val);
}

function toGraphSpan(name: string, raw: TraceAny) {
  if (!raw || typeof raw !== "object") return null;
  if (Array.isArray(raw.fields?.graph?.nodes)) return raw;
  return Array.isArray(raw.nodes)
    ? { name, kind: "graph", fields: { graph: raw }, children: raw.children || [] }
    : null;
}

function DiffTable({
  before,
  after,
  txt,
}: {
  before: TraceAny;
  after: TraceAny;
  txt: ReturnType<typeof traceText>;
}) {
  const rows = DIFF_FIELDS.map((field) => {
    const [prev, next] = [formatField(before?.[field]), formatField(after?.[field])];
    return { field, prev, next, changed: prev !== next };
  });
  const anyChanged = rows.some((r) => r.changed);
  return (
    <>
      <div className="overflow-x-auto rounded-control border border-border">
        <table className="w-full text-xs">
          <thead className="bg-ground text-muted border-b border-rule">
            <tr>
              {[txt.replayField, txt.replayBefore, txt.replayAfter].map((h) => (
                <th key={h} className="px-3 py-2 text-start font-medium">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {rows.map(({ field, prev, next, changed }) => (
              <tr key={field} className={changed ? "bg-brand-soft/35" : ""}>
                <td className="px-3 py-2 font-medium text-muted num whitespace-nowrap" dir="ltr">
                  {field} {changed && <Badge tone="brand">{txt.replayChanged}</Badge>}
                </td>
                <td className="px-3 py-2 text-muted break-words" dir="auto">
                  {prev}
                </td>
                <td
                  className={
                    changed
                      ? "px-3 py-2 text-ink font-medium break-words"
                      : "px-3 py-2 text-muted break-words"
                  }
                  dir="auto"
                >
                  {next}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!anyChanged && <div className="text-xs text-faint">{txt.replayUnchanged}</div>}
    </>
  );
}

export function TraceReplayPanel({
  traceId,
  replay: providedReplay = null,
  loading: externalLoading = false,
  error: externalError = "",
  onRunReplay,
  onClose,
  TraceGraphView,
  autoRun = false,
}: {
  traceId: string;
  replay?: TraceAny;
  loading?: boolean;
  error?: string;
  onRunReplay?: () => void;
  onClose?: () => void;
  // biome-ignore lint/suspicious/noExplicitAny: lazy component props
  TraceGraphView?: ComponentType<any>;
  autoRun?: boolean;
}) {
  const { t, lang } = useLanguage();
  const txt = traceText(lang);
  const [localReplay, setLocalReplay] = useState<TraceAny>(null);
  const [localLoading, setLocalLoading] = useState(false);
  const [localError, setLocalError] = useState("");
  const [activeGraph, setActiveGraph] = useState("");

  const replay = providedReplay ?? localReplay;
  const loading = externalLoading || localLoading;
  const error = externalError || localError;

  const runReplay = useCallback(async () => {
    if (!traceId) return;
    setLocalLoading(true);
    setLocalError("");
    try {
      const res = await api(`traces/${traceId}/replay`, { method: "POST" });
      setLocalReplay(res);
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : t.loadFailed);
    } finally {
      setLocalLoading(false);
    }
  }, [traceId, t.loadFailed]);

  useEffect(() => {
    if (autoRun && !providedReplay && traceId) void runReplay();
  }, [autoRun, providedReplay, traceId, runReplay]);

  const availableGraphs = useMemo(() => {
    const mem = toGraphSpan("memory_graph", replay?.memory_graph || replay?.graphs?.memory_graph);
    const cat = toGraphSpan(
      "categorize_graph",
      replay?.categorize_graph || replay?.graphs?.categorize_graph,
    );
    return [
      ...(mem ? [{ id: "memory_graph", label: "memory_graph", span: mem }] : []),
      ...(cat ? [{ id: "categorize_graph", label: "categorize_graph", span: cat }] : []),
    ];
  }, [replay]);

  const effectiveGraph = availableGraphs.some((g) => g.id === activeGraph)
    ? activeGraph
    : availableGraphs[0]?.id || "";

  const before = replay?.before && typeof replay.before === "object" ? replay.before : null;
  const after = replay?.after && typeof replay.after === "object" ? replay.after : null;
  const isEmpty = Boolean(replay && (replay.empty || replay.skipped || (!before && !after)));
  const selectedGraph = availableGraphs.find((g) => g.id === effectiveGraph) || null;
  const triggerReplay = onRunReplay || (() => void runReplay());

  const isNoTx = error === "no transaction linked";

  return (
    <Panel>
      <PanelHeader
        title={txt.replayTitle}
        action={
          <div className="flex items-center gap-2">
            {!loading && traceId && (
              <Button size="xs" variant="secondary" onClick={triggerReplay}>
                {txt.replayRetry}
              </Button>
            )}
            {onClose && (
              <Button size="xs" variant="ghost" onClick={onClose}>
                {t.close}
              </Button>
            )}
          </div>
        }
      />

      {loading ? (
        <SkeletonRows rows={4} />
      ) : isNoTx ? (
        <EmptyState message={txt.replayEmpty} />
      ) : error ? (
        <ErrorBlock message={error} onRetry={triggerReplay} />
      ) : !replay || isEmpty ? (
        <EmptyState message={txt.replayEmpty} />
      ) : (
        <div className="space-y-4">
          <DiffTable before={before} after={after} txt={txt} />
          {availableGraphs.length > 0 && TraceGraphView && (
            <div className="space-y-2 pt-2 border-t border-rule">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-medium text-muted">{txt.replayGraphs}</span>
                <div className="flex flex-wrap items-center gap-1.5">
                  {availableGraphs.map((g) => (
                    <Button
                      key={g.id}
                      size="xs"
                      variant={effectiveGraph === g.id ? "primary" : "secondary"}
                      onClick={() => setActiveGraph(g.id)}
                    >
                      {g.label}
                    </Button>
                  ))}
                </div>
              </div>
              {selectedGraph && (
                <Suspense fallback={<SkeletonRows rows={4} />}>
                  <TraceGraphView
                    graphSpan={selectedGraph.span}
                    flatSpans={flattenSpans(selectedGraph.span)}
                    traceStatus="ok"
                    hideModeSelector
                    height={360}
                  />
                </Suspense>
              )}
            </div>
          )}
        </div>
      )}
    </Panel>
  );
}
