import { type FormEvent, lazy, useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { api } from "@/api/api";
import { useLanguage } from "@/i18n";
import { Button, PageHeader, UnderlineTabs } from "@/ui/ui";
import { TraceDashboards } from "./TraceDashboards";
import { TraceDetailHeader } from "./TraceDetailHeader";
import { TraceEvalSheets } from "./TraceEvalSheets";
import { TraceListView } from "./TraceListView";
import { TraceReplayPanel } from "./TraceReplayPanel";
import { TraceSpanPanel } from "./TraceSpanPanel";
import { collectMediaRefs, findEmailPayload, flattenSpans, type TraceAny } from "./traceFormatters";

const TraceGraphView = lazy(() =>
  import("./TraceGraphView").then((m) => ({ default: m.TraceGraphView })),
);

export function TracesScreen({
  initialTraceId = "",
  onClearInitialTrace,
}: {
  initialTraceId?: string;
  onClearInitialTrace?: () => void;
}) {
  const { t } = useLanguage();
  const [subTab, setSubTab] = useState<"list" | "dashboards">("list");
  const [q, setQ] = useState("");
  const [source, setSource] = useState("");
  const [status, setStatus] = useState("");
  const [flag, setFlag] = useState("");
  const [fromDay, setFromDay] = useState("");
  const [toDay, setToDay] = useState("");

  const [items, setItems] = useState<TraceAny[]>([]);
  const [nextCursor, setNextCursor] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");

  const [selectedId, setSelectedId] = useState(initialTraceId || "");
  const [detail, setDetail] = useState<TraceAny>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [selectedSpanPath, setSelectedSpanPath] = useState("0");
  const [spanViewMode, setSpanViewMode] = useState<"graph" | "timeline">("graph");
  const [readable, setReadable] = useState(true);

  const [flagOpen, setFlagOpen] = useState(false);
  const [flagNote, setFlagNote] = useState("");
  const [busyAction, setBusyAction] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);

  const [evalSheetOpen, setEvalSheetOpen] = useState(false);
  const [evalText, setEvalText] = useState("");
  const [evalIntent, setEvalIntent] = useState("add");
  const [evalKind, setEvalKind] = useState("");
  const [evalAmounts, setEvalAmounts] = useState("");
  const [evalOffset, setEvalOffset] = useState("0");

  const [casesOpen, setCasesOpen] = useState(false);
  const [cases, setCases] = useState<TraceAny[]>([]);
  const [casesLoading, setCasesLoading] = useState(false);

  const [replayOpen, setReplayOpen] = useState(false);
  const [replayData, setReplayData] = useState<TraceAny>(null);
  const [replayLoading, setReplayLoading] = useState(false);
  const [replayError, setReplayError] = useState("");

  const buildQuery = useCallback(
    (after = "") => {
      const p = new URLSearchParams();
      if (q.trim()) p.set("q", q.trim());
      if (source) p.set("source", source);
      if (status) p.set("status", status);
      if (flag) p.set("flag", flag);
      if (fromDay) p.set("from", fromDay);
      if (toDay) p.set("to", toDay);
      if (after) p.set("after", after);
      const qs = p.toString();
      return qs ? `traces?${qs}` : "traces";
    },
    [q, source, status, flag, fromDay, toDay],
  );

  const loadList = useCallback(
    async (after = "", append = false) => {
      if (append) setLoadingMore(true);
      else setLoading(true);
      setError("");
      try {
        const res = await api(buildQuery(after));
        const rows: TraceAny[] = res.traces || [];
        setItems((prev) => (append ? [...prev, ...rows] : rows));
        setNextCursor(res.next || "");
      } catch (err) {
        setError(err instanceof Error ? err.message : t.loadFailed);
      } finally {
        setLoading(false);
        setLoadingMore(false);
      }
    },
    [buildQuery, t.loadFailed],
  );

  useEffect(() => {
    const timer = setTimeout(() => {
      void loadList("", false);
    }, 180);
    return () => clearTimeout(timer);
  }, [loadList]);

  const openDetail = useCallback(
    async (id: string) => {
      if (!id) return;
      setSelectedId(id);
      setSubTab("list");
      setDetailLoading(true);
      setDetailError("");
      setConfirmDelete(false);
      setFlagOpen(false);
      setFlagNote("");
      setReplayOpen(false);
      setReplayData(null);
      setReplayError("");
      try {
        const res = await api(`traces/${id}`);
        setDetail(res);
        setSelectedSpanPath("0");
      } catch (err) {
        setDetailError(err instanceof Error ? err.message : t.loadFailed);
        setDetail(null);
      } finally {
        setDetailLoading(false);
      }
    },
    [t.loadFailed],
  );

  useEffect(() => {
    if (initialTraceId) {
      void openDetail(initialTraceId);
      onClearInitialTrace?.();
    }
  }, [initialTraceId, onClearInitialTrace, openDetail]);

  const loadCases = async () => {
    setCasesLoading(true);
    try {
      const res = await api("evalcases");
      setCases(res.cases || []);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t.loadFailed);
    } finally {
      setCasesLoading(false);
    }
  };

  const openCasesSheet = () => {
    setCasesOpen(true);
    void loadCases();
  };

  const handleDeleteCase = async (caseId: string) => {
    setBusyAction(`del-case-${caseId}`);
    try {
      await api(`evalcases/${caseId}`, { method: "DELETE" });
      setCases((prev) => prev.filter((c) => c.id !== caseId));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t.loadFailed);
    } finally {
      setBusyAction("");
    }
  };

  const flatSpans = useMemo(() => (detail?.root ? flattenSpans(detail.root) : []), [detail]);

  const graphSpan = useMemo(
    () =>
      flatSpans.find(
        (s) => Array.isArray(s.span?.fields?.graph?.nodes) && s.span.fields.graph.nodes.length > 0,
      )?.span || null,
    [flatSpans],
  );

  const activeSpanEntry = useMemo(
    () => flatSpans.find((s) => s.path === selectedSpanPath) || flatSpans[0] || null,
    [flatSpans, selectedSpanPath],
  );

  const activeMediaRefs = useMemo(() => {
    if (!activeSpanEntry?.span) return [];
    return collectMediaRefs([activeSpanEntry.span.input, activeSpanEntry.span.output]);
  }, [activeSpanEntry]);

  const activeEmail = useMemo(() => {
    if (!activeSpanEntry?.span) return null;
    return (
      findEmailPayload(activeSpanEntry.span.input) || findEmailPayload(activeSpanEntry.span.output)
    );
  }, [activeSpanEntry]);

  const handleFlagSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!detail?.trace?.id) return;
    setBusyAction("flag");
    try {
      await api(`traces/${detail.trace.id}/flag`, {
        method: "POST",
        body: { note: flagNote.trim() },
      });
      setFlagOpen(false);
      await openDetail(detail.trace.id);
      void loadList("", false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t.loadFailed);
    } finally {
      setBusyAction("");
    }
  };

  const handleClearFlag = async () => {
    if (!detail?.trace?.id) return;
    setBusyAction("clearFlag");
    try {
      await api(`traces/${detail.trace.id}/flag`, { method: "DELETE" });
      await openDetail(detail.trace.id);
      void loadList("", false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t.loadFailed);
    } finally {
      setBusyAction("");
    }
  };

  const openSaveEval = () => {
    const tr = detail?.trace;
    if (!tr) return;
    setEvalText(tr.text || "");
    setEvalIntent("add");
    setEvalKind("");
    setEvalAmounts("");
    setEvalOffset("0");
    setEvalSheetOpen(true);
  };

  const handleSaveEval = async (e: FormEvent) => {
    e.preventDefault();
    if (!detail?.trace?.id || !evalText.trim()) return;
    const parsedAmounts = evalAmounts
      .split(",")
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isFinite(n) && n > 0);
    setBusyAction("eval");
    try {
      await api(`traces/${detail.trace.id}/eval`, {
        method: "POST",
        body: {
          text: evalText.trim(),
          intent: evalIntent,
          kind: evalKind || undefined,
          amounts: parsedAmounts,
          date_offset_days: Number(evalOffset) || 0,
        },
      });
      setEvalSheetOpen(false);
      await openDetail(detail.trace.id);
      void loadList("", false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t.loadFailed);
    } finally {
      setBusyAction("");
    }
  };

  const handleDeleteTrace = async () => {
    if (!detail?.trace?.id) return;
    if (!confirmDelete) {
      setConfirmDelete(true);
      return;
    }
    setBusyAction("delete");
    try {
      const removedId = detail.trace.id;
      await api(`traces/${removedId}`, { method: "DELETE" });
      setSelectedId("");
      setDetail(null);
      setItems((prev) => prev.filter((item) => item.id !== removedId));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t.loadFailed);
    } finally {
      setBusyAction("");
      setConfirmDelete(false);
    }
  };

  const handleReplay = useCallback(async () => {
    const id = detail?.trace?.id;
    if (!id) return;
    setReplayOpen(true);
    setReplayLoading(true);
    setReplayError("");
    try {
      setReplayData(await api(`traces/${id}/replay`, { method: "POST" }));
    } catch (err) {
      setReplayError(err instanceof Error ? err.message : t.loadFailed);
    } finally {
      setReplayLoading(false);
    }
  }, [detail?.trace?.id, t.loadFailed]);

  const hasFilters = Boolean(q || source || status || flag || fromDay || toDay);

  return (
    <div className="space-y-5">
      <PageHeader
        title={t.nav.traces}
        subtitle={t.navDesc.traces}
        actions={
          <Button size="sm" variant="secondary" onClick={openCasesSheet}>
            {t.tracesUi.flags.eval}
          </Button>
        }
      />

      <UnderlineTabs
        value={subTab}
        onChange={(v) => {
          setSubTab(v);
          if (v === "dashboards") setSelectedId("");
        }}
        items={[
          { value: "list", label: t.tracesUi.dash.tabs.list },
          { value: "dashboards", label: t.tracesUi.dash.tabs.dashboards },
        ]}
      />

      {subTab === "dashboards" ? (
        <TraceDashboards />
      ) : selectedId ? (
        <div className="space-y-4">
          <TraceDetailHeader
            selectedId={selectedId}
            setSelectedId={setSelectedId}
            setDetail={setDetail}
            confirmDelete={confirmDelete}
            setConfirmDelete={setConfirmDelete}
            detail={detail}
            detailLoading={detailLoading}
            detailError={detailError}
            openDetail={openDetail}
            onOpenTrace={openDetail}
            onReplay={() => void handleReplay()}
            replaying={replayLoading}
            flagOpen={flagOpen}
            setFlagOpen={setFlagOpen}
            busyAction={busyAction}
            handleClearFlag={() => void handleClearFlag()}
            openSaveEval={openSaveEval}
            handleDeleteTrace={() => void handleDeleteTrace()}
            flagNote={flagNote}
            setFlagNote={setFlagNote}
            handleFlagSubmit={handleFlagSubmit}
          />
          {!detailLoading && !detailError && detail?.trace && replayOpen && (
            <TraceReplayPanel
              traceId={detail.trace.id}
              replay={replayData}
              loading={replayLoading}
              error={replayError}
              onRunReplay={() => void handleReplay()}
              onClose={() => setReplayOpen(false)}
              TraceGraphView={TraceGraphView}
            />
          )}
          {!detailLoading && !detailError && detail?.trace && detail.root && (
            <TraceSpanPanel
              detail={detail}
              flatSpans={flatSpans}
              graphSpan={graphSpan}
              spanViewMode={spanViewMode}
              setSpanViewMode={setSpanViewMode}
              activeSpanEntry={activeSpanEntry}
              setSelectedSpanPath={setSelectedSpanPath}
              onOpenTrace={openDetail}
              readable={readable}
              setReadable={setReadable}
              activeMediaRefs={activeMediaRefs}
              activeEmail={activeEmail}
              TraceGraphView={TraceGraphView}
            />
          )}
        </div>
      ) : (
        <TraceListView
          q={q}
          setQ={setQ}
          source={source}
          setSource={setSource}
          status={status}
          setStatus={setStatus}
          flag={flag}
          setFlag={setFlag}
          fromDay={fromDay}
          setFromDay={setFromDay}
          toDay={toDay}
          onToDayChange={setToDay}
          hasFilters={hasFilters}
          loading={loading}
          error={error}
          items={items}
          openDetail={openDetail}
          loadList={loadList}
          nextCursor={nextCursor}
          loadingMore={loadingMore}
        />
      )}

      <TraceEvalSheets
        evalSheetOpen={evalSheetOpen}
        setEvalSheetOpen={setEvalSheetOpen}
        handleSaveEval={handleSaveEval}
        evalText={evalText}
        setEvalText={setEvalText}
        evalIntent={evalIntent}
        setEvalIntent={setEvalIntent}
        evalKind={evalKind}
        setEvalKind={setEvalKind}
        evalAmounts={evalAmounts}
        setEvalAmounts={setEvalAmounts}
        evalOffset={evalOffset}
        setEvalOffset={setEvalOffset}
        busyAction={busyAction}
        casesOpen={casesOpen}
        setCasesOpen={setCasesOpen}
        casesLoading={casesLoading}
        cases={cases}
        handleDeleteCase={(id) => void handleDeleteCase(id)}
      />
    </div>
  );
}
