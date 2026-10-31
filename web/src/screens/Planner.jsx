import { useEffect, useState } from "react";
import { useLang } from "../i18n";
import { api, egp, fmt, monthName, useData } from "../lib";
import { Button, Field, Loading, Message, Money, Panel, Section, useErrorText } from "../ui";

const toPt = (value) => Math.round((parseFloat(String(value).replaceAll(",", "")) || 0) * 100);

function MonthlySplit({ data, onSaved }) {
  const { t, lang } = useLang();
  const errorText = useErrorText();
  const active = data.goals.filter((goal) => goal.status === "active");
  const blank = () => ({
    income: egp(data.plan.income_pt),
    free: egp(data.plan.free_pt),
    fixed: egp(data.plan.fixed_pt),
    invest: egp(data.plan.invest_pt),
    safety: egp(data.plan.safety_pt),
    goals: Object.fromEntries(active.map((goal) => [goal.id, egp(data.plan.goal_allocations[goal.id] || 0)])),
  });
  const [form, setForm] = useState(blank);
  const [note, setNote] = useState({ text: "", tone: "muted" });
  useEffect(() => setForm(blank()), [data]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (name) => (event) => setForm({ ...form, [name]: event.target.value });
  const assigned = ["free", "fixed", "invest", "safety"].reduce((sum, key) => sum + toPt(form[key]), 0) + Object.values(form.goals).reduce((sum, value) => sum + toPt(value), 0);
  const rest = toPt(form.income) - assigned;

  async function save(event) {
    event.preventDefault();
    try {
      await api(`plans/${data.month}`, {
        method: "PUT",
        body: { income: form.income, free: form.free, fixed: form.fixed, invest: form.invest, safety: form.safety, goal_allocations: form.goals },
      });
      setNote({ text: t("saved"), tone: "brand" });
      onSaved();
    } catch (failure) {
      setNote({ text: errorText(failure), tone: "stop" });
    }
  }

  const rows = [
    ["income", "incomeMonth"],
    ["free", "freeNumber"],
    ["fixed", "fixedCosts"],
    ["invest", "investDeposit"],
    ["safety", "safety"],
  ];
  return (
    <Panel>
      <form onSubmit={save} className="grid gap-3">
        <div className="text-sm text-muted">{monthName(data.month, lang)}</div>
        <div className="grid grid-cols-2 gap-3">
          {rows.map(([key, label]) => (
            <Field key={key} label={t(label)}>
              <input id={`split-${key}`} inputMode="decimal" value={form[key]} onChange={set(key)} />
            </Field>
          ))}
          {active.map((goal) => (
            <Field key={goal.id} label={goal.name}>
              <input
                id={`split-goal-${goal.id}`}
                inputMode="decimal"
                value={form.goals[goal.id] ?? 0}
                onChange={(event) => setForm({ ...form, goals: { ...form.goals, [goal.id]: event.target.value } })}
              />
            </Field>
          ))}
        </div>
        <div className={`text-sm ${rest < 0 ? "text-stop" : "text-muted"}`}>
          {rest < 0 ? t("overAssigned") : t("unassigned")}: <span dir="ltr">{fmt(Math.abs(rest))}</span> {t("egp")}
        </div>
        <Message text={note.text} tone={note.tone} />
        <Button kind="main" type="submit" className="justify-self-start">
          {t("save")}
        </Button>
      </form>
    </Panel>
  );
}

function GoalCard({ goal, onChanged }) {
  const { t } = useLang();
  const part = goal.price_pt ? Math.min(100, (goal.saved_pt / goal.price_pt) * 100) : 0;
  const setStatus = async (status) => {
    await api(`goals/${goal.id}`, { method: "PATCH", body: { status } });
    onChanged();
  };
  return (
    <Panel className="grid gap-2">
      <div className="flex justify-between gap-3">
        <span className="font-semibold truncate" dir="auto">
          {goal.name}
        </span>
        <Money pt={goal.price_pt} />
      </div>
      <div className="h-2 rounded bg-bg overflow-hidden">
        <div className="h-full bg-brand rounded" style={{ width: `${part}%` }} />
      </div>
      <div className="text-sm text-muted">
        {t("savedSoFar")} <Money pt={goal.saved_pt} />
        {goal.monthly_pt > 0 && (
          <>
            {" · "}
            {t("monthlyAside")} <Money pt={goal.monthly_pt} />
          </>
        )}
      </div>
      <div className="text-sm font-medium">
        {goal.ready ? <span className="text-brand">{t("ready")}</span> : goal.ready_month ? `${t("readyIn")} ${goal.ready_month}` : <span className="text-muted font-normal">{t("noPlanYet")}</span>}
      </div>
      <div className="flex gap-2">
        <Button onClick={() => setStatus("bought")}>{t("bought")}</Button>
        <Button onClick={() => setStatus("dropped")}>{t("drop")}</Button>
      </div>
    </Panel>
  );
}

function AddForm({ fields, submit, onDone, label }) {
  const { t } = useLang();
  const errorText = useErrorText();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({});
  const [error, setError] = useState("");
  if (!open) return <Button onClick={() => setOpen(true)}>{label}</Button>;
  async function save(event) {
    event.preventDefault();
    try {
      await submit(form);
      setOpen(false);
      setForm({});
      setError("");
      onDone();
    } catch (failure) {
      setError(errorText(failure));
    }
  }
  return (
    <Panel>
      <form onSubmit={save} className="grid gap-3">
        <div className="grid sm:grid-cols-2 gap-3">
          {fields.map(([name, title, type]) => (
            <Field key={name} label={title}>
              {type === "area" ? (
                <textarea id={`add-${name}`} rows={2} value={form[name] ?? ""} onChange={(event) => setForm({ ...form, [name]: event.target.value })} />
              ) : (
                <input id={`add-${name}`} type={type === "date" ? "date" : "text"} inputMode={type === "number" ? "decimal" : undefined} value={form[name] ?? ""} onChange={(event) => setForm({ ...form, [name]: event.target.value })} />
              )}
            </Field>
          ))}
        </div>
        <Message text={error} tone="stop" />
        <div className="flex gap-2">
          <Button kind="main" type="submit">
            {t("save")}
          </Button>
          <Button onClick={() => setOpen(false)}>{t("cancel")}</Button>
        </div>
      </form>
    </Panel>
  );
}

function PathColumn({ path, onChanged }) {
  const { t } = useLang();
  const rows = [
    ["availableBy", "available_pt"],
    ["afterGoals", "left_after_goals_pt"],
  ];
  return (
    <Panel className="grid gap-3 content-start">
      <div className="flex justify-between gap-2">
        <span className="font-bold truncate" dir="auto">
          {path.name}
        </span>
        <button
          type="button"
          className="text-xs text-muted underline"
          onClick={async () => {
            await api(`paths/${path.id}`, { method: "DELETE" });
            onChanged();
          }}
        >
          {t("remove")}
        </button>
      </div>
      {path.income_end_date && (
        <div className="text-sm text-muted">
          {t("incomeEnd")} <span dir="ltr">{path.income_end_date}</span>
        </div>
      )}
      <dl className="grid gap-1 text-sm">
        <div className="flex justify-between gap-3">
          <dt className="text-muted">{t("salariesLeft")}</dt>
          <dd>{path.salaries_left}</dd>
        </div>
        <div className="flex justify-between gap-3">
          <dt className="text-muted">{t("needed")}</dt>
          <dd>
            <Money pt={path.needed_pt} />
          </dd>
        </div>
      </dl>
      {[
        ["normal", path.normal],
        ["ifDown", path.investments_down],
      ].map(([title, figures]) => (
        <div key={title} className="grid gap-1 text-sm border-t border-line pt-2">
          <div className="font-medium">{t(title)}</div>
          {rows.map(([label, key]) => (
            <div key={key} className="flex justify-between gap-3">
              <span className="text-muted">{t(label)}</span>
              <Money pt={figures[key]} className={figures[key] < 0 ? "text-stop font-semibold" : ""} />
            </div>
          ))}
          {figures.runway_months != null && (
            <div className="flex justify-between gap-3">
              <span className="text-muted">{t("runway")}</span>
              <span>{figures.runway_months}</span>
            </div>
          )}
        </div>
      ))}
      {path.notes && (
        <p className="text-sm text-muted" dir="auto">
          {path.notes}
        </p>
      )}
    </Panel>
  );
}

export default function Planner() {
  const { t } = useLang();
  const state = useData("planner");
  const { data, reload } = state;
  if (!data) return <Loading state={state} />;
  const active = data.goals.filter((goal) => goal.status === "active");
  return (
    <div className="grid gap-8">
      <Section title={t("goals")} action={null}>
        {active.length > 0 && (
          <div className="grid sm:grid-cols-2 gap-3">
            {active.map((goal) => (
              <GoalCard key={goal.id} goal={goal} onChanged={reload} />
            ))}
          </div>
        )}
        <AddForm
          label={t("addGoal")}
          onDone={reload}
          fields={[
            ["name", t("name")],
            ["price", t("price"), "number"],
          ]}
          submit={(form) => api("goals", { method: "POST", body: form })}
        />
      </Section>
      <Section title={t("monthlySplit")}>
        <MonthlySplit data={data} onSaved={reload} />
      </Section>
      <Section title={t("paths")}>
        <Panel className="grid grid-cols-3 gap-3 text-sm">
          <div className="col-span-3 font-medium">{t("moneyNow")}</div>
          <div className="grid">
            <span className="text-muted">{t("cash")}</span>
            <Money pt={data.money.cash_pt} />
          </div>
          <div className="grid">
            <span className="text-muted">{t("invested")}</span>
            <Money pt={data.money.investments_pt} />
          </div>
          <div className="grid">
            <span className="text-muted">{t("peopleNet")}</span>
            <Money pt={data.money.people_pt} />
          </div>
        </Panel>
        {data.paths.length > 0 && (
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {data.paths.map((path) => (
              <PathColumn key={path.id} path={path} onChanged={reload} />
            ))}
          </div>
        )}
        <AddForm
          label={t("addPath")}
          onDone={reload}
          fields={[
            ["name", t("name")],
            ["income_end_date", t("incomeEnd"), "date"],
            ["monthly_cost", t("monthlyCost"), "number"],
            ["upfront_cost", t("upfront"), "number"],
            ["months", t("months"), "number"],
            ["notes", t("notes"), "area"],
          ]}
          submit={(form) =>
            api("paths", {
              method: "POST",
              body: { ...form, income_end_date: form.income_end_date || "", monthly_cost: form.monthly_cost || 0, upfront_cost: form.upfront_cost || 0, months: Number(form.months) || 0 },
            })
          }
        />
      </Section>
    </div>
  );
}
