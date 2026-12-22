import { useLanguage } from "@/i18n";
import { formatNumber } from "@/ui/money";
import { Badge, Button, EmptyState, ErrorBlock, Input, Panel, Select, SkeletonRows } from "@/ui/ui";
import {
  flagTone,
  formatUtc,
  sourceLabel,
  sourceTone,
  statusTone,
  TRACE_FLAGS,
  TRACE_SOURCES,
  TRACE_STATUSES,
  type TraceAny,
} from "./traceFormatters";

export function TraceListView({
  q,
  setQ,
  source,
  setSource,
  status,
  setStatus,
  flag,
  setFlag,
  fromDay,
  setFromDay,
  toDay,
  onToDayChange,
  setToDay,
  hasFilters,
  loading,
  error,
  items,
  openDetail,
  loadList,
  nextCursor,
  loadingMore,
}: {
  q: string;
  setQ: (v: string) => void;
  source: string;
  setSource: (v: string) => void;
  status: string;
  setStatus: (v: string) => void;
  flag: string;
  setFlag: (v: string) => void;
  fromDay: string;
  setFromDay: (v: string) => void;
  toDay?: string;
  onToDayChange?: (v: string) => void;
  setToDay?: (v: string) => void;
  hasFilters: boolean;
  loading: boolean;
  error: string;
  items: TraceAny[];
  openDetail: (id: string) => void;
  loadList: (after: string, append: boolean) => void;
  nextCursor: string;
  loadingMore: boolean;
}) {
  const { t, lang } = useLanguage();
  const handleToDay = onToDayChange || setToDay;

  return (
    <>
      <Panel padding="p-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-3">
          <div className="lg:col-span-2">
            <Input
              compact
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={t.tracesUi.search}
            />
          </div>
          <Select compact value={source} onChange={(e) => setSource(e.target.value)}>
            <option value="">{t.tracesUi.source}</option>
            {TRACE_SOURCES.map((s) => (
              <option key={s} value={s}>
                {sourceLabel(s, lang)}
              </option>
            ))}
          </Select>
          <Select compact value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">{t.tracesUi.statusLabel}</option>
            {TRACE_STATUSES.map((s) => (
              <option key={s} value={s}>
                {t.tracesUi.status[s] || s}
              </option>
            ))}
          </Select>
          <Select compact value={flag} onChange={(e) => setFlag(e.target.value)}>
            <option value="">{t.tracesUi.anyFlag}</option>
            {TRACE_FLAGS.map((f) => (
              <option key={f} value={f}>
                {t.tracesUi.flags[f] || f}
              </option>
            ))}
          </Select>
          <Input
            compact
            type="date"
            value={fromDay}
            onChange={(e) => setFromDay(e.target.value)}
            aria-label={t.tracesUi.from}
          />
          <div className="flex items-center gap-2">
            <Input
              compact
              type="date"
              value={toDay || ""}
              onChange={(e) => handleToDay?.(e.target.value)}
              aria-label={t.tracesUi.to}
            />
            {hasFilters && (
              <Button
                size="xs"
                variant="ghost"
                onClick={() => {
                  setQ("");
                  setSource("");
                  setStatus("");
                  setFlag("");
                  setFromDay("");
                  handleToDay?.("");
                }}
              >
                {t.tracesUi.clearFilters}
              </Button>
            )}
          </div>
        </div>
      </Panel>

      <Panel>
        {loading ? (
          <SkeletonRows rows={6} />
        ) : error ? (
          <ErrorBlock message={error} onRetry={() => loadList("", false)} />
        ) : items.length === 0 ? (
          <EmptyState message={hasFilters ? t.tracesUi.noMatch : t.tracesUi.none} />
        ) : (
          <div className="divide-y divide-rule">
            {items.map((item) => {
              const titleText = item.name || item.label || item.id;
              const snippet = item.text || item.summary || "";
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => openDetail(item.id)}
                  className="w-full py-3 first:pt-1 last:pb-1 text-start flex flex-wrap items-center justify-between gap-3 hover:bg-raised/60 px-2 -mx-2 rounded-control transition-colors cursor-pointer"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={sourceTone(item.source)}>{sourceLabel(item.source, lang)}</Badge>
                      <Badge tone={statusTone(item.status)}>
                        {t.tracesUi.status[item.status] || item.status}
                      </Badge>
                      {((item.flags || []) as string[]).map((f) => (
                        <Badge key={f} tone={flagTone(f)}>
                          {t.tracesUi.flags[f] || f}
                        </Badge>
                      ))}
                      <span className="text-sm font-medium text-ink truncate" dir="auto">
                        {titleText}
                      </span>
                    </div>
                    {snippet && (
                      <div className="text-xs text-muted truncate max-w-3xl" dir="auto">
                        {snippet}
                      </div>
                    )}
                  </div>
                  <div
                    className="flex items-center gap-3 text-xs text-faint num shrink-0"
                    dir="ltr"
                  >
                    <span>{formatNumber(item.ms || 0)}ms</span>
                    {item.usd > 0 && <span>${Number(item.usd).toFixed(4)}</span>}
                    <span className="hidden sm:inline">{formatUtc(item.created_utc)}</span>
                  </div>
                </button>
              );
            })}
          </div>
        )}

        {nextCursor && (
          <div className="mt-4 pt-3 border-t border-rule flex justify-center">
            <Button
              size="sm"
              variant="secondary"
              disabled={loadingMore}
              onClick={() => loadList(nextCursor, true)}
            >
              {loadingMore ? t.loading : t.tracesUi.more}
            </Button>
          </div>
        )}
      </Panel>
    </>
  );
}
