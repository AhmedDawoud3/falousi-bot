import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { api, openTrace } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { egp, entryWhen, fromEgpInput, isoTimeCairo, isoTodayCairo, shortId } from "../lib/money.js";
import { announceSavedEntry } from "../lib/saveFeedback.js";
import { ReceiptEditor } from "./ReceiptEditor.jsx";
import { IconPlus, IconTrash } from "./Icons.jsx";
import { Badge, Button, Field, Input, Select, Sheet } from "./ui.jsx";

const KINDS = ["free", "fixed", "goal", "income", "transfer", "to_person", "from_person"];

export function EntryFormSheet({
  open,
  onClose,
  accounts = [],
  categories = [],
  goals = [],
  people = [],
  onSaved,
}) {
  const { t, tr } = useLanguage();
  const defaultAccount = useMemo(
    () => accounts.find((a) => a.is_default)?.id || accounts[0]?.id || "cash",
    [accounts]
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
  const othersTotal = others.reduce((acc, o) => acc + (Number(o.amount) || 0), 0);
  const myShare = splitOn && kind === "free" ? Math.max(0, parsedAmount - othersTotal) : parsedAmount;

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
          category: kind === "free" ? category.trim() : "",
          goal_id: kind === "goal" ? goalId : "",
          person: kind === "to_person" || kind === "from_person" ? person.trim() : "",
          paid_by: splitOn && kind === "free" ? (paidBy === "other" ? others[0]?.person || "other" : "me") : "me",
          others:
            splitOn && kind === "free"
              ? others
                  .filter((o) => o.person?.trim() && Number(o.amount) > 0)
                  .map((o) => ({ person: o.person.trim(), amount: Number(o.amount), paid: Boolean(o.paid) }))
              : [],
          date,
          time,
          account,
          to_account: kind === "transfer" ? toAccount : "",
        },
      });
      if (res?.entry) {
        announceSavedEntry(res, t, tr);
      } else {
        toast.success(t.saved);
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
                <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="num" dir="ltr" />
              </Field>
              <Field label={t.time}>
                <Input type="time" value={time} onChange={(e) => setTime(e.target.value)} className="num" dir="ltr" />
              </Field>
            </div>

            {kind === "free" && (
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
              <div className="pt-2 border-t border-rule space-y-3">
                <label className="flex items-center gap-2 text-sm text-ink cursor-pointer">
                  <input
                    type="checkbox"
                    checked={splitOn}
                    onChange={(e) => {
                      setSplitOn(e.target.checked);
                      if (e.target.checked && others.length === 0) {
                        setOthers([{ person: "", amount: "", paid: false }]);
                      }
                    }}
                    className="w-4 h-4 accent-brand"
                  />
                  <span>{t.SharedWith}</span>
                </label>

                {splitOn && (
                  <div className="space-y-2.5 bg-raised/70 border border-rule rounded-panel p-3">
                    <div className="flex items-center justify-between text-xs text-muted">
                      <div className="flex items-center gap-3">
                        <button
                          type="button"
                          onClick={() => setPaidBy("me")}
                          className={paidBy === "me" ? "text-ink font-semibold" : "text-faint"}
                        >
                          {t.iPaid}
                        </button>
                        <button
                          type="button"
                          onClick={() => setPaidBy("other")}
                          className={paidBy === "other" ? "text-ink font-semibold" : "text-faint"}
                        >
                          {t.theyPaid}
                        </button>
                      </div>
                      <span className="num">
                        {t.myPart}: {egp(Math.round(myShare * 100))} {t.egp}
                      </span>
                    </div>

                    {others.map((o, i) => (
                      <div key={i} className="grid grid-cols-12 gap-2 items-center">
                        <div className="col-span-6">
                          <Input
                            compact
                            list="falousi-people-suggestions"
                            placeholder={t.personName}
                            value={o.person}
                            onChange={(e) =>
                              setOthers((prev) =>
                                prev.map((row, idx) => (idx === i ? { ...row, person: e.target.value } : row))
                              )
                            }
                          />
                        </div>
                        <div className="col-span-4">
                          <Input
                            compact
                            type="number"
                            step="0.01"
                            inputMode="decimal"
                            placeholder={t.personPart}
                            value={o.amount}
                            onChange={(e) =>
                              setOthers((prev) =>
                                prev.map((row, idx) => (idx === i ? { ...row, amount: e.target.value } : row))
                              )
                            }
                            className="num"
                          />
                        </div>
                        <div className="col-span-2 flex justify-end">
                          <button
                            type="button"
                            onClick={() => setOthers((prev) => prev.filter((_, idx) => idx !== i))}
                            className="p-1.5 text-faint hover:text-negative"
                            aria-label={t.delete}
                          >
                            <IconTrash />
                          </button>
                        </div>
                      </div>
                    ))}

                    <Button
                      size="xs"
                      variant="secondary"
                      onClick={() => setOthers((prev) => [...prev, { person: "", amount: "", paid: false }])}
                    >
                      <IconPlus className="w-3.5 h-3.5" />
                      <span>{t.addPerson}</span>
                    </Button>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </form>
    </Sheet>
  );
}

export function EditEntrySheet({
  entry,
  focusField = "",
  accounts = [],
  categories = [],
  merchants = [],
  onClose,
  onSaved,
}) {
  const { t, tr } = useLanguage();
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [category, setCategory] = useState("");
  const [kind, setKind] = useState("free");
  const [account, setAccount] = useState("");
  const [date, setDate] = useState("");
  const [time, setTime] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [catBusy, setCatBusy] = useState(false);
  const formRef = useRef(null);
  const receiptRef = useRef(null);

  useEffect(() => {
    if (!entry) return;
    setAmount(fromEgpInput(entry.amount_pt));
    setNote(entry.note || "");
    setCategory(entry.category || "");
    setKind(entry.kind || "free");
    setAccount(entry.account || accounts[0]?.id || "");
    setDate(entry.date || "");
    setTime(entry.time || "");
    setConfirmDelete(false);
    setCatBusy(false);
  }, [entry, accounts]);

  useEffect(() => {
    if (!entry || !focusField) return;
    const timer = window.setTimeout(() => {
      if ((focusField === "merchant" || focusField === "receipt") && receiptRef.current) {
        receiptRef.current.scrollIntoView({ behavior: "smooth", block: "nearest" });
        receiptRef.current.querySelector("input")?.focus();
      } else {
        formRef.current?.querySelector(`[data-edit-field="${focusField}"]`)?.focus();
      }
    }, 50);
    return () => window.clearTimeout(timer);
  }, [entry, focusField]);

  if (!entry) return null;

  async function suggestCategory() {
    setCatBusy(true);
    try {
      const res = await api(`entries/${encodeURIComponent(entry.id)}/categorize`, { method: "POST" });
      if (res?.category) {
        setCategory(res.category);
      } else {
        toast.message(t.categorizeNone);
      }
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setCatBusy(false);
    }
  }

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await api(`entries/${encodeURIComponent(entry.id)}`, {
        method: "PATCH",
        body: {
          amount: Number(amount) || 0,
          note: note.trim(),
          category: kind === "free" ? category.trim() : "",
          kind,
          account,
          date,
          ...(time ? { time } : {}),
        },
      });
      toast.success(t.saved);
      onSaved?.();
      onClose?.();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!confirmDelete) {
      setConfirmDelete(true);
      return;
    }
    setBusy(true);
    try {
      await api(`entries/${encodeURIComponent(entry.id)}`, { method: "DELETE" });
      toast.success(t.deleted || t.saved);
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
      open={Boolean(entry)}
      onClose={onClose}
      title={t.edit}
      subtitle={entryWhen(entry, t.loggedOn)}
      footer={
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Button variant={confirmDelete ? "danger" : "ghost"} disabled={busy} onClick={remove}>
            <IconTrash className="w-4 h-4" />
            <span>{confirmDelete ? t.confirmDelete : t.delete}</span>
          </Button>
          <div className="flex items-center gap-2">
            <Button variant="ghost" onClick={onClose}>
              {t.cancel}
            </Button>
            <Button variant="primary" disabled={busy} onClick={save}>
              {busy ? t.saving : t.save}
            </Button>
          </div>
        </div>
      }
    >
      <form ref={formRef} onSubmit={save} className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="neutral">{t.kinds[entry.kind] || entry.kind}</Badge>
          {entry.estimated && <Badge tone="warning">{t.estimated}</Badge>}
          {entry.import_id && <Badge tone="neutral">{t.importUi.imported_badge}</Badge>}
          {entry.trace && (
            <button
              type="button"
              onClick={() => {
                onClose?.();
                openTrace(entry.trace);
              }}
              className="text-xs text-brand hover:underline ms-auto"
            >
              {t.tracesUi.open} ↗
            </button>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <Field label={t.amount}>
            <Input
              data-edit-field="amount"
              type="number"
              step="0.01"
              inputMode="decimal"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              className="num"
            />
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

        <Field label={t.note}>
          <Input value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          {kind === "free" && (
            <Field label={t.category}>
              <div className="flex items-center gap-2">
                <Input
                  list="falousi-edit-categories"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                />
                <Button type="button" size="sm" variant="secondary" disabled={catBusy} onClick={suggestCategory}>
                  {t.categorizeBtn}
                </Button>
              </div>
              <datalist id="falousi-edit-categories">
                {categories.map((c) => (
                  <option key={c} value={c} />
                ))}
              </datalist>
            </Field>
          )}

          <Field label={t.account}>
            <Select data-edit-field="account" value={account} onChange={(e) => setAccount(e.target.value)}>
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {tr(a.name)}
                </option>
              ))}
            </Select>
          </Field>

          <div className="grid grid-cols-2 gap-2.5">
            <Field label={t.date}>
              <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="num" dir="ltr" />
            </Field>
            <Field label={t.time}>
              <Input data-edit-field="time" type="time" value={time} onChange={(e) => setTime(e.target.value)} className="num" dir="ltr" />
            </Field>
          </div>
        </div>

        {Array.isArray(entry.shares) && entry.shares.length > 0 && (
          <div className="border-t border-rule pt-3 space-y-1.5 text-xs">
            <div className="text-muted font-medium">{t.SharedWith}</div>
            {entry.shares.map((s, idx) => (
              <div key={idx} className="flex items-center justify-between text-ink">
                <span>{tr(s.name || s.person)}</span>
                <span className="num">{egp(s.pt)} {t.egp}</span>
              </div>
            ))}
          </div>
        )}

        {entry.receipt && (
          <div ref={receiptRef}>
            <ReceiptEditor
              entry={entry}
              categories={categories}
              merchants={merchants}
              onReceiptSaved={(updated) => {
                if (updated?.amount_pt != null) setAmount(fromEgpInput(updated.amount_pt));
                onSaved?.();
              }}
            />
          </div>
        )}
      </form>
    </Sheet>
  );
}
