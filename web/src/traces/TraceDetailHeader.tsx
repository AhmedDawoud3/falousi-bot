import type { FormEvent } from "react";
import { useLanguage } from "@/i18n";
import type { Dict } from "@/types/domain";
import { formatNumber } from "@/ui/money";
import { Badge, Button, ErrorBlock, Field, Input, Panel, SkeletonRows } from "@/ui/ui";
import {
  flagTone,
  formatUtc,
  normalizeCorrection,
  sourceLabel,
  sourceTone,
  statusTone,
  type TraceAny,
  traceText,
} from "./traceFormatters";

function chipMeta(item: TraceAny) {
  if (typeof item === "string") return { id: item, label: item, source: "", status: "" };
  const id: string = item?.id || "";
  return {
    id,
    label: String(item?.name || item?.label || id),
    source: String(item?.source || ""),
    status: String(item?.status || ""),
  };
}

function TraceLineage({
  detail,
  onOpenTrace,
  lang,
}: {
  detail: TraceAny;
  onOpenTrace: (id: string) => void;
  lang: string;
}) {
  const txt = traceText(lang);
  const parentId =
    detail.trace?.parent || detail.parent_summary?.id || detail.trace?.parent_summary?.id || "";
  const parentSummary = detail.parent_summary || detail.trace?.parent_summary;
  const parentMeta = parentSummary
    ? chipMeta({ id: parentId, ...parentSummary })
    : chipMeta(parentId);
  const children = ((detail.children || detail.trace?.children || []) as TraceAny[])
    .map(chipMeta)
    .filter((c) => c.id);

  if (!parentMeta.id && children.length === 0) return null;
  return (
    <div className="mt-3 pt-3 border-t border-rule flex flex-wrap items-center gap-2 text-xs">
      {parentMeta.id && (
        <div className="inline-flex items-center gap-1.5 flex-wrap">
          <span className="text-faint">{txt.parentTrace}:</span>
          <button
            type="button"
            onClick={() => onOpenTrace(parentMeta.id)}
            className="inline-flex items-center gap-1.5 rounded-control border border-border bg-ground hover:bg-raised px-2 py-1 text-ink transition-colors cursor-pointer"
          >
            {parentMeta.source && (
              <Badge tone={sourceTone(parentMeta.source)}>
                {sourceLabel(parentMeta.source, lang)}
              </Badge>
            )}
            <bdi className="font-medium truncate max-w-[180px]">{parentMeta.label}</bdi>
            <span className="text-faint num" dir="ltr">
              {parentMeta.id.slice(-8)}
            </span>
          </button>
        </div>
      )}
      {children.length > 0 && (
        <div className="inline-flex items-center gap-1.5 flex-wrap">
          <span className="text-faint">{txt.childTraces}:</span>
          {children.map((child) => (
            <button
              key={child.id}
              type="button"
              onClick={() => onOpenTrace(child.id)}
              className="inline-flex items-center gap-1.5 rounded-control border border-border bg-ground hover:bg-raised px-2 py-1 text-ink transition-colors cursor-pointer"
            >
              {child.source && (
                <Badge tone={sourceTone(child.source)}>{sourceLabel(child.source, lang)}</Badge>
              )}
              {child.status === "error" && (
                <span className="w-1.5 h-1.5 rounded-full bg-negative" />
              )}
              <bdi className="font-medium truncate max-w-[160px]">{child.label}</bdi>
              <span className="text-faint num" dir="ltr">
                {child.id.slice(-8)}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function TraceCorrections({
  corrections,
  onOpenTrace,
  t,
}: {
  corrections: TraceAny[];
  onOpenTrace: (id: string) => void;
  t: Dict;
}) {
  if (!corrections || corrections.length === 0) return null;
  return (
    <div className="mt-4 pt-3 border-t border-rule space-y-2">
      <div className="text-xs font-medium text-muted">{t.tracesUi.corrections}</div>
      <div className="space-y-1.5">
        {corrections.map((raw, idx) => {
          const c = normalizeCorrection(raw);
          const label =
            c.action === "delete"
              ? t.tracesUi.removed
              : c.action === "undo_run"
                ? t.tracesUi.runUndone
                : t.tracesUi.edited;
          return (
            <div
              key={`${c.by || "c"}-${c.row || idx}-${idx}`}
              className="text-xs bg-ground rounded-control px-3 py-2 flex flex-wrap items-center justify-between gap-2"
            >
              <div className="flex flex-wrap items-center gap-2 min-w-0">
                <Badge tone={c.action === "delete" ? "negative" : "brand"}>{label}</Badge>
                {c.row && (
                  <bdi className="text-muted num truncate max-w-[200px]" dir="ltr">
                    {c.row}
                  </bdi>
                )}
                {c.detail && (
                  <span className="text-ink truncate max-w-[320px]" dir="auto">
                    {c.detail}
                  </span>
                )}
              </div>
              {c.by && (
                <button
                  type="button"
                  onClick={() => onOpenTrace(c.by)}
                  className="text-brand-ink hover:underline num shrink-0 cursor-pointer"
                  dir="ltr"
                >
                  {t.tracesUi.byTrace}: {c.by}
                </button>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function TraceDetailHeader({
  selectedId,
  setSelectedId,
  setDetail,
  confirmDelete,
  setConfirmDelete,
  detail,
  detailLoading,
  detailError,
  openDetail,
  onOpenTrace,
  onReplay,
  replaying = false,
  flagOpen,
  setFlagOpen,
  busyAction,
  handleClearFlag,
  openSaveEval,
  handleDeleteTrace,
  flagNote,
  setFlagNote,
  handleFlagSubmit,
}: {
  selectedId: string;
  setSelectedId: (id: string) => void;
  setDetail: (d: TraceAny) => void;
  confirmDelete: boolean;
  setConfirmDelete: (v: boolean) => void;
  detail: TraceAny;
  detailLoading: boolean;
  detailError: string;
  openDetail: (id: string) => void;
  onOpenTrace?: (id: string) => void;
  onReplay?: () => void;
  replaying?: boolean;
  flagOpen: boolean;
  setFlagOpen: (v: boolean | ((p: boolean) => boolean)) => void;
  busyAction: string;
  handleClearFlag: () => void;
  openSaveEval: () => void;
  handleDeleteTrace: () => void;
  flagNote: string;
  setFlagNote: (v: string) => void;
  handleFlagSubmit: (e: FormEvent) => void;
}) {
  const { t, lang } = useLanguage();
  const txt = traceText(lang);
  const jumpToTrace = onOpenTrace || openDetail;

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button
          size="sm"
          variant="secondary"
          onClick={() => {
            setSelectedId("");
            setDetail(null);
            setConfirmDelete(false);
          }}
        >
          {t.tracesUi.back}
        </Button>

        {detail?.trace && (
          <div className="flex flex-wrap items-center gap-2">
            {onReplay && detail.trace.status !== "outsider" && (
              <Button size="sm" variant="secondary" disabled={replaying} onClick={onReplay}>
                {replaying ? txt.replaying : txt.replayBtn}
              </Button>
            )}
            <Button size="sm" variant="secondary" onClick={() => setFlagOpen((v) => !v)}>
              {t.tracesUi.flagIt}
            </Button>
            {(detail.trace.flags || []).length > 0 && (
              <Button
                size="sm"
                variant="secondary"
                disabled={busyAction === "clearFlag"}
                onClick={handleClearFlag}
              >
                {t.tracesUi.clearFlag}
              </Button>
            )}
            <Button size="sm" variant="secondary" onClick={openSaveEval}>
              {t.tracesUi.saveCase}
            </Button>
            <Button
              size="sm"
              variant={confirmDelete ? "danger" : "ghost"}
              disabled={busyAction === "delete"}
              onClick={handleDeleteTrace}
            >
              {confirmDelete ? t.confirmDelete : t.delete}
            </Button>
          </div>
        )}
      </div>

      {detailLoading ? (
        <Panel>
          <SkeletonRows rows={5} />
        </Panel>
      ) : detailError ? (
        <ErrorBlock message={detailError} onRetry={() => openDetail(selectedId)} />
      ) : detail?.trace ? (
        <>
          {flagOpen && (
            <Panel>
              <form onSubmit={handleFlagSubmit} className="flex flex-wrap items-end gap-3">
                <Field label={t.tracesUi.flagIt} className="flex-1 min-w-[240px]">
                  <Input
                    value={flagNote}
                    onChange={(e) => setFlagNote(e.target.value)}
                    placeholder={t.tracesUi.notePlaceholder}
                  />
                </Field>
                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => setFlagOpen(false)}
                  >
                    {t.cancel}
                  </Button>
                  <Button
                    type="submit"
                    size="sm"
                    variant="primary"
                    disabled={busyAction === "flag"}
                  >
                    {t.save}
                  </Button>
                </div>
              </form>
            </Panel>
          )}

          <Panel>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1.5 min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={sourceTone(detail.trace.source)}>
                    {sourceLabel(detail.trace.source, lang)}
                  </Badge>
                  <Badge tone={statusTone(detail.trace.status)}>
                    {t.tracesUi.status[detail.trace.status] || detail.trace.status}
                  </Badge>
                  {((detail.trace.flags || []) as string[]).map((f) => (
                    <Badge key={f} tone={flagTone(f)}>
                      {t.tracesUi.flags[f] || f}
                    </Badge>
                  ))}
                  <span className="text-xs text-faint num" dir="ltr">
                    {detail.trace.id}
                  </span>
                </div>
                <h2 className="text-base font-semibold text-ink break-words" dir="auto">
                  {detail.trace.name || detail.trace.label || detail.trace.id}
                </h2>
                {detail.trace.text && (
                  <p className="text-sm text-muted whitespace-pre-wrap break-words" dir="auto">
                    {detail.trace.text}
                  </p>
                )}
              </div>

              <div
                className="flex flex-wrap items-center gap-4 text-xs text-muted num shrink-0"
                dir="ltr"
              >
                <span>{formatUtc(detail.trace.created_utc)}</span>
                <span>{formatNumber(detail.trace.ms)} ms</span>
                <span>${Number(detail.trace.usd || 0).toFixed(4)}</span>
                {detail.trace.media > 0 && <span>media: {detail.trace.media}</span>}
              </div>
            </div>

            {detail.trace.note && (
              <div
                className="mt-3 rounded-control bg-negative-soft/60 border border-negative/25 px-3 py-2 text-xs text-negative-ink whitespace-pre-wrap break-words"
                dir="auto"
              >
                {detail.trace.note}
              </div>
            )}

            {detail.trace.status === "outsider" && (
              <div className="mt-3 rounded-control bg-warning-soft/70 px-3 py-2.5 text-sm text-warning-ink">
                {t.tracesUi.outsider}{" "}
                {detail.trace.reason && (
                  <span className="num font-medium" dir="ltr">
                    ({detail.trace.reason})
                  </span>
                )}
              </div>
            )}

            <TraceLineage detail={detail} onOpenTrace={jumpToTrace} lang={lang} />
            <TraceCorrections
              corrections={detail.trace.corrections || []}
              onOpenTrace={jumpToTrace}
              t={t}
            />
          </Panel>
        </>
      ) : null}
    </>
  );
}
