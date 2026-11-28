import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import clsx from "clsx";
import {
  AccountsWidget,
  AnalyticsCustomizeSheet,
  CashFlowWidget,
  CategoriesWidget,
  NetWorthWidget,
  SpendPaceWidget,
  TopNotesWidget,
  WeekdayWidget,
} from "../components/AnalyticsWidgets.jsx";
import { EditEntrySheet } from "../components/EntrySheet.jsx";
import { IconDownload, IconRotateCcw, IconSliders } from "../components/Icons.jsx";
import {
  Badge,
  Button,
  CategoryPath,
  DividedStrip,
  EmptyState,
  ErrorBlock,
  HelpPopover,
  Input,
  MoneyValue,
  PageHeader,
  Panel,
  Select,
  Sheet,
  SkeletonRows,
} from "../components/ui.jsx";
import { api, onDataChanged } from "../lib/api.js";
import {
  applyPreset,
  defaultChartPrefs,
  loadLocalChartPrefs,
  mergeChartPrefs,
  saveLocalChartPrefs,
} from "../lib/chartsPrefs.js";
import { useLanguage } from "../lib/i18n.jsx";
import { egp, entryWhen } from "../lib/money.js";

const RANGE_OPTIONS = ["month", "last_month", "30d", "90d", "ytd", "12m", "all", "custom"];
const WINDOW_OPTIONS = [3, 6, 12, 24];
const KIND_OPTIONS = ["free", "fixed", "goal"];

function DeltaBadge({ pct, invertGood = false }) {
  if (pct == null || Number.isNaN(pct)) return null;
  const zero = Math.abs(pct) < 0.05;
  const good = zero ? null : invertGood ? pct < 0 : pct > 0;
  const tone = good === null ? "neutral" : good ? "positive" : "negative";
  const sign = pct > 0 ? "+" : "";
  return (
    <Badge tone={tone} className="num px-1.5 py-0 text-[10px] leading-4">
      <bdi dir="ltr">{`${sign}${pct}%`}</bdi>
    </Badge>
  );
}

export function ChartsScreen() {
  const { t, tr } = useLanguage();
  const [prefs, setPrefs] = useState(() => loadLocalChartPrefs() || defaultChartPrefs());
  const [dash, setDash] = useState(null);
  const [catPath, setCatPath] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [customizeOpen, setCustomizeOpen] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [drill, setDrill] = useState(null);
  const [editingEntry, setEditingEntry] = useState(null);

  const dirtyRef = useRef(false);
  const hydratedServerRef = useRef(false);
  const saveTimerRef = useRef(null);

  const syncToServer = useCallback((nextPrefs) => {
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
    (updater, markDirty = true) => {
      if (markDirty) dirtyRef.current = true;
      setPrefs((prev) => {
        const next = typeof updater === "function" ? updater(prev) : updater;
        syncToServer(next);
        return next;
      });
    },
    [syncToServer]
  );

  const updateFilters = useCallback(
    (patch) => {
      if ("category" in patch || "month" in patch || "range" in patch || "kinds" in patch) {
        setCatPath([]);
      }
      updatePrefs((prev) => ({
        ...prev,
        filters: { ...prev.filters, ...patch },
      }));
    },
    [updatePrefs]
  );

  const updateModes = useCallback(
    (patch) => {
      updatePrefs((prev) => ({
        ...prev,
        chartModes: { ...prev.chartModes, ...patch },
      }));
    },
    [updatePrefs]
  );

  const queryString = useMemo(() => {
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
  }, [prefs.filters, prefs.chartModes.notesLimit, prefs.chartModes.notesSort]);

  const load = useCallback(async () => {
    if (queryString === null) return;
    try {
      setError("");
      const q = queryString ? `?${queryString}` : "";
      const res = await api(`dashboard${q}`);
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
  }, [queryString, prefs.filters.account, prefs.filters.category, prefs.filters.range, t.loadFailed]);

  const openDrillDown = useCallback(
    async ({ type, key, label }) => {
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
        const res = await api(`entries?${params.toString()}`);
        setDrill({ type, key, label, loading: false, entries: res?.entries || [], error: "" });
      } catch {
        setDrill({ type, key, label, loading: false, entries: [], error: t.loadFailed });
      }
    },
    [dash?.period?.from, dash?.period?.to, dash?.month, prefs.filters.account, prefs.filters.category, t.loadFailed]
  );

  useEffect(() => {
    load();
    return onDataChanged(() => {
      load();
      if (drill?.key) {
        openDrillDown({ type: drill.type, key: drill.key, label: drill.label });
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
    if (!dash) return [];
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

    const builders = {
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
              <span>{t.chartsUi.entriesCountSub(summary.entry_count || 0, summary.days || dash.period?.days || 30)}</span>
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

    return (prefs.kpis || [])
      .map((id) => builders[id])
      .filter(Boolean);
  }, [dash, prefs.kpis, prefs.filters, t]);

  function toggleKind(kind) {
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

  const data = dash || {};
  const accountsList = data.filter_options?.accounts || [];
  const categoriesList = data.filter_options?.categories || [];
  const exportMonth = data.period?.range === "month" ? data.month : "all";
  const periodSubtitle = data.period?.from && data.period?.to ? `${data.period.from} → ${data.period.to}` : t.navDesc.charts;

  const widgetContent = {
    pace: (
      <SpendPaceWidget
        data={data}
        modes={prefs.chartModes}
        comparePrev={prefs.filters.comparePrev}
        onModeChange={updateModes}
      />
    ),
    net_worth: <NetWorthWidget data={data} modes={prefs.chartModes} onModeChange={updateModes} />,
    cashflow: <CashFlowWidget data={data} modes={prefs.chartModes} onModeChange={updateModes} />,
    categories: (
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
    ),
    accounts: <AccountsWidget data={data} modes={prefs.chartModes} onModeChange={updateModes} />,
    weekday: <WeekdayWidget data={data} modes={prefs.chartModes} onModeChange={updateModes} />,
    top_notes: (
      <TopNotesWidget
        data={data}
        modes={prefs.chartModes}
        onModeChange={updateModes}
        onDrillDown={openDrillDown}
      />
    ),
  };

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
      <Panel padding="p-3.5 sm:p-4" className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <Select
            compact
            aria-label={t.chartsUi.filtersTitle}
            value={prefs.filters.range}
            onChange={(e) => {
              const range = e.target.value;
              const patch = { range };
              if (range === "custom" && (!prefs.filters.from || !prefs.filters.to)) {
                patch.from = data.period?.from || `${data.month || "2026-11"}-01`;
                patch.to = data.period?.to || `${data.month || "2026-11"}-28`;
              }
              updateFilters(patch);
            }}
            className="w-36 sm:w-40"
          >
            {RANGE_OPTIONS.map((r) => (
              <option key={r} value={r}>
                {t.chartsUi.ranges[r]}
              </option>
            ))}
          </Select>

          {prefs.filters.range === "month" && (
            <Select
              compact
              aria-label={t.chartsUi.ranges.month}
              value={prefs.filters.month || data.month || ""}
              onChange={(e) => updateFilters({ month: e.target.value })}
              className="w-32 num"
            >
              {(data.months || [data.month]).filter(Boolean).map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </Select>
          )}

          {prefs.filters.range === "custom" && (
            <div className="flex flex-wrap items-center gap-1.5">
              <Input
                compact
                type="date"
                aria-label={t.chartsUi.fromDate}
                value={prefs.filters.from}
                onChange={(e) => updateFilters({ from: e.target.value })}
                className="w-36 num text-base sm:text-xs"
              />
              <span className="text-faint text-xs">→</span>
              <Input
                compact
                type="date"
                aria-label={t.chartsUi.toDate}
                value={prefs.filters.to}
                onChange={(e) => updateFilters({ to: e.target.value })}
                className="w-36 num text-base sm:text-xs"
              />
            </div>
          )}

          <Select
            compact
            aria-label={t.chartsUi.windowLabel}
            value={prefs.filters.window}
            onChange={(e) => updateFilters({ window: Number(e.target.value) })}
            className="w-24 sm:w-28"
          >
            {WINDOW_OPTIONS.map((w) => (
              <option key={w} value={w}>
                {t.chartsUi.windowOpt(w)}
              </option>
            ))}
          </Select>

          <Button
            size="sm"
            variant={filtersOpen ? "primary" : "secondary"}
            onClick={() => setFiltersOpen((o) => !o)}
            className="sm:hidden ms-auto"
          >
            <span>{t.chartsUi.toggleFilters}</span>
            {activeFilterCount > 0 && <Badge tone="brand">{activeFilterCount}</Badge>}
          </Button>

          {activeFilterCount > 0 && (
            <Button size="sm" variant="ghost" onClick={resetAllFilters} className="hidden sm:inline-flex ms-auto">
              <IconRotateCcw className="w-3.5 h-3.5" />
              <span>{t.chartsUi.resetFilters}</span>
            </Button>
          )}
        </div>

        <div
          className={clsx(
            "flex-wrap items-center gap-2.5 pt-2.5 border-t border-rule",
            filtersOpen ? "flex" : "hidden sm:flex"
          )}
        >
          <div className="inline-flex items-center gap-1">
            {KIND_OPTIONS.map((k) => {
              const active = prefs.filters.kinds.includes(k);
              return (
                <button
                  key={k}
                  type="button"
                  onClick={() => toggleKind(k)}
                  className={clsx(
                    "h-8 px-2.5 rounded-control border text-xs font-medium whitespace-nowrap transition-colors pressable cursor-pointer",
                    active
                      ? "bg-brand-soft text-brand-ink border-brand/35"
                      : "bg-surface text-muted border-control hover:text-ink"
                  )}
                >
                  {t.chartsUi.kindShort[k]}
                </button>
              );
            })}
          </div>

          <Select
            compact
            aria-label={t.chartsUi.accountLabel}
            value={prefs.filters.account}
            onChange={(e) => updateFilters({ account: e.target.value })}
            className="w-36 sm:w-40"
          >
            <option value="">{t.allAccounts}</option>
            {accountsList.map((a) => (
              <option key={a.id} value={a.id}>
                {tr(a.name)}
              </option>
            ))}
          </Select>

          <Select
            compact
            aria-label={t.chartsUi.categoryLabel}
            value={prefs.filters.category}
            onChange={(e) => updateFilters({ category: e.target.value })}
            className="w-36 sm:w-44"
          >
            <option value="">{t.allCategories}</option>
            {categoriesList.map((c) => (
              <option key={c} value={c}>
                {tr(c)}
              </option>
            ))}
          </Select>

          <div className="inline-flex items-center gap-1.5">
            <div className="inline-flex items-center gap-1 bg-raised border border-border rounded-control p-0.5">
              {["mine", "gross"].map((b) => (
                <button
                  key={b}
                  type="button"
                  onClick={() => updateFilters({ basis: b })}
                  className={clsx(
                    "h-7 px-2.5 rounded-[4px] text-xs font-medium whitespace-nowrap transition-colors pressable cursor-pointer",
                    prefs.filters.basis === b
                      ? "bg-surface text-ink border border-border"
                      : "text-muted hover:text-ink border border-transparent"
                  )}
                >
                  {t.chartsUi.basis[b]}
                </button>
              ))}
            </div>
            {data?.basis_formula && (
              <HelpPopover
                align="end"
                title={t.chartsUi.basisLabel}
                body={t.chartsUi.basisFormulaExplain({
                  mine: `${egp(data.basis_formula.mine_spend_pt || 0)} ${t.egp}`,
                  gross: `${egp(data.basis_formula.gross_spend_pt || 0)} ${t.egp}`,
                })}
              />
            )}
          </div>

          <button
            type="button"
            onClick={() => updateFilters({ comparePrev: !prefs.filters.comparePrev })}
            className={clsx(
              "h-8 px-2.5 rounded-control border text-xs font-medium whitespace-nowrap transition-colors pressable cursor-pointer",
              prefs.filters.comparePrev
                ? "bg-brand-soft text-brand-ink border-brand/35"
                : "bg-surface text-muted border-control hover:text-ink"
            )}
          >
            {t.chartsUi.comparePrev}
          </button>

          {activeFilterCount > 0 && (
            <Button size="xs" variant="ghost" onClick={resetAllFilters} className="sm:hidden">
              <IconRotateCcw className="w-3.5 h-3.5" />
              <span>{t.chartsUi.resetFilters}</span>
            </Button>
          )}
        </div>
      </Panel>

      {kpiItems.length > 0 && <DividedStrip items={kpiItems} />}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
        {prefs.widgets
          .filter((w) => w.visible && widgetContent[w.id])
          .map((w) => (
            <div key={w.id} className={w.span === "full" ? "lg:col-span-2 min-w-0" : "lg:col-span-1 min-w-0"}>
              {widgetContent[w.id]}
            </div>
          ))}
      </div>

      <AnalyticsCustomizeSheet
        open={customizeOpen}
        onClose={() => setCustomizeOpen(false)}
        prefs={prefs}
        onUpdatePrefs={updatePrefs}
        onApplyPreset={(presetKey) => updatePrefs(applyPreset(prefs, presetKey))}
        onReset={() => updatePrefs(defaultChartPrefs())}
      />

      <Sheet
        open={Boolean(drill)}
        onClose={() => setDrill(null)}
        title={drill?.label || ""}
        subtitle={drill && !drill.loading ? t.chartsUi.drillCount(drill.entries.length) : ""}
        size="md"
      >
        {drill?.loading ? (
          <SkeletonRows rows={4} />
        ) : drill?.error ? (
          <ErrorBlock
            message={drill.error}
            retry={() => openDrillDown({ type: drill.type, key: drill.key, label: drill.label })}
          />
        ) : (drill?.entries || []).length > 0 ? (
          <div className="divide-y divide-rule -mx-1">
            {drill.entries.map((entry) => {
              const myPt = entry.my_share_pt ?? entry.amount_pt;
              const accountName =
                accountsList.find((a) => a.id === entry.account)?.name || entry.account || "";
              return (
                <button
                  key={entry.id}
                  type="button"
                  onClick={() => setEditingEntry(entry)}
                  className="w-full px-2 py-3 text-start flex items-start justify-between gap-3 rounded-control hover:bg-raised/60 pressable cursor-pointer"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="text-sm font-medium text-ink truncate">
                      {entry.note ? tr(entry.note) : entry.merchant ? tr(entry.merchant) : t.kinds[entry.kind] || entry.kind}
                    </div>
                    <div className="text-xs text-faint flex flex-wrap items-center gap-x-2">
                      <span>{entryWhen(entry)}</span>
                      {entry.category && (
                        <>
                          <span>·</span>
                          <CategoryPath value={entry.category} translate={tr} />
                        </>
                      )}
                      {accountName && (
                        <>
                          <span>·</span>
                          <span>{tr(accountName)}</span>
                        </>
                      )}
                    </div>
                  </div>
                  <MoneyValue pt={myPt} className="text-sm font-semibold text-ink shrink-0" />
                </button>
              );
            })}
          </div>
        ) : (
          <EmptyState message={t.chartsUi.drillEmpty} />
        )}
      </Sheet>

      <EditEntrySheet
        entry={editingEntry}
        accounts={accountsList}
        categories={categoriesList}
        merchants={(data?.top_merchants || []).map((m) => m.name).filter(Boolean)}
        people={data?.filter_options?.people || []}
        goals={data?.goals || []}
        onClose={() => setEditingEntry(null)}
      />
    </div>
  );
}
