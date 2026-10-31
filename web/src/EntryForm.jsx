import { useState } from "react";
import { useLang } from "./i18n";
import { api, newId } from "./lib";
import { Button, Field, Message, useErrorText } from "./ui";

const KINDS = ["free", "fixed", "goal", "income", "transfer", "to_person", "from_person"];

export default function EntryForm({ accounts, categories, goals = [], onSaved, onCancel }) {
  const { t } = useLang();
  const errorText = useErrorText();
  const [form, setForm] = useState({ amount: "", note: "", kind: "free", category: "", account: "", to_account: "", person: "", goal_id: "", date: "", paid_by: "" });
  const [others, setOthers] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (name) => (event) => setForm({ ...form, [name]: event.target.value });
  const isSpending = ["free", "fixed", "goal"].includes(form.kind);
  const isPerson = form.kind === "to_person" || form.kind === "from_person";

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("entries", { method: "POST", body: { ...form, id: newId(), others: isSpending ? others : [] } });
      onSaved();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-3">
      <div className="grid grid-cols-2 gap-3">
        <Field label={t("amount")}>
          <input id="entry-amount" inputMode="decimal" required value={form.amount} onChange={set("amount")} />
        </Field>
        <Field label={t("kind")}>
          <select id="entry-kind" value={form.kind} onChange={set("kind")}>
            {KINDS.map((kind) => (
              <option key={kind} value={kind}>
                {t(kind)}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <Field label={t("note")}>
        <input id="entry-note" value={form.note} maxLength={80} onChange={set("note")} />
      </Field>
      {isPerson && (
        <Field label={t("person")}>
          <input id="entry-person" required value={form.person} onChange={set("person")} />
        </Field>
      )}
      {form.kind === "goal" && (
        <Field label={t("goal")}>
          <select id="entry-goal" value={form.goal_id} onChange={set("goal_id")}>
            <option value="" />
            {goals.map((goal) => (
              <option key={goal.id} value={goal.id}>
                {goal.name}
              </option>
            ))}
          </select>
        </Field>
      )}
      <div className="grid grid-cols-2 gap-3">
        <Field label={t("account")}>
          <select id="entry-account" value={form.account} onChange={set("account")}>
            <option value="" />
            {accounts.map((account) => (
              <option key={account.id} value={account.id}>
                {account.name}
              </option>
            ))}
          </select>
        </Field>
        {form.kind === "transfer" ? (
          <Field label={t("toAccount")}>
            <select id="entry-to" required value={form.to_account} onChange={set("to_account")}>
              <option value="" />
              {accounts.map((account) => (
                <option key={account.id} value={account.id}>
                  {account.name}
                </option>
              ))}
            </select>
          </Field>
        ) : (
          <Field label={t("date")}>
            <input id="entry-date" type="date" value={form.date} onChange={set("date")} />
          </Field>
        )}
      </div>
      {isSpending && (
        <>
          <Field label={t("category")}>
            <input id="entry-category" list="known-categories" value={form.category} onChange={set("category")} />
            <datalist id="known-categories">
              {categories.map((label) => (
                <option key={label} value={label} />
              ))}
            </datalist>
          </Field>
          <details className="text-sm" open={others.length > 0}>
            <summary className="cursor-pointer text-muted">{t("withPeople")}</summary>
            <div className="grid gap-3 pt-3">
              {others.map((other, index) => (
                <div key={index} className="grid grid-cols-[1fr_1fr_auto] gap-2 items-end">
                  <Field label={t("person")}>
                    <input
                      value={other.person}
                      required
                      onChange={(event) => setOthers(others.map((row, at) => (at === index ? { ...row, person: event.target.value } : row)))}
                    />
                  </Field>
                  <Field label={t("theirPart")}>
                    <input
                      inputMode="decimal"
                      required
                      value={other.amount}
                      onChange={(event) => setOthers(others.map((row, at) => (at === index ? { ...row, amount: event.target.value } : row)))}
                    />
                  </Field>
                  <label className="flex items-center gap-1 pb-2 text-xs whitespace-nowrap">
                    <input
                      type="checkbox"
                      className="w-auto"
                      checked={other.paid}
                      onChange={(event) => setOthers(others.map((row, at) => (at === index ? { ...row, paid: event.target.checked } : row)))}
                    />
                    {t("alreadyPaid")}
                  </label>
                </div>
              ))}
              <Button onClick={() => setOthers([...others, { person: "", amount: "", paid: false }])}>{t("addPerson")}</Button>
              <Field label={t("paidBy")} hint={form.paid_by ? t("myShare") : ""}>
                <input id="entry-paid-by" value={form.paid_by} onChange={set("paid_by")} />
              </Field>
            </div>
          </details>
        </>
      )}
      <Message text={error} tone="stop" />
      <div className="flex gap-2">
        <Button kind="main" type="submit" disabled={busy}>
          {t("save")}
        </Button>
        {onCancel && <Button onClick={onCancel}>{t("cancel")}</Button>}
      </div>
    </form>
  );
}
