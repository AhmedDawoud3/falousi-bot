import { useLanguage } from "../i18n/index.jsx";
import { Badge, Button, Field, Input, Select } from "../ui/ui.jsx";
import { KINDS } from "./EntrySheet.jsx";

export function EditEntryFields({
  entry,
  amount,
  setAmount,
  kind,
  setKind,
  note,
  setNote,
  merchant,
  setMerchant,
  category,
  setCategory,
  merchants,
  categories,
  catBusy,
  onSuggestCategory,
  merchantRule,
  setMerchantRule,
  goalId,
  setGoalId,
  goals,
  account,
  setAccount,
  accounts,
  toAccount,
  setToAccount,
  person,
  setPerson,
  people,
  date,
  setDate,
  time,
  setTime,
  canSpendMeta,
}) {
  const { t, tr } = useLanguage();
  return (
    <>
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
            dir="ltr"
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

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
        <Field label={t.note}>
          <Input data-edit-field="note" value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>

        {canSpendMeta && (
          <Field label={t.receiptUi.merchant}>
            <Input
              data-edit-field="merchant"
              list="falousi-edit-merchants"
              value={merchant}
              onChange={(e) => setMerchant(e.target.value)}
            />
            <datalist id="falousi-edit-merchants">
              {merchants.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
          </Field>
        )}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
        {canSpendMeta && (
          <Field label={t.category}>
            <div className="flex items-center gap-2">
              <Input
                data-edit-field="category"
                list="falousi-edit-categories"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
              />
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={catBusy}
                onClick={onSuggestCategory}
              >
                {catBusy ? "…" : t.categorizeBtn}
              </Button>
            </div>
            <datalist id="falousi-edit-categories">
              {categories.map((c) => (
                <option key={c} value={c} />
              ))}
            </datalist>
            {(entry.category_source || entry.category_reason || entry.category_needs_review) && (
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px] text-faint">
                {entry.category_source && <Badge tone="neutral">{entry.category_source}</Badge>}
                {entry.category_confidence > 0 && (
                  <Badge tone={entry.category_needs_review ? "warning" : "brand"}>
                    {Math.round(entry.category_confidence * 100)}%
                  </Badge>
                )}
                {entry.category_needs_review && (
                  <Badge tone="warning">{t.entriesUi.quick.needsReview}</Badge>
                )}
                {entry.category_reason && <span className="truncate">{entry.category_reason}</span>}
              </div>
            )}
          </Field>
        )}

        {canSpendMeta && merchant.trim() && category.trim() && (
          <div className="sm:col-span-2 flex flex-wrap items-center gap-1.5 text-xs">
            <span className="text-muted">{t.merchantRulesUi.rememberLabel}:</span>
            {[
              ["", t.merchantRulesUi.ruleNone],
              ["always", t.merchantRulesUi.ruleAlways],
              ["mixed", t.merchantRulesUi.ruleMixed],
              ["amount", t.merchantRulesUi.ruleAmount],
            ].map(([val, label]) => (
              <button
                key={val || "none"}
                type="button"
                onClick={() => setMerchantRule(val)}
                className={`px-2 py-0.5 rounded-full border transition-colors ${
                  merchantRule === val
                    ? "bg-brand text-brand-ink border-brand"
                    : "bg-ground text-muted border-border hover:text-ink"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        )}

        {kind === "goal" && goals.length > 0 && (
          <Field label={t.goalLabel}>
            <Select value={goalId} onChange={(e) => setGoalId(e.target.value)}>
              <option value="">{t.noGoal}</option>
              {goals.map((g) => (
                <option key={g.id} value={g.id}>
                  {tr(g.name)}
                </option>
              ))}
            </Select>
          </Field>
        )}

        <Field label={t.account}>
          <Select
            data-edit-field="account"
            value={account}
            onChange={(e) => setAccount(e.target.value)}
          >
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
              data-edit-field="time"
              type="time"
              value={time}
              onChange={(e) => setTime(e.target.value)}
              className="num"
              dir="ltr"
            />
          </Field>
        </div>
      </div>
    </>
  );
}
