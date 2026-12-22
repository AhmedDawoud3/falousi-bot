import { type FormEvent, type ReactNode, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { api } from "@/api/api";
import { catPathLabel, useLanguage } from "@/i18n";
import type { CategoryNode, Language, Merchant } from "@/types/domain";
import { IconClose, IconPlus, IconTrash } from "@/ui/Icons";
import { egp } from "@/ui/money";
import { Badge, Button, Field, Input, Select, Sheet } from "@/ui/ui";
import { merchantName } from "./merchantLabel";

export interface MerchantAmountRule {
  pt?: number;
  amount_pt?: number;
  category?: string;
  note?: string;
  [key: string]: unknown;
}

export interface MerchantRecord extends Merchant {
  key?: string;
  store_type?: string;
  rule_mode?: string;
  default_kind?: string;
  default_note?: string;
  amount_rules?: MerchantAmountRule[];
  memory_count?: number;
  last_date?: string;
}

interface MerchantForm {
  name_en: string;
  name_ar: string;
  store_type: string;
  rule_mode: string;
  category: string;
  default_kind: string;
  default_note: string;
  aliases: string[];
}

interface CategoryOption {
  value: string;
  label: string;
}

const RULE_MODES = ["auto", "fixed", "mixed", "variable"];
const DEFAULT_KINDS = ["free", "fixed", "goal", "refund"];
const makeForm = (m?: MerchantRecord | null): MerchantForm => ({
  name_en: m?.name_en || "",
  name_ar: m?.name_ar || "",
  store_type: m?.store_type || "",
  rule_mode: m?.rule_mode || "auto",
  category: m?.category || "",
  default_kind: m?.default_kind || "",
  default_note: m?.default_note || "",
  aliases: Array.isArray(m?.aliases) ? m.aliases.filter(Boolean) : [],
});

function categoryOptionsFor(
  categories: CategoryNode[] | undefined,
  current: string,
  lang: Language,
): CategoryOption[] {
  const seen = new Set<string>();
  const out: CategoryOption[] = [];
  for (const cat of categories || []) {
    const value = String(cat.canonical || cat.name_en || cat.name_ar || cat.id || "");
    if (!value || seen.has(value)) continue;
    seen.add(value);
    out.push({ value, label: catPathLabel(cat, lang) });
  }
  if (current && !seen.has(current)) out.unshift({ value: current, label: current });
  return out;
}

function Chip({
  label,
  busy,
  onRemove,
  ariaLabel,
}: {
  label: ReactNode;
  busy?: boolean;
  onRemove: () => void;
  ariaLabel: string;
}) {
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border border-border bg-raised text-xs text-ink">
      {label}
      <button
        type="button"
        disabled={busy}
        aria-label={ariaLabel}
        onClick={onRemove}
        className="text-faint hover:text-negative cursor-pointer"
      >
        <IconClose className="w-3 h-3" />
      </button>
    </span>
  );
}

export interface MerchantEditSheetProps {
  merchant?: MerchantRecord | null;
  categories?: CategoryNode[];
  onClose?: () => void;
  onDone?: (res?: unknown) => void;
  onNotifyUndo?: (msg: string, runId?: string) => void;
}

export function MerchantEditSheet({
  merchant,
  categories,
  onClose,
  onDone,
  onNotifyUndo,
}: MerchantEditSheetProps) {
  const { lang, t } = useLanguage();
  const [form, setForm] = useState<MerchantForm>(() => makeForm(merchant));
  const [aliasDraft, setAliasDraft] = useState("");
  const [amountRules, setAmountRules] = useState<MerchantAmountRule[]>(
    merchant?.amount_rules || [],
  );
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [clearRefs, setClearRefs] = useState(false);
  const [busy, setBusy] = useState(false);
  const id = merchant?.id || merchant?.key || "";
  const ui = t.merchantsUi;

  useEffect(() => {
    setForm(makeForm(merchant));
    setAmountRules(Array.isArray(merchant?.amount_rules) ? merchant.amount_rules : []);
    setAliasDraft("");
    setConfirmDelete(false);
    setClearRefs(false);
  }, [merchant]);

  const catOptions = useMemo(
    () => categoryOptionsFor(categories, form.category, lang),
    [categories, form.category, lang],
  );
  const setField =
    (k: Exclude<keyof MerchantForm, "aliases">) => (e: { target: { value: string } }) =>
      setForm((p) => ({ ...p, [k]: e.target.value }));

  async function runBusy(fn: () => Promise<void>) {
    if (!id) return;
    setBusy(true);
    try {
      await fn();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  function addAlias() {
    const val = aliasDraft.trim();
    if (val && !form.aliases.some((a) => a.toLowerCase() === val.toLowerCase())) {
      setForm((p) => ({ ...p, aliases: [...p.aliases, val] }));
    }
    setAliasDraft("");
  }

  const removeRule = (idx: number) =>
    runBusy(async () => {
      const url = `merchants/${encodeURIComponent(id)}/amount-rules/${idx}`;
      const res = await api<{ merchant?: { amount_rules?: MerchantAmountRule[] } }>(url, {
        method: "DELETE",
      });
      setAmountRules((prev) => res?.merchant?.amount_rules ?? prev.filter((_, i) => i !== idx));
      toast.success(ui.ruleDeleted);
    });

  const handleSave = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    return runBusy(async () => {
      const [en, ar] = [form.name_en.trim(), form.name_ar.trim()];
      const body = {
        ...form,
        name: merchant?.name || en || ar,
        name_en: en,
        name_ar: ar,
        store_type: form.store_type.trim(),
        default_note: form.default_note.trim(),
      };
      const res = await api<{ undo?: { run_id?: string } }>(`merchants/${encodeURIComponent(id)}`, {
        method: "PATCH",
        body,
      });
      onNotifyUndo?.(t.saved, res?.undo?.run_id);
      onDone?.(res);
      onClose?.();
    });
  };

  const handleDelete = () =>
    runBusy(async () => {
      const qs = clearRefs ? "?clear_refs=1" : "";
      const res = await api<{ undo?: { run_id?: string } }>(
        `merchants/${encodeURIComponent(id)}${qs}`,
        { method: "DELETE" },
      );
      onNotifyUndo?.(ui.deleted, res?.undo?.run_id);
      onDone?.(res);
      onClose?.();
    });

  const title = merchant ? merchantName(merchant, lang) || ui.editTitle : "";
  const selectRows: Array<{
    key: "rule_mode" | "category" | "default_kind";
    label: string;
    items: Array<string | CategoryOption>;
    fmt: (v: string | CategoryOption) => string;
    hasNone: boolean;
  }> = [
    {
      key: "rule_mode",
      label: ui.ruleMode,
      items: RULE_MODES,
      fmt: (v) => (typeof v === "string" ? t.merchantRulesUi.modes[v] || v : v.label),
      hasNone: false,
    },
    {
      key: "category",
      label: ui.defaultCategory,
      items: catOptions,
      fmt: (v) => (typeof v === "string" ? v : v.label),
      hasNone: true,
    },
    {
      key: "default_kind",
      label: ui.defaultKind,
      items: DEFAULT_KINDS,
      fmt: (v) => (typeof v === "string" ? t.kinds[v] || v : v.label),
      hasNone: true,
    },
  ];

  return (
    <Sheet open={Boolean(merchant)} onClose={onClose} title={title} size="md" variant="drawer">
      {merchant && (
        <form onSubmit={handleSave} className="space-y-4">
          {(merchant.memory_count || 0) > 0 && (
            <Badge tone="neutral">{ui.memoryCount(merchant.memory_count)}</Badge>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={ui.nameEn}>
              <Input compact dir="ltr" value={form.name_en} onChange={setField("name_en")} />
            </Field>
            <Field label={ui.nameAr}>
              <Input compact dir="rtl" value={form.name_ar} onChange={setField("name_ar")} />
            </Field>
            <Field label={ui.storeType}>
              <Input
                compact
                value={form.store_type}
                onChange={setField("store_type")}
                placeholder={ui.storeTypePlaceholder}
              />
            </Field>
            {selectRows.map(({ key, label, items, fmt, hasNone }) => (
              <Field key={key} label={label}>
                <Select compact value={form[key]} onChange={setField(key)}>
                  {hasNone && <option value="">{ui.noneOption}</option>}
                  {items.map((it) => {
                    const val = typeof it === "string" ? it : it.value;
                    return (
                      <option key={val} value={val}>
                        {fmt(it)}
                      </option>
                    );
                  })}
                </Select>
              </Field>
            ))}
          </div>
          <Field label={ui.defaultNote}>
            <Input compact value={form.default_note} onChange={setField("default_note")} />
          </Field>
          <Field label={ui.aliases}>
            <div className="flex items-center gap-2">
              <Input
                compact
                value={aliasDraft}
                onChange={(e) => setAliasDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    addAlias();
                  }
                }}
                placeholder={ui.aliasPlaceholder}
              />
              <Button size="sm" variant="secondary" onClick={addAlias}>
                <IconPlus className="w-3.5 h-3.5" />
                <span>{ui.addAlias}</span>
              </Button>
            </div>
            <div className="flex flex-wrap gap-1.5 pt-1">
              {form.aliases.map((alias, idx) => (
                <Chip
                  key={`${alias}-${idx}`}
                  label={<bdi>{alias}</bdi>}
                  ariaLabel={t.delete}
                  onRemove={() =>
                    setForm((p) => ({ ...p, aliases: p.aliases.filter((_, i) => i !== idx) }))
                  }
                />
              ))}
            </div>
          </Field>
          {amountRules.length > 0 && (
            <Field label={ui.amountRules}>
              <div className="flex flex-wrap gap-1.5">
                {amountRules.map((r, idx) => (
                  <Chip
                    key={`${r.pt ?? r.amount_pt ?? idx}-${idx}`}
                    busy={busy}
                    ariaLabel={t.delete}
                    onRemove={() => removeRule(idx)}
                    label={
                      <>
                        <span className="num font-medium" dir="ltr">
                          {egp(r.pt ?? r.amount_pt ?? 0)} {t.egp}
                        </span>
                        <span className="text-faint inline-block rtl:rotate-180" aria-hidden="true">
                          →
                        </span>
                        <bdi>{r.category || r.note || "—"}</bdi>
                      </>
                    }
                  />
                ))}
              </div>
            </Field>
          )}
          <div className="pt-3 border-t border-rule flex flex-wrap items-center justify-between gap-2">
            {confirmDelete ? (
              <div className="rounded-control border border-negative/40 bg-negative-soft/40 p-2.5 space-y-2">
                <div className="text-xs font-medium text-ink">{ui.deleteConfirm}</div>
                <label className="inline-flex items-center gap-2 text-xs text-muted cursor-pointer">
                  <input
                    type="checkbox"
                    checked={clearRefs}
                    onChange={(e) => setClearRefs(e.target.checked)}
                    className="accent-brand"
                  />
                  <span>{ui.clearRefsLabel}</span>
                </label>
                <div className="flex items-center gap-2">
                  <Button size="xs" variant="danger" disabled={busy} onClick={handleDelete}>
                    {t.confirmDelete}
                  </Button>
                  <Button size="xs" variant="ghost" onClick={() => setConfirmDelete(false)}>
                    {t.cancel}
                  </Button>
                </div>
              </div>
            ) : (
              <Button size="sm" variant="danger" onClick={() => setConfirmDelete(true)}>
                <IconTrash className="w-3.5 h-3.5" />
                <span>{ui.deleteMerchant}</span>
              </Button>
            )}
            <div className="flex items-center gap-2 ms-auto">
              <Button size="sm" variant="ghost" onClick={onClose}>
                {t.cancel}
              </Button>
              <Button type="submit" size="sm" variant="primary" disabled={busy}>
                {t.save}
              </Button>
            </div>
          </div>
        </form>
      )}
    </Sheet>
  );
}
