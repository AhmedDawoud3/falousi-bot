import {
  lazy,
  type ReactNode,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { api, dataChangedMatches, getCached, onDataChanged } from "@/api/api";
import { useLanguage } from "@/i18n";
import type { Account, CategoryNode, Entry, Goal, PersonItem } from "@/types/domain";
import { IconDownload, IconSliders } from "@/ui/Icons";
import { egp } from "@/ui/money";
import {
  Button,
  DividedStrip,
  ErrorBlock,
  PageHeader,
  Panel,
  PanelHeader,
  SkeletonRows,
} from "@/ui/ui";
import {
  AccountsWidget,
  AnalyticsCustomizeSheet,
  CashFlowWidget,
  CategoriesWidget,
  NetWorthWidget,
  SpendPaceWidget,
  TopNotesWidget,
  WeekdayWidget,
} from "./AnalyticsWidgets";
import { ChartsDrillSheet, type ChartsDrillState } from "./ChartsDrillSheet";
import { ChartsToolbar, DeltaBadge } from "./ChartsToolbar";
import {
  applyPreset,
  type ChartFilters,
  type ChartModes,
  type ChartPrefs,
  type DrillTarget,
  defaultChartPrefs,
  type FilterKind,
  type KpiId,
  loadLocalChartPrefs,
  mergeChartPrefs,
  saveLocalChartPrefs,
  type WidgetId,
} from "./chartsPrefs";
import type { MoneyFlowDrillItem } from "./MoneyFlowGraph";

const MoneyFlowGraph = lazy(() =>
  import("./MoneyFlowGraph").then((m) => ({ default: m.MoneyFlowGraph })),
);

const BUCKET_KIND: Record<string, string> = { free: "free", fixed: "fixed", goals: "goal" };
const DASH_INVALIDATE_TAGS = [
  "dashboard",
  "entries",
  "home",
  "categories",
  "planner",
  "investments",
  "settings",
  "merchants",
  "restore",
];

interface DashboardSummary {
  spend_pt?: number;
  fixed_pt?: number;
  goal_pt?: number;
  income_pt?: number;
  free_pt?: number;
  net_saved_pt?: number;
  savings_rate_pct?: number | null;
  daily_avg_pt?: number;
  entry_count?: number;
  days?: number;
  prev?: {
    spend_delta_pct?: number | null;
    income_delta_pct?: number | null;
  };
  [key: string]: unknown;
}

interface DashboardPayload {
  prefs?: unknown;
  month?: string;
  months?: string[];
  period?: { from?: string; to?: string; range?: string; days?: number };
  budget_pt?: number;
  used_pt?: number;
  fixed_pt?: number;
  goal_pt?: number;
  income_pt?: number;
  money?: { total_pt?: number; investments_pt?: number | null; [key: string]: unknown };
  summary?: DashboardSummary;
  filter_options?: {
    accounts?: Account[];
    categories?: string[];
    people?: PersonItem[];
  };
  categories?: Array<CategoryNode & { key?: string; category?: string }>;
  by_category?: Array<CategoryNode & { key?: string; category?: string }>;
  top_merchants?: Array<{ id?: string; key?: string; name?: string; [key: string]: unknown }>;
  goals?: Goal[];
  [key: string]: unknown;
}

interface KpiStripItem {
  key: KpiId;
  label: string;
  value: string;
  unit?: string;
  toneClass?: string;
  sub?: ReactNode;
}

function buildDashboardQuery(prefs: ChartPrefs): string | null {
  const f = prefs.filters;
  const params = new URLSearchParams();
  params.set("range", f.range || "month");
  if (f.range === "month" && f.month) params.set("month", f.month);
  if (f.range === "custom") {
    if (!f.from || !f.to || f.from > f.to) return null;
    params.set("from", f.from);
    params.set("to", f.to);
  }
  if (f.window && Number(f.window) !== 12) params.set("window", String(f.window));
  if (f.kinds?.length && (f.kinds.length !== 1 || f.kinds[0] !== "free")) {
    params.set("kinds", f.kinds.join(","));
  }
  if (f.account) params.set("account", f.account);
  if (f.category) params.set("category", f.category);
  if (f.basis && f.basis !== "mine") params.set("basis", f.basis);
  if (prefs.chartModes.notesLimit && prefs.chartModes.notesLimit !== 8) {
    params.set("limit", String(prefs.chartModes.notesLimit));
  }
  if (prefs.chartModes.notesSort && prefs.chartModes.notesSort !== "amount") {
    params.set("sort", prefs.chartModes.notesSort);
  }
  return params.toString();
}

function getInitialDashboard(initialPrefs: ChartPrefs): DashboardPayload | null {
  const qs = buildDashboardQuery(initialPrefs);
  const endpoint = qs ? `dashboard?${qs}` : "dashboard";
  return (
    getCached<DashboardPayload>(endpoint)?.data ||
    getCached<DashboardPayload>("dashboard")?.data ||
    null
  );
}

export function ChartsScreen() {
  const { t } = useLanguage();
  const [prefs, setPrefs] = useState<ChartPrefs>(
    () => loadLocalChartPrefs() || defaultChartPrefs(),
  );
  const [dash, setDash] = useState<DashboardPayload | null>(() => getInitialDashboard(prefs));
  const [catPath, setCatPath] = useState<string[]>([]);
  const [loading, setLoading] = useState(() => !dash);
  const [error, setError] = useState("");
  const [customizeOpen, setCustomizeOpen] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [flowOpen, setFlowOpen] = useState(false);
  const [drill, setDrill] = useState<ChartsDrillState | null>(null);
  const [editingEntry, setEditingEntry] = useState<Entry | null>(null);

  const dirtyRef = useRef(false);
  const hydratedServerRef = useRef(false);
  const saveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const syncToServer = useCallback((nextPrefs: ChartPrefs) => {
    saveLocalChartPrefs(nextPrefs);
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
    saveTimerRef.current = setTimeout(() => {
      api("dashboard/prefs", { method: "PUT", body: nextPrefs }).catch(() => {});
    }, 450);
  }, []);

  useEffect(() => {
    return () => {
      if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
    };
  }, []);

  const updatePrefs = useCallback(
    (updater: ChartPrefs | ((prev: ChartPrefs) => ChartPrefs), markDirty = true) => {
      if (markDirty) dirtyRef.current = true;
      setPrefs((prev) => {
        const next = typeof updater === "function" ? updater(prev) : updater;
        syncToServer(next);
        return next;
      });
    },
    [syncToServer],
  );

  const updateFilters = useCallback(
    (patch: Partial<ChartFilters>) => {
      if ("category" in patch || "month" in patch || "range" in patch || "kinds" in patch) {
        setCatPath([]);
      }
      updatePrefs((prev) => ({
        ...prev,
        filters: { ...prev.filters, ...patch },
      }));
    },
    [updatePrefs],
  );

  const updateModes = useCallback(
    (patch: Partial<ChartModes>) => {
      updatePrefs((prev) => ({
        ...prev,
        chartModes: { ...prev.chartModes, ...patch },
      }));
    },
    [updatePrefs],
  );

  const queryString = useMemo(() => buildDashboardQuery(prefs), [prefs]);

  const load = useCallback(async () => {
    if (queryString === null) return;
    try {
      setError("");
      const q = queryString ? `?${queryString}` : "";
      const res = await api<DashboardPayload>(`dashboard${q}`);
      setDash(res);
      if (!hydratedServerRef.current && !dirtyRef.current && res?.prefs) {
        hydratedServerRef.current = true;
        const merged = mergeChartPrefs(res.prefs);
        saveLocalChartPrefs(merged);
        setPrefs(merged);
        return;
      }
      hydratedServerRef.current = true;
      if (prefs.filters.account && res?.filter_options?.accounts) {
        const exists = res.filter_options.accounts.some((a) => a.id === prefs.filters.account);
        if (!exists) {
          setPrefs((prev) => ({ ...prev, filters: { ...prev.filters, account: "" } }));
        }
      }
    } catch {
      if (prefs.filters.account || prefs.filters.category || prefs.filters.range === "custom") {
        setPrefs(defaultChartPrefs());
      } else {
        setError(t.loadFailed);
      }
    } finally {
      setLoading(false);
    }
  }, [
    queryString,
    prefs.filters.account,
    prefs.filters.category,
    prefs.filters.range,
    t.loadFailed,
  ]);

  const openDrillDown = useCallback(
    async ({ type, key, label }: DrillTarget) => {
      if (!key) return;
      setDrill({ type, key, label, loading: true, entries: [], error: "" });
      try {
        const params = new URLSearchParams();
        if (dash?.period?.from) {
          params.set("from", dash.period.from);
          if (dash?.period?.to) params.set("to", dash.period.to);
        } else {
          params.set("month", dash?.month || "all");
        }
        params.set(type, key);
        if (prefs.filters.account) params.set("account", prefs.filters.account);
        if (prefs.filters.category) params.set("category", prefs.filters.category);
        const res = await api<{ entries?: Entry[] }>(`entries?${params.toString()}`);
        setDrill({ type, key, label, loading: false, entries: res?.entries || [], error: "" });
      } catch {
        setDrill({ type, key, label, loading: false, entries: [], error: t.loadFailed });
      }
    },
    [
      dash?.period?.from,
      dash?.period?.to,
      dash?.month,
      prefs.filters.account,
      prefs.filters.category,
      t.loadFailed,
    ],
  );

  const handleFlowDrill = useCallback(
    (item: MoneyFlowDrillItem) => {
      if (!item?.id || !item?.type) return;
      if (item.type === "bucket") {
        const kindKey = BUCKET_KIND[item.id];
        if (!kindKey) return;
        void openDrillDown({ type: "kind", key: kindKey, label: item.name });
        return;
      }
      void openDrillDown({ type: item.type, key: item.id, label: item.name });
    },
    [openDrillDown],
  );

  useEffect(() => {
    void load();
    return onDataChanged((e) => {
      if (!dataChangedMatches(e, DASH_INVALIDATE_TAGS)) return;
      void load();
      if (drill?.key) {
        void openDrillDown({ type: drill.type, key: drill.key, label: drill.label });
      }
    });
  }, [load, drill?.key, drill?.type, drill?.label, openDrillDown]);

  const activeFilterCount = useMemo(() => {
    const f = prefs.filters;
    let count = 0;
    if (f.range !== "month") count += 1;
    if (Number(f.window) !== 12) count += 1;
    if (f.kinds.length !== 1 || f.kinds[0] !== "free") count += 1;
    if (f.account) count += 1;
    if (f.category) count += 1;
    if (f.basis !== "mine") count += 1;
    if (f.comparePrev) count += 1;
    return count;
  }, [prefs.filters]);

  const kpiItems = useMemo(() => {
    if (!dash) return [] as KpiStripItem[];
    const money = dash.money || {};
    const summary = dash.summary || {};
    const prev = summary.prev || {};
    const showDelta = prefs.filters.comparePrev;
    const periodSpendPt = summary.spend_pt != null ? summary.spend_pt : dash.used_pt || 0;
    const isSingleFreeMonth =
      prefs.filters.range === "month" &&
      prefs.filters.kinds.length === 1 &&
      prefs.filters.kinds[0] === "free" &&
      !prefs.filters.account &&
      !prefs.filters.category;

    const builders: Record<KpiId, KpiStripItem> = {
      netWorth: {
        key: "netWorth",
        label: t.netWorth,
        value: egp(money.total_pt || 0),
        unit: t.egp,
      },
      periodSpend: {
        key: "periodSpend",
        label: isSingleFreeMonth ? t.freeBudget : t.chartsUi.kpis.periodSpend,
        value: egp(periodSpendPt),
        unit: t.egp,
        sub: (
          <span className="inline-flex flex-wrap items-center gap-1.5">
            {isSingleFreeMonth ? (
              <span>{`${t.target}: ${egp(dash.budget_pt || 0)}`}</span>
            ) : (
              <span>
                {t.chartsUi.entriesCountSub(
                  summary.entry_count || 0,
                  summary.days || dash.period?.days || 30,
                )}
              </span>
            )}
            {showDelta && <DeltaBadge pct={prev.spend_delta_pct} invertGood />}
          </span>
        ),
      },
      fixed: {
        key: "fixed",
        label: t.fixedBills,
        value: egp(summary.fixed_pt != null ? summary.fixed_pt : dash.fixed_pt || 0),
        unit: t.egp,
      },
      goals: {
        key: "goals",
        label: t.kinds.goal,
        value: egp(summary.goal_pt != null ? summary.goal_pt : dash.goal_pt || 0),
        unit: t.egp,
      },
      savingsRate: {
        key: "savingsRate",
        label: t.chartsUi.kpis.savingsRate,
        value: summary.savings_rate_pct != null ? `${summary.savings_rate_pct}%` : "—",
        toneClass:
          summary.savings_rate_pct == null
            ? "text-muted"
            : summary.savings_rate_pct >= 0
              ? "text-positive"
              : "text-negative",
        sub: (
          <span className="inline-flex flex-wrap items-center gap-1.5">
            <span>{t.chartsUi.savingsNet(`${egp(summary.net_saved_pt || 0)} ${t.egp}`)}</span>
            {showDelta && <DeltaBadge pct={prev.income_delta_pct} />}
          </span>
        ),
      },
      dailyAvg: {
        key: "dailyAvg",
        label: t.chartsUi.kpis.dailyAvg,
        value: egp(summary.daily_avg_pt || 0),
        unit: t.egp,
        sub: t.chartsUi.entriesCountSub(summary.entry_count || 0, summary.days || 30),
      },
    };

    return (prefs.kpis || []).map((id) => builders[id]).filter(Boolean);
  }, [dash, prefs.kpis, prefs.filters, t]);

  function toggleKind(kind: FilterKind) {
    const current = prefs.filters.kinds || ["free"];
    const has = current.includes(kind);
    if (has && current.length <= 1) return;
    const next = has ? current.filter((k) => k !== kind) : [...current, kind];
    updateFilters({ kinds: next });
  }

  function resetAllFilters() {
    setCatPath([]);
    updatePrefs((prev) => ({
      ...prev,
      filters: defaultChartPrefs().filters,
    }));
  }

  if (loading && !dash) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.charts} />
        <Panel>
          <SkeletonRows rows={6} />
        </Panel>
      </div>
    );
  }

  if (error && !dash) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.charts} />
        <ErrorBlock message={error} onRetry={load} />
      </div>
    );
  }

  const data: DashboardPayload = dash || {};
  const accountsList = data.filter_options?.accounts || [];
  const categoriesList = data.filter_options?.categories || [];
  const exportMonth = data.period?.range === "month" ? data.month : "all";
  const periodSubtitle =
    data.period?.from && data.period?.to ? (
      <bdi dir="ltr">
        {data.period.from} → {data.period.to}
      </bdi>
    ) : (
      t.navDesc.charts
    );

  function renderWidget(id: WidgetId) {
    switch (id) {
      case "pace":
        return (
          <SpendPaceWidget
            data={data}
            modes={prefs.chartModes}
            comparePrev={prefs.filters.comparePrev}
            onModeChange={updateModes}
          />
        );
      case "net_worth":
        return <NetWorthWidget data={data} modes={prefs.chartModes} onModeChange={updateModes} />;
      case "cashflow":
        return <CashFlowWidget data={data} modes={prefs.chartModes} onModeChange={updateModes} />;
      case "categories":
        return (
          <CategoriesWidget
            data={data}
            modes={prefs.chartModes}
            filters={prefs.filters}
            catPath={catPath}
            setCatPath={setCatPath}
            onFilterChange={updateFilters}
            onModeChange={updateModes}
            onDrillDown={openDrillDown}
          />
        );
      case "accounts":
        return <AccountsWidget data={data} modes={prefs.chartModes} onModeChange={updateModes} />;
      case "weekday":
        return <WeekdayWidget data={data} modes={prefs.chartModes} onModeChange={updateModes} />;
      case "top_notes":
        return (
          <TopNotesWidget
            data={data}
            modes={prefs.chartModes}
            onModeChange={updateModes}
            onDrillDown={openDrillDown}
          />
        );
      default:
        return null;
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title={t.nav.charts}
        subtitle={periodSubtitle}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <a
              href={`/api/export?month=${encodeURIComponent(exportMonth || "all")}`}
              download
              className="inline-flex items-center gap-1.5 h-8 px-3 rounded-control border border-control bg-surface text-[13px] font-medium text-ink hover:bg-raised pressable"
            >
              <IconDownload className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">{t.exportCsv}</span>
            </a>
            <Button size="sm" variant="secondary" onClick={() => setCustomizeOpen(true)}>
              <IconSliders className="w-3.5 h-3.5" />
              <span>{t.chartsUi.customize}</span>
            </Button>
          </div>
        }
      />

      {/* Global Filter Toolbar */}
      <ChartsToolbar
        prefs={prefs}
        data={data}
        accountsList={accountsList}
        categoriesList={categoriesList}
        activeFilterCount={activeFilterCount}
        filtersOpen={filtersOpen}
        setFiltersOpen={setFiltersOpen}
        updateFilters={updateFilters}
        toggleKind={toggleKind}
        resetAllFilters={resetAllFilters}
        flowOpen={flowOpen}
        onToggleFlow={() => setFlowOpen((v) => !v)}
      />

      {kpiItems.length > 0 && <DividedStrip items={kpiItems} />}

      {flowOpen && (
        <Panel>
          <PanelHeader title={t.moneyFlowTitle} />
          <Suspense fallback={<SkeletonRows rows={4} />}>
            <MoneyFlowGraph
              dashboard={data}
              categories={data.by_category || []}
              onDrill={handleFlowDrill}
              height={460}
            />
          </Suspense>
        </Panel>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
        {prefs.widgets
          .filter((w) => w.visible)
          .map((w) => {
            const content = renderWidget(w.id);
            if (!content) return null;
            return (
              <div
                key={w.id}
                className={w.span === "full" ? "lg:col-span-2 min-w-0" : "lg:col-span-1 min-w-0"}
              >
                {content}
              </div>
            );
          })}
      </div>

      <AnalyticsCustomizeSheet
        open={customizeOpen}
        onClose={() => setCustomizeOpen(false)}
        prefs={prefs}
        onUpdatePrefs={updatePrefs}
        onApplyPreset={(presetKey) => updatePrefs(applyPreset(prefs, presetKey))}
        onReset={() => updatePrefs(defaultChartPrefs())}
      />

      <ChartsDrillSheet
        drill={drill}
        onCloseDrill={() => setDrill(null)}
        onRetryDrill={() => {
          if (drill) void openDrillDown({ type: drill.type, key: drill.key, label: drill.label });
        }}
        accountsList={accountsList}
        categoriesList={categoriesList}
        data={data}
        editingEntry={editingEntry}
        setEditingEntry={setEditingEntry}
      />
    </div>
  );
}
