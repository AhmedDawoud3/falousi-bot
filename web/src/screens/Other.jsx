import { useState } from "react";
import { useLang } from "../i18n";
import { api, egp, fmt, useData } from "../lib";
import { Button, Field, Loading, Message, Money, Panel, Section, useErrorText } from "../ui";

export function People() {
  const { t } = useLang();
  const state = useData("people");
  const { data, reload } = state;
  if (!data) return <Loading state={state} />;
  const open = data.people.filter((person) => person.balance_pt);
  if (open.length === 0) return <Message text={t("noPeople")} />;
  return (
    <div className="grid gap-3">
      {open.map((person) => (
        <Panel key={person.key} className="grid gap-2">
          <div className="flex justify-between gap-3">
            <span className="font-semibold" dir="auto">
              {person.name}
            </span>
            <span className={person.balance_pt > 0 ? "text-brand" : "text-wait"}>
              {t(person.balance_pt > 0 ? "owes" : "iOwe")} <Money pt={Math.abs(person.balance_pt)} />
            </span>
          </div>
          <div className="flex items-center gap-3">
            <Button
              onClick={async () => {
                await api(`people/${encodeURIComponent(person.key)}/settle`, { method: "POST" });
                reload();
              }}
            >
              {t(person.balance_pt > 0 ? "forgive" : "keep")}
            </Button>
            <span className="text-xs text-muted">{t(person.balance_pt > 0 ? "forgiveNote" : "keepNote")}</span>
          </div>
        </Panel>
      ))}
    </div>
  );
}

function SmallForm({ title, fields, submit, onDone }) {
  const { t } = useLang();
  const errorText = useErrorText();
  const [form, setForm] = useState(() => Object.fromEntries(fields.map(([name, , options]) => [name, Array.isArray(options) ? options[0][0] : ""])));
  const [note, setNote] = useState({ text: "", tone: "muted" });
  async function save(event) {
    event.preventDefault();
    try {
      await submit(form);
      setNote({ text: t("saved"), tone: "brand" });
      onDone();
    } catch (failure) {
      setNote({ text: errorText(failure), tone: "stop" });
    }
  }
  return (
    <details className="bg-panel border border-line rounded-lg p-3">
      <summary className="cursor-pointer text-sm">{title}</summary>
      <form onSubmit={save} className="grid gap-3 pt-3">
        <div className="grid grid-cols-2 gap-3">
          {fields.map(([name, label, options]) => (
            <Field key={name} label={label}>
              {Array.isArray(options) ? (
                <select id={`small-${name}`} value={form[name]} onChange={(event) => setForm({ ...form, [name]: event.target.value })}>
                  {options.map(([value, text]) => (
                    <option key={value} value={value}>
                      {text}
                    </option>
                  ))}
                </select>
              ) : (
                <input id={`small-${name}`} type={options === "date" ? "date" : "text"} value={form[name]} onChange={(event) => setForm({ ...form, [name]: event.target.value })} />
              )}
            </Field>
          ))}
        </div>
        <Message text={note.text} tone={note.tone} />
        <Button kind="main" type="submit" className="justify-self-start">
          {t("save")}
        </Button>
      </form>
    </details>
  );
}

export function Investments() {
  const { t } = useLang();
  const state = useData("investments");
  const { data, reload } = state;
  if (!data) return <Loading state={state} />;
  return (
    <div className="grid gap-6">
      <Section title={t("holdings")}>
        {data.holdings.length === 0 && <Message text={t("noHoldings")} />}
        {data.total_pt > 0 && (
          <div className="grid">
            <span className="text-sm text-muted">{t("total")}</span>
            <Money pt={data.total_pt} className="text-3xl font-bold" />
          </div>
        )}
        <div className="grid gap-3">
          {data.holdings.map((row) => (
            <Panel key={row.ticker} className="grid gap-2">
              <div className="flex justify-between gap-3">
                <span className="font-semibold" dir="auto">
                  {row.ticker} {row.asset_class && <span className="text-xs text-muted font-normal">{t(row.asset_class)}</span>}
                </span>
                {row.quantity != null && (
                  <span className="text-sm">
                    {row.quantity}
                    {row.average_cost_pt != null && (
                      <>
                        {" × "}
                        <Money pt={row.average_cost_pt} />
                      </>
                    )}
                  </span>
                )}
              </div>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
                {[
                  ["cost", row.cost_pt],
                  ["value", row.value_pt],
                  ["realized", row.realized_pt],
                  ["unrealized", row.unrealized_pt],
                ].map(([key, pt]) => (
                  <div key={key} className="flex justify-between gap-2">
                    <dt className="text-muted">{t(key)}</dt>
                    <dd className={pt < 0 ? "text-stop" : ""}>{pt == null ? "-" : <Money pt={pt} />}</dd>
                  </div>
                ))}
              </dl>
            </Panel>
          ))}
        </div>
      </Section>
      <SmallForm
        title={t("addTrade")}
        onDone={reload}
        fields={[
          ["ticker", t("ticker")],
          ["side", t("kind"), [["buy", t("buy")], ["sell", t("sell")]]],
          ["quantity", t("quantity")],
          ["price", t("price")],
          ["fees", t("fees")],
          ["date", t("date"), "date"],
        ]}
        submit={(form) => api("trades", { method: "POST", body: { ...form, fees: form.fees || 0 } })}
      />
      <SmallForm
        title={t("addValue")}
        onDone={reload}
        fields={[
          ["ticker", t("ticker")],
          ["value", t("value")],
          ["as_of", t("date"), "date"],
        ]}
        submit={(form) => api("valuations", { method: "POST", body: form })}
      />
      {data.trades.length > 0 && (
        <Section title={t("trades")}>
          <div className="divide-y divide-line">
            {data.trades.map((trade) => (
              <div key={trade.id} className="flex justify-between items-center gap-3 py-2 text-sm">
                <span className="min-w-0 truncate">
                  {t(trade.side)} {trade.quantity} <bdi>{trade.ticker}</bdi> <span className="text-muted" dir="ltr">{trade.trade_date}</span>
                </span>
                <span className="flex items-center gap-3">
                  <Money pt={trade.price_pt} />
                  <button
                    type="button"
                    className="text-xs text-muted underline"
                    onClick={async () => {
                      await api(`trades/${trade.id}`, { method: "DELETE" });
                      reload();
                    }}
                  >
                    {t("remove")}
                  </button>
                </span>
              </div>
            ))}
          </div>
        </Section>
      )}
    </div>
  );
}

function AccountRow({ account, onChanged }) {
  const { t } = useLang();
  const errorText = useErrorText();
  const [opening, setOpening] = useState(String(egp(account.opening_balance_pt)));
  const [error, setError] = useState("");
  const change = async (body) => {
    try {
      await api(`accounts/${account.id}`, { method: "PATCH", body });
      setError("");
      onChanged();
    } catch (failure) {
      setError(errorText(failure));
    }
  };
  return (
    <Panel className="grid gap-2">
      <div className="flex justify-between gap-3">
        <span className="font-semibold">{account.name}</span>
        <span className="text-sm text-muted">
          {t("balance")} <Money pt={account.balance_pt} />
        </span>
      </div>
      <div className="grid grid-cols-[1fr_auto_auto] gap-2 items-end">
        <Field label={t("openingBalance")}>
          <input id={`opening-${account.id}`} inputMode="decimal" value={opening} onChange={(event) => setOpening(event.target.value)} />
        </Field>
        <Button onClick={() => change({ opening_balance: opening })}>{t("save")}</Button>
        <Button kind={account.is_default ? "main" : "plain"} disabled={account.is_default} onClick={() => change({ is_default: true })}>
          {t("makeDefault")}
        </Button>
      </div>
      <Message text={error} tone="stop" />
    </Panel>
  );
}

function CategoryRow({ category, onChanged }) {
  const { t } = useLang();
  const [limit, setLimit] = useState(category.limit_pt ? String(egp(category.limit_pt)) : "");
  return (
    <div className="grid grid-cols-[1fr_6rem_auto] gap-2 items-center text-sm">
      <span className="truncate" dir="auto">
        {category.canonical}
      </span>
      <input id={`limit-${category.key}`} aria-label={t("limit")} placeholder={t("limit")} inputMode="decimal" value={limit} onChange={(event) => setLimit(event.target.value)} />
      <Button
        onClick={async () => {
          await api(`categories/${encodeURIComponent(category.key)}`, { method: "PATCH", body: { limit } });
          onChanged();
        }}
      >
        {t("save")}
      </Button>
    </div>
  );
}

export function Settings({ extra }) {
  const { t, lang, setLang } = useLang();
  const errorText = useErrorText();
  const state = useData("settings");
  const { data, reload } = state;
  const [budget, setBudget] = useState(null);
  const [profile, setProfile] = useState(null);
  const [note, setNote] = useState({ text: "", tone: "muted" });
  if (!data) return <Loading state={state} />;
  const save = async (body) => {
    try {
      await api("settings", { method: "PATCH", body });
      setNote({ text: t("saved"), tone: "brand" });
      reload();
    } catch (failure) {
      setNote({ text: errorText(failure), tone: "stop" });
    }
  };
  return (
    <div className="grid gap-6">
      <Section title={t("language")}>
        <div className="flex gap-2">
          <Button kind={lang === "ar" ? "main" : "plain"} onClick={() => setLang("ar")}>
            العربية
          </Button>
          <Button kind={lang === "en" ? "main" : "plain"} onClick={() => setLang("en")}>
            English
          </Button>
        </div>
      </Section>
      <Section title={t("budget")}>
        <div className="flex gap-2">
          <input id="settings-budget" inputMode="decimal" aria-label={t("budget")} value={budget ?? egp(data.budget_pt)} onChange={(event) => setBudget(event.target.value)} />
          <Button kind="main" onClick={() => save({ budget: budget ?? egp(data.budget_pt) })}>
            {t("save")}
          </Button>
        </div>
        <Message text={note.text} tone={note.tone} />
      </Section>
      <Section title={t("accounts")}>
        <div className="grid gap-3">
          {data.accounts.map((account) => (
            <AccountRow key={account.id} account={account} onChanged={reload} />
          ))}
        </div>
        <SmallForm
          title={t("addAccount")}
          onDone={reload}
          fields={[
            ["name", t("name")],
            ["type", t("type"), [["cash", t("cashType")], ["bank", t("bank")], ["wallet", t("wallet")], ["investment", t("investment")]]],
            ["opening_balance", t("openingBalance")],
          ]}
          submit={(form) => api("accounts", { method: "POST", body: { ...form, opening_balance: form.opening_balance || 0 } })}
        />
      </Section>
      <Section title={t("categoryLimits")}>
        {data.categories.length === 0 ? (
          <Message text={t("noCategories")} />
        ) : (
          <div className="grid gap-2">
            {data.categories.map((category) => (
              <CategoryRow key={category.key} category={category} onChanged={reload} />
            ))}
          </div>
        )}
      </Section>
      <Section title={t("profile")}>
        <p className="text-sm text-muted">{t("profileHelp")}</p>
        <textarea id="settings-profile" rows={5} dir="auto" value={profile ?? data.profile} onChange={(event) => setProfile(event.target.value)} />
        <Button kind="main" className="justify-self-start" onClick={() => save({ profile: profile ?? data.profile })}>
          {t("save")}
        </Button>
      </Section>
      {extra}
    </div>
  );
}

export { fmt };
