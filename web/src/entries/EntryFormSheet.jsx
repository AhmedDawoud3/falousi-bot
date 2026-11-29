import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { api } from "../api/api.js";
import { announceSavedEntry } from "../app/saveFeedback.js";
import { useLanguage } from "../i18n/index.jsx";
import { isoTimeCairo, isoTodayCairo, shortId } from "../ui/money.js";
import { Button, Field, Input, Select, Sheet } from "../ui/ui.jsx";
import { KINDS } from "./EntrySheet.jsx";
import { ShareListEditor } from "./SharesFields.jsx";

export function EntryFormSheet({
  open,
  onClose,
  accounts = [],
  categories = [],
  goals = [],
  people = [],
  friends = [],
  onSaved,
}) {
  const { t, tr } = useLanguage();
  const defaultAccount = useMemo(
    () => accounts.find((a) => a.is_default)?.id || accounts[0]?.id || "cash",
    [accounts],
  );

  const [kind, setKind] = useState("free");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [category, setCategory] = useState("");
  const [goalId, setGoalId] = useState("");
  const [person, setPerson] = useState("");
  const [account, setAccount] = useState(defaultAccount);
  const [toAccount, setToAccount] = useState("");
  const [date, setDate] = useState(isoTodayCairo);
  const [time, setTime] = useState(isoTimeCairo);
  const [splitOn, setSplitOn] = useState(false);
  const [paidBy, setPaidBy] = useState("me");
  const [others, setOthers] = useState([]);
  const [showMore, setShowMore] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setKind("free");
    setAmount("");
    setNote("");
    setCategory("");
    setGoalId(goals[0]?.id || "");
    setPerson("");
    setAccount(defaultAccount);
    setToAccount(accounts.find((a) => a.id !== defaultAccount)?.id || "");
    setDate(isoTodayCairo());
    setTime(isoTimeCairo());
    setSplitOn(false);
    setPaidBy("me");
    setOthers([]);
    setShowMore(false);
  }, [open, defaultAccount, goals, accounts]);

  const parsedAmount = Number(amount) || 0;

  async function submit(e) {
    e.preventDefault();
    if (!parsedAmount || parsedAmount <= 0) return;
    setBusy(true);
    try {
      const res = await api("entries", {
        method: "POST",
        body: {
          id: shortId(),
          kind,
          amount: parsedAmount,
          note: note.trim(),
          category: kind === "free" || kind === "refund" ? category.trim() : "",
          goal_id: kind === "goal" ? goalId : "",
          person: kind === "to_person" || kind === "from_person" ? person.trim() : "",
          paid_by:
            splitOn && kind === "free"
              ? paidBy === "other"
                ? others[0]?.person || "other"
                : "me"
              : "me",
          others:
            splitOn && kind === "free"
              ? others
                  .filter((o) => o.person?.trim() && Number(o.amount) > 0)
                  .map((o) => ({
                    person: o.person.trim(),
                    amount: Number(o.amount),
                    paid: Boolean(o.paid),
                  }))
              : [],
          date,
          time,
          account,
          to_account: kind === "transfer" ? toAccount : "",
        },
      });
      if (res?.entry) {
        announceSavedEntry(res, t, tr);
      }
      onSaved?.(res);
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
      title={t.addEntry}
      footer={
        <div className="flex items-center justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            {t.cancel}
          </Button>
          <Button variant="primary" disabled={busy || parsedAmount <= 0} onClick={submit}>
            {busy ? t.saving : t.save}
          </Button>
        </div>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <Field label={t.amount}>
          <Input
            type="number"
            step="0.01"
            min="0"
            inputMode="decimal"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            placeholder="0.00"
            className="num"
            autoFocus
          />
        </Field>

        <Field label={t.note}>
          <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder={t.note} />
        </Field>

        <div className="pt-1">
          <button
            type="button"
            onClick={() => setShowMore((prev) => !prev)}
            aria-expanded={showMore}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-brand hover:underline"
          >
            <span>{showMore ? t.lessOptions : t.moreOptions}</span>
            <span aria-hidden="true">{showMore ? "−" : "+"}</span>
          </button>
        </div>

        {showMore && (
          <div className="space-y-4 pt-2 border-t border-rule">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <Field label={t.account}>
                <Select value={account} onChange={(e) => setAccount(e.target.value)}>
                  {accounts
                    .filter((a) => !a.archived)
                    .map((a) => (
                      <option key={a.id} value={a.id}>
                        {tr(a.name)}
                      </option>
                    ))}
                </Select>
              </Field>

              <Field label={t.kind}>
                <Select value={kind} onChange={(e) => setKind(e.target.value)}>
                  {KINDS.map((k) => (
                    <option key={k} value={k}>
                      {t.kinds[k]}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>

            <div className="grid grid-cols-2 gap-2.5">
              <Field label={t.date}>
                <Input
                  type="date"
                  value={date}
                  onChange={(e) => setDate(e.target.value)}
                  className="num"
                  dir="ltr"
                />
              </Field>
              <Field label={t.time}>
                <Input
                  type="time"
                  value={time}
                  onChange={(e) => setTime(e.target.value)}
                  className="num"
                  dir="ltr"
                />
              </Field>
            </div>

            {(kind === "free" || kind === "refund") && (
              <Field label={t.category}>
                <Input
                  list="falousi-category-suggestions"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  placeholder={t.uncategorized}
                />
                <datalist id="falousi-category-suggestions">
                  {categories.map((c) => (
                    <option key={c} value={c} />
                  ))}
                </datalist>
              </Field>
            )}

            {kind === "goal" && (
              <Field label={t.goals}>
                <Select value={goalId} onChange={(e) => setGoalId(e.target.value)}>
                  <option value="">{t.none || "—"}</option>
                  {goals.map((g) => (
                    <option key={g.id} value={g.id}>
                      {tr(g.name)}
                    </option>
                  ))}
                </Select>
              </Field>
            )}

            {kind === "transfer" && (
              <Field label={t.toAccount}>
                <Select value={toAccount} onChange={(e) => setToAccount(e.target.value)}>
                  {accounts
                    .filter((a) => !a.archived && a.id !== account)
                    .map((a) => (
                      <option key={a.id} value={a.id}>
                        {tr(a.name)}
                      </option>
                    ))}
                </Select>
              </Field>
            )}

            {(kind === "to_person" || kind === "from_person") && (
              <Field label={t.person}>
                <Input
                  list="falousi-people-suggestions"
                  value={person}
                  onChange={(e) => setPerson(e.target.value)}
                  placeholder={t.personName}
                />
                <datalist id="falousi-people-suggestions">
                  {people.map((p) => (
                    <option key={p.key} value={p.name || p.key} />
                  ))}
                </datalist>
              </Field>
            )}

            {kind === "free" && (
              <ShareListEditor
                splitOn={splitOn}
                setSplitOn={setSplitOn}
                paidBy={paidBy}
                setPaidBy={setPaidBy}
                others={others}
                setOthers={setOthers}
                parsedAmount={parsedAmount}
                people={people}
                friends={friends}
                datalistId="falousi-people-suggestions"
                t={t}
              />
            )}
          </div>
        )}
      </form>
    </Sheet>
  );
}
