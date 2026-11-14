import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { EditEntrySheet } from "../components/EntrySheet.jsx";
import { IconDownload, IconImport, IconPlus, IconSearch } from "../components/Icons.jsx";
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
import { egp, entryWhen, kindTone } from "../lib/money.js";

export function EntriesScreen({ onOpenNewEntry, onNavigate }) {
  const { t, tr } = useLanguage();
  const [month, setMonth] = useState("");
  const [monthsList, setMonthsList] = useState([]);
  const [entries, setEntries] = useState([]);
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
  const [enrichedIds, setEnrichedIds] = useState({});
  const [categorizing, setCategorizing] = useState(false);

  const uncategorizedCount = useMemo(
    () => entries.filter((e) => e.kind === "free" && !e.category).length,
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
        (sum, e) => (e.kind === "free" ? sum + (e.my_share_pt ?? e.amount_pt ?? 0) : sum),
        0
      ),
    [filtered]
  );

  const hasFilters = Boolean(search || kindFilter !== "all" || catFilter !== "all" || accountFilter !== "all");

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
        <Panel padding="p-0" className="overflow-hidden">
          {/* Desktop Structured Ledger Table */}
          <div className="hidden md:block overflow-x-auto">
            <table className="w-full text-start border-collapse">
              <thead>
                <tr className="border-b border-border text-xs text-muted">
                  <th className="py-3 px-4 font-normal text-start">{t.note}</th>
                  <th className="py-3 px-3 font-normal text-start">{t.category}</th>
                  <th className="py-3 px-3 font-normal text-start">{t.account}</th>
                  <th className="py-3 px-3 font-normal text-start">{t.kind}</th>
                  <th className="py-3 px-3 font-normal text-end">{t.date}</th>
                  <th className="py-3 px-4 font-normal text-end">{t.amount}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-rule text-sm">
                {filtered.map((entry) => {
                  const isInflow = entry.kind === "income" || entry.kind === "from_person";
                  const myPt = entry.my_share_pt ?? entry.amount_pt;
                  return (
                    <tr
                      key={entry.id}
                      onClick={() => setEditingEntry(entry)}
                      className="hover:bg-raised/60 cursor-pointer transition-colors"
                    >
                      <td className="py-3 px-4 max-w-[300px]">
                        <div className="font-medium text-ink truncate">
                          {entry.note ? tr(entry.note) : "—"}
                        </div>
                        {entry.shares?.length > 0 && (
                          <div className="text-xs text-faint truncate mt-0.5">
                            {entry.shares.map((s) => tr(s.name || s.person)).join(" · ")}
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-3 text-muted text-[13px]">
                        <CategoryPath
                          value={entry.category}
                          translate={tr}
                          className={enrichedIds[entry.id] ? "fade-in" : ""}
                        />
                      </td>
                      <td className="py-3 px-3 text-muted text-[13px] whitespace-nowrap">
                        {tr(accountMap[entry.account] || entry.account || "—")}
                        {entry.to_account && ` → ${tr(accountMap[entry.to_account] || entry.to_account)}`}
                      </td>
                      <td className="py-3 px-3">
                        <Badge tone={kindTone(entry.kind)}>{t.kinds[entry.kind] || entry.kind}</Badge>
                      </td>
                      <td className="py-3 px-3 text-end text-xs text-faint whitespace-nowrap">
                        {entryWhen(entry, t.loggedOn)}
                      </td>
                      <td className="py-3 px-4 text-end whitespace-nowrap">
                        <div
                          className={`num font-semibold ${isInflow ? "text-positive" : "text-ink"}`}
                          dir="ltr"
                        >
                          {isInflow ? `+${egp(myPt)}` : egp(myPt)}
                        </div>
                        {myPt !== entry.amount_pt && (
                          <div className="text-[11px] text-faint num" dir="ltr">
                            {t.totalAmount} {egp(entry.amount_pt)}
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Mobile Two-Line Rows (Zero dropped fields) */}
          <div className="md:hidden divide-y divide-rule">
            {filtered.map((entry) => {
              const isInflow = entry.kind === "income" || entry.kind === "from_person";
              const myPt = entry.my_share_pt ?? entry.amount_pt;
              return (
                <button
                  key={entry.id}
                  type="button"
                  onClick={() => setEditingEntry(entry)}
                  className="w-full px-4 py-3 text-start flex items-start justify-between gap-3 hover:bg-raised/60 pressable"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-ink truncate">
                        {entry.note ? tr(entry.note) : t.kinds[entry.kind] || entry.kind}
                      </span>
                      {entry.kind !== "free" && (
                        <Badge tone={kindTone(entry.kind)}>{t.kinds[entry.kind]}</Badge>
                      )}
                    </div>
                    <div className="text-xs text-faint flex flex-wrap items-center gap-x-2">
                      <span>{entryWhen(entry, t.loggedOn)}</span>
                      {entry.category && (
                        <>
                          <span>·</span>
                          <CategoryPath
                            value={entry.category}
                            translate={tr}
                            className={enrichedIds[entry.id] ? "fade-in" : ""}
                          />
                        </>
                      )}
                      <span>·</span>
                      <span>{tr(accountMap[entry.account] || entry.account || "")}</span>
                    </div>
                  </div>
                  <div className="text-end shrink-0">
                    <div
                      className={`num text-sm font-semibold ${isInflow ? "text-positive" : "text-ink"}`}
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
                </button>
              );
            })}
          </div>
        </Panel>
      )}

      <EditEntrySheet
        entry={editingEntry}
        accounts={accounts}
        categories={allCategoryChoices}
        merchants={Array.from(new Set(entries.map((e) => e.receipt?.merchant || e.merchant).filter(Boolean)))}
        people={people}
        onClose={() => setEditingEntry(null)}
      />
    </div>
  );
}
