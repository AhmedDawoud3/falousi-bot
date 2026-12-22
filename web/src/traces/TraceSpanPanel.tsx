import { type ComponentType, Suspense } from "react";
import { useLanguage } from "@/i18n";
import { cn } from "@/lib/utils";
import { EmptyState, Panel, PanelHeader, Segmented, SkeletonRows } from "@/ui/ui";
import { SpanPayload } from "./SpanPayloadView";
import type { FlatSpanEntry, MediaRef, TraceAny } from "./traceFormatters";

export function TraceSpanPanel({
  detail,
  flatSpans,
  graphSpan,
  spanViewMode,
  setSpanViewMode,
  activeSpanEntry,
  setSelectedSpanPath,
  onOpenTrace,
  readable,
  setReadable,
  activeMediaRefs,
  activeEmail,
  TraceGraphView,
}: {
  detail: TraceAny;
  flatSpans: FlatSpanEntry[];
  graphSpan: TraceAny;
  spanViewMode: "graph" | "timeline";
  setSpanViewMode: (m: "graph" | "timeline") => void;
  activeSpanEntry: FlatSpanEntry | null;
  setSelectedSpanPath: (p: string) => void;
  onOpenTrace: (id: string) => void;
  readable: boolean;
  setReadable: (v: boolean) => void;
  activeMediaRefs: MediaRef[];
  activeEmail: Record<string, TraceAny> | null;
  // biome-ignore lint/suspicious/noExplicitAny: lazy component props
  TraceGraphView: ComponentType<any>;
}) {
  const { t } = useLanguage();
  const canShowGraph = flatSpans.length > 0;
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      <Panel className="lg:col-span-5" padding="p-3">
        <PanelHeader
          title={`${flatSpans.length} ${t.tracesUi.steps}`}
          action={
            canShowGraph && (
              <Segmented
                value={spanViewMode}
                onChange={setSpanViewMode}
                items={[
                  { value: "graph", label: t.tracesUi.graphView },
                  { value: "timeline", label: t.tracesUi.timelineView },
                ]}
              />
            )
          }
          className="px-2 mb-2"
        />
        {canShowGraph && spanViewMode === "graph" ? (
          <Suspense fallback={<SkeletonRows rows={4} />}>
            <TraceGraphView
              graphSpan={graphSpan}
              flatSpans={flatSpans}
              selectedPath={activeSpanEntry?.path || ""}
              onSelectSpanPath={setSelectedSpanPath}
              onOpenTrace={onOpenTrace}
              traceStatus={detail?.trace?.status || "ok"}
              childrenTraces={detail?.children || detail?.trace?.children || []}
            />
          </Suspense>
        ) : (
          <div className="space-y-1">
            {flatSpans.map(({ span, depth, path }) => {
              const active = path === activeSpanEntry?.path;
              return (
                <button
                  key={path}
                  type="button"
                  onClick={() => setSelectedSpanPath(path)}
                  className={cn(
                    "w-full text-start px-2.5 py-2 rounded-control border transition-colors pressable flex items-center justify-between gap-2 cursor-pointer",
                    active
                      ? "bg-raised border-border text-ink"
                      : "bg-transparent border-transparent hover:bg-raised/60 text-muted",
                  )}
                  style={{ paddingInlineStart: `${10 + depth * 14}px` }}
                >
                  <div className="min-w-0 flex items-center gap-2">
                    <span
                      className={cn(
                        "w-1.5 h-1.5 rounded-full shrink-0",
                        span.error
                          ? "bg-negative"
                          : span.kind === "write"
                            ? "bg-positive"
                            : "bg-brand",
                      )}
                    />
                    <span className="text-xs font-medium text-ink truncate" dir="ltr">
                      {span.name}
                    </span>
                  </div>
                  <span className="text-xs text-faint num shrink-0" dir="ltr">
                    {span.ms ?? 0}ms
                    {span.fields?.usd ? ` · $${Number(span.fields.usd).toFixed(4)}` : ""}
                  </span>
                </button>
              );
            })}
          </div>
        )}

        {(detail.trace.writes || []).length > 0 && (
          <div className="mt-4 pt-3 border-t border-rule px-2">
            <div className="text-xs font-medium text-faint mb-1.5">Writes</div>
            <div className="space-y-1 text-xs text-muted num" dir="ltr">
              {(detail.trace.writes as string[]).map((w, idx) => (
                <div key={idx} className="truncate">
                  {w}
                </div>
              ))}
            </div>
          </div>
        )}
      </Panel>

      <Panel className="lg:col-span-7">
        {!activeSpanEntry ? (
          <EmptyState message={t.tracesUi.pick} />
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-rule">
              <div className="min-w-0">
                <div className="text-sm font-semibold text-ink break-all" dir="ltr">
                  {activeSpanEntry.span.name}
                </div>
                <div className="text-xs text-faint num mt-0.5 flex flex-wrap gap-3" dir="ltr">
                  <span>kind: {activeSpanEntry.span.kind}</span>
                  <span>start: +{activeSpanEntry.span.start_ms ?? 0}ms</span>
                  <span>dur: {activeSpanEntry.span.ms ?? 0}ms</span>
                  {activeSpanEntry.span.error && (
                    <span className="text-negative">error: {activeSpanEntry.span.error}</span>
                  )}
                </div>
              </div>
              <Segmented
                value={readable ? "readable" : "json"}
                onChange={(v) => setReadable(v === "readable")}
                items={[
                  { value: "readable", label: t.tracesUi.readable },
                  { value: "json", label: "JSON" },
                ]}
              />
            </div>

            {activeMediaRefs.length > 0 && (
              <div className="space-y-2">
                {activeMediaRefs.map((ref) => {
                  const url = `/api/traces/${detail.trace.id}/media/${ref.media}`;
                  if (ref.type.startsWith("audio/")) {
                    return (
                      <div
                        key={ref.media}
                        className="bg-ground border border-border rounded-control p-2.5"
                      >
                        <audio controls src={url} className="w-full h-9" />
                      </div>
                    );
                  }
                  if (ref.type.startsWith("image/")) {
                    return (
                      <div
                        key={ref.media}
                        className="bg-ground border border-border rounded-control p-2"
                      >
                        <img
                          src={url}
                          alt=""
                          className="max-h-72 w-auto rounded-control object-contain"
                        />
                      </div>
                    );
                  }
                  return (
                    <a
                      key={ref.media}
                      href={url}
                      className="inline-block text-xs text-brand-ink hover:underline num"
                      dir="ltr"
                    >
                      media #{ref.media} ({ref.type || "file"}, {ref.bytes} bytes)
                    </a>
                  );
                })}
              </div>
            )}

            {readable && activeEmail && (
              <div className="rounded-control border border-border bg-ground p-3 space-y-1.5">
                <div className="text-xs font-medium text-faint">{t.tracesUi.email}</div>
                {(activeEmail.from || activeEmail.sender) && (
                  <div className="text-xs text-muted" dir="auto">
                    {activeEmail.from || activeEmail.sender}
                  </div>
                )}
                {activeEmail.subject && (
                  <div className="text-sm font-semibold text-ink" dir="auto">
                    {activeEmail.subject}
                  </div>
                )}
                <pre
                  className="text-xs text-ink whitespace-pre-wrap break-words font-sans leading-relaxed"
                  dir="auto"
                >
                  {String(activeEmail.body || activeEmail.text || activeEmail.snippet || "")}
                </pre>
              </div>
            )}

            {activeSpanEntry.span.fields && Object.keys(activeSpanEntry.span.fields).length > 0 && (
              <div className="space-y-1">
                <div className="text-xs font-medium text-muted">{t.tracesUi.fields}</div>
                <SpanPayload value={activeSpanEntry.span.fields} readable={readable} />
              </div>
            )}

            <div className="space-y-1">
              <div className="text-xs font-medium text-muted">{t.tracesUi.input}</div>
              <SpanPayload value={activeSpanEntry.span.input} readable={readable} />
            </div>

            <div className="space-y-1">
              <div className="text-xs font-medium text-muted">{t.tracesUi.output}</div>
              <SpanPayload value={activeSpanEntry.span.output} readable={readable} />
            </div>
          </div>
        )}
      </Panel>
    </div>
  );
}
