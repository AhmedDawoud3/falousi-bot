import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";
import { AXIS_PROPS, ChartLegend, ChartTooltipBox, GRID_PROPS } from "../components/ChartWidgets.jsx";
import { IconCamera, IconPlus, IconTrash } from "../components/Icons.jsx";
import {
  Badge,
  Button,
  DividedStrip,
  EmptyState,
  ErrorBlock,
  Field,
  HelpPopover,
  Input,
  MoneyValue,
  PageHeader,
  Panel,
  PanelHeader,
  Select,
  Sheet,
  SkeletonRows,
  UnderlineTabs,
} from "../components/ui.jsx";
import { api, onDataChanged, sendImage } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { compactEgp, egp, egpNumber, formatNumber, isoTodayCairo, signedEgp } from "../lib/money.js";

function TradeSheet({ open, accounts = [], onClose, onSaved }) {
  const { t } = useLanguage();
  const [account, setAccount] = useState("");
  const [ticker, setTicker] = useState("");
  const [assetClass, setAssetClass] = useState("stock");
  const [side, setSide] = useState("buy");
  const [quantity, setQuantity] = useState("");
  const [price, setPrice] = useState("");
  const [fees, setFees] = useState("0");
  const [date, setDate] = useState(isoTodayCairo);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setAccount(accounts[0]?.id || "");
    setTicker("");
    setAssetClass("stock");
    setSide("buy");
    setQuantity("");
    setPrice("");
    setFees("0");
    setDate(isoTodayCairo());
  }, [open, accounts]);

  const resolvedAccount = accounts.length === 1 ? accounts[0].id : account;

  async function save(e) {
    e.preventDefault();
    if (!ticker.trim() || !(Number(quantity) > 0) || !(Number(price) > 0)) return;
    if (accounts.length > 1 && !resolvedAccount) return;
    setBusy(true);
    try {
      const payload = {
        ticker: ticker.trim().toUpperCase(),
        asset_class: assetClass,
        side,
        quantity: Number(quantity),
        price: Number(price),
        fees: Number(fees) || 0,
        date,
      };
      if (resolvedAccount) payload.account = resolvedAccount;
      await api("trades", {
        method: "POST",
        body: payload,
      });
      toast.success(t.saved);
      onSaved?.();
      onClose?.();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={t.addTrade}
      footer={
        <div className="flex items-center justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            {t.cancel}
          </Button>
          <Button
            variant="primary"
            disabled={busy || !ticker.trim() || !(Number(quantity) > 0) || (accounts.length > 1 && !resolvedAccount)}
            onClick={save}
          >
            {busy ? t.saving : t.save}
          </Button>
        </div>
      }
    >
      <form onSubmit={save} className="space-y-4">
        {accounts.length > 1 && (
          <Field label={t.investmentAccount}>
            <Select value={resolvedAccount} onChange={(e) => setAccount(e.target.value)}>
              {accounts.map((acc) => (
                <option key={acc.id} value={acc.id}>
                  {acc.name}
                </option>
              ))}
            </Select>
          </Field>
        )}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <Field label={t.ticker}>
            <Input value={ticker} onChange={(e) => setTicker(e.target.value)} placeholder="COMI" autoFocus dir="ltr" />
          </Field>
          <Field label={t.assetClass}>
            <Select value={assetClass} onChange={(e) => setAssetClass(e.target.value)}>
              <option value="stock">{t.assetClasses.stock}</option>
              <option value="fund">{t.assetClasses.fund}</option>
              <option value="gold">{t.assetClasses.gold}</option>
            </Select>
          </Field>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
          <Field label={t.side}>
            <Select value={side} onChange={(e) => setSide(e.target.value)}>
              <option value="buy">{t.sides.buy}</option>
              <option value="sell">{t.sides.sell}</option>
            </Select>
          </Field>
          <Field label={t.quantity}>
            <Input type="number" step="any" inputMode="decimal" value={quantity} onChange={(e) => setQuantity(e.target.value)} className="num" />
          </Field>
          <Field label={t.pricePerUnit}>
            <Input type="number" step="0.01" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} className="num" />
          </Field>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <Field label={t.fees}>
            <Input type="number" step="0.01" inputMode="decimal" value={fees} onChange={(e) => setFees(e.target.value)} className="num" />
          </Field>
          <Field label={t.date}>
            <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="num" dir="ltr" />
          </Field>
        </div>
      </form>
    </Sheet>
  );
}

function ValuationSheet({ open, holdings = [], accounts = [], onClose, onSaved }) {
  const { t } = useLanguage();
  const [account, setAccount] = useState("");
  const [ticker, setTicker] = useState("");
  const [value, setValue] = useState("");
  const [asOf, setAsOf] = useState(isoTodayCairo);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setAccount(accounts[0]?.id || "");
    setTicker("");
    setValue("");
    setAsOf(isoTodayCairo());
  }, [open, accounts]);

  const resolvedAccount = accounts.length === 1 ? accounts[0].id : account;

  async function save(e) {
    e.preventDefault();
    if (value === "" || Number(value) < 0) return;
    if (accounts.length > 1 && !resolvedAccount) return;
    setBusy(true);
    try {
      const payload = {
        ticker: ticker.trim().toUpperCase(),
        value: Number(value),
        as_of: asOf,
      };
      if (resolvedAccount) payload.account = resolvedAccount;
      await api("valuations", {
        method: "POST",
        body: payload,
      });
      toast.success(t.saved);
      onSaved?.();
      onClose?.();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={t.recordValue}
      footer={
        <div className="flex items-center justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            {t.cancel}
          </Button>
          <Button variant="primary" disabled={busy || value === "" || (accounts.length > 1 && !resolvedAccount)} onClick={save}>
            {busy ? t.saving : t.save}
          </Button>
        </div>
      }
    >
      <form onSubmit={save} className="space-y-4">
        {accounts.length > 1 && (
          <Field label={t.investmentAccount}>
            <Select value={resolvedAccount} onChange={(e) => setAccount(e.target.value)}>
              {accounts.map((acc) => (
                <option key={acc.id} value={acc.id}>
                  {acc.name}
                </option>
              ))}
            </Select>
          </Field>
        )}
        <Field label={t.ticker} hint={t.portfolioValue}>
          <Input list="falousi-holding-tickers" value={ticker} onChange={(e) => setTicker(e.target.value)} placeholder="COMI" dir="ltr" />
          <datalist id="falousi-holding-tickers">
            {holdings.map((h) => (
              <option key={h.ticker} value={h.ticker} />
            ))}
          </datalist>
        </Field>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <Field label={`${t.currentValue} (${t.egp})`}>
            <Input type="number" step="0.01" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} className="num" autoFocus />
          </Field>
          <Field label={t.date}>
            <Input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} className="num" dir="ltr" />
          </Field>
        </div>
      </form>
    </Sheet>
  );
}

export function InvestmentsScreen() {
  const { t } = useLanguage();
  const [data, setData] = useState(null);
  const [homeAccounts, setHomeAccounts] = useState([]);
  const [readsScreenshots, setReadsScreenshots] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [assetFilter, setAssetFilter] = useState("all");
  const [tradeOpen, setTradeOpen] = useState(false);
  const [valOpen, setValOpen] = useState(false);
  const shotRef = useRef(null);

  const load = useCallback(async () => {
    try {
      setError("");
      const [inv, home] = await Promise.all([api("investments"), api("home").catch(() => null)]);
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
    return onDataChanged(load);
  }, [load]);

  async function handleScreenshot(file) {
    if (!file) return;
    try {
      const res = await sendImage(file);
      if (res?.reply) toast.success(res.reply);
      load();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      if (shotRef.current) shotRef.current.value = "";
    }
  }

  async function deleteTrade(id) {
    try {
      await api(`trades/${encodeURIComponent(id)}`, { method: "DELETE" });
      toast.success(t.saved);
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  const holdings = useMemo(() => data?.holdings || [], [data]);
  const trades = useMemo(() => data?.trades || [], [data]);
  const investmentAccounts = useMemo(
    () => (data?.accounts?.length ? data.accounts : homeAccounts),
    [data, homeAccounts]
  );

  const filteredHoldings = useMemo(
    () => (assetFilter === "all" ? holdings : holdings.filter((h) => h.asset_class === assetFilter)),
    [holdings, assetFilter]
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
    [filteredHoldings]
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
              totals.unrealized > 0 ? "text-positive" : totals.unrealized < 0 ? "text-negative" : "text-ink",
          },
          {
            key: "realized",
            label: t.totalRealized,
            value: signedEgp(totals.realized),
            unit: t.egp,
            help: <HelpPopover align="end" title={t.totalRealized} body={investHelpText} />,
            toneClass:
              totals.realized > 0 ? "text-positive" : totals.realized < 0 ? "text-negative" : "text-ink",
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
                <YAxis {...AXIS_PROPS} tickFormatter={(v) => compactEgp(v * 100)} width={58} />
                <Tooltip
                  content={
                    <ChartTooltipBox
                      formatter={(val) => `${Number(val).toLocaleString("en-US")} ${t.egp}`}
                    />
                  }
                />
                <Bar dataKey="cost" name={t.costBasis} fill="var(--chart-2)" maxBarSize={24} radius={[3, 3, 0, 0]} />
                <Bar dataKey="value" name={t.currentValue} fill="var(--chart-1)" maxBarSize={24} radius={[3, 3, 0, 0]} />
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
                          <Badge tone="neutral">{t.assetClasses[h.asset_class] || h.asset_class}</Badge>
                        </td>
                        <td className="py-3 px-3 text-end num text-muted">{formatNumber(h.quantity, 4)}</td>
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
                            unreal > 0 ? "text-positive" : unreal < 0 ? "text-negative" : "text-faint"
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

      {/* Trade Ledger */}
      <Panel>
        <PanelHeader title={t.trades} />
        {trades.length > 0 ? (
          <div className="divide-y divide-rule text-sm">
            {trades.map((trItem) => (
              <div key={trItem.id} className="py-2.5 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5 min-w-0">
                  <Badge tone={trItem.side === "buy" ? "brand" : "warning"}>
                    {t.sides[trItem.side] || trItem.side}
                  </Badge>
                  <span className="font-mono font-semibold text-ink">{trItem.ticker}</span>
                  <span className="text-xs text-faint num" dir="ltr">
                    {formatNumber(trItem.quantity, 4)} @ {egp(trItem.price_pt)}
                  </span>
                  <span className="text-xs text-faint num" dir="ltr">
                    {trItem.trade_date}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => deleteTrade(trItem.id)}
                  aria-label={t.delete}
                  className="p-1.5 text-faint hover:text-negative pressable"
                >
                  <IconTrash className="w-4 h-4" />
                </button>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState message={t.noTrades} />
        )}
      </Panel>

      <TradeSheet open={tradeOpen} accounts={investmentAccounts} onClose={() => setTradeOpen(false)} onSaved={load} />
      <ValuationSheet open={valOpen} holdings={holdings} accounts={investmentAccounts} onClose={() => setValOpen(false)} onSaved={load} />
    </div>
  );
}
