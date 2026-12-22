import { merchantName } from "@/categories/merchantLabel";
import { useLanguage } from "@/i18n";
import type { HomeData } from "@/types/api";
import type { Account, Entry, Goal, TabId } from "@/types/domain";
import { egp, entryWhen, kindTone } from "@/ui/money";
import {
  Badge,
  Button,
  CategoryPath,
  EmptyState,
  HelpPopover,
  MoneyValue,
  Panel,
  PanelHeader,
  ProgressBar,
} from "@/ui/ui";

export function HomeAccountsPanel({
  data,
  liquidAccounts,
  investmentAccounts,
  totalLiquidPt,
  openHelp,
  setOpenHelp,
  liquidHelpText,
  onNavigate,
}: {
  data: HomeData;
  liquidAccounts: Account[];
  investmentAccounts: Account[];
  totalLiquidPt: number;
  openHelp: string;
  setOpenHelp: (updater: (prev: string) => string) => void;
  liquidHelpText: string;
  onNavigate: (tab: TabId) => void;
}) {
  const { t, tr } = useLanguage();
  return (
    <Panel className="lg:col-span-5 flex flex-col">
      <PanelHeader
        title={t.accounts}
        help={
          liquidHelpText ? (
            <HelpPopover
              open={openHelp === "accounts"}
              onToggle={() => setOpenHelp((prev) => (prev === "accounts" ? "" : "accounts"))}
              title={t.accounts}
              body={liquidHelpText}
            />
          ) : null
        }
        action={
          <div className="flex items-center gap-1.5 text-xs text-muted">
            <span>{t.totalLiquid}:</span>
            <MoneyValue pt={totalLiquidPt} className="text-sm font-semibold text-ink" />
          </div>
        }
      />
      {liquidAccounts.length > 0 ? (
        <div className="divide-y divide-rule">
          {liquidAccounts.map((acc) => (
            <div key={acc.id} className="py-2.5 flex items-center justify-between gap-3">
              <div className="min-w-0 flex items-center gap-2">
                <span className="text-sm font-medium text-ink truncate">{tr(acc.name)}</span>
                {Boolean(acc.is_default) && <Badge tone="neutral">{t.defaultAccount}</Badge>}
              </div>
              <MoneyValue
                pt={acc.balance_pt || 0}
                className="text-sm font-semibold text-ink shrink-0"
              />
            </div>
          ))}
        </div>
      ) : (
        <EmptyState message={t.noEntries} />
      )}
      {investmentAccounts.length > 0 && (
        <div className="mt-3 pt-3 border-t border-rule space-y-2">
          <div className="flex items-center justify-between text-xs font-medium text-faint">
            <span>{t.investmentsAccounts}</span>
            {data.investments_pt != null && (
              <span className="inline-flex items-center gap-1.5">
                {Boolean(data.investments_at_cost) && <Badge tone="neutral">{t.atCost}</Badge>}
                <MoneyValue pt={data.investments_pt} className="text-xs font-semibold text-ink" />
              </span>
            )}
          </div>
          <div className="divide-y divide-rule">
            {investmentAccounts.map((acc) => {
              const hasVal = acc.has_valuation ?? acc.value_pt != null;
              return (
                <div key={acc.id} className="py-2 flex items-center justify-between gap-3">
                  <div className="min-w-0 flex items-center gap-2">
                    <span className="text-sm font-medium text-ink truncate">{tr(acc.name)}</span>
                    {acc.at_cost && <Badge tone="neutral">{t.atCost}</Badge>}
                    {hasVal && acc.as_of && (
                      <span className="text-xs text-faint num" dir="ltr">
                        {acc.as_of}
                      </span>
                    )}
                  </div>
                  {hasVal ? (
                    <MoneyValue
                      pt={acc.value_pt ?? acc.balance_pt ?? 0}
                      className="text-sm font-semibold text-ink shrink-0"
                    />
                  ) : (
                    <button
                      type="button"
                      onClick={() => onNavigate("investments")}
                      className="text-xs text-brand hover:underline text-end pressable cursor-pointer"
                    >
                      {t.noValuationYet}
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
      {Boolean((data.bank_snapshot as { balance_pt?: number } | undefined)?.balance_pt != null) && (
        <div className="mt-2 pt-2 border-t border-rule/60 text-xs text-faint leading-relaxed">
          {(() => {
            const snap = data.bank_snapshot as {
              estimated_cash_pt?: number;
              balance_pt?: number;
              date?: string;
            };
            return t.smsUi.cashFootnote(
              egp(snap.estimated_cash_pt || 0),
              egp(snap.balance_pt || 0),
              snap.date || "",
            );
          })()}
        </div>
      )}
      <div className="mt-auto pt-3 border-t border-rule flex items-center justify-between gap-3">
        {data.net_worth_pt != null ? (
          <div className="flex items-center gap-1.5 text-xs text-muted">
            <span>{t.netWorth}:</span>
            <MoneyValue pt={data.net_worth_pt} className="font-semibold text-ink" />
          </div>
        ) : (
          <span />
        )}
        <button
          type="button"
          onClick={() => onNavigate("settings")}
          className="text-xs text-muted hover:text-ink cursor-pointer"
        >
          {t.nav.settings}
        </button>
      </div>
    </Panel>
  );
}

export function HomeRecentAndGoals({
  data,
  recent,
  activeGoals,
  enrichedIds,
  setEditingEntry,
  onNavigate,
  onOpenNewEntry,
}: {
  data: HomeData;
  recent: Entry[];
  activeGoals: Goal[];
  enrichedIds: Record<string, boolean>;
  setEditingEntry: (entry: Entry) => void;
  onNavigate: (tab: TabId) => void;
  onOpenNewEntry: () => void;
}) {
  const { lang, t, tr } = useLanguage();
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
      <Panel className="lg:col-span-7 flex flex-col">
        <PanelHeader
          title={t.recentEntries}
          action={
            <button
              type="button"
              onClick={() => onNavigate("entries")}
              className="text-xs font-medium text-brand hover:underline cursor-pointer"
            >
              {t.viewAllEntries} ({String(data.count ?? recent.length)})
            </button>
          }
        />
        {recent.length > 0 ? (
          <div className="divide-y divide-rule flex-1">
            {recent.map((entry) => {
              const isInflow =
                entry.kind === "income" || entry.kind === "from_person" || entry.kind === "refund";
              const myPt = entry.my_share_pt ?? entry.amount_pt ?? 0;
              const note = entry.note ? tr(entry.note) : "";
              const hasMerchant = Boolean(
                entry.merchant || entry.merchant_name_en || entry.merchant_name_ar,
              );
              const merchant = hasMerchant
                ? merchantName(
                    {
                      name_en: entry.merchant_name_en,
                      name_ar: entry.merchant_name_ar,
                      name: entry.merchant,
                    },
                    lang,
                  )
                : "";
              const primaryLabel =
                note || merchant || (entry.kind ? t.kinds[entry.kind] : "") || entry.kind || "—";
              const showMerchantBadge =
                merchant &&
                note &&
                merchant.toLowerCase() !== note.toLowerCase() &&
                (entry.merchant || "").toLowerCase() !== note.toLowerCase();
              return (
                <button
                  key={entry.id}
                  type="button"
                  onClick={() => setEditingEntry(entry)}
                  className="w-full py-2.5 px-1 -mx-1 rounded-control hover:bg-raised/70 text-start flex items-center justify-between gap-3 transition-colors pressable cursor-pointer"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-sm font-medium text-ink truncate">
                        <bdi>{primaryLabel}</bdi>
                      </span>
                      {showMerchantBadge && (
                        <Badge tone="neutral">
                          <bdi>{merchant}</bdi>
                        </Badge>
                      )}
                      {entry.kind && entry.kind !== "free" && (
                        <Badge tone={kindTone(entry.kind)}>{t.kinds[entry.kind]}</Badge>
                      )}
                    </div>
                    <div className="text-xs text-faint mt-0.5 flex flex-wrap items-center gap-x-2">
                      <span>{entryWhen(entry)}</span>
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
                    </div>
                  </div>
                  <div className="text-end shrink-0">
                    <div
                      className={`text-sm font-semibold num ${
                        isInflow ? "text-positive" : "text-ink"
                      }`}
                      dir="ltr"
                    >
                      {isInflow ? `+${egp(myPt)}` : egp(myPt)}
                    </div>
                    {myPt !== entry.amount_pt && (
                      <div className="text-xs text-faint num whitespace-nowrap" dir="ltr">
                        / {egp(entry.amount_pt ?? 0)}
                      </div>
                    )}
                  </div>
                </button>
              );
            })}
          </div>
        ) : (
          <EmptyState
            message={t.noEntries}
            action={
              <Button size="sm" variant="primary" onClick={onOpenNewEntry}>
                {t.addEntry}
              </Button>
            }
          />
        )}
      </Panel>

      <Panel className="lg:col-span-5 flex flex-col">
        <PanelHeader
          title={t.goals}
          action={
            <button
              type="button"
              onClick={() => onNavigate("planner")}
              className="text-xs text-muted hover:text-ink cursor-pointer"
            >
              {t.nav.planner}
            </button>
          }
        />
        {activeGoals.length > 0 ? (
          <div className="space-y-4 flex-1">
            {activeGoals.map((goal) => {
              const price = goal.price_pt || 0;
              const saved = goal.saved_pt || 0;
              const pct = price > 0 ? Math.min(100, Math.round((saved / price) * 100)) : 0;
              return (
                <div key={goal.id} className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2 text-sm">
                    <span className="font-medium text-ink truncate">{tr(goal.name)}</span>
                    <span className="num text-xs text-muted shrink-0">{pct}%</span>
                  </div>
                  <ProgressBar
                    value={saved}
                    max={Math.max(1, price)}
                    tone={goal.ready ? "positive" : "brand"}
                  />
                  <div className="flex items-center justify-between text-xs text-faint num">
                    <span>
                      {egp(saved)} / {egp(price)} {t.egp}
                    </span>
                    {Boolean(goal.ready_month) && <span dir="ltr">{String(goal.ready_month)}</span>}
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <EmptyState
            message={t.noGoals}
            action={
              <Button size="sm" onClick={() => onNavigate("planner")}>
                {t.addGoal}
              </Button>
            }
          />
        )}
      </Panel>
    </div>
  );
}
