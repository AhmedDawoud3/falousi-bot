import { useState } from "react";
import { toast } from "sonner";
import { useLanguage } from "./i18n.jsx";
import { api } from "./lib.js";
import { Button, Field, Icon, Input, Select } from "./ui.jsx";

const KINDS = ["free", "fixed", "goal", "income", "transfer", "to_person", "from_person"];

export function EntryForm({ accounts = [], categories = [], people = [], onDone, onCancel }) {
  const { t, tr } = useLanguage();
  const defaultAccount = accounts.find((item) => item.is_default)?.key || accounts[0]?.key || "cash";
  const [kind, setKind] = useState("free");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [category, setCategory] = useState("");
  const [account, setAccount] = useState(defaultAccount);
  const [toAccount, setToAccount] = useState("");
  const [person, setPerson] = useState("");
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [estimated, setEstimated] = useState(false);
  const [others, setOthers] = useState([]);
  const [saving, setSaving] = useState(false);

  const isSpending = ["free", "fixed", "goal"].includes(kind);
  const isPersonKind = ["to_person", "from_person"].includes(kind);

  function addOther() {
    setOthers([...others, { person: "", amount: "", paid: false }]);
  }

  function updateOther(index, patch) {
    setOthers(others.map((item, idx) => (idx === index ? { ...item, ...patch } : item)));
  }

  function removeOther(index) {
    setOthers(others.filter((_, idx) => idx !== index));
  }

  const totalNum = Number(amount) || 0;
  const othersSum = others.reduce((acc, item) => acc + (Number(item.amount) || 0), 0);
  const mySharePreview = Math.max(0, totalNum - othersSum);

  async function submit(event) {
    event.preventDefault();
    setSaving(true);
    try {
      await api("entries", {
        method: "POST",
        body: {
          kind,
          amount,
          note,
          category: isSpending ? category : "",
          account,
          to_account: kind === "transfer" ? toAccount : "",
          person: isPersonKind ? person : "",
          date,
          estimated,
          others: isSpending ? others.filter((item) => item.person && item.amount) : [],
        },
      });
      toast.success(t.saved);
      onDone?.();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field label={t.kind}>
          <Select value={kind} onChange={(e) => setKind(e.target.value)}>
            {KINDS.map((item) => (
              <option key={item} value={item}>
                {t.kinds[item]}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t.amount}>
          <Input
            type="number"
            step="0.01"
            min="0.01"
            inputMode="decimal"
            numeric
            required
            autoFocus
            placeholder="0.00"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
          />
        </Field>
        <Field label={t.note} className="sm:col-span-2">
          <Input
            value={note}
            placeholder={t.quickPlaceholder}
            onChange={(e) => setNote(e.target.value)}
          />
        </Field>
        {isSpending && (
          <Field label={t.category}>
            <Input
              list="falousi-categories"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            />
            <datalist id="falousi-categories">
              {categories.map((item) => (
                <option key={item} value={tr(item)} />
              ))}
            </datalist>
          </Field>
        )}
        <Field label={t.account}>
          <Select value={account} onChange={(e) => setAccount(e.target.value)}>
            {accounts.map((item) => (
              <option key={item.key} value={item.key}>
                {tr(item.name)}
              </option>
            ))}
          </Select>
        </Field>
        {kind === "transfer" && (
          <Field label={t.toAccount}>
            <Select value={toAccount} onChange={(e) => setToAccount(e.target.value)} required>
              <option value="">-</option>
              {accounts
                .filter((item) => item.key !== account)
                .map((item) => (
                  <option key={item.key} value={item.key}>
                    {tr(item.name)}
                  </option>
                ))}
            </Select>
          </Field>
        )}
        {isPersonKind && (
          <Field label={t.person}>
            <Input
              list="falousi-people"
              value={person}
              onChange={(e) => setPerson(e.target.value)}
              required
            />
          </Field>
        )}
        <Field label={t.date}>
          <Input type="date" numeric value={date} onChange={(e) => setDate(e.target.value)} required />
        </Field>
      </div>

      <datalist id="falousi-people">
        {people.map((item) => (
          <option key={item.key} value={tr(item.name)} />
        ))}
      </datalist>

      <label className="inline-flex items-center gap-2 text-xs font-medium text-muted cursor-pointer">
        <input
          type="checkbox"
          checked={estimated}
          onChange={(e) => setEstimated(e.target.checked)}
          className="rounded border-control text-brand focus:ring-brand"
        />
        <span>{t.estimated}</span>
      </label>

      {isSpending && (
        <div className="space-y-2.5 pt-3 border-t border-line">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-ink">{t.SharedWith}</span>
              {others.length > 0 && totalNum > 0 && (
                <span className="text-xs text-brand font-medium num">
                  ({t.myPart}: {mySharePreview.toLocaleString("en-US")} {t.egp})
                </span>
              )}
            </div>
            <Button variant="secondary" size="xs" onClick={addOther}>
              <Icon name="plus" className="w-3.5 h-3.5" />
              {t.addPerson}
            </Button>
          </div>
          {others.map((other, idx) => (
            <div
              key={idx}
              className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center p-2.5 rounded-md bg-raised border border-rule"
            >
              <div className="sm:col-span-5">
                <Input
                  list="falousi-people"
                  placeholder={t.personName}
                  value={other.person}
                  onChange={(e) => updateOther(idx, { person: e.target.value })}
                />
              </div>
              <div className="sm:col-span-4">
                <Input
                  type="number"
                  step="0.01"
                  min="0.01"
                  inputMode="decimal"
                  numeric
                  placeholder={t.personPart}
                  value={other.amount}
                  onChange={(e) => updateOther(idx, { amount: e.target.value })}
                />
              </div>
              <div className="sm:col-span-3 flex items-center justify-between gap-2">
                <label className="inline-flex items-center gap-1.5 text-xs text-muted cursor-pointer">
                  <input
                    type="checkbox"
                    checked={other.paid}
                    onChange={(e) => updateOther(idx, { paid: e.target.checked })}
                  />
                  <span>{other.paid ? t.theyPaid : t.iPaid}</span>
                </label>
                <button
                  type="button"
                  onClick={() => removeOther(idx)}
                  aria-label={t.delete}
                  className="pressable p-1 text-muted hover:text-stop rounded"
                >
                  <Icon name="x" className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="flex items-center justify-end gap-2 pt-3 border-t border-line">
        {onCancel && (
          <Button variant="secondary" onClick={onCancel}>
            {t.cancel}
          </Button>
        )}
        <Button type="submit" disabled={saving}>
          {saving ? t.saving : t.save}
        </Button>
      </div>
    </form>
  );
}
