import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { toast } from "sonner";
import clsx from "clsx";
import { useLanguage } from "../i18n.jsx";
import { api, formatNumber, fromEgp, sendImage } from "../lib.js";
import {
  Badge,
  inCategory,
  Button,
  EmptyState,
  Field,
  Icon,
  Input,
  KpiStrip,
  Money,
  Panel,
  Section,
  Select,
  Sheet,
  Skeleton,
} from "../ui.jsx";

export function People() {
  const { t, tr } = useLanguage();
  const [people, setPeople] = useState(null);
  const [busyKey, setBusyKey] = useState("");

  const load = useCallback(() => {
    api("people")
      .then((data) => setPeople(data.people || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    load();
    const handler = () => load();
    window.addEventListener("falousi:data-changed", handler);
    return () => window.removeEventListener("falousi:data-changed", handler);
  }, [load]);

  async function settle(key) {
    setBusyKey(key);
    try {
      await api(`people/${encodeURIComponent(key)}/settle`, { method: "POST" });
      toast.success(t.saved);
      load();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setBusyKey("");
    }
  }

  if (!people) {
    return <Panel><Skeleton rows={4} /></Panel>;
  }

  const owedToMePt = people
    .filter((p) => p.balance_pt > 0)
    .reduce((sum, p) => sum + p.balance_pt, 0);
  const iOwePt = people
    .filter((p) => p.balance_pt < 0)
    .reduce((sum, p) => sum + Math.abs(p.balance_pt), 0);

  return (
    <div className="space-y-4">
      <KpiStrip
        className="lg:grid-cols-2"
        items={[
          {
            label: t.peopleSummaryOwed,
            value: <Money pt={owedToMePt} className="text-brand" />,
          },
          {
            label: t.peopleSummaryOwing,
            value: <Money pt={iOwePt} className={iOwePt > 0 ? "text-wait" : "text-ink"} />,
          },
        ]}
      />

      <Section title={t.nav.people} description={t.navDesc.people}>
        {people.length === 0 ? (
          <EmptyState message={t.noPeople} />
        ) : (
          <div className="divide-y divide-rule">
            {people.map((person) => {
              const bal = person.balance_pt || 0;
              return (
                <div
                  key={person.key}
                  className="py-3.5 first:pt-0 last:pb-0 flex flex-wrap items-center justify-between gap-3"
                >
                  <div className="space-y-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-[14px] font-semibold text-ink">{tr(person.name)}</span>
                      <Badge tone={bal > 0 ? "brand" : bal < 0 ? "wait" : "neutral"}>
                        {bal > 0 ? t.owesMe : bal < 0 ? t.iOwe : t.settled}
                      </Badge>
                    </div>
                    {bal !== 0 && (
                      <p className="text-xs text-muted">
                        {bal > 0 ? t.forgiveHint : t.keepHint}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-3 shrink-0">
                    <div
                      className={clsx(
                        "text-base font-semibold",
                        bal > 0 ? "text-brand" : bal < 0 ? "text-wait" : "text-muted"
                      )}
                    >
                      <Money pt={Math.abs(bal)} />
                    </div>
                    {bal !== 0 && (
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={busyKey === person.key}
                        onClick={() => settle(person.key)}
                      >
                        {bal > 0 ? t.forgive : t.keepIt}
                      </Button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Section>
    </div>
  );
}

export function Investments() {
  const { lang, t } = useLanguage();
  const [data, setData] = useState(null);
  const [assetFilter, setAssetFilter] = useState("all");
  const [tradeSheet, setTradeSheet] = useState(false);
  const [valSheet, setValSheet] = useState(false);
  const [uploading, setUploading] = useState(false);

  const load = useCallback(() => {
    api("investments").then(setData).catch(() => {});
  }, []);

  useEffect(() => {
    load();
    const handler = () => load();
    window.addEventListener("falousi:data-changed", handler);
    return () => window.removeEventListener("falousi:data-changed", handler);
  }, [load]);

  const filteredHoldings = useMemo(() => {
    const list = data?.holdings || [];
    if (assetFilter === "all") return list;
    return list.filter((h) => h.asset_class === assetFilter);
  }, [data, assetFilter]);

  const totalUnrealizedPt = useMemo(
    () =>
      (data?.holdings || []).reduce(
        (sum, h) => sum + (h.unrealized_gain_pt || 0),
        0
      ),
    [data]
  );

  const totalRealizedPt = useMemo(
    () =>
      (data?.holdings || []).reduce(
        (sum, h) => sum + (h.realized_gain_pt || 0),
        0
      ),
    [data]
  );

  const holdingsChartData = useMemo(() => {
    return (data?.holdings || []).map((h) => {
      const costEgp = Math.round((h.cost_basis_pt || 0) / 100);
      const valEgp = Math.round(((h.current_value_pt ?? h.cost_basis_pt) || 0) / 100);
      const retPct = costEgp > 0 ? Number((((valEgp - costEgp) / costEgp) * 100).toFixed(1)) : 0;
      return {
        ticker: h.ticker,
        asset_class: h.asset_class,
        costEgp,
        valEgp,
        retPct,
      };
    });
  }, [data]);

  const assetAllocation = useMemo(() => {
    const map = new Map();
    const list = data?.holdings || [];
    let totalPt = 0;
    for (const h of list) {
      const valPt = (h.current_value_pt ?? h.cost_basis_pt) || 0;
      const costPt = h.cost_basis_pt || 0;
      totalPt += valPt;
      const cur = map.get(h.asset_class) || { cls: h.asset_class, valPt: 0, costPt: 0, count: 0 };
      cur.valPt += valPt;
      cur.costPt += costPt;
      cur.count += 1;
      map.set(h.asset_class, cur);
    }
    const colors = {
      stock: "var(--chart-1)",
      gold: "var(--chart-3)",
      fund: "var(--chart-2)",
    };
    return Array.from(map.values())
      .sort((a, b) => b.valPt - a.valPt)
      .map((item) => ({
        ...item,
        sharePct: totalPt > 0 ? Math.round((item.valPt / totalPt) * 100) : 0,
        retPct:
          item.costPt > 0
            ? Number((((item.valPt - item.costPt) / item.costPt) * 100).toFixed(1))
            : 0,
        color: colors[item.cls] || "var(--chart-4)",
      }));
  }, [data]);

  async function onUploadThndr(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setUploading(true);
    try {
      const res = await sendImage(file);
      if (res.reply) toast.success(res.reply);
      load();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setUploading(false);
    }
  }

  async function removeTrade(id) {
    try {
      await api(`trades/${id}`, { method: "DELETE" });
      toast.success(t.delete);
      load();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  if (!data) {
    return (
      <div className="space-y-4">
        <Panel><Skeleton rows={2} /></Panel>
        <Panel><Skeleton rows={4} /></Panel>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Wallet Lead Strip */}
      <Panel className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="text-xs font-medium text-muted">{t.portfolioValue}</div>
            <div className="text-3xl md:text-[34px] font-bold tracking-tight text-ink mt-1">
              <Money pt={data.portfolio_value_pt || 0} animate />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label
              className={clsx(
                "pressable h-9 px-3 rounded-md border border-control bg-surface text-ink text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer hover-surface",
                uploading && "opacity-45 pointer-events-none"
              )}
            >
              <Icon name="camera" className="w-3.5 h-3.5" />
              <span>{uploading ? t.readingImage : t.uploadThndrShot}</span>
              <input
                type="file"
                accept="image/*"
                className="hidden"
                disabled={uploading}
                onChange={onUploadThndr}
              />
            </label>
            <Button variant="secondary" size="md" onClick={() => setValSheet(true)}>
              {t.recordValue}
            </Button>
            <Button size="md" onClick={() => setTradeSheet(true)}>
              <Icon name="plus" className="w-4 h-4" />
              {t.addTrade}
            </Button>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 divide-x rtl:divide-x-reverse divide-line pt-3 border-t border-line text-xs">
          <div className="pe-3">
            <div className="text-muted">{t.totalUnrealized}</div>
            <div
              className={clsx(
                "text-sm font-semibold mt-0.5",
                totalUnrealizedPt >= 0 ? "text-brand" : "text-stop"
              )}
            >
              <Money pt={totalUnrealizedPt} signed />
            </div>
          </div>
          <div className="px-3">
            <div className="text-muted">{t.totalRealized}</div>
            <div
              className={clsx(
                "text-sm font-semibold mt-0.5",
                totalRealizedPt >= 0 ? "text-brand" : "text-stop"
              )}
            >
              <Money pt={totalRealizedPt} signed />
            </div>
          </div>
          <div className="ps-3 hidden sm:block">
            <div className="text-muted">{t.holdings}</div>
            <div className="text-sm font-semibold text-ink mt-0.5 num">
              {(data.holdings || []).length}
            </div>
          </div>
        </div>
      </Panel>

      {/* Portfolio Quantitative Charts */}
      {holdingsChartData.length > 0 && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
          <div className="lg:col-span-7 flex">
            <Section
              title={t.holdingsAnalyticsTitle}
              description={t.holdingsAnalyticsDesc}
              className="w-full"
            >
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-4 text-xs text-muted">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-sm bg-chart-2" />
                    {t.costBasis}
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-sm bg-chart-1" />
                    {t.currentValue}
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-full bg-chart-3" />
                    Return %
                  </span>
                </div>
                <div className="h-60 w-full" dir="ltr">
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart
                      data={holdingsChartData}
                      margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
                    >
                      <CartesianGrid stroke="var(--rule)" strokeDasharray="3 3" vertical={false} />
                      <XAxis
                        dataKey="ticker"
                        tick={{ fill: "var(--ink)", fontSize: 12 }}
                        axisLine={{ stroke: "var(--border)" }}
                        tickLine={false}
                      />
                      <YAxis
                        yAxisId="left"
                        tick={{ fill: "var(--muted)", fontSize: 12 }}
                        axisLine={false}
                        tickLine={false}
                        width={48}
                        tickFormatter={(v) => `${Math.round(v / 1000)}k`}
                      />
                      <YAxis
                        yAxisId="right"
                        orientation="right"
                        tick={{ fill: "var(--muted)", fontSize: 12 }}
                        axisLine={false}
                        tickLine={false}
                        width={42}
                        tickFormatter={(v) => `${v}%`}
                      />
                      <Tooltip
                        contentStyle={{
                          background: "var(--surface)",
                          border: "1px solid var(--border)",
                          borderRadius: "8px",
                          fontSize: "12px",
                        }}
                        formatter={(val, name) =>
                          String(name).includes("%")
                            ? [`+${val}%`, name]
                            : [`${formatNumber(val, lang)} ${t.currency}`, name]
                        }
                      />
                      <Bar
                        yAxisId="left"
                        dataKey="costEgp"
                        name={t.costBasis}
                        fill="var(--chart-2)"
                        radius={[3, 3, 0, 0]}
                        maxBarSize={26}
                      />
                      <Bar
                        yAxisId="left"
                        dataKey="valEgp"
                        name={t.currentValue}
                        fill="var(--chart-1)"
                        radius={[3, 3, 0, 0]}
                        maxBarSize={26}
                      />
                      <Line
                        yAxisId="right"
                        type="monotone"
                        dataKey="retPct"
                        name="Return %"
                        stroke="var(--chart-3)"
                        strokeWidth={2.25}
                        dot={{ r: 3.5, fill: "var(--chart-3)" }}
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </Section>
          </div>

          <div className="lg:col-span-5 flex">
            <Section
              title={t.assetClass}
              description={t.portfolioValue}
              className="w-full"
            >
              <div className="space-y-4">
                <div className="h-3 rounded-full bg-raised border border-line overflow-hidden flex">
                  {assetAllocation.map((a) => (
                    <div
                      key={a.cls}
                      className="h-full first:rounded-s-full last:rounded-e-full transition-[width]"
                      style={{
                        width: `${Math.max(4, a.sharePct)}%`,
                        backgroundColor: a.color,
                      }}
                      title={`${t.assetClasses[a.cls] || a.cls}: ${a.sharePct}%`}
                    />
                  ))}
                </div>

                <div className="divide-y divide-rule">
                  {assetAllocation.map((a) => (
                    <div key={a.cls} className="py-2.5 first:pt-0 last:pb-0 space-y-1">
                      <div className="flex items-center justify-between text-xs">
                        <span className="inline-flex items-center gap-2 font-semibold text-ink">
                          <span
                            className="w-2.5 h-2.5 rounded-sm shrink-0"
                            style={{ backgroundColor: a.color }}
                          />
                          {t.assetClasses[a.cls] || a.cls}
                          <Badge tone="neutral" className="num">
                            {a.sharePct}%
                          </Badge>
                        </span>
                        <span className="num font-semibold text-brand">
                          +{a.retPct}%
                        </span>
                      </div>
                      <div className="flex items-center justify-between text-xs text-muted num">
                        <span>
                          {t.costBasis}: <Money pt={a.costPt} />
                        </span>
                        <span className="text-ink font-semibold">
                          <Money pt={a.valPt} />
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </Section>
          </div>
        </div>
      )}

      {/* Holdings Ledger */}
      <Section
        title={t.holdings}
        noPad
        action={
          <div className="inline-flex rounded-md bg-raised border border-line p-0.5">
            {["all", "stock", "fund", "gold"].map((cls) => (
              <button
                key={cls}
                type="button"
                onClick={() => setAssetFilter(cls)}
                className={clsx(
                  "px-2.5 py-1 rounded text-xs font-medium transition-colors",
                  assetFilter === cls
                    ? "bg-surface text-ink border border-line"
                    : "text-muted hover:text-ink"
                )}
              >
                {t.assetClasses[cls]}
              </button>
            ))}
          </div>
        }
      >
        {filteredHoldings.length === 0 ? (
          <div className="p-6">
            <EmptyState message={t.noHoldings} />
          </div>
        ) : (
          <>
            <div className="hidden md:block overflow-x-auto">
              <table className="w-full text-xs border-collapse">
                <thead>
                  <tr className="bg-raised border-b border-line text-muted">
                    <th className="py-2.5 px-4 text-start font-medium">{t.ticker}</th>
                    <th className="py-2.5 px-3 text-start font-medium">{t.assetClass}</th>
                    <th className="py-2.5 px-3 text-end font-medium">{t.quantity}</th>
                    <th className="py-2.5 px-3 text-end font-medium">{t.costBasis}</th>
                    <th className="py-2.5 px-3 text-end font-medium">{t.currentValue}</th>
                    <th className="py-2.5 px-4 text-end font-medium">{t.unrealizedGain}</th>
                    <th className="py-2.5 px-4 text-end font-medium">{t.realizedGain}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule">
                  {filteredHoldings.map((h) => (
                    <tr key={h.ticker} className="hover-surface">
                      <td className="py-3 px-4 num font-semibold text-ink">
                        {h.ticker}
                      </td>
                      <td className="py-3 px-3">
                        <Badge tone="neutral">
                          {t.assetClasses[h.asset_class] || h.asset_class}
                        </Badge>
                      </td>
                      <td className="py-3 px-3 text-end num text-ink">{h.quantity}</td>
                      <td className="py-3 px-3 text-end">
                        <Money pt={h.cost_basis_pt} />
                      </td>
                      <td className="py-3 px-3 text-end font-semibold text-ink">
                        {h.current_value_pt !== null ? (
                          <Money pt={h.current_value_pt} />
                        ) : (
                          <span className="text-faint">{t.unvalued}</span>
                        )}
                      </td>
                      <td className="py-3 px-4 text-end">
                        {h.unrealized_gain_pt !== null ? (
                          <Money
                            pt={h.unrealized_gain_pt}
                            signed
                            className={
                              h.unrealized_gain_pt >= 0
                                ? "text-brand font-semibold"
                                : "text-stop font-semibold"
                            }
                          />
                        ) : (
                          <span className="text-faint">-</span>
                        )}
                      </td>
                      <td className="py-3 px-4 text-end">
                        <Money
                          pt={h.realized_gain_pt || 0}
                          signed
                          className={
                            (h.realized_gain_pt || 0) >= 0 ? "text-ink" : "text-stop"
                          }
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="md:hidden divide-y divide-rule">
              {filteredHoldings.map((h) => (
                <div key={h.ticker} className="p-3.5 space-y-2">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span className="num font-semibold text-ink text-sm">
                        {h.ticker}
                      </span>
                      <Badge tone="neutral">
                        {t.assetClasses[h.asset_class] || h.asset_class}
                      </Badge>
                    </div>
                    <span className="text-xs text-muted num">
                      {t.quantity}: {h.quantity}
                    </span>
                  </div>
                  <div className="grid grid-cols-3 gap-2 text-xs pt-1">
                    <div>
                      <div className="text-faint">{t.costBasis}</div>
                      <Money pt={h.cost_basis_pt} className="font-medium text-ink" />
                    </div>
                    <div>
                      <div className="text-faint">{t.currentValue}</div>
                      {h.current_value_pt !== null ? (
                        <Money pt={h.current_value_pt} className="font-semibold text-ink" />
                      ) : (
                        <span className="text-faint">{t.unvalued}</span>
                      )}
                    </div>
                    <div className="text-end">
                      <div className="text-faint">{t.unrealizedGain}</div>
                      {h.unrealized_gain_pt !== null ? (
                        <Money
                          pt={h.unrealized_gain_pt}
                          signed
                          className={
                            h.unrealized_gain_pt >= 0
                              ? "text-brand font-semibold"
                              : "text-stop font-semibold"
                          }
                        />
                      ) : (
                        <span className="text-faint">-</span>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </Section>

      {/* Trade History */}
      <Section title={t.trades} noPad>
        {(data.trades || []).length === 0 ? (
          <div className="p-6">
            <EmptyState message={t.noTrades} />
          </div>
        ) : (
          <div className="divide-y divide-rule">
            {data.trades.map((trade) => (
              <div
                key={trade.id}
                className="px-4 py-3 flex items-center justify-between gap-3 text-xs"
              >
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                  <span className="num font-semibold text-ink">{trade.ticker}</span>
                  <Badge
                    tone={
                      trade.side === "buy"
                        ? "brand"
                        : trade.side === "sell"
                        ? "wait"
                        : "neutral"
                    }
                  >
                    {t.sides[trade.side] || trade.side}
                  </Badge>
                  <span className="text-muted num">
                    {trade.quantity ? `${trade.quantity} × ` : ""}
                    <Money pt={trade.price_pt} />
                  </span>
                  <span className="text-faint num">· {trade.date}</span>
                </div>
                <Button variant="ghost" size="xs" onClick={() => removeTrade(trade.id)}>
                  <Icon name="trash" className="w-3.5 h-3.5" />
                  {t.delete}
                </Button>
              </div>
            ))}
          </div>
        )}
      </Section>

      <AddTradeSheet
        open={tradeSheet}
        onClose={() => setTradeSheet(false)}
        onSaved={() => {
          setTradeSheet(false);
          load();
        }}
      />

      <AddValuationSheet
        open={valSheet}
        onClose={() => setValSheet(false)}
        onSaved={() => {
          setValSheet(false);
          load();
        }}
      />
    </div>
  );
}

function AddTradeSheet({ open, onClose, onSaved }) {
  const { t } = useLanguage();
  const [ticker, setTicker] = useState("");
  const [side, setSide] = useState("buy");
  const [quantity, setQuantity] = useState("");
  const [price, setPrice] = useState("");
  const [fees, setFees] = useState("");
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await api("trades", {
        method: "POST",
        body: {
          ticker,
          side,
          quantity: Number(quantity),
          price,
          fees: fees || 0,
          date,
        },
      });
      toast.success(t.saved);
      setTicker("");
      setQuantity("");
      setPrice("");
      setFees("");
      onSaved();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={open} onClose={onClose} title={t.addTrade}>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label={t.ticker}>
            <Input value={ticker} onChange={(e) => setTicker(e.target.value)} required />
          </Field>
          <Field label={t.side}>
            <Select value={side} onChange={(e) => setSide(e.target.value)}>
              {["buy", "sell"].map((item) => (
                <option key={item} value={item}>
                  {t.sides[item]}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t.quantity}>
            <Input
              type="number"
              step="0.0001"
              min="0.0001"
              numeric
              required
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
            />
          </Field>
          <Field label={t.pricePerUnit}>
            <Input
              type="number"
              step="0.01"
              min="0.01"
              numeric
              required
              value={price}
              onChange={(e) => setPrice(e.target.value)}
            />
          </Field>
          <Field label={t.fees}>
            <Input
              type="number"
              step="0.01"
              min="0"
              numeric
              value={fees}
              onChange={(e) => setFees(e.target.value)}
            />
          </Field>
          <Field label={t.date}>
            <Input type="date" numeric value={date} onChange={(e) => setDate(e.target.value)} required />
          </Field>
        </div>
        <div className="flex justify-end gap-2 pt-3 border-t border-line">
          <Button variant="secondary" onClick={onClose}>
            {t.cancel}
          </Button>
          <Button type="submit" disabled={busy}>
            {busy ? t.saving : t.save}
          </Button>
        </div>
      </form>
    </Sheet>
  );
}

function AddValuationSheet({ open, onClose, onSaved }) {
  const { lang, t } = useLanguage();
  const [ticker, setTicker] = useState("");
  const [value, setValue] = useState("");
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await api("valuations", {
        method: "POST",
        body: { account: "thndr", ticker, value, as_of: date },
      });
      toast.success(t.saved);
      setTicker("");
      setValue("");
      onSaved();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={open} onClose={onClose} title={t.recordValue}>
      <form onSubmit={submit} className="space-y-4">
        <Field label={t.ticker}>
          <Input
            value={ticker}
            placeholder={lang === "ar" ? "COMI (أو سيبه فاضي لإجمالي المحفظة)" : "COMI (or leave blank for total portfolio)"}
            onChange={(e) => setTicker(e.target.value)}
          />
        </Field>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label={t.currentValue}>
            <Input
              type="number"
              step="0.01"
              min="0"
              numeric
              required
              value={value}
              onChange={(e) => setValue(e.target.value)}
            />
          </Field>
          <Field label={t.date}>
            <Input type="date" numeric value={date} onChange={(e) => setDate(e.target.value)} required />
          </Field>
        </div>
        <div className="flex justify-end gap-2 pt-3 border-t border-line">
          <Button variant="secondary" onClick={onClose}>
            {t.cancel}
          </Button>
          <Button type="submit" disabled={busy}>
            {busy ? t.saving : t.save}
          </Button>
        </div>
      </form>
    </Sheet>
  );
}

export function Settings() {
  const { lang, setLang, theme, setTheme, t } = useLanguage();
  const [data, setData] = useState(null);
  const [budget, setBudget] = useState("");
  const [accountName, setAccountName] = useState("");
  const [opening, setOpening] = useState("");

  const load = useCallback(() => {
    api("settings")
      .then((next) => {
        setData(next);
        setBudget(fromEgp(next.budget_pt));
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (!data) {
    return <Panel><Skeleton rows={5} /></Panel>;
  }

  async function saveBudget(e) {
    e.preventDefault();
    try {
      await api("settings", { method: "PATCH", body: { budget } });
      toast.success(t.saved);
      load();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  async function saveMode(budget_mode) {
    if (budget_mode === data.budget_mode) return;
    try {
      await api("settings", { method: "PATCH", body: { budget_mode } });
      toast.success(t.saved);
      load();
      window.dispatchEvent(new Event("falousi:data-changed"));
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  async function addAccount(e) {
    e.preventDefault();
    try {
      await api("accounts", {
        method: "POST",
        body: { name: accountName, opening_balance: opening || 0 },
      });
      setAccountName("");
      setOpening("");
      toast.success(t.saved);
      load();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  return (
    <div className="divide-y divide-line">
      {/* Row 1: Language & Theme */}
      <SettingRow title={t.language} description={t.languageDesc}>
        <Panel className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-xs font-medium text-muted">{t.language}</span>
            <div className="inline-flex rounded-md bg-raised border border-line p-0.5">
              <button
                type="button"
                onClick={() => setLang("ar")}
                className={clsx(
                  "px-3 py-1.5 rounded text-xs font-medium transition-colors",
                  lang === "ar"
                    ? "bg-surface text-ink border border-line"
                    : "text-muted hover:text-ink"
                )}
              >
                {t.arabic}
              </button>
              <button
                type="button"
                onClick={() => setLang("en")}
                className={clsx(
                  "px-3 py-1.5 rounded text-xs font-medium transition-colors",
                  lang === "en"
                    ? "bg-surface text-ink border border-line"
                    : "text-muted hover:text-ink"
                )}
              >
                {t.english}
              </button>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-rule">
            <div>
              <div className="text-xs font-medium text-ink">{t.themeLabel}</div>
              <div className="text-xs text-muted">{t.themeDesc}</div>
            </div>
            <div className="inline-flex rounded-md bg-raised border border-line p-0.5">
              {[
                { key: "light", label: t.themeLight },
                { key: "dark", label: t.themeDark },
                { key: "system", label: t.themeSystem },
              ].map((opt) => (
                <button
                  key={opt.key}
                  type="button"
                  onClick={() => setTheme(opt.key)}
                  className={clsx(
                    "px-2.5 py-1.5 rounded text-xs font-medium transition-colors",
                    theme === opt.key
                      ? "bg-surface text-ink border border-line"
                      : "text-muted hover:text-ink"
                  )}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
        </Panel>
      </SettingRow>

      {/* Budget mode: a monthly number, or a pool filled by splitting each income */}
      <SettingRow title={t.incomeUi.modeTitle} description={t.incomeUi.modeDesc}>
        <Panel className="flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex rounded-md bg-raised border border-line p-0.5" role="group" aria-label={t.incomeUi.modeTitle}>
            {["monthly", "income"].map((mode) => (
              <button
                key={mode}
                type="button"
                aria-pressed={data.budget_mode === mode}
                onClick={() => saveMode(mode)}
                className={clsx(
                  "px-3 py-1.5 rounded text-xs font-medium transition-colors",
                  data.budget_mode === mode ? "bg-surface text-ink border border-line" : "text-muted hover:text-ink"
                )}
              >
                {t.incomeUi[mode]}
              </button>
            ))}
          </div>
          {data.budget_mode === "income" && data.pool_start && (
            <span className="text-xs text-muted num">{t.incomeUi.poolSince(data.pool_start)}</span>
          )}
        </Panel>
      </SettingRow>

      {/* Row 2: Monthly Free Budget */}
      <SettingRow title={t.freeBudget} description={t.budgetDesc}>
        <Panel>
          <form onSubmit={saveBudget} className="flex flex-wrap items-end gap-3">
            <Field label={t.amount} className="flex-1 min-w-[200px]">
              <Input
                type="number"
                step="0.01"
                min="1"
                numeric
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
              />
            </Field>
            <Button type="submit">{t.save}</Button>
          </form>
        </Panel>
      </SettingRow>

      {/* Row 3: Accounts */}
      <SettingRow title={t.accounts} description={t.accountsDesc}>
        <Panel className="space-y-4">
          <div className="divide-y divide-rule">
            {(data.accounts || []).map((account) => (
              <AccountRow key={account.key} account={account} onChanged={load} />
            ))}
          </div>

          <form
            onSubmit={addAccount}
            className="grid grid-cols-1 sm:grid-cols-12 gap-2.5 items-end pt-3 border-t border-line"
          >
            <Field label={t.accountName} className="sm:col-span-5">
              <Input
                value={accountName}
                onChange={(e) => setAccountName(e.target.value)}
                required
              />
            </Field>
            <Field label={t.openingBalance} className="sm:col-span-4">
              <Input
                type="number"
                step="0.01"
                min="0"
                numeric
                value={opening}
                onChange={(e) => setOpening(e.target.value)}
              />
            </Field>
            <div className="sm:col-span-3">
              <Button type="submit" className="w-full">
                <Icon name="plus" className="w-3.5 h-3.5" />
                {t.addAccount}
              </Button>
            </div>
          </form>
        </Panel>
      </SettingRow>

      {/* Row 4: Category Monthly Limits */}
      <SettingRow title={t.categoryLimits} description={t.categoryLimitsDesc}>
        <CategoryTree categories={data.categories || []} onChanged={load} />
      </SettingRow>

      {/* Row 5: Owner Profile */}
      <SettingRow title={t.profile} description={t.profileDesc}>
        <Panel>
          <ProfileForm profile={typeof data.profile === "string" ? data.profile : ""} onChanged={load} />
        </Panel>
      </SettingRow>

      {/* Row 6: What the AI learned (lessons and notes), so the memory can be checked */}
      <SettingRow title={t.learned} description={t.learnedDesc}>
        <Learned />
      </SettingRow>
    </div>
  );
}

function Learned() {
  const { t, tr } = useLanguage();
  const [data, setData] = useState(null);
  const load = useCallback(() => {
    api("learned")
      .then(setData)
      .catch(() => setData({}));
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  async function forget(path) {
    try {
      await api(path, { method: "DELETE" });
      toast.success(t.forgotten);
      load();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  if (!data) return <Panel><Skeleton rows={2} /></Panel>;
  const lessons = data.lessons || [];
  const notes = data.notes || [];
  const row = (key, content, path) => (
    <div key={key} className="py-2.5 first:pt-0 last:pb-0 flex items-start justify-between gap-3">
      <div className="min-w-0 flex-1 text-[13px] text-ink leading-relaxed break-words">{content}</div>
      <Button variant="ghost" size="xs" onClick={() => forget(path)}>
        {t.forget}
      </Button>
    </div>
  );
  return (
    <Panel>
      {lessons.length === 0 && notes.length === 0 && <p className="text-xs text-muted">{t.learnedEmpty}</p>}
      {lessons.length > 0 && (
        <div className="space-y-2">
          <h4 className="text-xs font-semibold text-muted">{t.learnedLessons}</h4>
          <div className="divide-y divide-rule">
            {lessons.map((lesson) =>
              row(
                lesson.key,
                <>
                  <bdi>{tr(lesson.was || lesson.note)}</bdi>
                  <span className="text-faint mx-1.5 inline-block rtl:-scale-x-100" aria-hidden="true">→</span>
                  {lesson.was && <bdi className="font-medium">{tr(lesson.note)}</bdi>}
                  {lesson.was && lesson.category && <span className="text-faint">{" · "}</span>}
                  {lesson.category && <bdi className="font-medium">{tr(lesson.category)}</bdi>}
                  {lesson.kind !== "free" && (
                    <Badge tone="neutral" className="ms-1.5">
                      {t.kinds?.[lesson.kind] || lesson.kind}
                    </Badge>
                  )}
                  {lesson.count > 1 && (
                    <span className="text-[11px] text-faint ms-1.5">
                      <span className="num">{lesson.count}</span> {t.learnedTimes}
                    </span>
                  )}
                </>,
                `lessons/${encodeURIComponent(lesson.key)}`
              )
            )}
          </div>
        </div>
      )}
      {notes.length > 0 && (
        <div className={clsx("space-y-2", lessons.length > 0 && "mt-4 pt-4 border-t border-rule")}>
          <h4 className="text-xs font-semibold text-muted">{t.learnedNotes}</h4>
          <div className="divide-y divide-rule">
            {notes.map((note) => row(note.id, <span dir="auto" className="block whitespace-pre-wrap">{tr(note.text)}</span>, `notes/${note.id}`))}
          </div>
        </div>
      )}
    </Panel>
  );
}

function SettingRow({ title, description, children }) {
  return (
    <div className="py-5 first:pt-0 last:pb-0 grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      <div className="lg:col-span-4 space-y-1">
        <h3 className="text-[14px] font-semibold text-ink">{title}</h3>
        {description && <p className="text-xs text-muted leading-relaxed">{description}</p>}
      </div>
      <div className="lg:col-span-8">{children}</div>
    </div>
  );
}

function AccountRow({ account, onChanged }) {
  const { t, tr } = useLanguage();
  const [opening, setOpening] = useState(() => fromEgp(account.opening_pt));

  async function save(patch) {
    try {
      await api(`accounts/${account.key}`, { method: "PATCH", body: patch });
      toast.success(t.saved);
      onChanged();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  return (
    <div className="py-3 first:pt-0 last:pb-0 flex flex-wrap items-center justify-between gap-3">
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <span className="text-[13px] font-semibold text-ink">{tr(account.name)}</span>
          {account.is_default && <Badge tone="brand">{t.defaultAccount}</Badge>}
        </div>
        <div className="text-xs text-muted mt-0.5">
          <Money pt={account.balance_pt} />
        </div>
      </div>

      <div className="flex items-center gap-2">
        <Input
          type="number"
          step="0.01"
          min="0"
          numeric
          className="w-28"
          value={opening}
          onChange={(e) => setOpening(e.target.value)}
        />
        <Button variant="secondary" size="sm" onClick={() => save({ opening_balance: opening || 0 })}>
          {t.save}
        </Button>
        {!account.is_default && (
          <Button variant="ghost" size="sm" onClick={() => save({ is_default: true })}>
            {t.setDefault}
          </Button>
        )}
      </div>
    </div>
  );
}

// The backend sends nodes sorted by path, so each parent comes right before its children.
function CategoryTree({ categories, onChanged }) {
  const [closed, setClosed] = useState(() => new Set());
  const parents = new Set(categories.map((c) => c.parent).filter(Boolean));
  const hidden = (c) => [...closed].some((p) => inCategory(c.canonical, p) && c.canonical !== p);
  const toggle = (path) =>
    setClosed((prev) => {
      const next = new Set(prev);
      next.has(path) ? next.delete(path) : next.add(path);
      return next;
    });
  return (
    <Panel className="divide-y divide-rule">
      {categories
        .filter((c) => !hidden(c))
        .map((category) => (
          <CategoryRow
            key={category.key}
            category={category}
            onChanged={onChanged}
            open={parents.has(category.canonical) ? !closed.has(category.canonical) : null}
            onToggle={() => toggle(category.canonical)}
          />
        ))}
    </Panel>
  );
}

function CategoryRow({ category, onChanged, open, onToggle }) {
  const { t, tr } = useLanguage();
  const [limit, setLimit] = useState(() => fromEgp(category.monthly_limit_pt));

  async function save() {
    try {
      await api(`categories/${encodeURIComponent(category.key)}`, {
        method: "PATCH",
        body: { limit: limit || 0 },
      });
      toast.success(t.saved);
      onChanged();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  return (
    <div className="py-2.5 first:pt-0 last:pb-0 flex items-center justify-between gap-3">
      <div className="min-w-0 flex-1 flex items-center gap-1.5" style={{ paddingInlineStart: `${(category.depth || 0) * 20}px` }}>
        {open === null ? (
          <span className="w-5 shrink-0" aria-hidden="true" />
        ) : (
          <button
            type="button"
            onClick={onToggle}
            aria-expanded={open}
            aria-label={open ? t.collapse : t.expand}
            className="w-5 h-5 shrink-0 grid place-items-center rounded text-muted hover:text-ink"
          >
            <span aria-hidden="true" className={clsx("text-[10px] transition-transform", open ? "rotate-90" : "rtl:rotate-180")}>▶</span>
          </button>
        )}
        <bdi className={clsx("text-[13px] text-ink truncate", category.depth ? "font-normal" : "font-semibold")}>{tr(category.name)}</bdi>
      </div>
      <div className="flex items-center gap-2 shrink-0 w-40 sm:w-52">
        <Input
          type="number"
          step="0.01"
          min="0"
          numeric
          className="w-28"
          placeholder={t.noLimit}
          value={limit}
          onChange={(e) => setLimit(e.target.value)}
        />
        <Button variant="secondary" size="sm" onClick={save}>
          {t.save}
        </Button>
      </div>
    </div>
  );
}

function ProfileForm({ profile, onChanged }) {
  const { t } = useLanguage();
  const [text, setText] = useState(profile);

  async function submit(e) {
    e.preventDefault();
    try {
      await api("settings", { method: "PATCH", body: { profile: text } });
      toast.success(t.saved);
      onChanged();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  return (
    <form onSubmit={submit} className="space-y-3">
      <textarea
        value={text}
        maxLength={4000}
        rows={6}
        dir="auto"
        placeholder={t.plannerUi.profileText}
        onChange={(e) => setText(e.target.value)}
        className="w-full rounded-md bg-surface border border-control px-3 py-2 text-[13px] text-ink"
      />
      <div className="flex justify-end pt-2 border-t border-rule">
        <Button type="submit">{t.save}</Button>
      </div>
    </form>
  );
}
