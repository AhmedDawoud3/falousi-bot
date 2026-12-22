import { lazy, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { api, emitEntryRemoved, emitEntrySaved, openTrace } from "@/api/api";
import { useCurrentUser } from "@/auth/AuthContext";
import { useLanguage } from "@/i18n";
import type { Account, Entry, Friend, Goal, PersonItem, ShareItem } from "@/types/domain";
import { IconTrash } from "@/ui/Icons";
import { egp, entrySavedAt, entryWhen, fromEgpInput } from "@/ui/money";
import { Badge, Button, Sheet } from "@/ui/ui";
import { EditEntryExtras } from "./EditEntryExtras";
import {
  type CategoryOptionItem,
  EditEntryFields,
  type MemorySuggestion,
  type MerchantOptionItem,
} from "./EditEntryFields";
import type { ReceiptRecord } from "./entryCategories";
import {
  buildReceiptPayload,
  computeReceiptTotalPt,
  type ReceiptDraft,
  receiptFromEntry,
  receiptHasContent,
  receiptHasPricedOrFees,
} from "./receiptDraft";
import { type ShareDraftRow, ShareListEditor } from "./SharesFields";

const ReceiptEditor = lazy(() =>
  import("./ReceiptEditor").then((m) => ({ default: m.ReceiptEditor })),
);

interface ShareWithName extends ShareItem {
  name?: string;
}

interface SuggestResponse {
  result?: { suggestion?: MemorySuggestion | null };
  suggestion?: MemorySuggestion | null;
}

interface ApplySuggestionResponse {
  entry?: Entry;
  memory_rule?: { label?: string };
  run_id?: string;
}

interface CategorizeResponse {
  category?: string;
  lines?: Array<{ id?: string; category?: string; category_id?: string }>;
}

interface ReimburseResponse {
  candidates?: Entry[];
  undo?: { run_id?: string };
}

interface SaveEntryResponse {
  entry?: Entry;
  memory_saved?: { summary?: string };
  mismatch_pt?: number;
  receipt_total_pt?: number;
}

export interface EditEntrySheetProps {
  entry: Entry | null;
  focusField?: string;
  accounts?: Account[];
  categories?: Array<CategoryOptionItem | string>;
  merchants?: Array<MerchantOptionItem | string>;
  people?: PersonItem[];
  friends?: Friend[];
  goals?: Goal[];
  onClose?: () => void;
  onSaved?: (entry?: Entry) => void;
}

function hasSuggestionAction(sug: MemorySuggestion | null | undefined): boolean {
  if (!sug || typeof sug !== "object") return false;
  return Boolean(
    sug.note ||
      sug.merchant_id ||
      sug.merchant ||
      sug.merchant_name ||
      sug.merchant_name_en ||
      sug.merchant_name_ar ||
      sug.category_id ||
      sug.category ||
      sug.category_name ||
      sug.kind,
  );
}

export function EditEntrySheet({
  entry,
  focusField = "",
  accounts = [],
  categories = [],
  merchants = [],
  people = [],
  friends = [],
  goals = [],
  onClose,
  onSaved,
}: EditEntrySheetProps) {
  const { t } = useLanguage();
  const { currentUser } = useCurrentUser();
  const isSuperAdmin = !currentUser || currentUser.role === "super_admin";
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [merchant, setMerchant] = useState("");
  const [merchantId, setMerchantId] = useState("");
  const [category, setCategory] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [kind, setKind] = useState("free");
  const [goalId, setGoalId] = useState("");
  const [account, setAccount] = useState("");
  const [toAccount, setToAccount] = useState("");
  const [person, setPerson] = useState("");
  const [date, setDate] = useState("");
  const [time, setTime] = useState("");
  const [splitOn, setSplitOn] = useState(false);
  const [paidBy, setPaidBy] = useState("me");
  const [shares, setShares] = useState<ShareDraftRow[]>([]);
  const [receiptDraft, setReceiptDraft] = useState<ReceiptDraft>(() => receiptFromEntry(null));
  const [receiptOpen, setReceiptOpen] = useState(false);
  const [receiptTouched, setReceiptTouched] = useState(false);
  const [smsTextOpen, setSmsTextOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [catBusy, setCatBusy] = useState(false);
  const [suggestBusy, setSuggestBusy] = useState(false);
  const [liveSuggestion, setLiveSuggestion] = useState<MemorySuggestion | null>(null);
  const [suggestionDismissed, setSuggestionDismissed] = useState(false);
  const [reimburseCands, setReimburseCands] = useState<Entry[]>([]);
  const loadedIdRef = useRef("");
  const formRef = useRef<HTMLFormElement>(null);
  const receiptRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!entry) {
      loadedIdRef.current = "";
      return;
    }
    if (entry.id === loadedIdRef.current) return;
    loadedIdRef.current = entry.id;

    const entryShares = Array.isArray(entry.shares) ? (entry.shares as ShareWithName[]) : [];
    const isPaidByOther =
      entry.amount_pt === 0 &&
      (entry.my_share_pt || 0) > 0 &&
      entryShares.some((s) => (s.pt || 0) < 0);
    setAmount(fromEgpInput(isPaidByOther ? entry.my_share_pt : entry.amount_pt));
    setNote(entry.note || "");
    setMerchant(entry.merchant || entry.receipt?.merchant || "");
    setMerchantId(entry.merchant_id || "");
    setCategory(entry.category || "");
    setCategoryId(entry.category_id || "");
    const eKind = entry.kind || "free";
    const eAcc = entry.account || accounts[0]?.id || "";
    setKind(eKind);
    setGoalId(typeof entry.goal_id === "string" ? entry.goal_id : "");
    setAccount(eAcc);
    setToAccount(entry.to_account || accounts.find((a) => a.id !== eAcc && !a.archived)?.id || "");
    const firstShare = entryShares.length > 0 ? entryShares[0] : null;
    setPerson(firstShare ? firstShare.name || firstShare.person || "" : "");
    const canSplit = ["free", "fixed", "goal"].includes(eKind) && entryShares.length > 0;
    setSplitOn(canSplit);
    setPaidBy(isPaidByOther ? "other" : "me");
    setShares(
      canSplit
        ? entryShares.map((s) => ({
            person: s.name || s.person || "",
            amount: fromEgpInput(Math.abs(s.pt || 0)),
          }))
        : [],
    );
    setDate(entry.date || "");
    setTime(entry.time || "");
    const initialReceipt = receiptFromEntry(entry);
    setReceiptDraft(initialReceipt);
    setReceiptOpen(
      Boolean(
        entry.receipt?.lines?.length ||
          receiptHasContent(initialReceipt) ||
          focusField === "receipt",
      ),
    );
    setReceiptTouched(false);
    setSmsTextOpen(false);
    setConfirmDelete(false);
    setCatBusy(false);
    setSuggestBusy(false);
    setLiveSuggestion(null);
    setSuggestionDismissed(false);
    setReimburseCands([]);
  }, [entry, accounts, focusField]);

  useEffect(() => {
    if (!entry?.id) return;
    if (!["free", "fixed", "income", "from_person"].includes(entry.kind || "")) return;
    if (entry.reimbursed_by || entry.reimbursed_of) return;
    let active = true;
    api<ReimburseResponse>(`entries/${encodeURIComponent(entry.id)}/reimburse`)
      .then((res) => {
        if (active) setReimburseCands(res?.candidates || []);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [entry?.id, entry?.kind, entry?.reimbursed_by, entry?.reimbursed_of]);

  useEffect(() => {
    if (!entry?.id || !focusField) return;
    const timer = window.setTimeout(() => {
      if (focusField === "receipt") {
        setReceiptOpen(true);
        receiptRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        const lineInput = receiptRef.current?.querySelector<HTMLElement>(
          '[data-receipt-line-name="first"], input',
        );
        lineInput?.focus();
      } else {
        formRef.current?.querySelector<HTMLElement>(`[data-edit-field="${focusField}"]`)?.focus();
      }
    }, 60);
    return () => window.clearTimeout(timer);
  }, [entry?.id, focusField]);

  const receiptTotalPt = useMemo(() => computeReceiptTotalPt(receiptDraft), [receiptDraft]);
  const receiptHasPriced = useMemo(() => receiptHasPricedOrFees(receiptDraft), [receiptDraft]);

  if (!entry) return null;
  const activeEntry = entry;

  const canSpendMeta = ["free", "fixed", "goal", "refund"].includes(kind);
  const entrySuggestion =
    activeEntry.memory_suggestion && Object.keys(activeEntry.memory_suggestion).length
      ? (activeEntry.memory_suggestion as MemorySuggestion)
      : null;
  const activeSuggestion = suggestionDismissed ? null : liveSuggestion || entrySuggestion;

  const categoryNames = categories.map((c) =>
    typeof c === "string" ? c : String(c.name || c.value || c.id || ""),
  );

  async function suggestMemory() {
    setSuggestBusy(true);
    try {
      const res = await api<SuggestResponse>(
        `entries/${encodeURIComponent(activeEntry.id)}/suggest`,
        { method: "POST" },
      );
      const sug = res?.result?.suggestion || res?.suggestion || null;
      if (hasSuggestionAction(sug)) {
        setLiveSuggestion(sug);
        setSuggestionDismissed(false);
      } else {
        toast.message(t.rememberUi.suggestionNone);
      }
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setSuggestBusy(false);
    }
  }

  async function applySuggestion(rememberAsRule: boolean) {
    if (!activeSuggestion) return;
    setSuggestBusy(true);
    try {
      const res = await api<ApplySuggestionResponse>(
        `entries/${encodeURIComponent(activeEntry.id)}/apply-suggestion`,
        {
          method: "POST",
          body: { suggestion: activeSuggestion, remember_as_rule: Boolean(rememberAsRule) },
        },
      );
      const updated = res?.entry;
      if (updated) {
        emitEntrySaved(updated);
        setNote(updated.note || "");
        setMerchant(updated.merchant || "");
        setMerchantId(updated.merchant_id || "");
        setCategory(updated.category || "");
        setCategoryId(updated.category_id || "");
        if (updated.kind) setKind(updated.kind);
      }
      setLiveSuggestion(null);
      setSuggestionDismissed(true);
      const rLabel = res?.memory_rule?.label;
      const runId = res?.run_id;
      toast.success(rLabel ? t.rememberUi.appliedRemembered(rLabel) : t.rememberUi.applied, {
        duration: 4500,
        action: runId
          ? {
              label: t.undo,
              onClick: async () => {
                try {
                  await api(`runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
                  onSaved?.();
                } catch {
                  toast.error(t.chatUi.failed);
                }
              },
            }
          : undefined,
      });
      onSaved?.(updated);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setSuggestBusy(false);
    }
  }

  function handleReceiptChange(nextDraft: ReceiptDraft) {
    setReceiptDraft(nextDraft);
    setReceiptTouched(true);
  }

  async function suggestCategory() {
    setCatBusy(true);
    try {
      const res = await api<CategorizeResponse>(
        `entries/${encodeURIComponent(activeEntry.id)}/categorize`,
        {
          method: "POST",
          body: { note: note.trim(), merchant: merchant.trim(), kind },
        },
      );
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

  async function categorizeReceiptLines() {
    setCatBusy(true);
    try {
      const payload = buildReceiptPayload(
        receiptDraft,
        merchant,
        time,
        (activeEntry.receipt as ReceiptRecord | undefined) || null,
      );
      const res = await api<CategorizeResponse>(
        `entries/${encodeURIComponent(activeEntry.id)}/categorize`,
        {
          method: "POST",
          body: { note: note.trim(), merchant: merchant.trim(), kind, receipt: payload },
        },
      );
      if (Array.isArray(res?.lines)) {
        const byId = new Map(res.lines.map((ln) => [ln.id, ln]));
        handleReceiptChange({
          ...receiptDraft,
          lines: (receiptDraft.lines || []).map((ln) => {
            const hit = byId.get(ln.id);
            if (!hit?.category || ln.category?.trim()) return ln;
            return { ...ln, category: hit.category, category_id: hit.category_id || "" };
          }),
        });
      } else {
        toast.message(t.categorizeNone);
      }
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setCatBusy(false);
    }
  }

  async function linkReimburse(cand: Entry) {
    setBusy(true);
    try {
      const res = await api<ReimburseResponse>(
        `entries/${encodeURIComponent(activeEntry.id)}/reimburse`,
        {
          method: "POST",
          body: { other_id: cand.id },
        },
      );
      const runId = res?.undo?.run_id;
      toast.success(t.smsUi.reimburseLinked, {
        duration: 4500,
        action: runId
          ? {
              label: t.undo,
              onClick: async () => {
                try {
                  await api(`runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
                  onSaved?.();
                } catch {
                  toast.error(t.chatUi.failed);
                }
              },
            }
          : undefined,
      });
      onSaved?.();
      onClose?.();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function save(e?: { preventDefault?: () => void }) {
    e?.preventDefault?.();
    const lines = receiptDraft?.lines || [];
    if ((receiptTouched || activeEntry.receipt) && lines.some((l) => !(Number(l.qty) > 0))) {
      toast.error(t.chatUi.failed);
      return;
    }
    setBusy(true);
    try {
      const canSplit = ["free", "fixed", "goal"].includes(kind);
      const cleanShares = splitOn
        ? shares
            .filter((s) => s.person?.trim() && Number(s.amount) > 0)
            .map((s) => ({ person: s.person.trim(), amount: Number(s.amount) }))
        : [];
      const includeReceipt =
        canSpendMeta &&
        (Boolean(activeEntry.receipt) || receiptTouched || receiptHasContent(receiptDraft));
      const body = {
        amount: Number(amount) || 0,
        note: note.trim(),
        category: canSpendMeta ? category.trim() : "",
        ...(canSpendMeta && categoryId ? { category_id: categoryId } : {}),
        kind,
        account,
        date,
        ...(time ? { time } : {}),
        ...(canSpendMeta ? { merchant: merchant.trim() } : {}),
        ...(kind === "goal" ? { goal_id: goalId } : {}),
        ...(kind === "transfer" ? { to_account: toAccount } : {}),
        ...(kind === "to_person" || kind === "from_person" ? { person: person.trim() } : {}),
        ...(canSplit ? { shares: cleanShares, paid_by: splitOn ? paidBy : "me" } : {}),
        ...(includeReceipt
          ? {
              receipt: buildReceiptPayload(
                receiptDraft,
                merchant,
                time,
                (activeEntry.receipt as ReceiptRecord | undefined) || null,
              ),
            }
          : {}),
      };
      const res = await api<SaveEntryResponse>(`entries/${encodeURIComponent(activeEntry.id)}`, {
        method: "PATCH",
        body,
      });
      if (res?.entry) emitEntrySaved(res.entry);
      if (res?.memory_saved?.summary) toast.success(res.memory_saved.summary);
      const mismatchPt = Number(res?.mismatch_pt) || 0;
      const showMismatch =
        mismatchPt > 0 || (activeEntry.source === "screenshot" && Boolean(res?.mismatch_pt));
      if (showMismatch) {
        const recTotal = res.receipt_total_pt ?? receiptTotalPt;
        const entryPt = res.entry?.amount_pt ?? Math.round((Number(amount) || 0) * 100);
        toast.warning(
          activeEntry.source === "sms"
            ? t.receiptUi.bankMismatch(egp(recTotal), egp(entryPt))
            : t.receiptUi.mismatchWarning(egp(receiptDraft?.statedTotalPt ?? entryPt)),
        );
      }
      onSaved?.(res?.entry);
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
    const removedEntry = activeEntry;
    try {
      await api(`entries/${encodeURIComponent(removedEntry.id)}`, { method: "DELETE" });
      emitEntryRemoved(removedEntry.id);
      toast.success(t.deleted || t.saved, {
        duration: 4500,
        action: {
          label: t.undo,
          onClick: async () => {
            try {
              await api(`entries/${encodeURIComponent(removedEntry.id)}/restore`, {
                method: "POST",
              });
              emitEntrySaved(removedEntry);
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

  const lineCount = (receiptDraft?.lines || []).filter(
    (l) => l.name?.trim() || l.unitInput !== "",
  ).length;
  const traceId = typeof activeEntry.trace === "string" ? activeEntry.trace : "";
  const enrichTraceId =
    typeof activeEntry.enrich_trace === "string" ? activeEntry.enrich_trace : "";

  return (
    <Sheet
      variant="drawer"
      size="lg"
      open={Boolean(activeEntry)}
      onClose={onClose}
      title={t.edit}
      subtitle={activeEntry.logged ? entrySavedAt(activeEntry, t.savedAt) : entryWhen(activeEntry)}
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
          <Badge tone="neutral">{t.kinds[kind] || kind}</Badge>
          {activeEntry.source === "sms" && <Badge tone="brand">{t.bankSmsBadge}</Badge>}
          {Boolean(activeEntry.sms_matched) && <Badge tone="positive">{t.matchedBadge}</Badge>}
          {Boolean(activeEntry.reimbursed_by || activeEntry.reimbursed_of) && (
            <Badge tone="positive">{t.reimbursedBadge}</Badge>
          )}
          {Boolean(activeEntry.estimated) && <Badge tone="warning">{t.estimated}</Badge>}
          {Boolean(activeEntry.import_id) && (
            <Badge tone="neutral">{t.importUi.imported_badge}</Badge>
          )}
          {isSuperAdmin && (traceId || enrichTraceId) && (
            <div className="flex items-center gap-2.5 ms-auto text-xs">
              {traceId && (
                <button
                  type="button"
                  onClick={() => {
                    onClose?.();
                    openTrace(traceId);
                  }}
                  className="text-brand hover:underline"
                >
                  {t.rememberUi.traceCapture}{" "}
                  <span className="inline-block rtl:rotate-180" aria-hidden="true">
                    ↗
                  </span>
                </button>
              )}
              {enrichTraceId && enrichTraceId !== traceId && (
                <button
                  type="button"
                  onClick={() => {
                    onClose?.();
                    openTrace(enrichTraceId);
                  }}
                  className="text-brand hover:underline"
                >
                  {t.rememberUi.traceEnrich}{" "}
                  <span className="inline-block rtl:rotate-180" aria-hidden="true">
                    ↗
                  </span>
                </button>
              )}
            </div>
          )}
        </div>

        <EditEntryFields
          entry={activeEntry}
          amount={amount}
          setAmount={setAmount}
          kind={kind}
          setKind={setKind}
          note={note}
          setNote={setNote}
          merchant={merchant}
          setMerchant={setMerchant}
          merchantId={merchantId}
          setMerchantId={setMerchantId}
          category={category}
          setCategory={setCategory}
          categoryId={categoryId}
          setCategoryId={setCategoryId}
          merchants={merchants}
          categories={categories}
          catBusy={catBusy}
          onSuggestCategory={suggestCategory}
          suggestBusy={suggestBusy}
          onSuggestMemory={suggestMemory}
          suggestion={activeSuggestion}
          onAcceptSuggestion={applySuggestion}
          onDismissSuggestion={() => {
            setLiveSuggestion(null);
            setSuggestionDismissed(true);
          }}
          onRuleSaved={() => onSaved?.()}
          goalId={goalId}
          setGoalId={setGoalId}
          goals={goals}
          account={account}
          setAccount={setAccount}
          accounts={accounts}
          toAccount={toAccount}
          setToAccount={setToAccount}
          person={person}
          setPerson={setPerson}
          people={people}
          date={date}
          setDate={setDate}
          time={time}
          setTime={setTime}
          canSpendMeta={canSpendMeta}
        />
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
            friends={friends}
            datalistId="falousi-edit-people-suggestions"
            t={t}
          />
        )}

        <EditEntryExtras
          entry={activeEntry}
          canSpendMeta={canSpendMeta}
          categories={categoryNames}
          receiptRef={receiptRef}
          receiptOpen={receiptOpen}
          setReceiptOpen={setReceiptOpen}
          lineCount={lineCount}
          receiptHasPriced={receiptHasPriced}
          receiptTotalPt={receiptTotalPt}
          receiptDraft={receiptDraft}
          amount={amount}
          entryCategory={category}
          catBusy={catBusy}
          onCategorizeLines={categorizeReceiptLines}
          onReceiptChange={handleReceiptChange}
          onAmountChange={setAmount}
          ReceiptEditor={ReceiptEditor}
          reimburseCands={reimburseCands}
          busy={busy}
          onLinkReimburse={linkReimburse}
          smsTextOpen={smsTextOpen}
          setSmsTextOpen={setSmsTextOpen}
        />
      </form>
    </Sheet>
  );
}
