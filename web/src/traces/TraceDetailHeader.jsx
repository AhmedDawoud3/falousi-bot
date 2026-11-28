import { useLanguage } from "../i18n/index.jsx";
import { formatNumber } from "../ui/money.js";
import { Badge, Button, ErrorBlock, Field, Input, Panel, SkeletonRows } from "../ui/ui.jsx";
import { flagTone, formatUtc, statusTone } from "./traceFormatters.js";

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
  flagOpen,
  setFlagOpen,
  busyAction,
  handleClearFlag,
  openSaveEval,
  handleDeleteTrace,
  flagNote,
  setFlagNote,
  handleFlagSubmit,
}) {
  const { t } = useLanguage();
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
                  <Badge tone="neutral">{detail.trace.source}</Badge>
                  <Badge tone={statusTone(detail.trace.status)}>
                    {t.tracesUi.status[detail.trace.status] || detail.trace.status}
                  </Badge>
                  {(detail.trace.flags || []).map((f) => (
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

            {(detail.trace.corrections || []).length > 0 && (
              <div className="mt-4 pt-3 border-t border-rule space-y-2">
                <div className="text-xs font-medium text-muted">{t.tracesUi.corrections}</div>
                <div className="space-y-1.5">
                  {detail.trace.corrections.map((c, idx) => (
                    <div
                      key={idx}
                      className="text-xs bg-ground rounded-control px-3 py-2 flex flex-wrap items-center justify-between gap-2"
                    >
                      <span className="text-ink" dir="auto">
                        {c.action === "delete"
                          ? t.tracesUi.removed
                          : c.action === "undo_run"
                            ? t.tracesUi.runUndone
                            : t.tracesUi.edited}
                        {c.note ? ` — ${c.note}` : ""}
                      </span>
                      {c.trace && (
                        <button
                          type="button"
                          onClick={() => openDetail(c.trace)}
                          className="text-brand-ink hover:underline num"
                          dir="ltr"
                        >
                          {t.tracesUi.byTrace}: {c.trace}
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </Panel>
        </>
      ) : null}
    </>
  );
}
