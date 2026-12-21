import { useLanguage } from "../i18n/index.jsx";
import { IconSearch, IconSliders } from "../ui/Icons.jsx";
import { Badge, Button, Input, Panel, Select } from "../ui/ui.jsx";

export function EntriesFilterBar({
  search,
  setSearch,
  month,
  setMonth,
  monthsList,
  filtersOpen,
  setFiltersOpen,
  advancedActiveCount,
  selectMode,
  setSelectMode,
  setSelectedIds,
  quickChips,
  quickFilter,
  setQuickFilter,
  hasFilters,
  clearAllFilters,
  kindFilter,
  setKindFilter,
  catFilter,
  setCatFilter,
  allCategoryChoices,
  accountFilter,
  setAccountFilter,
  accounts,
  merchantFilter,
  setMerchantFilter,
  merchantOptions = [],
  sourceFilter,
  setSourceFilter,
}) {
  const { t, tr } = useLanguage();
  return (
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
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 pt-2.5 border-t border-rule">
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

          <Select
            compact
            value={merchantFilter}
            onChange={(e) => setMerchantFilter(e.target.value)}
          >
            <option value="all">{t.allMerchants}</option>
            {merchantOptions.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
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
  );
}
