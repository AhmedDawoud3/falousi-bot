import { useLang } from "../i18n";
import { api, fmt, useData } from "../lib";
import { Button, Loading, Message, Panel, Section } from "../ui";

const TITLES = { budget: "budgetProposal", split: "splitProposal", profile: "profileProposal", email_review: "reviewEmail" };

function Payload({ item }) {
  const { t } = useLang();
  const { payload, type } = item;
  if (type === "profile") return <p className="text-sm whitespace-pre-line" dir="auto">{payload.profile}</p>;
  if (type === "email_review") {
    return (
      <ul className="text-sm grid gap-1">
        {payload.trades.map((trade, index) => (
          <li key={index}>
            {t(trade.side)} {trade.quantity} <bdi>{trade.ticker}</bdi>, <bdi dir="ltr">{fmt(trade.price_pt)}</bdi> {t("egp")}
          </li>
        ))}
        {payload.balance_pt != null && (
          <li>
            {t("balance")}: <bdi dir="ltr">{fmt(payload.balance_pt)}</bdi> {t("egp")}
          </li>
        )}
      </ul>
    );
  }
  const labels = { free: "freeNumber", income: "incomeMonth", fixed: "fixedCosts", invest: "investDeposit", safety: "safety" };
  return (
    <ul className="text-sm grid gap-1">
      {Object.entries(payload).map(([name, pt]) => (
        <li key={name}>
          {t(labels[name])}: <bdi dir="ltr">{fmt(pt)}</bdi> {t("egp")}
        </li>
      ))}
    </ul>
  );
}

export default function Inbox() {
  const { t } = useLang();
  const state = useData("inbox");
  const { data, reload } = state;
  if (!data) return <Loading state={state} />;
  const act = async (path) => {
    await api(path, { method: path.includes("notes/") ? "DELETE" : "POST" });
    reload();
  };
  return (
    <div className="grid gap-8">
      {data.insight && (
        <Section title={t("insights")}>
          <Panel>
            <p className="text-sm whitespace-pre-line" dir="auto">
              {data.insight}
            </p>
          </Panel>
        </Section>
      )}
      <Section title={t("proposals")}>
        {data.proposals.length === 0 && <Message text={t("noProposals")} />}
        {data.proposals.map((item) => (
          <Panel key={item.id} className="grid gap-2">
            <div className="font-semibold">{t(TITLES[item.type])}</div>
            <Payload item={item} />
            <p className="text-sm text-muted" dir="auto">
              {item.reason}
            </p>
            <div className="flex gap-2">
              <Button kind="main" onClick={() => act(`proposals/${item.id}/approve`)}>
                {t("approve")}
              </Button>
              <Button onClick={() => act(`proposals/${item.id}/reject`)}>{t("reject")}</Button>
            </div>
          </Panel>
        ))}
      </Section>
      <Section title={t("activity")}>
        {data.runs.length === 0 && <Message text={t("noActivity")} />}
        <div className="divide-y divide-line">
          {data.runs.map((run) => (
            <div key={run.id} className="py-3 grid gap-1">
              <div className="flex justify-between gap-3 text-sm">
                <span className="text-muted" dir="ltr">
                  {run.created_utc.slice(0, 16).replace("T", " ")}
                </span>
                {run.changes > 0 && (
                  <span>
                    {run.changes} {t("changes")}
                  </span>
                )}
              </div>
              {run.summary && (
                <p className="text-sm whitespace-pre-line" dir="auto">
                  {run.summary}
                </p>
              )}
              {run.changes > 0 && (run.undone ? <span className="text-xs text-muted">{t("undone")}</span> : <Button className="justify-self-start" onClick={() => act(`runs/${run.id}/undo`)}>{t("undoRun")}</Button>)}
            </div>
          ))}
        </div>
      </Section>
      <Section title={t("agentNotes")}>
        {data.notes.length === 0 && <Message text={t("noNotes")} />}
        {data.notes.map((note) => (
          <div key={note.id} className="flex justify-between items-start gap-3 text-sm">
            <span dir="auto">{note.text}</span>
            <button type="button" className="text-xs text-muted underline" onClick={() => act(`notes/${note.id}`)}>
              {t("remove")}
            </button>
          </div>
        ))}
      </Section>
      <Section title={t("aiUsage")}>
        <p className="text-sm" dir="ltr" style={{ textAlign: "start" }}>
          ${data.usage.usd} / ${data.usage.cap}
        </p>
        {data.usage.over && <Message text={t("capReached")} tone="stop" />}
      </Section>
    </div>
  );
}
