import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { api, emitEntryRemoved, emitEntrySaved, openTrace } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { egp, entrySavedAt, entryWhen, fromEgpInput, isoTimeCairo, isoTodayCairo, shortId } from "../lib/money.js";
import { announceSavedEntry } from "../lib/saveFeedback.js";
import { IconPlus, IconTrash } from "./Icons.jsx";

const ReceiptEditor = lazy(() =>
  import("./ReceiptEditor.jsx").then((m) => ({ default: m.ReceiptEditor })),
);
import { Badge, Button, Field, Input, Select, Sheet } from "./ui.jsx";

const KINDS = ["free", "fixed", "goal", "refund", "income", "transfer", "to_person", "from_person"];

function ShareListEditor({
  splitOn,
  setSplitOn,
  paidBy,
  setPaidBy,
  others,
  setOthers,
  parsedAmount,
  people = [],
  datalistId,
  t,
}) {
  const othersTotal = others.reduce((acc, o) => acc + (Number(o.amount) || 0), 0);
  const myShare = paidBy === "other" ? parsedAmount : Math.max(0, parsedAmount - othersTotal);

  return (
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
                  list={datalistId}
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
            type="button"
            size="xs"
            variant="secondary"
            onClick={() => setOthers((prev) => [...prev, { person: "", amount: "", paid: false }])}
          >
            <IconPlus className="w-3.5 h-3.5" />
            <span>{t.addPerson}</span>
          </Button>
          {people.length > 0 && datalistId && (
            <datalist id={datalistId}>
              {people.map((p) => (
                <option key={p.key || p.name} value={p.name || p.key} />
              ))}
            </datalist>
          )}
        </div>
      )}
    </div>
  );
}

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

export function EditEntrySheet({
  entry,
  focusField = "",
  accounts = [],
  categories = [],
  merchants = [],
  people = [],
  onClose,
  onSaved,
}) {
  const { t, tr } = useLanguage();
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [category, setCategory] = useState("");
  const [kind, setKind] = useState("free");
  const [account, setAccount] = useState("");
  const [toAccount, setToAccount] = useState("");
  const [person, setPerson] = useState("");
  const [date, setDate] = useState("");
  const [time, setTime] = useState("");
  const [splitOn, setSplitOn] = useState(false);
  const [paidBy, setPaidBy] = useState("me");
  const [shares, setShares] = useState([]);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [catBusy, setCatBusy] = useState(false);
  const formRef = useRef(null);
  const receiptRef = useRef(null);

  useEffect(() => {
    if (!entry) return;
    const isPaidByOther = entry.amount_pt === 0 && (entry.my_share_pt || 0) > 0 && Array.isArray(entry.shares) && entry.shares.some((s) => s.pt < 0);
    setAmount(fromEgpInput(isPaidByOther ? entry.my_share_pt : entry.amount_pt));
    setNote(entry.note || "");
    setCategory(entry.category || "");
    const eKind = entry.kind || "free";
    const eAcc = entry.account || accounts[0]?.id || "";
    setKind(eKind);
    setAccount(eAcc);
    setToAccount(entry.to_account || accounts.find((a) => a.id !== eAcc && !a.archived)?.id || "");
    const firstShare = Array.isArray(entry.shares) && entry.shares.length > 0 ? entry.shares[0] : null;
    setPerson(firstShare ? (firstShare.name || firstShare.person || "") : "");
    const canSplit = ["free", "fixed", "goal"].includes(eKind) && Array.isArray(entry.shares) && entry.shares.length > 0;
    setSplitOn(canSplit);
    setPaidBy(isPaidByOther ? "other" : "me");
    setShares(
      canSplit
        ? entry.shares.map((s) => ({
            person: s.name || s.person || "",
            amount: fromEgpInput(Math.abs(s.pt || 0)),
          }))
        : []
    );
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
      const canSplit = ["free", "fixed", "goal"].includes(kind);
      const cleanShares = splitOn
        ? shares
            .filter((s) => s.person?.trim() && Number(s.amount) > 0)
            .map((s) => ({ person: s.person.trim(), amount: Number(s.amount) }))
        : [];
      const body = {
        amount: Number(amount) || 0,
        note: note.trim(),
        category: ["free", "fixed", "goal", "refund"].includes(kind) ? category.trim() : "",
        kind,
        account,
        date,
        ...(time ? { time } : {}),
        ...(kind === "transfer" ? { to_account: toAccount } : {}),
        ...(kind === "to_person" || kind === "from_person" ? { person: person.trim() } : {}),
        ...(canSplit ? { shares: cleanShares, paid_by: splitOn ? paidBy : "me" } : {}),
      };
      await api(`entries/${encodeURIComponent(entry.id)}`, {
        method: "PATCH",
        body,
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
    const removedEntry = entry;
    try {
      await api(`entries/${encodeURIComponent(removedEntry.id)}`, { method: "DELETE" });
      emitEntryRemoved(removedEntry.id);
      toast.success(t.deleted || t.saved, {
        duration: 5000,
        action: {
          label: t.undo,
          onClick: async () => {
            try {
              await api(`entries/${encodeURIComponent(removedEntry.id)}/restore`, { method: "POST" });
              emitEntrySaved(removedEntry);
              toast.success(t.undone);
            } catch {
              toast.error(t.chatUi?.failed || t.retry);
            }
          },
        },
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
      open={Boolean(entry)}
      onClose={onClose}
      title={t.edit}
      subtitle={entry.logged ? entrySavedAt(entry, t.savedAt) : entryWhen(entry)}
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
          {(kind === "free" || kind === "refund") && (
            <Field label={t.category}>
              <div className="flex items-center gap-2">
                <Input
                  data-edit-field="category"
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

          {kind === "transfer" && (
            <Field label={t.toAccount}>
              <Select value={toAccount} onChange={(e) => setToAccount(e.target.value)}>
                {accounts
                  .filter((a) => a.id !== account && !a.archived)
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
                list="falousi-edit-people-suggestions"
                value={person}
                onChange={(e) => setPerson(e.target.value)}
                placeholder={t.personName}
              />
              {people.length > 0 && (
                <datalist id="falousi-edit-people-suggestions">
                  {people.map((p) => (
                    <option key={p.key || p.name} value={p.name || p.key} />
                  ))}
                </datalist>
              )}
            </Field>
          )}

          <div className="grid grid-cols-2 gap-2.5">
            <Field label={t.date}>
              <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="num" dir="ltr" />
            </Field>
            <Field label={t.time}>
              <Input data-edit-field="time" type="time" value={time} onChange={(e) => setTime(e.target.value)} className="num" dir="ltr" />
            </Field>
          </div>
        </div>

        {["free", "fixed", "goal"].includes(kind) && (
          <ShareListEditor
            splitOn={splitOn}
            setSplitOn={setSplitOn}
            paidBy={paidBy}
            setPaidBy={setPaidBy}
            others={shares}
            setOthers={setShares}
            parsedAmount={Number(amount) || 0}
            people={people}
            datalistId="falousi-edit-people-suggestions"
            t={t}
          />
        )}

        {entry.receipt && (
          <div ref={receiptRef}>
            <Suspense fallback={<div className="py-4 text-xs text-muted">…</div>}>
              <ReceiptEditor
                entry={entry}
                categories={categories}
                merchants={merchants}
                onReceiptSaved={(updated) => {
                  if (updated?.amount_pt != null) setAmount(fromEgpInput(updated.amount_pt));
                  onSaved?.();
                }}
              />
            </Suspense>
          </div>
        )}
      </form>
    </Sheet>
  );
}
