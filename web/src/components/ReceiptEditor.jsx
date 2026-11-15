import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { api } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { egp, fromEgpInput } from "../lib/money.js";
import { Button, Field, Input } from "./ui.jsx";

function parseUnitPt(text) {
  const raw = String(text ?? "").trim();
  if (!raw) return null;
  const num = Number(raw);
  if (!Number.isFinite(num) || num < 0) return null;
  return Math.round(num * 100);
}

function toLineState(raw, idx) {
  const qty = Number(raw?.qty) > 0 ? Number(raw.qty) : 1;
  const unitPt =
    raw?.unit_pt !== undefined
      ? raw.unit_pt
      : raw?.pt != null
        ? Math.round(Number(raw.pt) / qty)
        : null;
  return {
    id: raw?.id || `l${idx + 1}`,
    name: raw?.name || raw?.item || "",
    original: raw?.original !== undefined ? raw.original : raw?.item || "",
    item_key: raw?.item_key || "",
    qty: String(qty),
    unitInput: unitPt == null ? "" : String(unitPt / 100),
    category: raw?.category || "",
  };
}

export function ReceiptEditor({ entry, categories = [], merchants = [], onReceiptSaved }) {
  const { t } = useLanguage();
  const receipt = entry?.receipt;
  const [merchant, setMerchant] = useState("");
  const [storeType, setStoreType] = useState("");
  const [time, setTime] = useState("");
  const [payment, setPayment] = useState("");
  const [vat, setVat] = useState("");
  const [service, setService] = useState("");
  const [delivery, setDelivery] = useState("");
  const [discount, setDiscount] = useState("");
  const [lines, setLines] = useState([]);
  const [statedTotalPt, setStatedTotalPt] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!receipt) return;
    setMerchant(receipt.merchant || "");
    setStoreType(receipt.store_type || "");
    setTime(receipt.time || "");
    setPayment(receipt.payment || "");
    setVat(fromEgpInput(receipt.vat_pt));
    setService(fromEgpInput(receipt.service_pt));
    setDelivery(fromEgpInput(receipt.delivery_pt));
    setDiscount(fromEgpInput(receipt.discount_pt));
    setLines(Array.isArray(receipt.lines) ? receipt.lines.map(toLineState) : []);
    const stated =
      receipt.stated_total_pt !== undefined
        ? receipt.stated_total_pt
        : receipt.v !== 2 && receipt.total_pt != null
          ? receipt.total_pt
          : null;
    setStatedTotalPt(stated);
  }, [entry?.id, receipt]);

  const computedTotalPt = useMemo(() => {
    const linesSum = lines.reduce((sum, line) => {
      const unitPt = parseUnitPt(line.unitInput);
      const qty = Number(line.qty) > 0 ? Number(line.qty) : 0;
      return unitPt == null || qty <= 0 ? sum : sum + Math.round(unitPt * qty);
    }, 0);
    const extras =
      (parseUnitPt(vat) || 0) +
      (parseUnitPt(service) || 0) +
      (parseUnitPt(delivery) || 0) -
      (parseUnitPt(discount) || 0);
    return Math.max(0, linesSum + extras);
  }, [lines, vat, service, delivery, discount]);

  if (!receipt) return null;

  function updateLine(idx, patch) {
    setLines((prev) => prev.map((line, i) => (i === idx ? { ...line, ...patch } : line)));
  }

  function stepQty(idx, delta) {
    setLines((prev) =>
      prev.map((line, i) => {
        if (i !== idx) return line;
        const cur = Number(line.qty) || 1;
        const next = Math.max(1, Math.round((cur + delta) * 100) / 100);
        return { ...line, qty: String(next) };
      })
    );
  }

  function addLine() {
    setLines((prev) => [
      ...prev,
      { id: `l${prev.length + 1}`, name: "", original: "", item_key: "", qty: "1", unitInput: "", category: "" },
    ]);
  }

  function removeLine(idx) {
    setLines((prev) => prev.filter((_, i) => i !== idx));
  }

  async function saveReceipt() {
    if (lines.some((l) => !(Number(l.qty) > 0))) {
      toast.error(t.chatUi.failed);
      return;
    }
    setBusy(true);
    try {
      const payload = {
        merchant: merchant.trim(),
        store_type: storeType.trim(),
        time: time.trim(),
        payment: payment.trim(),
        source: receipt.source || "",
        vat_pt: parseUnitPt(vat) || 0,
        service_pt: parseUnitPt(service) || 0,
        delivery_pt: parseUnitPt(delivery) || 0,
        discount_pt: parseUnitPt(discount) || 0,
        stated_total_pt: statedTotalPt,
        lines: lines.map((line, i) => ({
          id: line.id || `l${i + 1}`,
          name: line.name.trim(),
          original: line.original.trim(),
          item_key: line.item_key || "",
          qty: Number(line.qty),
          unit_pt: parseUnitPt(line.unitInput),
          category: line.category.trim(),
        })),
      };
      const res = await api(`entries/${encodeURIComponent(entry.id)}/receipt`, {
        method: "PATCH",
        body: payload,
      });
      if (res?.mismatch_pt) {
        toast.warning(
          isSms
            ? t.receiptUi.bankMismatch(egp(res.entry?.receipt?.total_pt ?? computedTotalPt), egp(res.entry?.amount_pt ?? bankTotalPt))
            : t.receiptUi.mismatchWarning(egp(statedTotalPt))
        );
      } else {
        toast.success(t.saved);
      }
      if (res?.entry) onReceiptSaved?.(res.entry);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  const isSms = entry?.source === "sms";
  const bankTotalPt = isSms ? entry.amount_pt : null;
  const mismatch = !isSms && statedTotalPt != null && computedTotalPt !== statedTotalPt;
  const bankMismatch = isSms && bankTotalPt != null && computedTotalPt !== bankTotalPt;

  return (
    <div className="border-t border-rule pt-3 space-y-3 text-xs overflow-x-hidden">
      <div className="flex items-center justify-between gap-2">
        <span className="text-muted font-medium">{t.receiptUi.title}</span>
        <Button type="button" size="sm" variant="secondary" disabled={busy} onClick={saveReceipt}>
          {t.receiptUi.save}
        </Button>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        <Field label={t.receiptUi.merchant}>
          <Input
            list="falousi-receipt-merchants"
            value={merchant}
            onChange={(e) => setMerchant(e.target.value)}
            className="text-base"
          />
          <datalist id="falousi-receipt-merchants">
            {merchants.map((m) => (
              <option key={m} value={m} />
            ))}
          </datalist>
        </Field>
        <Field label={t.receiptUi.storeType}>
          <Input value={storeType} onChange={(e) => setStoreType(e.target.value)} className="text-base" />
        </Field>
        <Field label={t.time}>
          <Input type="time" value={time} onChange={(e) => setTime(e.target.value)} className="num text-base" dir="ltr" />
        </Field>
        <Field label={t.receiptUi.payment}>
          <Input value={payment} onChange={(e) => setPayment(e.target.value)} className="text-base" />
        </Field>
        <Field label={t.receiptUi.vat}>
          <Input type="number" step="0.01" min="0" value={vat} onChange={(e) => setVat(e.target.value)} className="num text-base" dir="ltr" />
        </Field>
        <Field label={t.receiptUi.service}>
          <Input type="number" step="0.01" min="0" value={service} onChange={(e) => setService(e.target.value)} className="num text-base" dir="ltr" />
        </Field>
        <Field label={t.receiptUi.delivery}>
          <Input type="number" step="0.01" min="0" value={delivery} onChange={(e) => setDelivery(e.target.value)} className="num text-base" dir="ltr" />
        </Field>
        <Field label={t.receiptUi.discount}>
          <Input type="number" step="0.01" min="0" value={discount} onChange={(e) => setDiscount(e.target.value)} className="num text-base" dir="ltr" />
        </Field>
      </div>

      <datalist id="falousi-receipt-categories">
        {categories.map((c) => (
          <option key={c} value={c} />
        ))}
      </datalist>

      <div className="space-y-2">
        {lines.map((line, idx) => {
          const unitPt = parseUnitPt(line.unitInput);
          const qty = Number(line.qty) > 0 ? Number(line.qty) : 0;
          const missing = unitPt == null;
          const computedLine = !missing && qty > 0 ? Math.round(unitPt * qty) : null;
          return (
            <div
              key={line.id || idx}
              className={`grid grid-cols-1 sm:grid-cols-12 gap-2 items-center rounded-md border p-2 ${
                missing ? "border-negative/70 ring-1 ring-negative/30 bg-negative/5" : "border-rule bg-surface-2/50"
              }`}
            >
              <div className="sm:col-span-4 space-y-0.5 min-w-0">
                <Input
                  value={line.name}
                  onChange={(e) => updateLine(idx, { name: e.target.value })}
                  placeholder={t.receiptUi.lineName}
                  className="text-base"
                />
                {line.original && line.original !== line.name ? (
                  <div className="text-[11px] text-faint truncate px-1">{line.original}</div>
                ) : null}
              </div>

              <div className="sm:col-span-2 flex items-center gap-1" dir="ltr">
                <button
                  type="button"
                  onClick={() => stepQty(idx, -1)}
                  className="h-9 w-8 shrink-0 rounded border border-rule bg-surface text-base font-medium"
                  aria-label="decrease qty"
                >
                  −
                </button>
                <Input
                  type="number"
                  step="any"
                  min="0.01"
                  value={line.qty}
                  onChange={(e) => updateLine(idx, { qty: e.target.value })}
                  className="num text-center text-base px-1"
                />
                <button
                  type="button"
                  onClick={() => stepQty(idx, 1)}
                  className="h-9 w-8 shrink-0 rounded border border-rule bg-surface text-base font-medium"
                  aria-label="increase qty"
                >
                  +
                </button>
              </div>

              <div className="sm:col-span-2 space-y-0.5 min-w-0">
                <Input
                  type="number"
                  step="0.01"
                  min="0"
                  value={line.unitInput}
                  onChange={(e) => updateLine(idx, { unitInput: e.target.value })}
                  placeholder={t.receiptUi.unitPrice}
                  className={`num text-base ${missing ? "border-negative" : ""}`}
                  dir="ltr"
                />
                <div className={`text-[11px] num px-1 ${missing ? "text-negative font-medium" : "text-faint"}`} dir="ltr">
                  {missing ? t.receiptUi.noPrice : `${egp(computedLine)} ${t.egp}`}
                </div>
              </div>

              <div className="sm:col-span-3 min-w-0">
                <Input
                  list="falousi-receipt-categories"
                  value={line.category}
                  onChange={(e) => updateLine(idx, { category: e.target.value })}
                  placeholder={t.category}
                  className="text-base"
                />
              </div>

              <div className="sm:col-span-1 flex justify-end">
                <Button type="button" size="sm" variant="ghost" onClick={() => removeLine(idx)}>
                  {t.delete}
                </Button>
              </div>
            </div>
          );
        })}

        <Button type="button" size="sm" variant="secondary" onClick={addLine}>
          {t.receiptUi.addLine}
        </Button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-rule text-xs">
        <span className="text-muted font-medium">{t.receiptUi.totalFromLines}</span>
        <div className="flex flex-wrap items-center gap-2">
          {bankMismatch ? (
            <span className="text-warning font-medium">
              {t.receiptUi.bankMismatch(egp(computedTotalPt), egp(bankTotalPt))}
            </span>
          ) : (
            mismatch && (
              <span className="text-warning font-medium">{t.receiptUi.receiptSaid(egp(statedTotalPt))}</span>
            )
          )}
          <span className="num font-semibold text-ink" dir="ltr">
            {egp(computedTotalPt)} {t.egp}
          </span>
        </div>
      </div>
    </div>
  );
}
