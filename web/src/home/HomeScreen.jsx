import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import {
  api,
  dataChangedMatches,
  getCached,
  onDataChanged,
  onEntryEnriched,
  onEntryRemoved,
  onEntrySaved,
  uploadRestore,
} from "../api/api.js";
import { QuickCapture } from "../app/QuickCapture.jsx";
import { ChartLegend } from "../charts/ChartWidgets.jsx";
import { useLanguage } from "../i18n/index.jsx";
import { IconPlus } from "../ui/Icons.jsx";
import { egp, egpNumber } from "../ui/money.js";
import {
  Button,
  EmptyState,
  ErrorBlock,
  HelpPopover,
  PageHeader,
  Panel,
  PanelHeader,
  SkeletonRows,
} from "../ui/ui.jsx";

const EditEntrySheet = lazy(() =>
  import("../entries/EntrySheet.jsx").then((m) => ({ default: m.EditEntrySheet })),
);

import { HomeBurnChart } from "./HomeBurnChart.jsx";
import { HomeHeroCard } from "./HomeHeroCard.jsx";
import { HomeAccountsPanel, HomeRecentAndGoals } from "./HomeListsSection.jsx";
import { buildHomeHelpTexts, HomeRestorePanel } from "./HomeRestoreAndHelp.jsx";

const HOME_INVALIDATE_TAGS = [
  "home",
  "entries",
  "settings",
  "planner",
  "categories",
  "merchants",
  "investments",
  "people",
  "inbox",
  "restore",
];

export function HomeScreen({ onNavigate, onOpenNewEntry, onHomeLoaded }) {
  const { lang, t, tr } = useLanguage();
  const initialHome = getCached("home")?.data || null;
  const [home, setHome] = useState(() => initialHome);
  const [loading, setLoading] = useState(() => !initialHome);
  const [error, setError] = useState("");
  const [editingEntry, setEditingEntry] = useState(null);
  const [editFocus, setEditFocus] = useState("");
  const [enrichedIds, setEnrichedIds] = useState({});
  const [restoring, setRestoring] = useState(false);
  const [restoreResult, setRestoreResult] = useState(null);
  const [openingInput, setOpeningInput] = useState("");
  const [savingOpening, setSavingOpening] = useState(false);
  const [openHelp, setOpenHelp] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      const h = await api("home");
      setHome(h);
      onHomeLoaded?.(h);
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [onHomeLoaded, t.loadFailed]);

  useEffect(() => {
    load();
    return onDataChanged((e) => {
      if (dataChangedMatches(e, HOME_INVALIDATE_TAGS)) {
        load();
      }
    });
  }, [load]);

  useEffect(() => {
    const unsubSave = onEntrySaved((entry) => {
      setHome((prev) =>
        prev
          ? {
              ...prev,
              count:
                (prev.count || 0) + ((prev.recent || []).some((e) => e.id === entry.id) ? 0 : 1),
              recent: [entry, ...(prev.recent || []).filter((e) => e.id !== entry.id)],
            }
          : prev,
      );
    });
    const unsubEnrich = onEntryEnriched((entry) => {
      setHome((prev) =>
        prev
          ? {
              ...prev,
              recent: (prev.recent || []).map((e) => (e.id === entry.id ? { ...e, ...entry } : e)),
            }
          : prev,
      );
      setEnrichedIds((prev) => ({ ...prev, [entry.id]: true }));
      window.setTimeout(() => {
        setEnrichedIds((prev) => {
          const next = { ...prev };
          delete next[entry.id];
          return next;
        });
      }, 1800);
    });
    const unsubRemove = onEntryRemoved((id) => {
      setHome((prev) =>
        prev ? { ...prev, recent: (prev.recent || []).filter((e) => e.id !== id) } : prev,
      );
    });
    return () => {
      unsubSave();
      unsubEnrich();
      unsubRemove();
    };
  }, []);

  async function handleRestoreFile(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || restoring) return;
    setRestoring(true);
    try {
      const res = await uploadRestore(file);
      setRestoreResult(res);
      const total = Object.values(res?.counts || {}).reduce((a, b) => a + b, 0);
      toast.success(t.restoreUi.done(total));
    } catch {
      toast.error(t.restoreUi.failed);
    } finally {
      setRestoring(false);
    }
  }

  if (loading && !home) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.home} />
        <Panel>
          <SkeletonRows rows={4} />
        </Panel>
      </div>
    );
  }

  if (error && !home) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.home} />
        <ErrorBlock message={error} onRetry={load} />
      </div>
    );
  }

  async function setPaceStart(val) {
    try {
      await api("settings", { method: "PATCH", body: { pace_start: val || "" } });
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function handleStartingBalance(e) {
    e.preventDefault();
    const parsed = Number(openingInput);
    if (openingInput === "" || Number.isNaN(parsed) || parsed < 0 || savingOpening) return;
    setSavingOpening(true);
    try {
      await api("pool/start", { method: "PUT", body: { amount: parsed } });
      setOpeningInput("");
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setSavingOpening(false);
    }
  }

  const data = home || {};
  const isIncomeMode = data.mode === "income";
  const isEmptyPool = isIncomeMode && data.pool_state === "empty";
  const guidance = data.guidance || {};
  const budgetPt = data.budget_pt || 0;
  const usedPt = data.used_pt || 0;
  const remainingPt = data.remaining_pt || 0;
  const overBudget = remainingPt < 0;
  const overProjected = !isIncomeMode && budgetPt > 0 && (guidance.projected_pt || 0) > budgetPt;

  const formula = data.formula || {};
  const {
    formulaHelpText,
    paceHelpText,
    lastsHelpText,
    insightHelpText,
    liquidHelpText,
    liquidAccounts,
    investmentAccounts,
    totalLiquidPt,
  } = buildHomeHelpTexts({
    t,
    tr,
    data,
    isIncomeMode,
    isEmptyPool,
    formula,
    guidance,
    budgetPt,
    usedPt,
    remainingPt,
  });

  const activeGoals = (data.goals || []).filter((g) => g.status === "active").slice(0, 4);
  const recent = (data.recent || []).slice(0, 5);
  const pastDays = data.on_track?.days || [];
  const futureDays = !isEmptyPool ? data.on_track?.future || [] : [];
  const todayIdx = pastDays.length - 1;
  const todayKey =
    pastDays.length > 0 ? pastDays[todayIdx].label || String(pastDays[todayIdx].day) : null;
  const burnSeries = [
    ...pastDays.map((d, idx) => ({
      day: d.label || String(d.day),
      actual: egpNumber(d.used_pt),
      pacePast: isEmptyPool ? null : egpNumber(d.pace_pt),
      paceFuture:
        !isEmptyPool && idx === todayIdx && futureDays.length > 0 ? egpNumber(d.pace_pt) : null,
    })),
    ...futureDays.map((f) => ({
      day: f.label || String(f.day),
      actual: null,
      pacePast: null,
      paceFuture: egpNumber(f.pace_pt),
    })),
  ];
  const paceSentence = !isEmptyPool
    ? (lang === "ar" ? data.on_track?.pace_sentence_ar : data.on_track?.pace_sentence_en) || ""
    : "";
  const paceStatus = data.on_track?.pace_status || "even";

  const ratioTone = overBudget
    ? "negative"
    : overProjected || (budgetPt > 0 && usedPt / budgetPt > 0.85)
      ? "warning"
      : "positive";

  return (
    <div className="space-y-5">
      <PageHeader
        title={t.nav.home}
        subtitle={t.navDesc.home}
        meta={data.month}
        actions={
          <Button
            variant="primary"
            size="sm"
            onClick={onOpenNewEntry}
            className="hidden sm:inline-flex"
          >
            <IconPlus className="w-4 h-4" />
            <span>{t.addEntry}</span>
          </Button>
        }
      />

      <QuickCapture
        pending={data.pending || ""}
        pendingChoices={data.pending_choices || []}
        pendingType={data.pending_type || ""}
        friends={data.friends || []}
        readsScreenshots={Boolean(data.reads_screenshots)}
        onOpenForm={onOpenNewEntry}
        onEditEntry={(entry, field) => {
          setEditingEntry(entry);
          setEditFocus(field || "");
        }}
      />

      <HomeRestorePanel
        data={data}
        restoreResult={restoreResult}
        restoring={restoring}
        handleRestoreFile={handleRestoreFile}
      />

      {isIncomeMode && (data.unsplit_count || 0) > 0 && (
        <div
          className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 rounded-panel border bg-warning-soft text-warning-ink text-sm"
          style={{ borderColor: "var(--warning-border)" }}
        >
          <span>
            {t.incomeUi.unsplitBanner(`${egp(data.unsplit_pt)} ${t.egp}`, data.unsplit_count)}
          </span>
          <Button size="xs" variant="secondary" onClick={() => onNavigate("planner")}>
            {t.incomeUi.split}
          </Button>
        </div>
      )}

      {/* Primary Free-to-Spend Position Hero */}
      <HomeHeroCard
        data={data}
        guidance={guidance}
        isIncomeMode={isIncomeMode}
        isEmptyPool={isEmptyPool}
        remainingPt={remainingPt}
        budgetPt={budgetPt}
        usedPt={usedPt}
        totalLiquidPt={totalLiquidPt}
        overBudget={overBudget}
        overProjected={overProjected}
        ratioTone={ratioTone}
        openHelp={openHelp}
        setOpenHelp={setOpenHelp}
        formulaHelpText={formulaHelpText}
        lastsHelpText={lastsHelpText}
        insightHelpText={insightHelpText}
        openingInput={openingInput}
        setOpeningInput={setOpeningInput}
        savingOpening={savingOpening}
        handleStartingBalance={handleStartingBalance}
        onOpenNewEntry={onOpenNewEntry}
        onNavigate={onNavigate}
      />

      {/* Burn Pace Plot + Accounts */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        <Panel className="lg:col-span-7 flex flex-col">
          <PanelHeader
            title={t.onTrack}
            action={
              <button
                type="button"
                onClick={() => onNavigate("charts")}
                className="text-xs text-muted hover:text-ink shrink-0"
              >
                {t.nav.charts}
              </button>
            }
          />
          {paceSentence && (
            <p
              className={`text-xs font-medium mb-2 ${
                paceStatus === "ahead"
                  ? "text-positive"
                  : paceStatus === "behind"
                    ? "text-warning-ink"
                    : "text-muted"
              }`}
            >
              {paceSentence}
            </p>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
            <ChartLegend
              items={[
                { label: t.actualCumulative, color: "var(--chart-1)" },
                ...(!isEmptyPool
                  ? [{ label: t.budgetPaceLine, color: "var(--muted)", dashed: true }]
                  : []),
              ]}
            />
            <div className="flex flex-wrap items-center gap-2">
              {!isEmptyPool && data.on_track?.start_date && (
                <label className="inline-flex items-center gap-1.5 text-xs text-muted">
                  <span>{t.paceStartFrom}</span>
                  <input
                    type="date"
                    dir="ltr"
                    value={data.on_track.start_date}
                    min={data.on_track.default_start_date || undefined}
                    max={data.on_track.today_date || undefined}
                    onChange={(e) => setPaceStart(e.target.value)}
                    aria-label={t.paceStartFrom}
                    className="h-7 px-1.5 rounded-control border border-control bg-surface text-ink text-xs num"
                  />
                </label>
              )}
              {!isEmptyPool && data.on_track?.custom_start && (
                <Button size="xs" variant="ghost" onClick={() => setPaceStart("")}>
                  {t.paceReset}
                </Button>
              )}
              {!isEmptyPool && paceHelpText && (
                <HelpPopover
                  open={openHelp === "pace"}
                  onToggle={() => setOpenHelp((prev) => (prev === "pace" ? "" : "pace"))}
                  title={t.budgetPaceLine}
                  body={paceHelpText}
                />
              )}
            </div>
          </div>
          {burnSeries.length > 0 ? (
            <HomeBurnChart
              burnSeries={burnSeries}
              todayKey={todayKey}
              todayIdx={todayIdx}
              futureDays={futureDays}
              isEmptyPool={isEmptyPool}
              t={t}
            />
          ) : (
            <EmptyState message={t.noEntries} />
          )}
        </Panel>

        <HomeAccountsPanel
          data={data}
          liquidAccounts={liquidAccounts}
          investmentAccounts={investmentAccounts}
          totalLiquidPt={totalLiquidPt}
          openHelp={openHelp}
          setOpenHelp={setOpenHelp}
          liquidHelpText={liquidHelpText}
          onNavigate={onNavigate}
        />
      </div>

      <HomeRecentAndGoals
        data={data}
        recent={recent}
        activeGoals={activeGoals}
        enrichedIds={enrichedIds}
        setEditingEntry={setEditingEntry}
        onNavigate={onNavigate}
        onOpenNewEntry={onOpenNewEntry}
      />

      {editingEntry && (
        <Suspense fallback={null}>
          <EditEntrySheet
            entry={editingEntry}
            focusField={editFocus}
            accounts={data.accounts || []}
            categories={data.categories || []}
            merchants={Array.from(
              new Set(
                [
                  ...(data.merchants || []),
                  ...(data.recent || []).map((e) => e.receipt?.merchant || e.merchant),
                ].filter(Boolean),
              ),
            )}
            people={data.people || []}
            friends={data.friends || []}
            goals={data.goals || []}
            onClose={() => {
              setEditingEntry(null);
              setEditFocus("");
            }}
          />
        </Suspense>
      )}
    </div>
  );
}
