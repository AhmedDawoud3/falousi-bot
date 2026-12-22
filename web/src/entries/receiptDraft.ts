import type { Entry } from "@/types/domain";
import { fromEgpInput } from "@/ui/money";
import type { ReceiptLineInput, ReceiptRecord } from "./entryCategories";

export interface ReceiptLineDraft {
  id: string;
  name: string;
  original: string;
  item_key: string;
  qty: string;
  unitInput: string;
  amountInput?: string;
  category: string;
  category_id: string;
}

export interface ReceiptDraft {
  storeType: string;
  payment: string;
  vat: string;
  service: string;
  delivery: string;
  discount: string;
  statedTotalPt: number | null;
  lines: ReceiptLineDraft[];
}

export interface ReceiptPayloadLine {
  id: string;
  name: string;
  original: string;
  item_key: string;
  qty: number;
  unit_pt: number | null;
  category: string;
  category_id: string;
}

export interface ReceiptPayload {
  merchant: string;
  store_type: string;
  time: string;
  payment: string;
  source: string;
  vat_pt: number;
  service_pt: number;
  delivery_pt: number;
  discount_pt: number;
  stated_total_pt: number | null;
  lines: ReceiptPayloadLine[];
}

export function parseUnitPt(text: unknown): number | null {
  const raw = String(text ?? "").trim();
  if (!raw) return null;
  const num = Number(raw);
  if (!Number.isFinite(num) || num < 0) return null;
  return Math.round(num * 100);
}

export function toLineState(
  raw: ReceiptLineInput | null | undefined,
  idx: number,
): ReceiptLineDraft {
  const qty = Number(raw?.qty) > 0 ? Number(raw?.qty) : 1;
  const unitPt =
    raw?.unit_pt !== undefined
      ? raw.unit_pt
      : raw?.pt != null
        ? Math.round(Number(raw.pt) / qty)
        : null;
  const linePt =
    raw?.pt != null ? Number(raw.pt) : unitPt != null ? Math.round(unitPt * qty) : null;
  return {
    id: raw?.id || `l${idx + 1}`,
    name: raw?.name || raw?.item || "",
    original: raw?.original !== undefined ? raw.original : raw?.item || "",
    item_key: raw?.item_key || "",
    qty: String(qty),
    unitInput: unitPt == null ? "" : String(unitPt / 100),
    amountInput: linePt == null ? "" : String(linePt / 100),
    category: raw?.category || "",
    category_id: raw?.category_id || "",
  };
}

export function receiptFromEntry(entry?: Entry | null): ReceiptDraft {
  const rec = (entry?.receipt as ReceiptRecord | undefined) || null;
  const statedTotalPt = rec
    ? rec.stated_total_pt !== undefined
      ? rec.stated_total_pt
      : rec.v !== 2 && rec.total_pt != null
        ? rec.total_pt
        : null
    : null;
  return {
    storeType: rec?.store_type || "",
    payment: rec?.payment || "",
    vat: fromEgpInput(rec?.vat_pt),
    service: fromEgpInput(rec?.service_pt),
    delivery: fromEgpInput(rec?.delivery_pt),
    discount: fromEgpInput(rec?.discount_pt),
    statedTotalPt,
    lines: Array.isArray(rec?.lines) ? rec.lines.map(toLineState) : [],
  };
}

export function receiptHasPricedOrFees(draft?: ReceiptDraft | null): boolean {
  if (!draft) return false;
  const hasLinePrice = (draft.lines || []).some((l) => parseUnitPt(l.unitInput) != null);
  const hasFees = Boolean(
    parseUnitPt(draft.vat) ||
      parseUnitPt(draft.service) ||
      parseUnitPt(draft.delivery) ||
      parseUnitPt(draft.discount),
  );
  return hasLinePrice || hasFees;
}

export function receiptHasContent(draft?: ReceiptDraft | null): boolean {
  if (!draft) return false;
  return Boolean(
    draft.storeType?.trim() ||
      draft.payment?.trim() ||
      receiptHasPricedOrFees(draft) ||
      (draft.lines || []).some((l) => l.name?.trim() || parseUnitPt(l.unitInput) != null),
  );
}

export function computeReceiptTotalPt(draft?: ReceiptDraft | null): number {
  if (!draft) return 0;
  const linesSum = (draft.lines || []).reduce((sum, line) => {
    const unitPt = parseUnitPt(line.unitInput);
    const qty = Math.max(0, Number(line.qty) || 0);
    return unitPt == null || qty <= 0 ? sum : sum + Math.round(unitPt * qty);
  }, 0);
  const extras =
    (parseUnitPt(draft.vat) || 0) +
    (parseUnitPt(draft.service) || 0) +
    (parseUnitPt(draft.delivery) || 0) -
    (parseUnitPt(draft.discount) || 0);
  return Math.max(0, linesSum + extras);
}

export function buildReceiptPayload(
  draft?: ReceiptDraft | null,
  merchant = "",
  time = "",
  baseReceipt: ReceiptRecord | null = null,
): ReceiptPayload {
  const cleanLines: ReceiptPayloadLine[] = (draft?.lines || [])
    .filter(
      (l) =>
        l.name?.trim() ||
        l.original?.trim() ||
        l.category?.trim() ||
        parseUnitPt(l.unitInput) != null,
    )
    .map((line, i) => ({
      id: line.id || `l${i + 1}`,
      name: (line.name || "").trim(),
      original: (line.original || "").trim(),
      item_key: line.item_key || "",
      qty: Number(line.qty) > 0 ? Number(line.qty) : 1,
      unit_pt: parseUnitPt(line.unitInput),
      category: (line.category || "").trim(),
      category_id: (line.category_id || "").trim(),
    }));
  return {
    merchant: (merchant || "").trim(),
    store_type: (draft?.storeType || "").trim(),
    time: (time || "").trim(),
    payment: (draft?.payment || "").trim(),
    source: baseReceipt?.source || "",
    vat_pt: parseUnitPt(draft?.vat) || 0,
    service_pt: parseUnitPt(draft?.service) || 0,
    delivery_pt: parseUnitPt(draft?.delivery) || 0,
    discount_pt: parseUnitPt(draft?.discount) || 0,
    stated_total_pt: draft?.statedTotalPt ?? null,
    lines: cleanLines,
  };
}
