import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { api, onDataChanged } from "@/api/api";
import { catPathLabel, useLanguage } from "@/i18n";
import type { Account, CategoryNode, Dict, Language, Merchant } from "@/types/domain";
import { IconPlus, IconTrash } from "@/ui/Icons";
import { egp, fromEgpInput } from "@/ui/money";
import {
  Badge,
  Button,
  EmptyState,
  Field,
  Input,
  MoneyValue,
  Panel,
  PanelHeader,
  Select,
  Sheet,
} from "@/ui/ui";
import { merchantName } from "./merchantLabel";

export interface MemoryRuleItem {
  id: string;
  label?: string;
  enabled?: boolean;
  priority?: number;
  origin?: string;
  hits?: number;
  last_hit?: string;
  merchant_id?: string;
  raw_payee_pattern?: string;
  keyword?: string;
  account_id?: string;
  time_window?: string;
  day_type?: string;
  min_amount_pt?: number | string | null;
  max_amount_pt?: number | string | null;
  set_note?: string;
  set_merchant_id?: string;
  set_merchant_name?: string;
  set_category_id?: string;
  set_category_name?: string;
  set_kind?: string;
  [key: string]: unknown;
}

interface MemoryRuleDraft {
  label: string;
  enabled: boolean;
  priority: string;
  merchant_id: string;
  raw_payee_pattern: string;
  keyword: string;
  account_id: string;
  time_window: string;
  day_type: string;
  min_egp: string;
  max_egp: string;
  set_note: string;
  set_merchant_id: string;
  set_category_id: string;
  set_kind: string;
}

interface MemoryRulePayload {
  label: string;
  enabled: boolean;
  priority: number;
  merchant_id: string;
  raw_payee_pattern: string;
  keyword: string;
  account_id: string;
  time_window: string;
  day_type: string;
  min_amount_pt: number | null;
  max_amount_pt: number | null;
  set_note: string;
  set_merchant_id: string;
  set_merchant_name: string;
  set_category_id: string;
  set_category_name: string;
  set_kind: string;
}

interface MemoryTestMatch {
  id: string;
  note?: string;
  merchant?: string;
  date?: string;
  amount_pt?: number;
}

interface MemoryTestResult {
  count: number;
  matches?: MemoryTestMatch[];
}

type ChipPair = [string, string];
type DraftStringKey = Exclude<keyof MemoryRuleDraft, "enabled">;
type FormFieldSpec = [
  DraftStringKey,
  string,
  "select" | "text" | "num",
  string?,
  Array<[string, string]>?,
];

const TIME_WINDOWS = ["morning", "afternoon", "evening", "night"] as const;
const DAY_TYPES = ["weekday", "weekend"] as const;
const KINDS = ["free", "fixed", "goal", "to_person", "from_person"] as const;
const ORIGIN_TONE: Record<string, "brand" | "neutral" | "warning"> = {
  owner: "brand",
  migrated: "neutral",
  agent: "warning",
};
const COND_STR = [
  "merchant_id",
  "raw_payee_pattern",
  "keyword",
  "account_id",
  "time_window",
  "day_type",
] as const;
const ACT_KEYS = ["set_note", "set_merchant_id", "set_category_id", "set_kind"] as const;

const idOf = (x?: { id?: string; key?: unknown } | null) => String(x?.id || x?.key || "");
const toPt = (raw: string | number | null | undefined): number | null => {
  const s = String(raw ?? "").trim();
  const n = s ? Number(s) : Number.NaN;
  return Number.isFinite(n) && n >= 0 ? Math.round(n * 100) : null;
};

function makeDraft(r: MemoryRuleItem | null = null): MemoryRuleDraft {
  return {
    label: String(r?.label || ""),
    enabled: r?.enabled !== false,
    priority: String(r?.priority ?? 0),
    merchant_id: String(r?.merchant_id || ""),
    raw_payee_pattern: String(r?.raw_payee_pattern || ""),
    keyword: String(r?.keyword || ""),
    account_id: String(r?.account_id || ""),
    time_window: String(r?.time_window || ""),
    day_type: String(r?.day_type || ""),
    min_egp: fromEgpInput(r?.min_amount_pt ?? 0),
    max_egp: fromEgpInput(r?.max_amount_pt ?? 0),
    set_note: String(r?.set_note || ""),
    set_merchant_id: String(r?.set_merchant_id || ""),
    set_category_id: String(r?.set_category_id || ""),
    set_kind: String(r?.set_kind || ""),
  };
}

function buildPayload(
  d: MemoryRuleDraft,
  mMap: Map<string, Merchant>,
  cMap: Map<string, CategoryNode>,
  lang: Language,
): MemoryRulePayload {
  const setM = mMap.get(d.set_merchant_id);
  const setC = cMap.get(d.set_category_id);
  return {
    label: d.label.trim(),
    enabled: Boolean(d.enabled),
    priority: Number(d.priority) || 0,
    merchant_id: d.merchant_id.trim(),
    raw_payee_pattern: d.raw_payee_pattern.trim(),
    keyword: d.keyword.trim(),
    account_id: d.account_id.trim(),
    time_window: d.time_window.trim(),
    day_type: d.day_type.trim(),
    min_amount_pt: toPt(d.min_egp),
    max_amount_pt: toPt(d.max_egp),
    set_note: d.set_note.trim(),
    set_merchant_id: d.set_merchant_id,
    set_merchant_name: setM ? merchantName(setM, lang) : "",
    set_category_id: d.set_category_id,
    set_category_name: setC ? catPathLabel(setC, lang) : "",
    set_kind: d.set_kind,
  };
}

function validatePayload(p: MemoryRulePayload, ui: Dict, needAct = true): string {
  if (p.min_amount_pt !== null && p.max_amount_pt !== null && p.min_amount_pt > p.max_amount_pt) {
    return ui.badRange;
  }
  const hasC = COND_STR.some((k) => p[k]) || p.min_amount_pt !== null || p.max_amount_pt !== null;
  if (!hasC) return ui.needCondition;
  return needAct && !ACT_KEYS.some((k) => p[k]) ? ui.needAction : "";
}

function formatAmt(
  lo: number | string | null | undefined,
  hi: number | string | null | undefined,
  ui: Dict,
): string {
  const hasLo = lo != null && lo !== "";
  const hasHi = hi != null && hi !== "";
  if (!hasLo && !hasHi) return "";
  if (hasLo && hasHi) {
    return Number(lo) === Number(hi)
      ? ui.amountExactTol(egp(lo))
      : ui.amountRange(egp(lo), egp(hi));
  }
  return hasLo ? ui.amountMin(egp(lo)) : ui.amountMax(egp(hi ?? 0));
}

function buildChips(
  r: MemoryRuleItem,
  mMap: Map<string, Merchant>,
  cMap: Map<string, CategoryNode>,
  aMap: Map<string, Account>,
  ui: Dict,
  lang: Language,
  t: Dict,
): { conds: ChipPair[]; acts: ChipPair[] } {
  const ch = ui.chips;
  const mL = (id?: string, fb?: string) => {
    const found = id ? mMap.get(id) : undefined;
    return found ? merchantName(found, lang) : fb || id || "";
  };
  const cL = (id?: string, fb?: string) => {
    const found = id ? cMap.get(id) : undefined;
    return found ? catPathLabel(found, lang) : fb || id || "";
  };
  const amt = formatAmt(r.min_amount_pt, r.max_amount_pt, ui);
  const rawConds: Array<ChipPair | false | "" | undefined> = [
    r.merchant_id ? [ch.merchant, mL(r.merchant_id)] : false,
    r.raw_payee_pattern ? [ch.raw_payee, r.raw_payee_pattern] : false,
    r.keyword ? [ch.keyword, r.keyword] : false,
    amt ? [ch.amount, amt] : false,
    r.time_window ? [ch.time_window, ui.timeWindows[r.time_window] || r.time_window] : false,
    r.day_type ? [ch.day_type, ui.dayTypes[r.day_type] || r.day_type] : false,
    r.account_id ? [ch.account, aMap.get(r.account_id)?.name || r.account_id] : false,
  ];
  const rawActs: Array<ChipPair | false | "" | undefined> = [
    r.set_note ? [ch.note, r.set_note] : false,
    r.set_merchant_id || r.set_merchant_name
      ? [ch.merchant, mL(r.set_merchant_id, r.set_merchant_name)]
      : false,
    r.set_category_id || r.set_category_name
      ? [ch.category, cL(r.set_category_id, r.set_category_name)]
      : false,
    r.set_kind ? [ch.kind, t.kinds[r.set_kind] || r.set_kind] : false,
  ];
  return {
    conds: rawConds.filter((x): x is ChipPair => Boolean(x)),
    acts: rawActs.filter((x): x is ChipPair => Boolean(x)),
  };
}

function TestResults({ res, ui }: { res: MemoryTestResult | null | undefined; ui: Dict }) {
  if (!res) return null;
  return (
    <div className="mt-2 pt-2 border-t border-rule text-xs space-y-1">
      <div className="font-medium text-brand">
        {res.count > 0 ? ui.testMatches(res.count) : ui.testNone}
      </div>
      {(res.matches || []).slice(0, 5).map((m) => (
        <div key={m.id} className="flex items-center justify-between gap-2 text-muted">
          <span className="truncate">
            <bdi>{m.note || m.merchant || m.id}</bdi>
          </span>
          <span className="flex items-center gap-2 shrink-0 num">
            {m.date && (
              <span className="text-faint" dir="ltr">
                {m.date}
              </span>
            )}
            <MoneyValue pt={m.amount_pt || 0} className="text-ink font-medium" />
          </span>
        </div>
      ))}
    </div>
  );
}

function FormField({
  spec: [key, label, type, ph, opts],
  value,
  onChange,
}: {
  spec: FormFieldSpec;
  value: string;
  onChange: (e: { target: { value: string; name?: string } }) => void;
}) {
  const numProps =
    type === "num" ? { type: "number", step: "0.01", min: "0", className: "num" } : {};
  return (
    <Field label={label} className={key === "set_note" ? "sm:col-span-2" : ""}>
      {type === "select" ? (
        <Select compact value={value} onChange={onChange}>
          <option value="">{ph}</option>
          {(opts || []).map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </Select>
      ) : (
        <Input compact value={value} onChange={onChange} placeholder={ph} {...numProps} />
      )}
    </Field>
  );
}

function RuleRow({
  rule,
  chips,
  ui,
  busy,
  testRes,
  testing,
  onTest,
  onToggle,
  onEdit,
  onDelete,
}: {
  rule: MemoryRuleItem;
  chips: { conds: ChipPair[]; acts: ChipPair[] };
  ui: Dict;
  busy: boolean;
  testRes?: MemoryTestResult | null;
  testing: boolean;
  onTest: () => void;
  onToggle: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const origin = rule.origin || "owner";
  const chip = ([k, v]: ChipPair, i: number, cls: string) => (
    <span
      key={`${k}-${i}`}
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-xs ${cls}`}
    >
      <span className="text-faint">{k}:</span>
      <span className="font-medium">
        <bdi>{v}</bdi>
      </span>
    </span>
  );
  return (
    <div className="py-3 space-y-1.5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className={`text-sm font-semibold ${rule.enabled ? "text-ink" : "text-muted"}`}>
              <bdi>{rule.label || chips.conds[0]?.[1] || rule.id}</bdi>
            </span>
            <Badge tone={ORIGIN_TONE[origin] || "neutral"}>{ui.origins[origin] || origin}</Badge>
            <span className="text-xs text-faint num">
              {rule.priority ? `p=${rule.priority} · ` : ""}
              {rule.hits || 0} {ui.hits}
            </span>
            {rule.last_hit && (
              <span className="text-xs text-faint num" dir="ltr">
                · {rule.last_hit.slice(0, 10)}
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {chips.conds.map((c, i) => chip(c, i, "border-border bg-raised text-ink"))}
            <span
              className="text-faint text-xs px-0.5 inline-block rtl:rotate-180"
              aria-hidden="true"
            >
              →
            </span>
            {chips.acts.map((a, i) => chip(a, i, "border-brand/35 bg-brand-soft/40 text-ink"))}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
          <Button size="xs" variant="ghost" disabled={busy || testing} onClick={onTest}>
            {testing ? ui.testing : ui.testBtn}
          </Button>
          <Button
            size="xs"
            variant={rule.enabled ? "secondary" : "ghost"}
            disabled={busy}
            onClick={onToggle}
          >
            {rule.enabled ? ui.enabled : ui.disabled}
          </Button>
          <Button size="xs" variant="secondary" disabled={busy} onClick={onEdit}>
            {ui.edit}
          </Button>
          <Button
            size="xs"
            variant="ghost"
            disabled={busy}
            onClick={onDelete}
            aria-label={ui.delete}
          >
            <IconTrash className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>
      <TestResults res={testRes} ui={ui} />
    </div>
  );
}

function MemoryRuleSheet({
  open,
  editingId,
  draft,
  setDraft,
  lists,
  busy,
  error,
  testRes,
  onTest,
  onClose,
  onSave,
}: {
  open: boolean;
  editingId: string;
  draft: MemoryRuleDraft;
  setDraft: (fn: MemoryRuleDraft | ((prev: MemoryRuleDraft) => MemoryRuleDraft)) => void;
  lists: {
    m: Array<[string, string]>;
    c: Array<[string, string]>;
    a: Array<[string, string]>;
  };
  busy: boolean;
  error: string;
  testRes: MemoryTestResult | null;
  onTest: () => void;
  onClose: () => void;
  onSave: (e: FormEvent<HTMLFormElement>) => void;
}) {
  const { t } = useLanguage();
  const ui = t.memoryRulesUi;
  const set = (k: DraftStringKey) => (e: { target: { value: string } }) =>
    setDraft((p) => ({ ...p, [k]: e.target.value }));
  const wOpts: Array<[string, string]> = TIME_WINDOWS.map((w) => [w, ui.timeWindows[w]]);
  if (draft.time_window && !(TIME_WINDOWS as ReadonlyArray<string>).includes(draft.time_window)) {
    wOpts.push([draft.time_window, draft.time_window]);
  }
  const condSpec: FormFieldSpec[] = [
    ["merchant_id", ui.merchantCond, "select", ui.anyOption, lists.m],
    ["raw_payee_pattern", ui.rawPayee, "text", ui.rawPayeePlaceholder],
    ["keyword", ui.keyword, "text", ui.keywordPlaceholder],
    ["account_id", ui.account, "select", ui.anyOption, lists.a],
    ["min_egp", ui.minAmount, "num"],
    ["max_egp", ui.maxAmount, "num"],
    ["time_window", ui.timeWindow, "select", ui.anyOption, wOpts],
    ["day_type", ui.dayType, "select", ui.anyOption, DAY_TYPES.map((d) => [d, ui.dayTypes[d]])],
  ];
  const actSpec: FormFieldSpec[] = [
    ["set_note", ui.setNote, "text", ui.setNotePlaceholder],
    ["set_merchant_id", ui.setMerchant, "select", ui.noAction, lists.m],
    ["set_category_id", ui.setCategory, "select", ui.noAction, lists.c],
    ["set_kind", ui.setKind, "select", ui.noAction, KINDS.map((k) => [k, t.kinds[k] || k])],
  ];
  const footer = (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <Button size="sm" variant="secondary" disabled={busy} onClick={onTest}>
        {ui.testBtn}
      </Button>
      <div className="flex items-center gap-2 ms-auto">
        <Button size="sm" variant="ghost" onClick={onClose}>
          {t.cancel}
        </Button>
        <Button type="submit" form="mem-rule-form" size="sm" variant="primary" disabled={busy}>
          {ui.saveRule}
        </Button>
      </div>
    </div>
  );
  const sections: Array<[string, FormFieldSpec[]]> = [
    [ui.conditionsTitle, condSpec],
    [ui.actionsTitle, actSpec],
  ];
  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={editingId ? ui.editTitle : ui.addRule}
      variant="drawer"
      size="md"
      footer={footer}
    >
      <form id="mem-rule-form" onSubmit={onSave} className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
          <Field label={ui.label} className="sm:col-span-2">
            <Input
              compact
              value={draft.label}
              onChange={set("label")}
              placeholder={ui.labelPlaceholder}
            />
          </Field>
          <Field label={ui.priority}>
            <Input
              compact
              type="number"
              value={draft.priority}
              onChange={set("priority")}
              className="num"
            />
          </Field>
        </div>
        <label className="inline-flex items-center gap-2 text-xs text-muted cursor-pointer">
          <input
            type="checkbox"
            checked={draft.enabled}
            onChange={(e) => setDraft((p) => ({ ...p, enabled: e.target.checked }))}
            className="accent-brand"
          />
          <span>{ui.enabled}</span>
        </label>
        {sections.map(([title, specs]) => (
          <div
            key={title}
            className="pt-2 border-t border-rule grid grid-cols-1 sm:grid-cols-2 gap-3"
          >
            <div className="sm:col-span-2 text-xs font-semibold text-ink">{title}</div>
            {specs.map((spec) => (
              <FormField key={spec[0]} spec={spec} value={draft[spec[0]]} onChange={set(spec[0])} />
            ))}
          </div>
        ))}
        {error && <p className="text-xs text-negative font-medium">{error}</p>}
        <TestResults res={testRes} ui={ui} />
      </form>
    </Sheet>
  );
}

export interface MemoryRulesPanelProps {
  categories?: CategoryNode[];
  merchants?: Merchant[];
  accounts?: Account[];
  memories?: MemoryRuleItem[] | null;
  onChanged?: () => void | Promise<void>;
  editRule?: MemoryRuleItem | null;
  onEditRuleCleared?: () => void;
}

export function MemoryRulesPanel({
  categories = [],
  merchants = [],
  accounts = [],
  memories: propMemories = null,
  onChanged,
  editRule = null,
  onEditRuleCleared,
}: MemoryRulesPanelProps) {
  const { lang, t } = useLanguage();
  const ui = t.memoryRulesUi;
  const [memories, setMemories] = useState<MemoryRuleItem[]>(propMemories || []);
  const [loading, setLoading] = useState(propMemories === null);
  const [busy, setBusy] = useState(false);
  const [sheet, setSheet] = useState<{
    open: boolean;
    id: string;
    draft: MemoryRuleDraft;
    err: string;
    test: MemoryTestResult | null;
  }>({
    open: false,
    id: "",
    draft: makeDraft(),
    err: "",
    test: null,
  });
  const [rowTests, setRowTests] = useState<Record<string, MemoryTestResult>>({});
  const [testingId, setTestingId] = useState("");
  const mMap = useMemo(() => new Map(merchants.map((m) => [idOf(m), m])), [merchants]);
  const cMap = useMemo(() => new Map(categories.map((c) => [idOf(c), c])), [categories]);
  const aMap = useMemo(() => new Map(accounts.map((a) => [idOf(a), a])), [accounts]);
  const lists = useMemo(
    () => ({
      m: merchants.map((m): [string, string] => [idOf(m), merchantName(m, lang)]),
      c: categories.map((c): [string, string] => [idOf(c), catPathLabel(c, lang)]),
      a: accounts.map((a): [string, string] => [idOf(a), a.name || idOf(a)]),
    }),
    [merchants, categories, accounts, lang],
  );

  const load = useCallback(async () => {
    try {
      const res = await api<{ memories?: MemoryRuleItem[] }>("memories");
      setMemories(res?.memories || []);
    } catch {
      toast.error(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [t.loadFailed]);

  useEffect(() => {
    if (propMemories !== null) {
      setMemories(propMemories);
      setLoading(false);
      return undefined;
    }
    load();
    return onDataChanged(load);
  }, [propMemories, load]);

  const openEditor = useCallback(
    (r: MemoryRuleItem | null = null) =>
      setSheet({ open: true, id: r?.id || "", draft: makeDraft(r), err: "", test: null }),
    [],
  );
  useEffect(() => {
    if (editRule) {
      openEditor(editRule);
      onEditRuleCleared?.();
    }
  }, [editRule, openEditor, onEditRuleCleared]);
  const refresh = () => (onChanged ? onChanged() : load());

  const runBusy = async (fn: () => Promise<void>, setFlag: (val: boolean) => void = setBusy) => {
    setFlag(true);
    try {
      await fn();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setFlag(false);
    }
  };

  function submitDraft(e: FormEvent<HTMLFormElement> | null, isTest = false) {
    e?.preventDefault();
    const p = buildPayload(sheet.draft, mMap, cMap, lang);
    const err = validatePayload(p, ui, !isTest);
    if (err) {
      setSheet((s) => ({ ...s, err }));
      return;
    }
    setSheet((s) => ({ ...s, err: "" }));
    void runBusy(async () => {
      if (isTest) {
        const test = await api<MemoryTestResult>("memories/test", { method: "POST", body: p });
        setSheet((s) => ({ ...s, test }));
        return;
      }
      const url = sheet.id ? `memories/${encodeURIComponent(sheet.id)}` : "memories";
      await api(url, { method: sheet.id ? "PATCH" : "POST", body: p });
      setSheet((s) => ({ ...s, open: false }));
      await refresh();
      toast.success(t.saved);
    });
  }

  const testRow = (id: string) =>
    runBusy(
      async () => {
        const res = await api<MemoryTestResult>("memories/test", {
          method: "POST",
          body: { rule_id: id },
        });
        setRowTests((prev) => ({ ...prev, [id]: res }));
      },
      (v) => setTestingId(v ? id : ""),
    );
  const toggleRow = (r: MemoryRuleItem) =>
    runBusy(async () => {
      await api(`memories/${encodeURIComponent(r.id)}`, {
        method: "PATCH",
        body: { enabled: !r.enabled },
      });
      await refresh();
    });
  const deleteRow = (id: string) =>
    runBusy(async () => {
      const res = await api<{ run_id?: string }>(`memories/${encodeURIComponent(id)}`, {
        method: "DELETE",
      });
      await refresh();
      const runId = res?.run_id;
      const undo = () =>
        runBusy(async () => {
          if (!runId) return;
          await api(`runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
          toast.success(t.undone);
          await refresh();
        });
      toast.success(ui.deleted, {
        duration: runId ? 5500 : 2500,
        action: runId ? { label: t.undo, onClick: undo } : undefined,
      });
    });

  return (
    <Panel>
      <PanelHeader
        title={ui.title}
        subtitle={`${ui.desc} (${memories.length})`}
        action={
          <Button size="sm" variant="primary" onClick={() => openEditor(null)}>
            <IconPlus className="w-4 h-4" />
            <span>{ui.addRule}</span>
          </Button>
        }
      />
      {loading ? (
        <p className="text-xs text-faint">…</p>
      ) : !memories.length ? (
        <EmptyState message={ui.empty} />
      ) : (
        <div className="divide-y divide-rule">
          {memories.map((r) => (
            <RuleRow
              key={r.id}
              rule={r}
              chips={buildChips(r, mMap, cMap, aMap, ui, lang, t)}
              ui={ui}
              busy={busy}
              testRes={rowTests[r.id]}
              testing={testingId === r.id}
              onTest={() => testRow(r.id)}
              onToggle={() => toggleRow(r)}
              onEdit={() => openEditor(r)}
              onDelete={() => deleteRow(r.id)}
            />
          ))}
        </div>
      )}
      <MemoryRuleSheet
        open={sheet.open}
        editingId={sheet.id}
        draft={sheet.draft}
        setDraft={(fn) =>
          setSheet((s) => ({ ...s, draft: typeof fn === "function" ? fn(s.draft) : fn }))
        }
        lists={lists}
        busy={busy}
        error={sheet.err}
        testRes={sheet.test}
        onTest={() => submitDraft(null, true)}
        onClose={() => setSheet((s) => ({ ...s, open: false }))}
        onSave={(e) => submitDraft(e, false)}
      />
    </Panel>
  );
}
