import clsx from "clsx";
import { useLanguage } from "@/i18n";
import type { Account } from "@/types/domain";
import { IconRotateCcw } from "@/ui/Icons";
import { egp } from "@/ui/money";
import { Badge, Button, HelpPopover, Input, Panel, Select } from "@/ui/ui";
import type { ChartFilters, ChartPrefs, FilterKind, SpendBasis } from "./chartsPrefs";

const RANGE_OPTIONS = ["month", "last_month", "30d", "90d", "ytd", "12m", "all", "custom"] as const;
const WINDOW_OPTIONS = [3, 6, 12, 24] as const;
const KIND_OPTIONS: FilterKind[] = ["free", "fixed", "goal"];
const BASIS_OPTIONS: SpendBasis[] = ["mine", "gross"];

export function DeltaBadge({
  pct,
  invertGood = false,
}: {
  pct?: number | null;
  invertGood?: boolean;
}) {
  if (pct == null || Number.isNaN(pct)) return null;
  const zero = Math.abs(pct) < 0.05;
  const good = zero ? null : invertGood ? pct < 0 : pct > 0;
  const tone = good === null ? "neutral" : good ? "positive" : "negative";
  const sign = pct > 0 ? "+" : "";
  return (
    <Badge tone={tone} className="num px-1.5 py-0 text-xs leading-4">
      <bdi dir="ltr">{`${sign}${pct}%`}</bdi>
    </Badge>
  );
}

export interface ChartsToolbarData {
  month?: string;
  months?: string[];
  period?: { from?: string; to?: string; range?: string; days?: number };
  basis_formula?: { mine_spend_pt?: number; gross_spend_pt?: number };
  [key: string]: unknown;
}

export interface ChartsToolbarProps {
  prefs: ChartPrefs;
  data: ChartsToolbarData;
  accountsList: Account[];
  categoriesList: string[];
  activeFilterCount: number;
  filtersOpen: boolean;
  setFiltersOpen: (fn: boolean | ((prev: boolean) => boolean)) => void;
  updateFilters: (patch: Partial<ChartFilters>) => void;
  toggleKind: (kind: FilterKind) => void;
  resetAllFilters: () => void;
  flowOpen?: boolean;
  onToggleFlow?: () => void;
}

export function ChartsToolbar({
  prefs,
  data,
  accountsList,
  categoriesList,
  activeFilterCount,
  filtersOpen,
  setFiltersOpen,
  updateFilters,
  toggleKind,
  resetAllFilters,
  flowOpen = false,
  onToggleFlow,
}: ChartsToolbarProps) {
  const { t, tr } = useLanguage();
  return (
    <Panel padding="p-3.5 sm:p-4" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Select
          compact
          aria-label={t.chartsUi.filtersTitle}
          value={prefs.filters.range}
          onChange={(e) => {
            const range = e.target.value;
            const patch: Partial<ChartFilters> = { range };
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
            {(data.months || [data.month])
              .filter((m): m is string => Boolean(m))
              .map((m) => (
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
            <span className="text-faint text-xs inline-block rtl:rotate-180" aria-hidden="true">
              →
            </span>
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
          <Button
            size="sm"
            variant="ghost"
            onClick={resetAllFilters}
            className="hidden sm:inline-flex ms-auto"
          >
            <IconRotateCcw className="w-3.5 h-3.5" />
            <span>{t.chartsUi.resetFilters}</span>
          </Button>
        )}
      </div>

      <div
        className={clsx(
          "flex-wrap items-center gap-2.5 pt-2.5 border-t border-rule",
          filtersOpen ? "flex" : "hidden sm:flex",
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
                    : "bg-surface text-muted border-control hover:text-ink",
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
            {BASIS_OPTIONS.map((b) => (
              <button
                key={b}
                type="button"
                onClick={() => updateFilters({ basis: b })}
                className={clsx(
                  "h-7 px-2.5 rounded-[4px] text-xs font-medium whitespace-nowrap transition-colors pressable cursor-pointer",
                  prefs.filters.basis === b
                    ? "bg-surface text-ink border border-border"
                    : "text-muted hover:text-ink border border-transparent",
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
              : "bg-surface text-muted border-control hover:text-ink",
          )}
        >
          {t.chartsUi.comparePrev}
        </button>

        {onToggleFlow && (
          <button
            type="button"
            onClick={onToggleFlow}
            className={clsx(
              "h-8 px-2.5 rounded-control border text-xs font-medium whitespace-nowrap transition-colors pressable cursor-pointer",
              flowOpen
                ? "bg-brand-soft text-brand-ink border-brand/35"
                : "bg-surface text-muted border-control hover:text-ink",
            )}
          >
            {t.moneyFlowTitle}
          </button>
        )}

        {activeFilterCount > 0 && (
          <Button size="xs" variant="ghost" onClick={resetAllFilters} className="sm:hidden">
            <IconRotateCcw className="w-3.5 h-3.5" />
            <span>{t.chartsUi.resetFilters}</span>
          </Button>
        )}
      </div>
    </Panel>
  );
}
