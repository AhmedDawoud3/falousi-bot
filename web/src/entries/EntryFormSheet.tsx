import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { api } from "@/api/api";
import { announceSavedEntry, type SavedResponse } from "@/app/saveFeedback";
import { useLanguage } from "@/i18n";
import type { Account, Dict, Friend, Goal, PersonItem } from "@/types/domain";
import { Combobox } from "@/ui/Combobox";
import { isoTimeCairo, isoTodayCairo, shortId } from "@/ui/money";
import { Button, Field, Input, Select, Sheet } from "@/ui/ui";
import {
  type CategoryOptionItem,
  type MerchantOptionItem,
  toCategoryOptions,
  toMerchantOptions,
} from "./EditEntryFields";
import { KINDS } from "./EntrySheet";
import { type ShareDraftRow, ShareListEditor } from "./SharesFields";

interface PreviewMatch {
  actions?: {
    note?: string;
    merchant_name?: string;
    merchant_id?: string;
    category_name?: string;
    kind?: string;
  };
}

interface PreviewResponse {
  match?: PreviewMatch | null;
}

interface MerchantsResponse {
  merchants?: MerchantOptionItem[];
}

export interface EntryFormSheetProps {
  open: boolean;
  onClose?: () => void;
  accounts?: Account[];
  categories?: Array<CategoryOptionItem | string>;
  merchants?: Array<MerchantOptionItem | string>;
  goals?: Goal[];
  people?: PersonItem[];
  friends?: Friend[];
  onSaved?: (res: SavedResponse) => void;
}

function previewSummary(match: PreviewMatch | null, tr: (v: unknown) => string, t: Dict): string {
  const acts = match?.actions || {};
  const parts = [
    acts.note || "",
    acts.category_name ? tr(acts.category_name) : "",
    acts.merchant_name || "",
    acts.kind ? t.kinds[acts.kind] || acts.kind : "",
  ].filter(Boolean);
  return parts.join(" · ");
}

function previewHasChange(
  match: PreviewMatch | null,
  cur: { note: string; merchant: string; merchantId: string; category: string; kind: string },
): boolean {
  const a = match?.actions || {};
  return Boolean(
    (a.note && a.note !== cur.note.trim()) ||
      (a.merchant_name && a.merchant_name !== cur.merchant.trim()) ||
      (a.merchant_id && a.merchant_id !== cur.merchantId) ||
      (a.category_name && a.category_name !== cur.category.trim()) ||
      (a.kind && a.kind !== cur.kind),
  );
}

export function EntryFormSheet({
  open,
  onClose,
  accounts = [],
  categories = [],
  merchants = [],
  goals = [],
  people = [],
  friends = [],
  onSaved,
}: EntryFormSheetProps) {
  const { t, tr, lang } = useLanguage();
  const r = t.rememberUi;
  const defaultAccount = useMemo(
    () => accounts.find((a) => a.is_default)?.id || accounts[0]?.id || "cash",
    [accounts],
  );

  const [kind, setKind] = useState("free");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [merchant, setMerchant] = useState("");
  const [merchantId, setMerchantId] = useState("");
  const [loadedMerchants, setLoadedMerchants] = useState<MerchantOptionItem[]>([]);
  const [category, setCategory] = useState("");
  const [goalId, setGoalId] = useState("");
  const [person, setPerson] = useState("");
  const [account, setAccount] = useState(defaultAccount);
  const [toAccount, setToAccount] = useState("");
  const [date, setDate] = useState(isoTodayCairo);
  const [time, setTime] = useState(isoTimeCairo);
  const [splitOn, setSplitOn] = useState(false);
  const [paidBy, setPaidBy] = useState("me");
  const [others, setOthers] = useState<ShareDraftRow[]>([]);
  const [showMore, setShowMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [previewMatch, setPreviewMatch] = useState<PreviewMatch | null>(null);
  const lastQueryRef = useRef("");

  useEffect(() => {
    if (!open) return;
    setKind("free");
    setAmount("");
    setNote("");
    setMerchant("");
    setMerchantId("");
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
    setPreviewMatch(null);
    lastQueryRef.current = "";
  }, [open, defaultAccount, goals, accounts]);

  useEffect(() => {
    if (!open || merchants.length > 0 || loadedMerchants.length > 0) return;
    let active = true;
    api<MerchantsResponse>("merchants")
      .then((res) => {
        if (active && Array.isArray(res?.merchants)) setLoadedMerchants(res.merchants);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [open, merchants.length, loadedMerchants.length]);

  const parsedAmount = Number(amount) || 0;
  const effMerchants = merchants.length > 0 ? merchants : loadedMerchants;
  const merchantOptions = useMemo(
    () => toMerchantOptions(effMerchants, lang),
    [effMerchants, lang],
  );
  const categoryOptions = useMemo(() => toCategoryOptions(categories, tr), [categories, tr]);

  useEffect(() => {
    if (!open) return;
    const m = merchant.trim();
    const n = note.trim();
    if (!m && !n && parsedAmount <= 0) {
      setPreviewMatch(null);
      return;
    }
    const payload = {
      merchant: m,
      ...(merchantId ? { merchant_id: merchantId } : {}),
      note: n,
      amount: parsedAmount,
      time,
      date,
      account,
    };
    const key = JSON.stringify(payload);
    if (key === lastQueryRef.current) return;
    let active = true;
    const timer = window.setTimeout(() => {
      lastQueryRef.current = key;
      api<PreviewResponse>("memories/preview", { method: "POST", body: payload })
        .then((res) => {
          if (active) setPreviewMatch(res?.match || null);
        })
        .catch(() => {
          if (active) setPreviewMatch(null);
        });
    }, 350);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [open, merchant, merchantId, note, parsedAmount, time, date, account]);

  function applyPreview() {
    const acts = previewMatch?.actions || {};
    if (acts.note) setNote(acts.note);
    if (acts.merchant_name) setMerchant(acts.merchant_name);
    if (acts.merchant_id) setMerchantId(acts.merchant_id);
    if (acts.category_name) setCategory(acts.category_name);
    if (acts.kind) setKind(acts.kind);
    setPreviewMatch(null);
  }

  async function submit(e?: FormEvent | { preventDefault?: () => void }) {
    e?.preventDefault?.();
    if (!parsedAmount || parsedAmount <= 0) return;
    setBusy(true);
    try {
      const res = await api<SavedResponse>("entries", {
        method: "POST",
        body: {
          id: shortId(),
          kind,
          amount: parsedAmount,
          note: note.trim(),
          merchant: merchant.trim(),
          ...(merchantId ? { merchant_id: merchantId } : {}),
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
      if (res?.entry) announceSavedEntry(res, t, tr);
      onSaved?.(res);
      onClose?.();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  const showPreview =
    previewMatch && previewHasChange(previewMatch, { note, merchant, merchantId, category, kind });
  const previewText = showPreview ? previewSummary(previewMatch, tr, t) : "";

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
            className="num min-h-10"
            autoFocus
          />
        </Field>

        <Field label={t.note}>
          <Input
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder={t.note}
            className="min-h-10"
          />
        </Field>

        {showPreview && previewText && (
          <button
            type="button"
            onClick={applyPreview}
            className="inline-flex max-w-full items-center gap-2 rounded-full border border-brand/30 bg-brand/5 px-3 py-1.5 text-xs text-ink hover:bg-brand/10 transition-colors"
          >
            <bdi className="truncate">{r.previewLabel(previewText)}</bdi>
            <span className="shrink-0 font-medium text-brand">{r.apply}</span>
          </button>
        )}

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
            <Field label={t.receiptUi.merchant}>
              <Combobox
                value={merchant}
                onChange={(val, opt) => {
                  setMerchant(val);
                  setMerchantId(typeof opt?.id === "string" ? opt.id : "");
                }}
                options={merchantOptions}
                placeholder={r.merchantPlaceholder}
                createLabel={r.createOption}
                emptyText={r.noMatches}
                clearable
              />
            </Field>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <Field label={t.account}>
                <Select
                  value={account}
                  onChange={(e) => setAccount(e.target.value)}
                  className="min-h-10"
                >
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
                <Select value={kind} onChange={(e) => setKind(e.target.value)} className="min-h-10">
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
                  className="num min-h-10"
                  dir="ltr"
                />
              </Field>
              <Field label={t.time}>
                <Input
                  type="time"
                  value={time}
                  onChange={(e) => setTime(e.target.value)}
                  className="num min-h-10"
                  dir="ltr"
                />
              </Field>
            </div>

            {(kind === "free" || kind === "refund") && (
              <Field label={t.category}>
                <Combobox
                  value={category}
                  onChange={(val) => setCategory(val)}
                  options={categoryOptions}
                  placeholder={r.categoryPlaceholder}
                  createLabel={r.createOption}
                  emptyText={r.noMatches}
                  clearable
                />
              </Field>
            )}

            {kind === "goal" && (
              <Field label={t.goals}>
                <Select
                  value={goalId}
                  onChange={(e) => setGoalId(e.target.value)}
                  className="min-h-10"
                >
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
                <Select
                  value={toAccount}
                  onChange={(e) => setToAccount(e.target.value)}
                  className="min-h-10"
                >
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
                  className="min-h-10"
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
