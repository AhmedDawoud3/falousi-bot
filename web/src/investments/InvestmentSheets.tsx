import { type FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";
import { api } from "@/api/api";
import { useLanguage } from "@/i18n";
import type { Account } from "@/types/domain";
import { isoTodayCairo } from "@/ui/money";
import { Button, Field, Input, Select, Sheet } from "@/ui/ui";

export interface InvestmentHolding {
  ticker: string;
  asset_class: string;
  quantity: number;
  cost_pt?: number;
  value_pt?: number | null;
  unrealized_pt?: number;
  realized_pt?: number;
}

export interface TradeSheetProps {
  open: boolean;
  accounts?: Account[];
  onClose?: () => void;
  onSaved?: () => void;
}

export function TradeSheet({ open, accounts = [], onClose, onSaved }: TradeSheetProps) {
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

  async function save(e?: FormEvent) {
    e?.preventDefault();
    if (!ticker.trim() || !(Number(quantity) > 0) || !(Number(price) > 0)) return;
    if (accounts.length > 1 && !resolvedAccount) return;
    setBusy(true);
    try {
      const payload: {
        ticker: string;
        asset_class: string;
        side: string;
        quantity: number;
        price: number;
        fees: number;
        date: string;
        account?: string;
      } = {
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
            disabled={
              busy ||
              !ticker.trim() ||
              !(Number(quantity) > 0) ||
              (accounts.length > 1 && !resolvedAccount)
            }
            onClick={() => save()}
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
            <Input
              value={ticker}
              onChange={(e) => setTicker(e.target.value)}
              placeholder="COMI"
              autoFocus
              dir="ltr"
            />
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
            <Input
              type="number"
              step="any"
              inputMode="decimal"
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              className="num"
            />
          </Field>
          <Field label={t.pricePerUnit}>
            <Input
              type="number"
              step="0.01"
              inputMode="decimal"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
              className="num"
            />
          </Field>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <Field label={t.fees}>
            <Input
              type="number"
              step="0.01"
              inputMode="decimal"
              value={fees}
              onChange={(e) => setFees(e.target.value)}
              className="num"
            />
          </Field>
          <Field label={t.date}>
            <Input
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className="num"
              dir="ltr"
            />
          </Field>
        </div>
      </form>
    </Sheet>
  );
}

export interface ValuationSheetProps {
  open: boolean;
  holdings?: InvestmentHolding[];
  accounts?: Account[];
  onClose?: () => void;
  onSaved?: () => void;
}

export function ValuationSheet({
  open,
  holdings = [],
  accounts = [],
  onClose,
  onSaved,
}: ValuationSheetProps) {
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

  async function save(e?: FormEvent) {
    e?.preventDefault();
    if (value === "" || Number(value) < 0) return;
    if (accounts.length > 1 && !resolvedAccount) return;
    setBusy(true);
    try {
      const payload: {
        ticker: string;
        value: number;
        as_of: string;
        account?: string;
      } = {
        ticker: ticker.trim().toUpperCase(),
        value: Number(value),
        as_of: asOf,
      };
      if (resolvedAccount) payload.account = resolvedAccount;
      await api("valuations", {
        method: "POST",
        body: payload,
      });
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
          <Button
            variant="primary"
            disabled={busy || value === "" || (accounts.length > 1 && !resolvedAccount)}
            onClick={() => save()}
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
        <Field label={t.ticker} hint={t.portfolioValue}>
          <Input
            list="falousi-holding-tickers"
            value={ticker}
            onChange={(e) => setTicker(e.target.value)}
            placeholder="COMI"
            dir="ltr"
          />
          <datalist id="falousi-holding-tickers">
            {holdings.map((h) => (
              <option key={h.ticker} value={h.ticker} />
            ))}
          </datalist>
        </Field>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <Field label={`${t.currentValue} (${t.egp})`}>
            <Input
              type="number"
              step="0.01"
              inputMode="decimal"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              className="num"
              autoFocus
            />
          </Field>
          <Field label={t.date}>
            <Input
              type="date"
              value={asOf}
              onChange={(e) => setAsOf(e.target.value)}
              className="num"
              dir="ltr"
            />
          </Field>
        </div>
      </form>
    </Sheet>
  );
}
