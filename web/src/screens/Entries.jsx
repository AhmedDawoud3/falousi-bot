import { useCallback, useEffect, useMemo, useState } from "react";
import clsx from "clsx";
import { useLanguage } from "../i18n.jsx";
import { api, egp, entryWhen } from "../lib.js";
import {
  Badge,
  CATEGORY_SEP,
  CategoryPath,
  inCategory,
  Button,
  EmptyState,
  Icon,
  Input,
  Money,
  Panel,
  Select,
  Skeleton,
} from "../ui.jsx";
import { EditEntrySheet } from "./Home.jsx";

export function Entries({ onOpenEntry, onImport }) {
  const { t, tr } = useLanguage();
  const [month, setMonth] = useState("");
  const [months, setMonths] = useState([]);
  const [entries, setEntries] = useState(null);
  const [categories, setCategories] = useState([]);
  const [accounts, setAccounts] = useState([]);
  const [search, setSearch] = useState("");
  const [kindFilter, setKindFilter] = useState("all");
  const [catFilter, setCatFilter] = useState("all");
  const [accFilter, setAccFilter] = useState("all");
  const [editing, setEditing] = useState(null);

  const load = useCallback((target) => {
    const query = target ? `?month=${encodeURIComponent(target)}` : "";
    Promise.all([
      api(`entries${query}`),
      api("dashboard").catch(() => ({ months: [] })),
      api("home").catch(() => ({ categories: [], accounts: [] })),
    ])
      .then(([entryData, dashData, homeData]) => {
        setMonth(entryData.month);
        setEntries(entryData.entries || []);
        setMonths(dashData.months || [entryData.month]);
        setCategories(homeData.categories || []);
        setAccounts(homeData.accounts || []);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    load("");
    const handler = () => load(month);
    window.addEventListener("falousi:data-changed", handler);
    return () => window.removeEventListener("falousi:data-changed", handler);
  }, [load, month]);

  const filtered = useMemo(() => {
    if (!entries) return [];
    const q = search.trim().toLowerCase();
    return entries.filter((item) => {
      if (kindFilter !== "all" && item.kind !== kindFilter) return false;
      if (catFilter !== "all" && !inCategory(item.category, catFilter)) return false;
      if (accFilter !== "all" && item.account !== accFilter) return false;
      if (!q) return true;
      const hay = [
        item.note,
        tr(item.note),
        item.category,
        tr(item.category),
        item.account,
        tr(item.account),
        item.date,
        ...(item.shares || []).flatMap((s) => [s.name, tr(s.name)]),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });
  }, [entries, search, kindFilter, catFilter, accFilter, tr]);

  const filteredFreeSumPt = useMemo(
    () =>
      filtered
        .filter((item) => item.kind === "free")
        .reduce((sum, item) => sum + (item.my_share_pt || 0), 0),
    [filtered]
  );

  const hasActiveFilters =
    Boolean(search.trim()) ||
    kindFilter !== "all" ||
    catFilter !== "all" ||
    accFilter !== "all";

  return (
    <div className="space-y-4">
      <Panel className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-rule">
          <div className="flex items-center gap-2">
            <h2 className="text-[15px] font-semibold text-ink">{t.nav.entries}</h2>
            {entries && (
              <Badge tone="neutral" className="num">
                {t.filteredCount(filtered.length)}
              </Badge>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Select
              className="w-auto min-w-[128px]"
              value={month}
              onChange={(e) => load(e.target.value)}
            >
              {months.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
              <option value="all">{t.allMonths}</option>
            </Select>

            <a
              href={`/api/export?month=${encodeURIComponent(month || "all")}`}
              download
              className="pressable h-9 px-3 rounded-md bg-surface border border-control text-ink text-xs font-medium inline-flex items-center gap-1.5 hover-surface"
            >
              <Icon name="download" className="w-3.5 h-3.5" />
              <span>{t.exportCsv}</span>
            </a>

            {onImport && (
              <Button size="md" variant="secondary" onClick={onImport}>
                <Icon name="import" className="w-3.5 h-3.5" />
                <span>{t.importUi.open}</span>
              </Button>
            )}

            {onOpenEntry && (
              <Button size="md" onClick={onOpenEntry}>
                <Icon name="plus" className="w-4 h-4" />
                <span>{t.newEntryTrigger}</span>
              </Button>
            )}
          </div>
        </div>

        {/* Search & Filter Row */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-2.5">
          <div className="sm:col-span-2 lg:col-span-5 relative">
            <Icon
              name="search"
              className="w-4 h-4 text-faint absolute start-3 top-1/2 -translate-y-1/2 pointer-events-none"
            />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t.searchEntries}
              className="ps-9"
            />
          </div>
          <div className="lg:col-span-2">
            <Select value={kindFilter} onChange={(e) => setKindFilter(e.target.value)}>
              <option value="all">{t.allKinds}</option>
              {Object.keys(t.kinds).map((k) => (
                <option key={k} value={k}>
                  {t.kinds[k]}
                </option>
              ))}
            </Select>
          </div>
          <div className="lg:col-span-3">
            <Select value={catFilter} onChange={(e) => setCatFilter(e.target.value)}>
              <option value="all">{t.allCategories}</option>
              {categories.map((c) => {
                const parts = c.split(CATEGORY_SEP);
                return (
                  <option key={c} value={c}>
                    {"  ".repeat(parts.length - 1)}
                    {tr(parts[parts.length - 1])}
                  </option>
                );
              })}
            </Select>
          </div>
          <div className="lg:col-span-2">
            <Select value={accFilter} onChange={(e) => setAccFilter(e.target.value)}>
              <option value="all">{t.allAccounts}</option>
              {accounts.map((a) => (
                <option key={a.key} value={a.key}>
                  {tr(a.name)}
                </option>
              ))}
            </Select>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs text-muted">
          <div className="flex items-center gap-2">
            <span>{t.filteredFreeSum}:</span>
            <Money pt={filteredFreeSumPt} className="font-semibold text-ink" />
          </div>
          {hasActiveFilters && (
            <button
              type="button"
              onClick={() => {
                setSearch("");
                setKindFilter("all");
                setCatFilter("all");
                setAccFilter("all");
              }}
              className="text-brand font-medium hover:underline"
            >
              {t.clearFilters}
            </button>
          )}
        </div>
      </Panel>

      <Panel noPad className="overflow-hidden">
        {!entries ? (
          <div className="p-4">
            <Skeleton rows={6} />
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-6">
            <EmptyState message={hasActiveFilters ? t.noMatches : t.noEntries} />
          </div>
        ) : (
          <>
            {/* Desktop multi-column ledger table */}
            <div className="hidden md:block overflow-x-auto">
              <table className="w-full text-xs border-collapse">
                <thead>
                  <tr className="bg-raised border-b border-line text-muted font-medium">
                    <th className="py-2.5 px-4 text-start font-medium w-44">{t.date}</th>
                    <th className="py-2.5 px-4 text-start font-medium">{t.note}</th>
                    <th className="py-2.5 px-3 text-start font-medium">{t.category}</th>
                    <th className="py-2.5 px-3 text-start font-medium">{t.kind}</th>
                    <th className="py-2.5 px-3 text-start font-medium">{t.account}</th>
                    <th className="py-2.5 px-4 text-end font-medium">{t.myPart}</th>
                    <th className="py-2.5 px-3 text-end font-medium w-16">{t.edit}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule">
                  {filtered.map((entry) => (
                    <tr
                      key={entry.id}
                      onClick={() => setEditing(entry)}
                      className="hover-surface cursor-pointer transition-colors"
                    >
                      <td className="py-3 px-4 text-muted num whitespace-nowrap">{entryWhen(entry, t.loggedOn)}</td>
                      <td className="py-3 px-4">
                        <div className="font-medium text-ink text-[13px] flex flex-wrap items-center gap-1.5">
                          {entry.note ? tr(entry.note) : t.kinds[entry.kind] || entry.kind}
                          {entry.source === "sms" && <Badge tone="neutral">{t.fromSms}</Badge>}
                          {entry.import_id && <Badge tone="neutral">{t.importUi.imported_badge}</Badge>}
                        </div>
                        {entry.shares?.length > 0 && (
                          <div className="mt-1 flex flex-wrap gap-1.5">
                            {entry.shares.map((share) => (
                              <Badge key={share.person} tone="brand">
                                {tr(share.name)}: {egp(share.pt)} {t.egp}
                              </Badge>
                            ))}
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-3">
                        {entry.category ? (
                          <Badge tone="neutral"><CategoryPath path={entry.category} /></Badge>
                        ) : (
                          <span className="text-faint">-</span>
                        )}
                      </td>
                      <td className="py-3 px-3 text-muted whitespace-nowrap">
                        {t.kinds[entry.kind] || entry.kind}
                      </td>
                      <td className="py-3 px-3 text-muted whitespace-nowrap">
                        {tr(entry.account)}
                        {entry.to_account ? ` → ${tr(entry.to_account)}` : ""}
                      </td>
                      <td className="py-3 px-4 text-end whitespace-nowrap">
                        <div
                          className={clsx(
                            "text-[13px] font-semibold",
                            entry.kind === "income" ? "text-brand" : "text-ink"
                          )}
                        >
                          <Money pt={entry.my_share_pt} signed={entry.kind === "income"} />
                        </div>
                        {entry.my_share_pt !== entry.amount_pt && (
                          <div className="text-xs text-faint">
                            {t.totalAmount}: <Money pt={entry.amount_pt} />
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-3 text-end">
                        <span className="inline-flex items-center justify-center w-7 h-7 rounded text-muted hover:text-ink">
                          <Icon name="edit" className="w-3.5 h-3.5" />
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Mobile 2-line ledger rows */}
            <div className="md:hidden divide-y divide-rule">
              {filtered.map((entry) => (
                <button
                  key={entry.id}
                  type="button"
                  onClick={() => setEditing(entry)}
                  className="w-full p-3.5 text-start flex items-start justify-between gap-3 hover-surface"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[13px] font-medium text-ink">
                        {entry.note ? tr(entry.note) : t.kinds[entry.kind] || entry.kind}
                      </span>
                      {entry.category && <Badge tone="neutral"><CategoryPath path={entry.category} /></Badge>}
                      {entry.source === "sms" && <Badge tone="neutral">{t.fromSms}</Badge>}
                    </div>
                    <div className="text-xs text-faint num flex flex-wrap items-center gap-1.5">
                      <span>{entryWhen(entry, t.loggedOn)}</span>
                      <span>·</span>
                      <span>{t.kinds[entry.kind] || entry.kind}</span>
                      {entry.account && (
                        <>
                          <span>·</span>
                          <span>{tr(entry.account)}</span>
                        </>
                      )}
                    </div>
                    {entry.shares?.length > 0 && (
                      <div className="flex flex-wrap gap-1 pt-0.5">
                        {entry.shares.map((share) => (
                          <Badge key={share.person} tone="brand">
                            {tr(share.name)}: {egp(share.pt)} {t.egp}
                          </Badge>
                        ))}
                      </div>
                    )}
                  </div>
                  <div className="text-end shrink-0">
                    <div
                      className={clsx(
                        "text-[13px] font-semibold",
                        entry.kind === "income" ? "text-brand" : "text-ink"
                      )}
                    >
                      <Money pt={entry.my_share_pt} signed={entry.kind === "income"} />
                    </div>
                    {entry.my_share_pt !== entry.amount_pt && (
                      <div className="text-[11px] text-faint">
                        {t.totalAmount}: <Money pt={entry.amount_pt} />
                      </div>
                    )}
                  </div>
                </button>
              ))}
            </div>
          </>
        )}
      </Panel>

      <EditEntrySheet
        entry={editing}
        categories={categories}
        onClose={() => setEditing(null)}
        onSaved={() => {
          setEditing(null);
          load(month);
        }}
      />
    </div>
  );
}
