import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";
import { api, dataChangedMatches, getCached, onDataChanged, sendImage } from "@/api/api";
import { AXIS_PROPS, ChartLegend, ChartTooltipBox, GRID_PROPS } from "@/charts/ChartWidgets";
import { useLanguage } from "@/i18n";
import type { HomeData } from "@/types/api";
import type { Account } from "@/types/domain";
import { IconCamera, IconPlus } from "@/ui/Icons";
import { compactEgp, egp, egpNumber, formatNumber, signedEgp } from "@/ui/money";
import {
  Badge,
  Button,
  DividedStrip,
  EmptyState,
  ErrorBlock,
  HelpPopover,
  MoneyValue,
  PageHeader,
  Panel,
  PanelHeader,
  SkeletonRows,
  UnderlineTabs,
} from "@/ui/ui";

import { type InvestmentHolding, TradeSheet, ValuationSheet } from "./InvestmentSheets";
import { type InvestmentTradeItem, TradesLedgerPanel } from "./TradesLedgerPanel";

const INV_INVALIDATE_TAGS = ["investments", "home", "entries", "settings", "restore"];

interface InvestmentsResponse {
  holdings?: InvestmentHolding[];
  trades?: InvestmentTradeItem[];
  accounts?: Account[];
  total_pt?: number;
  at_cost?: boolean;
  formula?: {
    total_value_pt?: number;
    total_cost_pt?: number;
    total_unrealized_pt?: number;
    total_realized_pt?: number;
    holdings_count?: number;
    trades_count?: number;
  };
}

export function InvestmentsScreen() {
  const { t } = useLanguage();
  const initialInv = (getCached<InvestmentsResponse>("investments")?.data ||
    null) as InvestmentsResponse | null;
  const initialHome = (getCached<HomeData>("home")?.data || null) as HomeData | null;
  const [data, setData] = useState<InvestmentsResponse | null>(() => initialInv);
  const [homeAccounts, setHomeAccounts] = useState<Account[]>(() =>
    (initialHome?.accounts || []).filter((a) => a.type === "investment" && !a.archived),
  );
  const [readsScreenshots, setReadsScreenshots] = useState(() =>
    Boolean(initialHome?.reads_screenshots),
  );
  const [loading, setLoading] = useState(() => !initialInv);
  const [error, setError] = useState("");
  const [assetFilter, setAssetFilter] = useState("all");
  const [tradeOpen, setTradeOpen] = useState(false);
  const [valOpen, setValOpen] = useState(false);
  const shotRef = useRef<HTMLInputElement | null>(null);

  const load = useCallback(async () => {
    try {
      setError("");
      const [inv, home] = await Promise.all([
        api<InvestmentsResponse>("investments"),
        api<HomeData>("home").catch(() => null),
      ]);
      setData(inv);
      setHomeAccounts((home?.accounts || []).filter((a) => a.type === "investment" && !a.archived));
      setReadsScreenshots(Boolean(home?.reads_screenshots));
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [t.loadFailed]);

  useEffect(() => {
    load();
    return onDataChanged((e) => {
      if (dataChangedMatches(e, INV_INVALIDATE_TAGS)) {
        load();
      }
    });
  }, [load]);

  async function handleScreenshot(file?: File) {
    if (!file) return;
    try {
      const res = await sendImage(file);
      if (res?.reply) toast.success(res.reply);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      if (shotRef.current) shotRef.current.value = "";
    }
  }

  async function deleteTrade(id: string) {
    try {
      await api(`trades/${encodeURIComponent(id)}`, { method: "DELETE" });
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  const holdings = useMemo(() => data?.holdings || [], [data]);
  const trades = useMemo(() => data?.trades || [], [data]);
  const investmentAccounts = useMemo(
    () => (data?.accounts?.length ? data.accounts : homeAccounts),
    [data, homeAccounts],
  );

  const filteredHoldings = useMemo(
    () =>
      assetFilter === "all" ? holdings : holdings.filter((h) => h.asset_class === assetFilter),
    [holdings, assetFilter],
  );

  const formula = data?.formula || {};
  const totals = {
    unrealized: formula.total_unrealized_pt ?? 0,
    realized: formula.total_realized_pt ?? 0,
  };
  const investHelpText = t.investFormulaExplain({
    value: `${egp(formula.total_value_pt ?? data?.total_pt ?? 0)} ${t.egp}`,
    cost: `${egp(formula.total_cost_pt ?? 0)} ${t.egp}`,
    unrealized: `${signedEgp(totals.unrealized)} ${t.egp}`,
    realized: `${signedEgp(totals.realized)} ${t.egp}`,
    holdingsCount: formula.holdings_count ?? holdings.length,
    tradesCount: formula.trades_count ?? trades.length,
  });

  const chartData = useMemo(
    () =>
      filteredHoldings.map((h) => ({
        ticker: h.ticker,
        cost: egpNumber(h.cost_pt),
        value: egpNumber(h.value_pt ?? h.cost_pt),
      })),
    [filteredHoldings],
  );

  if (loading && !data) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.investments} />
        <Panel>
          <SkeletonRows rows={5} />
        </Panel>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.investments} />
        <ErrorBlock message={error} onRetry={load} />
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title={t.nav.investments}
        subtitle={t.navDesc.investments}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {readsScreenshots && (
              <>
                <input
                  ref={shotRef}
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => handleScreenshot(e.target.files?.[0])}
                />
                <Button size="sm" variant="secondary" onClick={() => shotRef.current?.click()}>
                  <IconCamera className="w-4 h-4" />
                  <span>{t.uploadThndrShot}</span>
                </Button>
              </>
            )}
            <Button size="sm" variant="secondary" onClick={() => setValOpen(true)}>
              {t.recordValue}
            </Button>
            <Button size="sm" variant="primary" onClick={() => setTradeOpen(true)}>
              <IconPlus className="w-4 h-4" />
              <span>{t.addTrade}</span>
            </Button>
          </div>
        }
      />

      <DividedStrip
        items={[
          {
            key: "total",
            label: data?.at_cost ? `${t.portfolioValue} (${t.atCost})` : t.portfolioValue,
            value: egp(data?.total_pt || 0),
            unit: t.egp,
          },
          {
            key: "unrealized",
            label: t.totalUnrealized,
            value: signedEgp(totals.unrealized),
            unit: t.egp,
            help: <HelpPopover title={t.totalUnrealized} body={investHelpText} />,
            toneClass:
              totals.unrealized > 0
                ? "text-positive"
                : totals.unrealized < 0
                  ? "text-negative"
                  : "text-ink",
          },
          {
            key: "realized",
            label: t.totalRealized,
            value: signedEgp(totals.realized),
            unit: t.egp,
            help: <HelpPopover align="end" title={t.totalRealized} body={investHelpText} />,
            toneClass:
              totals.realized > 0
                ? "text-positive"
                : totals.realized < 0
                  ? "text-negative"
                  : "text-ink",
          },
          {
            key: "count",
            label: t.holdings,
            value: String(holdings.length),
          },
        ]}
      />

      {chartData.length > 0 && (
        <Panel>
          <PanelHeader
            title={t.holdings}
            action={
              <ChartLegend
                items={[
                  { label: t.costBasis, color: "var(--chart-2)" },
                  { label: t.currentValue, color: "var(--chart-1)" },
                ]}
              />
            }
          />
          <div className="h-[200px] w-full" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 6, right: 8, left: 4, bottom: 0 }}>
                <CartesianGrid {...GRID_PROPS} />
                <XAxis dataKey="ticker" {...AXIS_PROPS} />
                <YAxis
                  {...AXIS_PROPS}
                  tickFormatter={(v) => compactEgp(Number(v) * 100)}
                  width={58}
                />
                <Tooltip
                  content={
                    <ChartTooltipBox
                      formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`}
                    />
                  }
                />
                <Bar
                  dataKey="cost"
                  name={t.costBasis}
                  fill="var(--chart-2)"
                  maxBarSize={24}
                  radius={[3, 3, 0, 0]}
                />
                <Bar
                  dataKey="value"
                  name={t.currentValue}
                  fill="var(--chart-1)"
                  maxBarSize={24}
                  radius={[3, 3, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      )}

      {/* Holdings Table */}
      <Panel padding="p-0" className="overflow-hidden">
        <div className="px-5 pt-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-[15px] font-semibold text-ink">{t.holdings}</h2>
          <UnderlineTabs
            value={assetFilter}
            onChange={setAssetFilter}
            items={[
              { value: "all", label: t.assetClasses.all },
              { value: "stock", label: t.assetClasses.stock },
              { value: "fund", label: t.assetClasses.fund },
              { value: "gold", label: t.assetClasses.gold },
            ]}
          />
        </div>

        {filteredHoldings.length === 0 ? (
          <div className="p-5">
            <EmptyState message={t.noHoldings} />
          </div>
        ) : (
          <>
            <div className="hidden md:block overflow-x-auto">
              <table className="w-full text-start border-collapse">
                <thead>
                  <tr className="border-b border-border text-xs text-muted">
                    <th className="py-3 px-5 font-normal text-start">{t.ticker}</th>
                    <th className="py-3 px-3 font-normal text-start">{t.assetClass}</th>
                    <th className="py-3 px-3 font-normal text-end">{t.quantity}</th>
                    <th className="py-3 px-3 font-normal text-end">{t.costBasis}</th>
                    <th className="py-3 px-3 font-normal text-end">{t.currentValue}</th>
                    <th className="py-3 px-3 font-normal text-end">{t.unrealizedGain}</th>
                    <th className="py-3 px-5 font-normal text-end">{t.realizedGain}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule text-sm">
                  {filteredHoldings.map((h) => {
                    const unreal = h.unrealized_pt || 0;
                    const real = h.realized_pt || 0;
                    return (
                      <tr key={h.ticker}>
                        <td className="py-3 px-5 font-mono font-semibold text-ink">{h.ticker}</td>
                        <td className="py-3 px-3">
                          <Badge tone="neutral">
                            {t.assetClasses[h.asset_class] || h.asset_class}
                          </Badge>
                        </td>
                        <td className="py-3 px-3 text-end num text-muted">
                          {formatNumber(h.quantity, 4)}
                        </td>
                        <td className="py-3 px-3 text-end num text-muted">{egp(h.cost_pt)}</td>
                        <td className="py-3 px-3 text-end num font-semibold text-ink">
                          {h.value_pt != null ? (
                            egp(h.value_pt)
                          ) : h.cost_pt != null && h.cost_pt > 0 ? (
                            <span className="inline-flex items-center gap-1.5">
                              <span>{egp(h.cost_pt)}</span>
                              <Badge tone="neutral">{t.atCost}</Badge>
                            </span>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td
                          className={`py-3 px-3 text-end num font-medium ${
                            unreal > 0
                              ? "text-positive"
                              : unreal < 0
                                ? "text-negative"
                                : "text-faint"
                          }`}
                          dir="ltr"
                        >
                          {signedEgp(unreal)}
                        </td>
                        <td
                          className={`py-3 px-5 text-end num ${
                            real > 0 ? "text-positive" : real < 0 ? "text-negative" : "text-faint"
                          }`}
                          dir="ltr"
                        >
                          {signedEgp(real)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="md:hidden divide-y divide-rule">
              {filteredHoldings.map((h) => (
                <div key={h.ticker} className="px-4 py-3 flex items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-sm font-semibold text-ink">{h.ticker}</span>
                      <Badge tone="neutral">{t.assetClasses[h.asset_class] || h.asset_class}</Badge>
                    </div>
                    <div className="text-xs text-faint num mt-0.5">
                      {formatNumber(h.quantity, 4)} · {t.costBasis}: {egp(h.cost_pt)}
                    </div>
                  </div>
                  <div className="text-end">
                    {h.value_pt != null ? (
                      <MoneyValue pt={h.value_pt} className="text-sm font-semibold text-ink" />
                    ) : h.cost_pt != null && h.cost_pt > 0 ? (
                      <div className="flex items-center justify-end gap-1.5">
                        <Badge tone="neutral">{t.atCost}</Badge>
                        <MoneyValue pt={h.cost_pt} className="text-sm font-semibold text-ink" />
                      </div>
                    ) : (
                      <MoneyValue pt={0} className="text-sm font-semibold text-ink" />
                    )}
                    <div
                      className={`text-xs num ${
                        (h.unrealized_pt || 0) > 0
                          ? "text-positive"
                          : (h.unrealized_pt || 0) < 0
                            ? "text-negative"
                            : "text-faint"
                      }`}
                      dir="ltr"
                    >
                      {signedEgp(h.unrealized_pt || 0)}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </Panel>

      <TradesLedgerPanel trades={trades} onDeleteTrade={deleteTrade} />

      <TradeSheet
        open={tradeOpen}
        accounts={investmentAccounts}
        onClose={() => setTradeOpen(false)}
      />
      <ValuationSheet
        open={valOpen}
        holdings={holdings}
        accounts={investmentAccounts}
        onClose={() => setValOpen(false)}
      />
    </div>
  );
}
