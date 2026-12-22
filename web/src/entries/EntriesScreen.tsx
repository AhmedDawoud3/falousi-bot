import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import {
  api,
  dataChangedMatches,
  emitEntryRemoved,
  emitEntrySaved,
  getCached,
  onDataChanged,
  onEntryEnriched,
  onEntryRemoved,
  onEntrySaved,
} from "@/api/api";
import { merchantName } from "@/categories/merchantLabel";
import { useLanguage } from "@/i18n";
import type { DashboardData, EntriesResponse, HomeData } from "@/types/api";
import type { Account, Entry, Goal, PersonItem, TabId } from "@/types/domain";
import { entryTime } from "@/ui/money";
import { Button, EmptyState, ErrorBlock, Panel, SkeletonRows } from "@/ui/ui";
import type { MerchantOptionItem } from "./EditEntryFields";
import { EntriesFilterBar, type MerchantFilterOption } from "./EntriesFilterBar";
import { EntriesHeader } from "./EntriesHeader";
import { type DayTotal, EntriesList, type GroupedDay } from "./EntriesList";
import { entryCategorySlices } from "./entryCategories";
import { filterEntries, summarizeEntries } from "./entryFilters";
import type { ReceiptPayload } from "./receiptDraft";

const EditEntrySheet = lazy(() =>
  import("./EntrySheet").then((m) => ({ default: m.EditEntrySheet })),
);
const BulkActionBar = lazy(() =>
  import("./EntriesExtras").then((m) => ({ default: m.BulkActionBar })),
);
const InlineCategoryPopover = lazy(() =>
  import("./EntriesExtras").then((m) => ({ default: m.InlineCategoryPopover })),
);
const InlineReceiptPreview = lazy(() =>
  import("./EntriesExtras").then((m) => ({ default: m.InlineReceiptPreview })),
);

interface EntriesHomePayload extends HomeData {
  merchant_items?: MerchantOptionItem[];
}

interface EntriesDashboardPayload extends DashboardData {
  months?: string[];
}

interface MutationResult {
  entry?: Entry;
  count?: number;
  updated?: number;
  deleted?: number;
  category?: string;
  undo?: { run_id?: string };
}

export interface EntriesScreenProps {
  onOpenNewEntry: () => void;
  onNavigate: (tab: TabId) => void;
}

export function EntriesScreen({ onOpenNewEntry, onNavigate }: EntriesScreenProps) {
  const { lang, t, tr } = useLanguage();
  const initialEntries = getCached<EntriesResponse>("entries")?.data || null;
  const initialHome = getCached<EntriesHomePayload>("home")?.data || null;
  const initialDash = getCached<EntriesDashboardPayload>("dashboard")?.data || null;
  const [selectedMonth, setSelectedMonth] = useState("");
  const [resolvedMonth, setResolvedMonth] = useState(() => initialEntries?.month || "");
  const month = selectedMonth || resolvedMonth;
  const [monthsList, setMonthsList] = useState<string[]>(() => initialDash?.months || []);
  const [entries, setEntries] = useState<Entry[]>(() => initialEntries?.entries || []);
  const [dayTotals, setDayTotals] = useState<Record<string, DayTotal>>(() =>
    Object.fromEntries((initialEntries?.days || []).map((d) => [d.date, d])),
  );
  const [accounts, setAccounts] = useState<Account[]>(() => initialHome?.accounts || []);
  const [categories, setCategories] = useState<string[]>(
    () => (initialHome?.categories as unknown as string[]) || [],
  );
  const [merchantItems, setMerchantItems] = useState<MerchantOptionItem[]>(
    () => initialHome?.merchant_items || [],
  );
  const [people, setPeople] = useState<PersonItem[]>(() => initialHome?.people || []);
  const [goals, setGoals] = useState<Goal[]>(() => initialHome?.goals || []);
  const [search, setSearch] = useState("");
  const [quickFilter, setQuickFilter] = useState("all");
  const [kindFilter, setKindFilter] = useState("all");
  const [catFilter, setCatFilter] = useState("all");
  const [accountFilter, setAccountFilter] = useState("all");
  const [merchantFilter, setMerchantFilter] = useState("all");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [loading, setLoading] = useState(() => !initialEntries);
  const [error, setError] = useState("");
  const [editingEntry, setEditingEntry] = useState<Entry | null>(null);
  const [editFocus, setEditFocus] = useState("");
  const [enrichedIds, setEnrichedIds] = useState<Record<string, boolean>>({});
  const [categorizing, setCategorizing] = useState(false);
  const [selectMode, setSelectMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});
  const [catEditId, setCatEditId] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState("");

  const uncategorizedCount = useMemo(
    () =>
      entries.filter(
        (e) =>
          ["free", "fixed", "goal", "refund"].includes(e.kind || "") &&
          entryCategorySlices(e).hasUncategorized,
      ).length,
    [entries],
  );
  const needsReviewCount = useMemo(
    () => entries.filter((e) => Boolean(e.category_needs_review)).length,
    [entries],
  );

  const load = useCallback(async () => {
    try {
      setError("");
      const q = selectedMonth ? `?month=${encodeURIComponent(selectedMonth)}` : "";
      const [entRes, homeRes, dashRes] = await Promise.all([
        api<EntriesResponse>(`entries${q}`),
        api<EntriesHomePayload>("home").catch(() => null),
        api<EntriesDashboardPayload>("dashboard").catch(() => null),
      ]);
      setEntries(entRes?.entries || []);
      setDayTotals(Object.fromEntries((entRes?.days || []).map((d) => [d.date, d])));
      if (!selectedMonth && entRes?.month) setResolvedMonth(entRes.month);
      if (homeRes?.accounts) setAccounts(homeRes.accounts);
      if (homeRes?.categories) setCategories(homeRes.categories as unknown as string[]);
      if (homeRes?.merchant_items) setMerchantItems(homeRes.merchant_items);
      if (homeRes?.people) setPeople(homeRes.people);
      if (homeRes?.goals) setGoals(homeRes.goals);
      if (dashRes?.months) setMonthsList(dashRes.months);
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [selectedMonth, t.loadFailed]);

  useEffect(() => {
    load();
    return onDataChanged((e) => {
      if (
        dataChangedMatches(e, [
          "entries",
          "home",
          "merchants",
          "categories",
          "accounts",
          "people",
          "settings",
          "restore",
        ])
      ) {
        load();
      }
    });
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
    const s = new Set<string>(categories);
    for (const e of entries) {
      if (e.category) s.add(e.category);
      for (const ln of e.receipt?.lines || []) {
        if (ln.category) s.add(ln.category);
      }
    }
    return Array.from(s).sort();
  }, [categories, entries]);

  const merchantOptions = useMemo<MerchantFilterOption[]>(() => {
    const byKey = new Map<string, MerchantFilterOption>();
    const knownNames = new Set<string>();
    for (const m of merchantItems) {
      if (!m) continue;
      const id = String(m.id || m.key || "").trim();
      const label = merchantName(m, lang);
      if (!id && !label) continue;
      const names = [m.name, m.name_en, m.name_ar, ...(m.aliases || [])]
        .filter(Boolean)
        .map((s) => String(s).toLowerCase());
      for (const n of names) knownNames.add(n);
      byKey.set(id || label.toLowerCase(), {
        value: id || label.toLowerCase(),
        label: label || id,
        names: new Set(names),
      });
    }
    for (const e of entries) {
      const raw = String(e.receipt?.merchant || e.merchant || "").trim();
      const id = String(e.merchant_id || "").trim();
      const key = id || raw.toLowerCase();
      if (!key || byKey.has(key) || (raw && !id && knownNames.has(raw.toLowerCase()))) continue;
      const label =
        merchantName(
          { name: raw, name_en: e.merchant_name_en, name_ar: e.merchant_name_ar },
          lang,
        ) || id;
      byKey.set(key, {
        value: key,
        label,
        names: new Set([raw.toLowerCase()].filter(Boolean)),
      });
    }
    return Array.from(byKey.values()).sort((a, b) => a.label.localeCompare(b.label));
  }, [merchantItems, entries, lang]);

  const filtered = useMemo(() => {
    const base = filterEntries(entries, {
      quickFilter,
      kindFilter,
      accountFilter,
      sourceFilter,
      catFilter,
      search,
      accountMap,
      tr,
    });
    if (merchantFilter === "all") return base;
    const selected = merchantOptions.find((m) => m.value === merchantFilter);
    const names = selected?.names || new Set([merchantFilter.toLowerCase()]);
    return base.filter((e) => {
      if (e.merchant_id && e.merchant_id === merchantFilter) return true;
      const raw = String(e.receipt?.merchant || e.merchant || "")
        .trim()
        .toLowerCase();
      return Boolean(raw && names.has(raw));
    });
  }, [
    entries,
    quickFilter,
    kindFilter,
    accountFilter,
    merchantFilter,
    merchantOptions,
    sourceFilter,
    catFilter,
    search,
    accountMap,
    tr,
  ]);

  const summary = useMemo(() => summarizeEntries(filtered), [filtered]);

  const advancedActiveCount =
    (kindFilter !== "all" ? 1 : 0) +
    (catFilter !== "all" ? 1 : 0) +
    (accountFilter !== "all" ? 1 : 0) +
    (merchantFilter !== "all" ? 1 : 0) +
    (sourceFilter !== "all" ? 1 : 0);
  const hasFilters = Boolean(search || quickFilter !== "all" || advancedActiveCount > 0);

  function clearAllFilters() {
    setSearch("");
    setQuickFilter("all");
    setKindFilter("all");
    setCatFilter("all");
    setAccountFilter("all");
    setMerchantFilter("all");
    setSourceFilter("all");
  }

  const groupedDays = useMemo<GroupedDay[]>(() => {
    const groups = new Map<string, Entry[]>();
    for (const entry of filtered) {
      const day = entry.date || "";
      const list = groups.get(day);
      if (list) list.push(entry);
      else groups.set(day, [entry]);
    }
    return Array.from(groups.entries())
      .sort(([a], [b]) => b.localeCompare(a))
      .map(([day, list]) => ({
        date: day,
        items: [...list].sort((a, b) => entryTime(b).localeCompare(entryTime(a))),
      }));
  }, [filtered]);

  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds]);

  const toggleSelected = useCallback((id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }, []);

  function showUndoToast(label: string, runId?: string) {
    if (!runId) return;
    toast.success(label, {
      duration: 5000,
      action: {
        label: t.undo,
        onClick: async () => {
          try {
            await api(`runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
          } catch {
            toast.error(t.chatUi.failed);
          }
        },
      },
    });
  }

  async function quickDelete(entry: Entry) {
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

  async function saveInlineCategory(entry: Entry, category: string) {
    try {
      const res = await api<MutationResult>(`entries/${encodeURIComponent(entry.id)}`, {
        method: "PATCH",
        body: { category },
      });
      if (res?.entry) emitEntrySaved(res.entry);
      setCatEditId("");
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function saveInlineSplit(entry: Entry, fallbackCategory: string, receipt: ReceiptPayload) {
    try {
      const res = await api<MutationResult>(`entries/${encodeURIComponent(entry.id)}`, {
        method: "PATCH",
        body: { category: fallbackCategory, receipt },
      });
      if (res?.entry) emitEntrySaved(res.entry);
      setCatEditId("");
      showUndoToast(t.saved, res?.undo?.run_id);
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function handleBulkCategorize(category: string) {
    if (!selectedIds.length) return;
    setBulkBusy(true);
    try {
      const res = await api<MutationResult>("entries/bulk", {
        method: "POST",
        body: { action: "categorize", ids: selectedIds, category },
      });
      setSelectedIds([]);
      setSelectMode(false);
      showUndoToast(
        t.entriesUi.bulkCategorizeDone(res?.count ?? res?.updated ?? 0),
        res?.undo?.run_id,
      );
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
      const res = await api<MutationResult>("entries/bulk", {
        method: "POST",
        body: { action: "categorize", ids: selectedIds },
      });
      setSelectedIds([]);
      setSelectMode(false);
      showUndoToast(t.entriesUi.aiCategorizeDone(res?.count ?? 0), res?.undo?.run_id);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBulkBusy(false);
    }
  }

  async function suggestInlineCategory(entry: Entry): Promise<string> {
    try {
      const res = await api<MutationResult>(`entries/${encodeURIComponent(entry.id)}/categorize`, {
        method: "POST",
      });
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
      const res = await api<MutationResult>("entries/bulk", {
        method: "POST",
        body: { action: "delete", ids: selectedIds },
      });
      setSelectedIds([]);
      setSelectMode(false);
      showUndoToast(t.entriesUi.bulkDeleteDone(res?.count ?? res?.deleted ?? 0), res?.undo?.run_id);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBulkBusy(false);
    }
  }

  const quickChips: Array<[string, string]> = [
    ["all", t.entriesUi.quick.all],
    ["uncategorized", t.entriesUi.quick.uncategorized],
    [
      "needs_review",
      `${t.entriesUi.quick.needsReview}${needsReviewCount ? ` (${needsReviewCount})` : ""}`,
    ],
    ["expenses", t.entriesUi.quick.expenses],
    ["income", t.entriesUi.quick.income],
    ["receipt", t.entriesUi.quick.withReceipt],
    ["sms", t.entriesUi.quick.sms],
  ];

  const merchantsList = useMemo(
    () =>
      Array.from(
        new Set(
          entries
            .map((e) => e.receipt?.merchant || e.merchant)
            .filter((v): v is string => Boolean(v)),
        ),
      ),
    [entries],
  );

  return (
    <div className="space-y-4">
      <EntriesHeader
        filteredCount={filtered.length}
        uncategorizedCount={uncategorizedCount}
        categorizing={categorizing}
        setCategorizing={setCategorizing}
        month={month}
        showUndoToast={showUndoToast}
        onNavigate={onNavigate}
        onOpenNewEntry={onOpenNewEntry}
        summary={summary}
      />

      {/* Compact Filter Bar + Quick Chips */}
      <EntriesFilterBar
        search={search}
        setSearch={setSearch}
        month={month}
        setMonth={setSelectedMonth}
        monthsList={monthsList}
        filtersOpen={filtersOpen}
        setFiltersOpen={setFiltersOpen}
        advancedActiveCount={advancedActiveCount}
        selectMode={selectMode}
        setSelectMode={setSelectMode}
        setSelectedIds={setSelectedIds}
        quickChips={quickChips}
        quickFilter={quickFilter}
        setQuickFilter={setQuickFilter}
        hasFilters={hasFilters}
        clearAllFilters={clearAllFilters}
        kindFilter={kindFilter}
        setKindFilter={setKindFilter}
        catFilter={catFilter}
        setCatFilter={setCatFilter}
        allCategoryChoices={allCategoryChoices}
        accountFilter={accountFilter}
        setAccountFilter={setAccountFilter}
        accounts={accounts}
        merchantFilter={merchantFilter}
        setMerchantFilter={setMerchantFilter}
        merchantOptions={merchantOptions}
        sourceFilter={sourceFilter}
        setSourceFilter={setSourceFilter}
      />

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
        <EntriesList
          groupedDays={groupedDays}
          dayTotals={dayTotals}
          hasFilters={hasFilters}
          resetKey={`${month}|${quickFilter}|${kindFilter}|${catFilter}|${accountFilter}|${merchantFilter}|${sourceFilter}|${search}`}
          selectMode={selectMode}
          selectedSet={selectedSet}
          expandedIds={expandedIds}
          catEditId={catEditId}
          confirmDeleteId={confirmDeleteId}
          accountMap={accountMap}
          allCategoryChoices={allCategoryChoices}
          enrichedIds={enrichedIds}
          toggleSelected={toggleSelected}
          setExpandedIds={setExpandedIds}
          setCatEditId={setCatEditId}
          setConfirmDeleteId={setConfirmDeleteId}
          setEditFocus={setEditFocus}
          setEditingEntry={setEditingEntry}
          quickDelete={quickDelete}
          saveInlineCategory={saveInlineCategory}
          saveInlineSplit={saveInlineSplit}
          suggestInlineCategory={suggestInlineCategory}
          InlineReceiptPreview={InlineReceiptPreview}
          InlineCategoryPopover={InlineCategoryPopover}
        />
      )}

      {editingEntry && (
        <Suspense fallback={null}>
          <EditEntrySheet
            entry={editingEntry}
            focusField={editFocus}
            accounts={accounts}
            categories={allCategoryChoices}
            merchants={merchantItems.length > 0 ? merchantItems : merchantsList}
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
