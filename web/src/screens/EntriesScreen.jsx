import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { IconCheck, IconDownload, IconImport, IconPlus, IconSearch, IconSliders, IconTrash } from "../components/Icons.jsx";
import {
  Badge,
  Button,
  CategoryPath,
  DividedStrip,
  EmptyState,
  ErrorBlock,
  Input,
  MoneyValue,
  PageHeader,
  Panel,
  Select,
  SkeletonRows,
} from "../components/ui.jsx";
import { api, emitEntryRemoved, emitEntrySaved, onDataChanged, onEntryEnriched, onEntryRemoved, onEntrySaved } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { egp, entryTime, formatNumber, kindTone } from "../lib/money.js";

const EditEntrySheet = lazy(() =>
  import("../components/EntrySheet.jsx").then((m) => ({ default: m.EditEntrySheet })),
);
const BulkActionBar = lazy(() =>
  import("../components/EntriesExtras.jsx").then((m) => ({ default: m.BulkActionBar })),
);
const InlineCategoryPopover = lazy(() =>
  import("../components/EntriesExtras.jsx").then((m) => ({ default: m.InlineCategoryPopover })),
);
const InlineReceiptPreview = lazy(() =>
  import("../components/EntriesExtras.jsx").then((m) => ({ default: m.InlineReceiptPreview })),
);

function matchesSourceFilter(entry, sourceFilter) {
  if (sourceFilter === "all") return true;
  if (sourceFilter === "sms") return entry.source === "sms" || Boolean(entry.sms_matched);
  if (sourceFilter === "screenshot") return entry.source === "screenshot";
  if (sourceFilter === "import") return Boolean(entry.import_id);
  return !entry.import_id && entry.source !== "sms" && entry.source !== "screenshot";
}

function matchesQuickFilter(entry, quick) {
  if (quick === "all") return true;
  if (quick === "uncategorized") {
    return ["free", "fixed", "goal", "refund"].includes(entry.kind) && !entry.category;
  }
  if (quick === "needs_review") {
    return Boolean(entry.category_needs_review);
  }
  if (quick === "expenses") return ["free", "fixed", "goal"].includes(entry.kind);
  if (quick === "income") return entry.kind === "income";
  if (quick === "receipt") return (entry.receipt?.lines?.length || 0) > 0;
  if (quick === "sms") return entry.source === "sms" || Boolean(entry.sms_matched);
  return true;
}

export function EntriesScreen({ onOpenNewEntry, onNavigate }) {
  const { t, tr } = useLanguage();
  const [month, setMonth] = useState("");
  const [monthsList, setMonthsList] = useState([]);
  const [entries, setEntries] = useState([]);
  const [dayTotals, setDayTotals] = useState({});
  const [accounts, setAccounts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [people, setPeople] = useState([]);
  const [goals, setGoals] = useState([]);
  const [search, setSearch] = useState("");
  const [quickFilter, setQuickFilter] = useState("all");
  const [kindFilter, setKindFilter] = useState("all");
  const [catFilter, setCatFilter] = useState("all");
  const [accountFilter, setAccountFilter] = useState("all");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editingEntry, setEditingEntry] = useState(null);
  const [editFocus, setEditFocus] = useState("");
  const [enrichedIds, setEnrichedIds] = useState({});
  const [categorizing, setCategorizing] = useState(false);
  const [selectMode, setSelectMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState([]);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [expandedIds, setExpandedIds] = useState({});
  const [catEditId, setCatEditId] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState("");

  const uncategorizedCount = useMemo(
    () => entries.filter((e) => ["free", "fixed", "goal", "refund"].includes(e.kind) && !e.category).length,
    [entries],
  );
  const needsReviewCount = useMemo(
    () => entries.filter((e) => Boolean(e.category_needs_review)).length,
    [entries],
  );

  const load = useCallback(async () => {
    try {
      setError("");
      const q = month ? `?month=${encodeURIComponent(month)}` : "";
      const [entRes, homeRes, dashRes] = await Promise.all([
        api(`entries${q}`),
        api("home").catch(() => null),
        api("dashboard").catch(() => null),
      ]);
      setEntries(entRes?.entries || []);
      setDayTotals(Object.fromEntries((entRes?.days || []).map((d) => [d.date, d])));
      if (!month && entRes?.month) setMonth(entRes.month);
      if (homeRes?.accounts) setAccounts(homeRes.accounts);
      if (homeRes?.categories) setCategories(homeRes.categories);
      if (homeRes?.people) setPeople(homeRes.people);
      if (homeRes?.goals) setGoals(homeRes.goals);
      if (dashRes?.months) setMonthsList(dashRes.months);
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [month, t.loadFailed]);

  useEffect(() => {
    load();
    return onDataChanged(load);
  }, [load]);

  useEffect(() => {
    const unsubSave = onEntrySaved((entry) => {
      if (month && month !== "all" && entry.date && !entry.date.startsWith(month)) return;
      setEntries((prev) => [entry, ...prev.filter((e) => e.id !== entry.id)]);
    });
    const unsubEnrich = onEntryEnriched((entry) => {
      setEntries((prev) => prev.map((e) => (e.id === entry.id ? { ...e, ...entry } : e)));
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
      setEntries((prev) => prev.filter((e) => e.id !== id));
    });
    return () => {
      unsubSave();
      unsubEnrich();
      unsubRemove();
    };
  }, [month]);

  const accountMap = useMemo(
    () => Object.fromEntries(accounts.map((a) => [a.id, a.name])),
    [accounts],
  );

  const allCategoryChoices = useMemo(() => {
    const s = new Set(categories);
    for (const e of entries) {
      if (e.category) s.add(e.category);
    }
    return Array.from(s).sort();
  }, [categories, entries]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return entries.filter((e) => {
      if (!matchesQuickFilter(e, quickFilter)) return false;
      if (kindFilter !== "all" && e.kind !== kindFilter) return false;
      if (accountFilter !== "all" && e.account !== accountFilter && e.to_account !== accountFilter) return false;
      if (!matchesSourceFilter(e, sourceFilter)) return false;
      if (catFilter !== "all") {
        if (catFilter === "__none__") {
          if (e.category) return false;
        } else if (e.category !== catFilter && !String(e.category || "").startsWith(`${catFilter} › `)) {
          return false;
        }
      }
      if (q) {
        const hay = [
          e.note,
          tr(e.note),
          e.merchant,
          tr(e.merchant),
          e.category,
          tr(e.category),
          accountMap[e.account],
          tr(accountMap[e.account]),
          ...(e.shares || []).map((s) => `${s.name} ${s.person}`),
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [entries, quickFilter, kindFilter, accountFilter, sourceFilter, catFilter, search, accountMap, tr]);

  const summary = useMemo(() => {
    let spentPt = 0;
    let incomePt = 0;
    let freePt = 0;
    for (const e of filtered) {
      const share = e.my_share_pt ?? e.amount_pt ?? 0;
      if (e.kind === "income") {
        incomePt += e.amount_pt ?? 0;
      } else if (e.kind === "refund") {
        spentPt -= share;
        freePt -= share;
      } else if (e.kind === "free") {
        spentPt += share;
        freePt += share;
      } else if (e.kind === "fixed" || e.kind === "goal") {
        spentPt += share;
      }
    }
    return { spentPt, incomePt, freePt, count: filtered.length };
  }, [filtered]);

  const advancedActiveCount =
    (kindFilter !== "all" ? 1 : 0) +
    (catFilter !== "all" ? 1 : 0) +
    (accountFilter !== "all" ? 1 : 0) +
    (sourceFilter !== "all" ? 1 : 0);
  const hasFilters = Boolean(search || quickFilter !== "all" || advancedActiveCount > 0);

  function clearAllFilters() {
    setSearch("");
    setQuickFilter("all");
    setKindFilter("all");
    setCatFilter("all");
    setAccountFilter("all");
    setSourceFilter("all");
  }

  const groupedDays = useMemo(() => {
    const groups = new Map();
    for (const entry of filtered) {
      const day = entry.date || "";
      if (!groups.has(day)) groups.set(day, []);
      groups.get(day).push(entry);
    }
    return Array.from(groups.entries())
      .sort(([a], [b]) => b.localeCompare(a))
      .map(([day, list]) => ({
        date: day,
        items: [...list].sort((a, b) => entryTime(b).localeCompare(entryTime(a))),
      }));
  }, [filtered]);

  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds]);

  function toggleSelected(id) {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  function showUndoToast(label, runId) {
    if (!runId) return;
    toast.success(label, {
      duration: 5000,
      action: {
        label: t.undo,
        onClick: async () => {
          try {
            await api(`runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
            await load();
          } catch {
            toast.error(t.chatUi.failed);
          }
        },
      },
    });
  }

  async function quickDelete(entry) {
    if (confirmDeleteId !== entry.id) {
      setConfirmDeleteId(entry.id);
      return;
    }
    setConfirmDeleteId("");
    try {
      await api(`entries/${encodeURIComponent(entry.id)}`, { method: "DELETE" });
      emitEntryRemoved(entry.id);
      toast.success(t.deleted || t.saved, {
        duration: 4500,
        action: {
          label: t.undo,
          onClick: async () => {
            try {
              await api(`entries/${encodeURIComponent(entry.id)}/restore`, { method: "POST" });
              emitEntrySaved(entry);
            } catch {
              toast.error(t.chatUi?.failed || t.retry);
            }
          },
        },
      });
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function saveInlineCategory(entry, category) {
    try {
      const res = await api(`entries/${encodeURIComponent(entry.id)}`, {
        method: "PATCH",
        body: { category },
      });
      if (res?.entry) emitEntrySaved(res.entry);
      setCatEditId("");
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function handleBulkCategorize(category) {
    if (!selectedIds.length) return;
    setBulkBusy(true);
    try {
      const res = await api("entries/bulk", {
        method: "POST",
        body: { action: "categorize", ids: selectedIds, category },
      });
      setSelectedIds([]);
      setSelectMode(false);
      await load();
      showUndoToast(t.entriesUi.bulkCategorizeDone(res?.count ?? res?.updated ?? 0), res?.undo?.run_id);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBulkBusy(false);
    }
  }

  async function handleBulkAiCategorize() {
    if (!selectedIds.length) return;
    setBulkBusy(true);
    try {
      const res = await api("entries/bulk", {
        method: "POST",
        body: { action: "categorize", ids: selectedIds },
      });
      setSelectedIds([]);
      setSelectMode(false);
      await load();
      showUndoToast(t.entriesUi.aiCategorizeDone(res?.count ?? 0), res?.undo?.run_id);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBulkBusy(false);
    }
  }

  async function suggestInlineCategory(entry) {
    try {
      const res = await api(`entries/${encodeURIComponent(entry.id)}/categorize`, { method: "POST" });
      if (!res?.category) toast.message(t.categorizeNone);
      return res?.category || "";
    } catch {
      toast.error(t.chatUi.failed);
      return "";
    }
  }

  async function handleBulkDelete() {
    if (!selectedIds.length) return;
    setBulkBusy(true);
    try {
      const res = await api("entries/bulk", {
        method: "POST",
        body: { action: "delete", ids: selectedIds },
      });
      setSelectedIds([]);
      setSelectMode(false);
      await load();
      showUndoToast(t.entriesUi.bulkDeleteDone(res?.count ?? res?.deleted ?? 0), res?.undo?.run_id);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBulkBusy(false);
    }
  }

  const quickChips = [
    ["all", t.entriesUi.quick.all],
    ["uncategorized", t.entriesUi.quick.uncategorized],
    ["needs_review", `${t.entriesUi.quick.needsReview}${needsReviewCount ? ` (${needsReviewCount})` : ""}`],
    ["expenses", t.entriesUi.quick.expenses],
    ["income", t.entriesUi.quick.income],
    ["receipt", t.entriesUi.quick.withReceipt],
    ["sms", t.entriesUi.quick.sms],
  ];

  const merchantsList = useMemo(
    () => Array.from(new Set(entries.map((e) => e.receipt?.merchant || e.merchant).filter(Boolean))),
    [entries],
  );

  return (
    <div className="space-y-4">
      <PageHeader
        title={t.nav.entries}
        subtitle={t.navDesc.entries}
        meta={t.filteredCount(filtered.length)}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {uncategorizedCount > 0 && (
              <Button
                size="sm"
                variant="secondary"
                disabled={categorizing}
                onClick={async () => {
                  setCategorizing(true);
                  try {
                    const res = await api("entries/categorize", {
                      method: "POST",
                      body: { month: month || "all" },
                    });
                    await load();
                    if (res?.count > 0) {
                      showUndoToast(t.categorizedCount(res.count), res?.undo?.run_id);
                    } else {
                      toast.message(t.categorizeNone);
                    }
                  } catch {
                    toast.error(t.chatUi.failed);
                  } finally {
                    setCategorizing(false);
                  }
                }}
              >
                <span>{t.categorizeCount(uncategorizedCount)}</span>
              </Button>
            )}
            <Button size="sm" variant="secondary" onClick={() => onNavigate("import")}>
              <IconImport className="w-4 h-4" />
              <span>{t.importUi.open}</span>
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                window.location.href = `/api/export?month=${encodeURIComponent(month || "all")}`;
              }}
            >
              <IconDownload className="w-4 h-4" />
              <span>{t.exportCsv}</span>
            </Button>
            <Button size="sm" variant="primary" onClick={onOpenNewEntry}>
              <IconPlus className="w-4 h-4" />
              <span>{t.addEntry}</span>
            </Button>
          </div>
        }
      />

      <DividedStrip
        items={[
          { label: t.entriesUi.spentLabel, value: `${egp(summary.spentPt)} ${t.egp}`, tone: "ink" },
          { label: t.entriesUi.incomeLabel, value: `${egp(summary.incomePt)} ${t.egp}`, tone: "positive" },
          { label: t.entriesUi.freeLabel, value: `${egp(summary.freePt)} ${t.egp}`, tone: "ink" },
          { label: t.entriesUi.countLabel, value: formatNumber(summary.count), tone: "muted" },
        ]}
      />

      {/* Compact Filter Bar + Quick Chips */}
      <Panel padding="p-3.5" className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex-1 min-w-[200px] relative">
            <IconSearch className="w-4 h-4 text-faint absolute top-1/2 -translate-y-1/2 start-3 pointer-events-none" />
            <Input
              compact
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t.searchEntries}
              className="ps-9"
            />
          </div>

          <div className="w-36 sm:w-40">
            <Select compact value={month || "all"} onChange={(e) => setMonth(e.target.value)}>
              <option value="all">{t.allMonths}</option>
              {monthsList.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </Select>
          </div>

          <Button
            size="sm"
            variant={filtersOpen || advancedActiveCount > 0 ? "secondary" : "ghost"}
            onClick={() => setFiltersOpen((v) => !v)}
          >
            <IconSliders className="w-4 h-4" />
            <span>{t.entriesUi.filters}</span>
            {advancedActiveCount > 0 && <Badge tone="brand">{advancedActiveCount}</Badge>}
          </Button>

          <Button
            size="sm"
            variant={selectMode ? "secondary" : "ghost"}
            onClick={() => {
              setSelectMode((v) => !v);
              setSelectedIds([]);
            }}
          >
            <span>{selectMode ? t.entriesUi.cancelSelect : t.entriesUi.select}</span>
          </Button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            {quickChips.map(([id, label]) => {
              const active = quickFilter === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => setQuickFilter(id)}
                  className={`px-2.5 py-1 rounded-full text-xs font-medium transition-colors border ${
                    active
                      ? "bg-brand text-brand-ink border-brand"
                      : "bg-ground text-muted border-border hover:text-ink"
                  }`}
                >
                  {label}
                </button>
              );
            })}
          </div>

          {hasFilters && (
            <button
              type="button"
              onClick={clearAllFilters}
              className="text-xs text-brand hover:underline font-medium"
            >
              {t.clearFilters}
            </button>
          )}
        </div>

        {(filtersOpen || advancedActiveCount > 0) && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 pt-2.5 border-t border-rule">
            <Select compact value={kindFilter} onChange={(e) => setKindFilter(e.target.value)}>
              <option value="all">{t.allKinds}</option>
              {Object.entries(t.kinds).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </Select>

            <Select compact value={catFilter} onChange={(e) => setCatFilter(e.target.value)}>
              <option value="all">{t.allCategories}</option>
              <option value="__none__">{t.uncategorized}</option>
              {allCategoryChoices.map((c) => (
                <option key={c} value={c}>
                  {tr(c)}
                </option>
              ))}
            </Select>

            <Select compact value={accountFilter} onChange={(e) => setAccountFilter(e.target.value)}>
              <option value="all">{t.allAccounts}</option>
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {tr(a.name)}
                </option>
              ))}
            </Select>

            <Select compact value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)}>
              <option value="all">{t.entriesUi.sources.all}</option>
              <option value="sms">{t.entriesUi.sources.sms}</option>
              <option value="manual">{t.entriesUi.sources.manual}</option>
              <option value="screenshot">{t.entriesUi.sources.screenshot}</option>
              <option value="import">{t.entriesUi.sources.import}</option>
            </Select>
          </div>
        )}
      </Panel>

      {selectMode && selectedIds.length > 0 && (
        <Suspense fallback={null}>
          <BulkActionBar
            selectedCount={selectedIds.length}
            categories={allCategoryChoices}
            onBulkCategorize={handleBulkCategorize}
            onBulkAiCategorize={handleBulkAiCategorize}
            onBulkDelete={handleBulkDelete}
            onClearSelection={() => {
              setSelectedIds([]);
              setSelectMode(false);
            }}
            busy={bulkBusy}
          />
        </Suspense>
      )}

      {error && <ErrorBlock message={error} onRetry={load} />}

      {loading && entries.length === 0 ? (
        <Panel>
          <SkeletonRows rows={6} />
        </Panel>
      ) : filtered.length === 0 ? (
        <EmptyState
          message={hasFilters ? t.noMatches : t.noEntries}
          action={
            hasFilters ? (
              <Button size="sm" onClick={clearAllFilters}>
                {t.clearFilters}
              </Button>
            ) : (
              <Button size="sm" variant="primary" onClick={onOpenNewEntry}>
                {t.addEntry}
              </Button>
            )
          }
        />
      ) : (
        <div className="space-y-4">
          {groupedDays.map((group) => {
            const apiDay = dayTotals[group.date];
            return (
              <Panel key={group.date} padding="p-0">
                <div className="sticky top-0 z-10 bg-surface/95 backdrop-blur border-b border-rule px-4 py-2.5 flex items-center justify-between gap-2 rounded-t-panel">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-ink num" dir="ltr">
                      {group.date || "—"}
                    </span>
                    <span className="text-[11px] text-faint num">({group.items.length})</span>
                  </div>
                  {!hasFilters && apiDay && (
                    <div className="text-xs text-muted flex items-center gap-1.5">
                      <span>{t.dayFreeTotal}:</span>
                      <MoneyValue pt={apiDay.free_pt || 0} className="font-semibold text-ink" />
                    </div>
                  )}
                </div>

                <div className="divide-y divide-rule">
                  {group.items.map((entry) => {
                    const isInflow = entry.kind === "income" || entry.kind === "from_person" || entry.kind === "refund";
                    const myPt = entry.my_share_pt ?? entry.amount_pt;
                    const timeStr = entryTime(entry);
                    const receiptCount = entry.receipt?.lines?.length || 0;
                    const merchant = entry.merchant ? tr(entry.merchant) : "";
                    const note = entry.note ? tr(entry.note) : "";
                    const primaryLabel = note || merchant || t.kinds[entry.kind] || entry.kind;
                    const accountLabel = tr(accountMap[entry.account] || entry.account || "");
                    const toLabel = entry.to_account
                      ? ` → ${tr(accountMap[entry.to_account] || entry.to_account)}`
                      : "";
                    const canCategorize = ["free", "fixed", "goal", "refund"].includes(entry.kind);
                    const isChecked = selectedSet.has(entry.id);
                    const isExpanded = Boolean(expandedIds[entry.id]);
                    const isEditingCat = catEditId === entry.id;
                    const isConfirmDel = confirmDeleteId === entry.id;

                    return (
                      <div key={entry.id} className="px-4 py-3 hover:bg-raised/40 transition-colors">
                        <div
                          role="button"
                          tabIndex={0}
                          onClick={() => {
                            if (selectMode) {
                              toggleSelected(entry.id);
                            } else {
                              setConfirmDeleteId("");
                              setEditFocus("");
                              setEditingEntry(entry);
                            }
                          }}
                          onKeyDown={(ev) => {
                            if (ev.key === "Enter" || ev.key === " ") {
                              ev.preventDefault();
                              if (selectMode) {
                                toggleSelected(entry.id);
                              } else {
                                setConfirmDeleteId("");
                                setEditFocus("");
                                setEditingEntry(entry);
                              }
                            }
                          }}
                          className="w-full text-start flex items-start justify-between gap-3 cursor-pointer"
                        >
                          {selectMode && (
                            <input
                              type="checkbox"
                              checked={isChecked}
                              onChange={() => toggleSelected(entry.id)}
                              onClick={(ev) => ev.stopPropagation()}
                              className="mt-1 w-4 h-4 accent-brand shrink-0"
                            />
                          )}

                          <div className="min-w-0 flex-1 space-y-1">
                            <div className="flex flex-wrap items-center gap-1.5">
                              {timeStr && (
                                <span className="text-xs text-faint num shrink-0" dir="ltr">
                                  {timeStr}
                                </span>
                              )}
                              <span className="text-sm font-medium text-ink truncate">
                                {primaryLabel}
                              </span>
                              {merchant && note && merchant.toLowerCase() !== note.toLowerCase() && (
                                <Badge tone="neutral">{merchant}</Badge>
                              )}
                              {entry.kind !== "free" && (
                                <Badge tone={kindTone(entry.kind)}>{t.kinds[entry.kind] || entry.kind}</Badge>
                              )}
                              {entry.source === "sms" && <Badge tone="brand">{t.bankSmsBadge}</Badge>}
                              {entry.sms_matched && <Badge tone="positive">{t.matchedBadge}</Badge>}
                              {(entry.reimbursed_by || entry.reimbursed_of) && (
                                <Badge tone="positive">{t.reimbursedBadge}</Badge>
                              )}
                              {entry.shares?.length > 0 && <Badge tone="neutral">{t.splitBadge}</Badge>}
                              {receiptCount > 0 && (
                                <button
                                  type="button"
                                  onClick={(ev) => {
                                    ev.stopPropagation();
                                    setExpandedIds((prev) => ({ ...prev, [entry.id]: !prev[entry.id] }));
                                  }}
                                  className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium border border-border bg-ground hover:border-brand text-muted hover:text-brand"
                                >
                                  {t.itemsCount(receiptCount)}
                                </button>
                              )}
                            </div>

                            <div className="text-xs text-faint flex flex-wrap items-center gap-x-2 gap-y-1">
                              {entry.category ? (
                                <button
                                  type="button"
                                  onClick={(ev) => {
                                    ev.stopPropagation();
                                    if (!canCategorize) return;
                                    setCatEditId((cur) => (cur === entry.id ? "" : entry.id));
                                  }}
                                  className="hover:text-brand text-start"
                                >
                                  <CategoryPath
                                    value={entry.category}
                                    translate={tr}
                                    className={enrichedIds[entry.id] ? "fade-in" : ""}
                                  />
                                </button>
                              ) : (
                                canCategorize && (
                                  <button
                                    type="button"
                                    onClick={(ev) => {
                                      ev.stopPropagation();
                                      setCatEditId((cur) => (cur === entry.id ? "" : entry.id));
                                    }}
                                    className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium border border-dashed border-brand/50 text-brand hover:bg-brand/10"
                                  >
                                    {t.uncategorized}
                                  </button>
                                )
                              )}
                              {entry.category_needs_review && (
                                <Badge tone="warning">
                                  {t.entriesUi.quick.needsReview}
                                  {entry.category_confidence ? ` ${Math.round(entry.category_confidence * 100)}%` : ""}
                                </Badge>
                              )}
                              {accountLabel && (
                                <span>
                                  {entry.category || canCategorize ? "· " : ""}
                                  {accountLabel}
                                  {toLabel}
                                </span>
                              )}
                              {entry.shares?.length > 0 && (
                                <span>
                                  · {entry.shares.map((s) => tr(s.name || s.person)).join(" · ")}
                                </span>
                              )}
                            </div>
                          </div>

                          <div className="flex items-start gap-2 shrink-0">
                            <div className="text-end">
                              <div
                                className={`num text-sm font-semibold ${
                                  isInflow ? "text-positive" : "text-ink"
                                }`}
                                dir="ltr"
                              >
                                {isInflow ? `+${egp(myPt)}` : egp(myPt)}
                              </div>
                              {myPt !== entry.amount_pt && (
                                <div className="text-[11px] text-faint num" dir="ltr">
                                  / {egp(entry.amount_pt)}
                                </div>
                              )}
                            </div>

                            {!selectMode && (
                              <button
                                type="button"
                                aria-label={isConfirmDel ? t.confirmDelete : t.delete}
                                title={isConfirmDel ? t.entriesUi.confirmQuickDelete : t.delete}
                                onClick={(ev) => {
                                  ev.stopPropagation();
                                  quickDelete(entry);
                                }}
                                className={`h-7 px-1.5 inline-flex items-center justify-center rounded-control transition-colors ${
                                  isConfirmDel
                                    ? "bg-negative text-white text-[11px] font-medium"
                                    : "text-faint hover:text-negative hover:bg-raised"
                                }`}
                              >
                                {isConfirmDel ? <IconCheck className="w-3.5 h-3.5" /> : <IconTrash className="w-3.5 h-3.5" />}
                              </button>
                            )}
                          </div>
                        </div>

                        {isExpanded && entry.receipt && (
                          <Suspense fallback={null}>
                            <InlineReceiptPreview receipt={entry.receipt} tr={tr} t={t} />
                          </Suspense>
                        )}

                        {isEditingCat && (
                          <Suspense fallback={null}>
                            <InlineCategoryPopover
                              entry={entry}
                              categories={allCategoryChoices}
                              tr={tr}
                              t={t}
                              onPick={(cat) => saveInlineCategory(entry, cat)}
                              onSuggest={() => suggestInlineCategory(entry)}
                              onClose={() => setCatEditId("")}
                            />
                          </Suspense>
                        )}
                      </div>
                    );
                  })}
                </div>
              </Panel>
            );
          })}
        </div>
      )}

      {editingEntry && (
        <Suspense fallback={null}>
          <EditEntrySheet
            entry={editingEntry}
            focusField={editFocus}
            accounts={accounts}
            categories={allCategoryChoices}
            merchants={merchantsList}
            people={people}
            goals={goals}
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
