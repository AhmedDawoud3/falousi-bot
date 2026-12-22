import { type InputHTMLAttributes, useMemo } from "react";
import {
  type MerchantLabelLike,
  merchantName,
  merchantSecondary,
} from "@/categories/merchantLabel";
import { useLanguage } from "@/i18n";
import type {
  Account,
  Dict,
  Entry,
  Goal,
  Language,
  PersonItem,
  SelectOption,
} from "@/types/domain";
import { Combobox } from "@/ui/Combobox";
import { Badge, Button, Field, Input, Select } from "@/ui/ui";
import { KINDS } from "./EntrySheet";
import { RememberRuleBuilder } from "./RememberRuleBuilder";

export interface MerchantOptionItem extends MerchantLabelLike {
  id?: string;
  aliases?: string[];
}

export interface CategoryOptionItem {
  id?: string;
  name?: string;
  value?: string;
}

export interface EntrySelectOption extends SelectOption {
  id: string;
}

export interface MemorySuggestion {
  note?: string;
  merchant_id?: string;
  merchant?: string;
  merchant_name?: string;
  merchant_name_en?: string;
  merchant_name_ar?: string;
  category_id?: string;
  category?: string;
  category_name?: string;
  kind?: string;
  confidence?: number;
  reasoning?: string;
  [key: string]: unknown;
}

export function toMerchantOptions(
  items: Array<MerchantOptionItem | string> = [],
  lang: Language | string = "ar",
): EntrySelectOption[] {
  const seen = new Set<string>();
  const out: EntrySelectOption[] = [];
  for (const item of items || []) {
    if (!item) continue;
    const isStr = typeof item === "string";
    const id = isStr ? "" : String(item.id || item.key || "").trim();
    const label = merchantName(item, lang);
    if (!label) continue;
    const dedupe = (id || label).toLowerCase();
    if (seen.has(dedupe)) continue;
    seen.add(dedupe);
    const aliases = !isStr && Array.isArray(item.aliases) ? item.aliases.map(String) : [];
    const keywords = [
      !isStr ? item.name : "",
      !isStr ? item.name_en : "",
      !isStr ? item.name_ar : "",
      id,
      ...aliases,
    ].filter((k): k is string => Boolean(k));
    out.push({ value: label, label, secondary: merchantSecondary(item, lang), keywords, id });
  }
  return out;
}

export function toCategoryOptions(
  items: Array<CategoryOptionItem | string> = [],
  tr?: (v: unknown) => string,
): EntrySelectOption[] {
  const seen = new Set<string>();
  const out: EntrySelectOption[] = [];
  for (const item of items || []) {
    if (!item) continue;
    const isStr = typeof item === "string";
    const value = isStr ? item.trim() : String(item.name || item.value || item.id || "").trim();
    if (!value || seen.has(value.toLowerCase())) continue;
    seen.add(value.toLowerCase());
    const label = tr ? tr(value) : value;
    out.push({
      value,
      label,
      secondary: label !== value ? value : "",
      keywords: [value, label, !isStr ? item.id : ""].filter((k): k is string => Boolean(k)),
      id: isStr ? "" : String(item.id || "").trim(),
    });
  }
  return out;
}

interface SuggestionBannerProps {
  suggestion: MemorySuggestion | null;
  lang: Language | string;
  t: Dict;
  busy: boolean;
  onAccept: (rememberAsRule: boolean) => void;
  onDismiss: () => void;
}

function SuggestionBanner({
  suggestion,
  lang,
  t,
  busy,
  onAccept,
  onDismiss,
}: SuggestionBannerProps) {
  if (!suggestion) return null;
  const r = t.rememberUi;
  const merchantText =
    lang === "en"
      ? suggestion.merchant_name_en ||
        suggestion.merchant ||
        suggestion.merchant_name ||
        suggestion.merchant_name_ar ||
        ""
      : suggestion.merchant_name_ar ||
        suggestion.merchant ||
        suggestion.merchant_name ||
        suggestion.merchant_name_en ||
        "";
  const parts = [
    suggestion.note ? ([r.outNote, suggestion.note] as const) : null,
    merchantText ? ([r.outMerchant, merchantText] as const) : null,
    suggestion.category || suggestion.category_name || suggestion.category_id
      ? ([
          r.outCategory,
          suggestion.category || suggestion.category_name || suggestion.category_id,
        ] as const)
      : null,
    suggestion.kind ? ([r.outKind, t.kinds[suggestion.kind] || suggestion.kind] as const) : null,
  ].filter((p): p is readonly [string, string] => p !== null);
  if (parts.length === 0) return null;

  const confidence = Number(suggestion.confidence) || 0;

  return (
    <div className="sm:col-span-2 rounded-panel border border-brand/30 bg-brand/5 p-3 space-y-2 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium text-ink">{r.suggestionTitle}</span>
        {confidence > 0 && <Badge tone="brand">{Math.round(confidence * 100)}%</Badge>}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {parts.map(([label, val]) => (
          <span
            key={label}
            className="inline-flex items-center gap-1 rounded-full border border-border bg-surface px-2.5 py-0.5 text-ink"
          >
            <span className="text-muted">{label}:</span>
            <bdi className="font-medium">{val}</bdi>
          </span>
        ))}
      </div>
      {suggestion.reasoning && <p className="text-muted leading-snug">{suggestion.reasoning}</p>}
      <div className="flex flex-wrap items-center gap-2 pt-0.5">
        <Button
          type="button"
          size="sm"
          variant="primary"
          disabled={busy}
          onClick={() => onAccept(false)}
        >
          {r.accept}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="secondary"
          disabled={busy}
          onClick={() => onAccept(true)}
        >
          {r.acceptRemember}
        </Button>
        <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={onDismiss}>
          {r.dismiss}
        </Button>
      </div>
    </div>
  );
}

const dataEditField = (field: string) =>
  ({ "data-edit-field": field }) as InputHTMLAttributes<HTMLInputElement>;

export interface EditEntryFieldsProps {
  entry: Entry;
  amount: string;
  setAmount: (val: string) => void;
  kind: string;
  setKind: (val: string) => void;
  note: string;
  setNote: (val: string) => void;
  merchant: string;
  setMerchant: (val: string) => void;
  merchantId: string;
  setMerchantId?: (val: string) => void;
  category: string;
  setCategory: (val: string) => void;
  categoryId: string;
  setCategoryId?: (val: string) => void;
  merchants: Array<MerchantOptionItem | string>;
  categories: Array<CategoryOptionItem | string>;
  catBusy: boolean;
  onSuggestCategory: () => void;
  suggestBusy: boolean;
  onSuggestMemory: () => void;
  suggestion: MemorySuggestion | null;
  onAcceptSuggestion: (rememberAsRule: boolean) => void;
  onDismissSuggestion: () => void;
  onRuleSaved: () => void;
  goalId: string;
  setGoalId: (val: string) => void;
  goals: Goal[];
  account: string;
  setAccount: (val: string) => void;
  accounts: Account[];
  toAccount: string;
  setToAccount: (val: string) => void;
  person: string;
  setPerson: (val: string) => void;
  people: PersonItem[];
  date: string;
  setDate: (val: string) => void;
  time: string;
  setTime: (val: string) => void;
  canSpendMeta: boolean;
}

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
  merchantId,
  setMerchantId,
  category,
  setCategory,
  categoryId,
  setCategoryId,
  merchants,
  categories,
  catBusy,
  onSuggestCategory,
  suggestBusy,
  onSuggestMemory,
  suggestion,
  onAcceptSuggestion,
  onDismissSuggestion,
  onRuleSaved,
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
}: EditEntryFieldsProps) {
  const { t, tr, lang } = useLanguage();
  const r = t.rememberUi;
  const merchantOptions = useMemo(() => toMerchantOptions(merchants, lang), [merchants, lang]);
  const categoryOptions = useMemo(() => toCategoryOptions(categories, tr), [categories, tr]);
  const rawNote = String(entry?.raw_note || "").trim();
  const showRawRef = Boolean(rawNote) && rawNote !== note.trim();
  const categoryConfidence = Number(entry.category_confidence) || 0;
  const categoryReason = typeof entry.category_reason === "string" ? entry.category_reason : "";
  const categoryNeedsReview = Boolean(entry.category_needs_review);

  return (
    <>
      <SuggestionBanner
        suggestion={suggestion}
        lang={lang}
        t={t}
        busy={suggestBusy}
        onAccept={onAcceptSuggestion}
        onDismiss={onDismissSuggestion}
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
        <Field label={t.amount}>
          <Input
            data-edit-field="amount"
            type="number"
            step="0.01"
            inputMode="decimal"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            className="num min-h-10"
            dir="ltr"
          />
        </Field>

        <Field label={t.kind}>
          <Select value={kind} onChange={(e) => setKind(e.target.value)} className="min-h-10">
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
          <Input
            data-edit-field="note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            className="min-h-10"
          />
          {showRawRef && (
            <div className="mt-1.5 flex items-center justify-between gap-2 text-xs text-faint">
              <span className="truncate">
                {r.rawSmsRef}: <bdi dir="auto">{rawNote}</bdi>
              </span>
              <button
                type="button"
                onClick={() => setNote(rawNote)}
                className="shrink-0 text-brand hover:underline"
              >
                {r.restoreRaw}
              </button>
            </div>
          )}
        </Field>

        {canSpendMeta && (
          <Field label={t.receiptUi.merchant}>
            <Combobox
              value={merchant}
              onChange={(val, opt) => {
                setMerchant(val);
                setMerchantId?.(typeof opt?.id === "string" ? opt.id : "");
              }}
              options={merchantOptions}
              placeholder={r.merchantPlaceholder}
              createLabel={r.createOption}
              emptyText={r.noMatches}
              clearable
              inputProps={dataEditField("merchant")}
            />
          </Field>
        )}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
        {canSpendMeta && (
          <Field label={t.category}>
            <div className="flex items-center gap-2">
              <Combobox
                className="flex-1"
                value={category}
                onChange={(val, opt) => {
                  setCategory(val);
                  setCategoryId?.(typeof opt?.id === "string" ? opt.id : "");
                }}
                options={categoryOptions}
                placeholder={r.categoryPlaceholder}
                createLabel={r.createOption}
                emptyText={r.noMatches}
                clearable
                inputProps={dataEditField("category")}
              />
              <Button
                type="button"
                size="sm"
                variant="secondary"
                className="min-h-10 shrink-0"
                disabled={catBusy}
                onClick={onSuggestCategory}
              >
                {catBusy ? "…" : t.categorizeBtn}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                className="min-h-10 shrink-0"
                disabled={suggestBusy}
                onClick={onSuggestMemory}
              >
                {suggestBusy ? "…" : r.suggestBtn}
              </Button>
            </div>
            {(entry.category_source || categoryReason || categoryNeedsReview) && (
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-faint">
                {entry.category_source && <Badge tone="neutral">{entry.category_source}</Badge>}
                {categoryConfidence > 0 && (
                  <Badge tone={categoryNeedsReview ? "warning" : "brand"}>
                    {Math.round(categoryConfidence * 100)}%
                  </Badge>
                )}
                {categoryNeedsReview && (
                  <Badge tone="warning">{t.entriesUi.quick.needsReview}</Badge>
                )}
                {categoryReason && <span className="truncate">{categoryReason}</span>}
              </div>
            )}
          </Field>
        )}

        <RememberRuleBuilder
          key={entry?.id || "new"}
          entry={entry}
          merchant={merchant}
          merchantId={merchantId}
          category={category}
          categoryId={categoryId}
          note={note}
          kind={kind}
          amount={amount}
          time={time}
          onSavedRule={onRuleSaved}
        />

        {kind === "goal" && goals.length > 0 && (
          <Field label={t.goalLabel}>
            <Select value={goalId} onChange={(e) => setGoalId(e.target.value)} className="min-h-10">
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
            className="min-h-10"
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
            <Select
              value={toAccount}
              onChange={(e) => setToAccount(e.target.value)}
              className="min-h-10"
            >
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
              className="min-h-10"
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
              className="num min-h-10"
              dir="ltr"
            />
          </Field>
          <Field label={t.time}>
            <Input
              data-edit-field="time"
              type="time"
              value={time}
              onChange={(e) => setTime(e.target.value)}
              className="num min-h-10"
              dir="ltr"
            />
          </Field>
        </div>
      </div>
    </>
  );
}
