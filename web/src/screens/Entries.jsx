import { useState } from "react";
import EntryForm from "../EntryForm";
import { useLang } from "../i18n";
import { api, currentMonth, monthName, shiftMonth, useData } from "../lib";
import { Button, Field, Loading, Message, Money, Panel, Section, useErrorText } from "../ui";

export function EntryRow({ entry, onClick }) {
  const { t } = useLang();
  const counts = entry.kind === "free" && entry.my_share_pt !== entry.amount_pt;
  const shown = entry.amount_pt || entry.my_share_pt;
  const body = (
    <>
      <span className="min-w-0 grid">
        <span className="truncate" dir="auto">
          {entry.note || t(entry.kind)}
        </span>
        <span className="text-xs text-muted truncate">
          <span dir="ltr">{entry.date}</span>
          {entry.category && ` · ${entry.category}`}
          {entry.kind !== "free" && ` · ${t(entry.kind)}`}
        </span>
        {entry.shares.length > 0 && (
          <span className="text-xs text-muted truncate">
            {entry.shares.map((share) => share.name).join("، ")}
            {counts && (
              <>
                {" · "}
                {t("myShare")} <Money pt={entry.my_share_pt} />
              </>
            )}
          </span>
        )}
      </span>
      <Money pt={shown} className={entry.kind === "income" || entry.kind === "from_person" ? "text-brand font-medium" : "font-medium"} />
    </>
  );
  const shape = "flex justify-between items-center gap-3 py-2.5 w-full text-start";
  return onClick ? (
    <button type="button" className={shape} onClick={onClick}>
      {body}
    </button>
  ) : (
    <div className={shape}>{body}</div>
  );
}

function EditEntry({ entry, accounts, onDone }) {
  const { t } = useLang();
  const errorText = useErrorText();
  const canChangeKind = ["free", "fixed", "goal", "income"].includes(entry.kind);
  const [form, setForm] = useState({
    amount: String((entry.amount_pt || entry.my_share_pt) / 100),
    note: entry.note,
    date: entry.date,
    category: entry.category,
    account: entry.account,
    kind: entry.kind,
  });
  const [error, setError] = useState("");
  const set = (name) => (event) => setForm({ ...form, [name]: event.target.value });

  async function run(action) {
    try {
      await action();
      onDone();
    } catch (failure) {
      setError(errorText(failure));
    }
  }

  function save(event) {
    event.preventDefault();
    const { kind, ...rest } = form;
    run(() => api(`entries/${entry.id}`, { method: "PATCH", body: canChangeKind ? form : rest }));
  }

  return (
    <form onSubmit={save} className="grid gap-3 py-3">
      <div className="grid grid-cols-2 gap-3">
        <Field label={t("amount")}>
          <input id={`edit-amount-${entry.id}`} inputMode="decimal" required value={form.amount} onChange={set("amount")} />
        </Field>
        <Field label={t("date")}>
          <input id={`edit-date-${entry.id}`} type="date" required value={form.date} onChange={set("date")} />
        </Field>
      </div>
      <Field label={t("note")}>
        <input id={`edit-note-${entry.id}`} value={form.note} onChange={set("note")} />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label={t("category")}>
          <input id={`edit-category-${entry.id}`} value={form.category} onChange={set("category")} />
        </Field>
        <Field label={t("account")}>
          <select id={`edit-account-${entry.id}`} value={form.account} onChange={set("account")}>
            {accounts.map((account) => (
              <option key={account.id} value={account.id}>
                {account.name}
              </option>
            ))}
          </select>
        </Field>
      </div>
      {canChangeKind && (
        <Field label={t("kind")}>
          <select id={`edit-kind-${entry.id}`} value={form.kind} onChange={set("kind")}>
            {["free", "fixed", "goal", "income"].map((kind) => (
              <option key={kind} value={kind}>
                {t(kind)}
              </option>
            ))}
          </select>
        </Field>
      )}
      <Message text={error} tone="stop" />
      <div className="flex gap-2">
        <Button kind="main" type="submit">
          {t("save")}
        </Button>
        <Button onClick={onDone}>{t("cancel")}</Button>
        <Button kind="danger" className="ms-auto" onClick={() => run(() => api(`entries/${entry.id}`, { method: "DELETE" }))}>
          {t("remove")}
        </Button>
      </div>
    </form>
  );
}

export default function Entries() {
  const { t, lang } = useLang();
  const [month, setMonth] = useState(currentMonth());
  const state = useData(`entries?month=${month}`);
  const home = useData("home");
  const planner = useData("planner");
  const [editing, setEditing] = useState("");
  const [adding, setAdding] = useState(false);
  const { data, reload } = state;
  const accounts = home.data?.accounts || [];
  const done = () => {
    setEditing("");
    setAdding(false);
    reload();
  };
  return (
    <div className="grid gap-5">
      <div className="flex items-center justify-between gap-2">
        <Button aria-label="-" disabled={month === "all"} onClick={() => setMonth(shiftMonth(month, -1))}>
          ‹
        </Button>
        <span className="font-bold">{month === "all" ? t("all") : monthName(month, lang)}</span>
        <div className="flex gap-2">
          <Button aria-label="+" disabled={month === "all"} onClick={() => setMonth(shiftMonth(month, 1))}>
            ›
          </Button>
          <Button onClick={() => setMonth(month === "all" ? currentMonth() : "all")}>{month === "all" ? t("month") : t("all")}</Button>
        </div>
      </div>
      {adding ? (
        <Panel>
          <EntryForm accounts={accounts} categories={home.data?.categories || []} goals={(planner.data?.goals || []).filter((goal) => goal.status === "active")} onCancel={() => setAdding(false)} onSaved={done} />
        </Panel>
      ) : (
        <Button kind="main" onClick={() => setAdding(true)}>
          {t("addEntry")}
        </Button>
      )}
      <Section>
        {!data ? (
          <Loading state={state} />
        ) : data.entries.length === 0 ? (
          <Message text={t("noEntries")} />
        ) : (
          <div className="divide-y divide-line">
            {data.entries.map((entry) =>
              editing === entry.id ? (
                <EditEntry key={entry.id} entry={entry} accounts={accounts} onDone={done} />
              ) : (
                <EntryRow key={entry.id} entry={entry} onClick={() => setEditing(entry.id)} />
              ),
            )}
          </div>
        )}
      </Section>
    </div>
  );
}
