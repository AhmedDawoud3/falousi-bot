import type { Entry, ShareItem } from "@/types/domain";
import { entryCategorySlices, type ReceiptRecord } from "./entryCategories";

const CAT_KINDS = new Set(["free", "fixed", "goal", "refund"]);

interface ShareWithName extends ShareItem {
  name?: string;
}

export interface EntryFilterParams {
  quickFilter: string;
  kindFilter: string;
  accountFilter: string;
  sourceFilter: string;
  catFilter: string;
  search: string;
  accountMap: Record<string, string>;
  tr: (v: unknown) => string;
}

export interface EntrySummary {
  spentPt: number;
  incomePt: number;
  freePt: number;
  count: number;
}

export function matchesSourceFilter(entry: Entry, sourceFilter: string): boolean {
  if (sourceFilter === "all") return true;
  if (sourceFilter === "sms") return entry.source === "sms" || Boolean(entry.sms_matched);
  if (sourceFilter === "screenshot") return entry.source === "screenshot";
  if (sourceFilter === "import") return Boolean(entry.import_id);
  return !entry.import_id && entry.source !== "sms" && entry.source !== "screenshot";
}

export function matchesQuickFilter(entry: Entry, quick: string): boolean {
  if (quick === "all") return true;
  if (quick === "uncategorized") {
    return CAT_KINDS.has(entry.kind || "") && entryCategorySlices(entry).hasUncategorized;
  }
  if (quick === "needs_review") {
    return Boolean(entry.category_needs_review);
  }
  if (quick === "expenses") return ["free", "fixed", "goal"].includes(entry.kind || "");
  if (quick === "income") return entry.kind === "income";
  if (quick === "receipt")
    return ((entry.receipt as ReceiptRecord | undefined)?.lines?.length || 0) > 0;
  if (quick === "sms") return entry.source === "sms" || Boolean(entry.sms_matched);
  return true;
}

export function filterEntries(
  entries: Entry[],
  {
    quickFilter,
    kindFilter,
    accountFilter,
    sourceFilter,
    catFilter,
    search,
    accountMap,
    tr,
  }: EntryFilterParams,
): Entry[] {
  const q = search.trim().toLowerCase();
  return entries.filter((e) => {
    if (!matchesQuickFilter(e, quickFilter)) return false;
    if (kindFilter !== "all" && e.kind !== kindFilter) return false;
    if (accountFilter !== "all" && e.account !== accountFilter && e.to_account !== accountFilter)
      return false;
    if (!matchesSourceFilter(e, sourceFilter)) return false;
    if (catFilter !== "all") {
      const catInfo = entryCategorySlices(e);
      if (catFilter === "__none__") {
        if (!catInfo.hasUncategorized) return false;
      } else {
        const hits = catInfo.slices.some(
          (s) => s.category === catFilter || String(s.category || "").startsWith(`${catFilter} › `),
        );
        const topMatch =
          e.category === catFilter || String(e.category || "").startsWith(`${catFilter} › `);
        if (!hits && !topMatch) return false;
      }
    }
    if (q) {
      const rec = e.receipt as ReceiptRecord | undefined;
      const lineText = (rec?.lines || []).flatMap((ln) => [
        ln.name,
        ln.original,
        ln.category,
        tr(ln.category),
      ]);
      const accName = e.account ? accountMap[e.account] : "";
      const hay = [
        e.note,
        tr(e.note),
        e.merchant,
        tr(e.merchant),
        e.category,
        tr(e.category),
        accName,
        tr(accName),
        ...(e.shares || []).map((s) => `${(s as ShareWithName).name ?? ""} ${s.person ?? ""}`),
        ...lineText,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

export function summarizeEntries(filtered: Entry[]): EntrySummary {
  let spentPt = 0;
  let incomePt = 0;
  let freePt = 0;
  for (const e of filtered) {
    const share = e.my_share_pt ?? e.amount_pt ?? 0;
    if (e.kind === "income") {
      incomePt += e.amount_pt ?? 0;
    } else if (e.kind === "refund") {
      spentPt -= share;
      freePt -= share;
    } else if (e.kind === "free") {
      spentPt += share;
      freePt += share;
    } else if (e.kind === "fixed" || e.kind === "goal") {
      spentPt += share;
    }
  }
  return { spentPt, incomePt, freePt, count: filtered.length };
}
