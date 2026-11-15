import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { IconDownload, IconImport, IconPlus, IconSearch } from "../components/Icons.jsx";

const EditEntrySheet = lazy(() =>
  import("../components/EntrySheet.jsx").then((m) => ({ default: m.EditEntrySheet })),
);
import {
  Badge,
  Button,
  CategoryPath,
  EmptyState,
  ErrorBlock,
  Input,
  MoneyValue,
  PageHeader,
  Panel,
  Select,
  SkeletonRows,
} from "../components/ui.jsx";
import { api, onDataChanged, onEntryEnriched, onEntryRemoved, onEntrySaved } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { egp, entryTime, kindTone } from "../lib/money.js";

export function EntriesScreen({ onOpenNewEntry, onNavigate }) {
  const { t, tr } = useLanguage();
  const [month, setMonth] = useState("");
  const [monthsList, setMonthsList] = useState([]);
  const [entries, setEntries] = useState([]);
  const [dayTotals, setDayTotals] = useState({});
  const [accounts, setAccounts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [people, setPeople] = useState([]);
  const [search, setSearch] = useState("");
  const [kindFilter, setKindFilter] = useState("all");
  const [catFilter, setCatFilter] = useState("all");
  const [accountFilter, setAccountFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editingEntry, setEditingEntry] = useState(null);
  const [editFocus, setEditFocus] = useState("");
  const [enrichedIds, setEnrichedIds] = useState({});
  const [categorizing, setCategorizing] = useState(false);

  const uncategorizedCount = useMemo(
    () => entries.filter((e) => (e.kind === "free" || e.kind === "refund") && !e.category).length,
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
      if (month && entry.date && !entry.date.startsWith(month)) return;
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
    [accounts]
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
      if (kindFilter !== "all" && e.kind !== kindFilter) return false;
      if (accountFilter !== "all" && e.account !== accountFilter && e.to_account !== accountFilter) return false;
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
  }, [entries, kindFilter, accountFilter, catFilter, search, accountMap, tr]);

  const freeSumPt = useMemo(
    () =>
      filtered.reduce(
        (sum, e) =>
          e.kind === "refund"
            ? sum - (e.my_share_pt ?? e.amount_pt ?? 0)
            : e.kind === "free"
              ? sum + (e.my_share_pt ?? e.amount_pt ?? 0)
              : sum,
        0
      ),
    [filtered]
  );

  const hasFilters = Boolean(search || kindFilter !== "all" || catFilter !== "all" || accountFilter !== "all");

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

  return (
    <div className="space-y-5">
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
                      body: month ? { month } : {},
                    });
                    await load();
                    const runId = res?.undo?.run_id;
                    if (res?.count > 0) {
                      toast.success(t.categorizedCount(res.count), {
                        duration: 5000,
                        action: runId
                          ? {
                              label: t.undo,
                              onClick: async () => {
                                try {
                                  await api(`runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
                                  toast.success(t.undone);
                                  await load();
                                } catch {
                                  toast.error(t.chatUi.failed);
                                }
                              },
                            }
                          : undefined,
                      });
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
            <Button
              size="sm"
              variant="secondary"
              onClick={() => onNavigate("import")}
            >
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

      {/* Filter Bar + Filtered Summary */}
      <Panel padding="p-3.5">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-2.5 items-center">
          <div className="lg:col-span-4 relative">
            <IconSearch className="w-4 h-4 text-faint absolute top-1/2 -translate-y-1/2 start-3 pointer-events-none" />
            <Input
              compact
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t.searchEntries}
              className="ps-9"
            />
          </div>

          <div className="lg:col-span-2">
            <Select compact value={month || "all"} onChange={(e) => setMonth(e.target.value)}>
              <option value="all">{t.allMonths}</option>
              {monthsList.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </Select>
          </div>

          <div className="lg:col-span-2">
            <Select compact value={kindFilter} onChange={(e) => setKindFilter(e.target.value)}>
              <option value="all">{t.allKinds}</option>
              {Object.entries(t.kinds).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </Select>
          </div>

          <div className="lg:col-span-2">
            <Select compact value={catFilter} onChange={(e) => setCatFilter(e.target.value)}>
              <option value="all">{t.allCategories}</option>
              <option value="__none__">{t.uncategorized}</option>
              {allCategoryChoices.map((c) => (
                <option key={c} value={c}>
                  {tr(c)}
                </option>
              ))}
            </Select>
          </div>

          <div className="lg:col-span-2">
            <Select compact value={accountFilter} onChange={(e) => setAccountFilter(e.target.value)}>
              <option value="all">{t.allAccounts}</option>
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {tr(a.name)}
                </option>
              ))}
            </Select>
          </div>
        </div>

        <div className="mt-3 pt-2.5 border-t border-rule flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-4 text-muted">
            <span>{t.filteredCount(filtered.length)}</span>
            <span className="inline-flex items-center gap-1.5">
              <span>{t.filteredFreeSum}:</span>
              <MoneyValue pt={freeSumPt} className="font-semibold text-ink" />
            </span>
          </div>
          {hasFilters && (
            <button
              type="button"
              onClick={() => {
                setSearch("");
                setKindFilter("all");
                setCatFilter("all");
                setAccountFilter("all");
              }}
              className="text-brand hover:underline font-medium"
            >
              {t.clearFilters}
            </button>
          )}
        </div>
      </Panel>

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
              <Button
                size="sm"
                onClick={() => {
                  setSearch("");
                  setKindFilter("all");
                  setCatFilter("all");
                  setAccountFilter("all");
                }}
              >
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
                    return (
                      <div
                        key={entry.id}
                        role="button"
                        tabIndex={0}
                        onClick={() => {
                          setEditFocus("");
                          setEditingEntry(entry);
                        }}
                        onKeyDown={(ev) => {
                          if (ev.key === "Enter" || ev.key === " ") {
                            ev.preventDefault();
                            setEditFocus("");
                            setEditingEntry(entry);
                          }
                        }}
                        className="w-full px-4 py-3 text-start flex items-start justify-between gap-3 hover:bg-raised/60 transition-colors cursor-pointer pressable"
                      >
                        <div className="min-w-0 flex-1 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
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
                            {receiptCount > 0 && (
                              <Badge tone="neutral">{t.itemsCount(receiptCount)}</Badge>
                            )}
                          </div>

                          <div className="text-xs text-faint flex flex-wrap items-center gap-x-2 gap-y-1">
                            {entry.category ? (
                              <CategoryPath
                                value={entry.category}
                                translate={tr}
                                className={enrichedIds[entry.id] ? "fade-in" : ""}
                              />
                            ) : (
                              (entry.kind === "free" || entry.kind === "refund") && (
                                <button
                                  type="button"
                                  onClick={(ev) => {
                                    ev.stopPropagation();
                                    setEditFocus("category");
                                    setEditingEntry(entry);
                                  }}
                                  className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium border border-dashed border-brand/50 text-brand hover:bg-brand/10"
                                >
                                  {t.uncategorized}
                                </button>
                              )
                            )}
                            {accountLabel && (
                              <span>
                                {entry.category || entry.kind === "free" ? "· " : ""}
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

                        <div className="text-end shrink-0">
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
            merchants={Array.from(new Set(entries.map((e) => e.receipt?.merchant || e.merchant).filter(Boolean)))}
            people={people}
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
