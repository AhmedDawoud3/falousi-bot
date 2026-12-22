import { useMemo, useState } from "react";
import { toast } from "sonner";
import { api } from "@/api/api";
import type { Dict, Entry } from "@/types/domain";
import { IconCheck, IconClose, IconPlus, IconTrash } from "@/ui/Icons";
import { egp, fromEgpInput } from "@/ui/money";
import { Button, Input } from "@/ui/ui";
import type { ReceiptRecord } from "./entryCategories";
import {
  buildReceiptPayload,
  parseUnitPt,
  type ReceiptDraft,
  type ReceiptPayload,
  receiptFromEntry,
} from "./receiptDraft";

interface SplitRow {
  id: string;
  name: string;
  original: string;
  item_key: string;
  qty: string;
  category: string;
  category_id: string;
  amountInput: string;
}

interface CategorizeLineRes {
  id?: string;
  category?: string;
  category_id?: string;
}

export interface InlineSplitEditorProps {
  entry: Entry;
  categories?: string[];
  tr: (v: unknown) => string;
  t: Dict;
  onSaveSplit?: (fallbackCategory: string, receipt: ReceiptPayload) => void | Promise<void>;
  onClose?: () => void;
}

function initialRows(entry?: Entry | null): SplitRow[] {
  const rec = entry?.receipt as ReceiptRecord | undefined;
  if (Array.isArray(rec?.lines) && rec.lines.length > 0) {
    return rec.lines.map((ln, idx) => {
      const qtyNum = Number(ln.qty) > 0 ? Number(ln.qty) : 1;
      const pt =
        ln.pt != null
          ? Number(ln.pt)
          : ln.unit_pt != null
            ? Math.round(Number(ln.unit_pt) * qtyNum)
            : null;
      return {
        id: ln.id || `l${idx + 1}`,
        name: ln.name || ln.original || "",
        original: ln.original ?? ln.name ?? "",
        item_key: ln.item_key || "",
        qty: String(qtyNum),
        category: ln.category || "",
        category_id: ln.category_id || "",
        amountInput: pt != null ? fromEgpInput(pt) : "",
      };
    });
  }
  return [
    {
      id: "l1",
      name: "",
      original: "",
      item_key: "",
      qty: "1",
      category: "",
      category_id: "",
      amountInput: "",
    },
  ];
}

export function InlineSplitEditor({
  entry,
  categories = [],
  tr,
  t,
  onSaveSplit,
  onClose,
}: InlineSplitEditorProps) {
  const [rows, setRows] = useState<SplitRow[]>(() => initialRows(entry));
  const [fallbackCat, setFallbackCat] = useState(entry?.category || "");
  const [busy, setBusy] = useState(false);

  const baseDraft = useMemo(() => receiptFromEntry(entry), [entry]);
  const entryTotalPt = Math.abs(entry?.amount_pt || entry?.my_share_pt || 0);
  const extrasPt = useMemo(() => {
    const rec = entry?.receipt as ReceiptRecord | undefined;
    if (!rec) return 0;
    return (
      (Number(rec.vat_pt) || 0) +
      (Number(rec.service_pt) || 0) +
      (Number(rec.delivery_pt) || 0) -
      (Number(rec.discount_pt) || 0)
    );
  }, [entry]);

  const linesSumPt = useMemo(
    () =>
      rows.reduce((sum, r) => {
        const pt = parseUnitPt(r.amountInput);
        return pt == null ? sum : sum + pt;
      }, 0),
    [rows],
  );
  const allocPt = Math.max(0, linesSumPt + extrasPt);
  const remainderPt = entryTotalPt - allocPt;
  const exceeds = entryTotalPt > 0 && allocPt > entryTotalPt;

  function updateRow(idx: number, patch: Partial<SplitRow>) {
    setRows((prev) => prev.map((r, i) => (i === idx ? { ...r, ...patch } : r)));
  }

  function addRow() {
    setRows((prev) => [
      ...prev,
      {
        id: `l${prev.length + 1}`,
        name: "",
        original: "",
        item_key: "",
        qty: "1",
        category: "",
        category_id: "",
        amountInput: "",
      },
    ]);
  }

  function removeRow(idx: number) {
    setRows((prev) => prev.filter((_, i) => i !== idx));
  }

  function buildDraft(): ReceiptDraft {
    const cleanLines = rows
      .filter((r) => r.name?.trim() || r.category?.trim() || parseUnitPt(r.amountInput) != null)
      .map((r, idx) => {
        const amtPt = parseUnitPt(r.amountInput);
        const qty = Number(r.qty) > 0 ? Number(r.qty) : 1;
        const unitPt = amtPt == null ? null : Math.round(amtPt / qty);
        return {
          id: r.id || `l${idx + 1}`,
          name: r.name,
          original: r.original,
          item_key: r.item_key,
          qty: String(qty),
          unitInput: unitPt == null ? "" : String(unitPt / 100),
          category: r.category,
          category_id: r.category_id,
        };
      });
    return { ...baseDraft, statedTotalPt: entryTotalPt || null, lines: cleanLines };
  }

  async function aiCategorizeLines() {
    const payload = buildReceiptPayload(
      buildDraft(),
      entry?.merchant || "",
      entry?.time || "",
      (entry?.receipt as ReceiptRecord | undefined) || null,
    );
    if (!payload.lines.length) return;
    setBusy(true);
    try {
      const res = await api<{ lines?: CategorizeLineRes[]; category?: string }>(
        `entries/${encodeURIComponent(entry.id)}/categorize`,
        {
          method: "POST",
          body: {
            note: entry?.note || "",
            merchant: entry?.merchant || "",
            kind: entry?.kind || "free",
            receipt: payload,
          },
        },
      );
      if (Array.isArray(res?.lines)) {
        const byId = new Map(res.lines.map((ln) => [ln.id, ln]));
        setRows((prev) =>
          prev.map((r) => {
            const hit = byId.get(r.id);
            if (!hit?.category || r.category?.trim()) return r;
            return { ...r, category: hit.category, category_id: hit.category_id || "" };
          }),
        );
      }
      if (!fallbackCat.trim() && res?.category) setFallbackCat(res.category);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function apply() {
    if (exceeds) return;
    setBusy(true);
    try {
      const payload = buildReceiptPayload(
        buildDraft(),
        entry?.merchant || "",
        entry?.time || "",
        (entry?.receipt as ReceiptRecord | undefined) || null,
      );
      await onSaveSplit?.(fallbackCat.trim(), payload);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2.5">
      <datalist id={`falousi-split-cats-${entry.id}`}>
        {categories.map((c) => (
          <option key={c} value={c}>
            {tr(c)}
          </option>
        ))}
      </datalist>

      <div className="space-y-1.5">
        {rows.map((r, idx) => (
          <div key={r.id || idx} className="grid grid-cols-12 gap-1.5 items-center">
            <Input
              compact
              value={r.name}
              onChange={(e) => updateRow(idx, { name: e.target.value })}
              placeholder={t.entriesUi.optionalItem}
              className="col-span-4"
            />
            <Input
              compact
              list={`falousi-split-cats-${entry.id}`}
              value={r.category}
              onChange={(e) => updateRow(idx, { category: e.target.value, category_id: "" })}
              placeholder={t.category}
              className="col-span-4"
            />
            <Input
              compact
              type="number"
              step="0.01"
              min="0"
              value={r.amountInput}
              onChange={(e) => updateRow(idx, { amountInput: e.target.value })}
              placeholder={t.receiptUi.lineAmount}
              className="col-span-3 num"
              dir="ltr"
            />
            <button
              type="button"
              onClick={() => removeRow(idx)}
              aria-label={t.delete}
              className="col-span-1 h-8 inline-flex items-center justify-center rounded-control text-faint hover:text-negative"
            >
              <IconTrash className="w-3.5 h-3.5" />
            </button>
          </div>
        ))}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-rule text-xs">
        <div className="flex items-center gap-1.5">
          <Button type="button" size="xs" variant="secondary" onClick={addRow}>
            <IconPlus className="w-3 h-3" />
            <span>{t.entriesUi.addSlice}</span>
          </Button>
          <Button
            type="button"
            size="xs"
            variant="ghost"
            disabled={busy}
            onClick={aiCategorizeLines}
          >
            {busy ? "…" : t.categorizeBtn}
          </Button>
        </div>

        <div className="flex items-center gap-2">
          {exceeds ? (
            <span className="text-negative font-medium">
              {t.receiptUi.exceedsTotal(egp(allocPt - entryTotalPt))}
            </span>
          ) : remainderPt > 0 ? (
            <div className="flex items-center gap-1.5">
              <span className="text-muted num">{t.receiptUi.remainderTo(egp(remainderPt))}</span>
              <Input
                compact
                list={`falousi-split-cats-${entry.id}`}
                value={fallbackCat}
                onChange={(e) => setFallbackCat(e.target.value)}
                placeholder={t.entriesUi.fallbackCategory}
                className="w-32"
              />
            </div>
          ) : (
            <span className="text-positive font-medium">{t.entriesUi.fullyAllocated}</span>
          )}
        </div>
      </div>

      <div className="flex items-center justify-end gap-1.5">
        <Button type="button" size="xs" variant="ghost" onClick={onClose}>
          <IconClose className="w-3.5 h-3.5" />
        </Button>
        <Button
          type="button"
          size="xs"
          variant="primary"
          disabled={busy || exceeds}
          onClick={apply}
        >
          <IconCheck className="w-3.5 h-3.5" />
          <span>{t.entriesUi.apply}</span>
        </Button>
      </div>
    </div>
  );
}
