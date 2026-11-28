export function matchesSourceFilter(entry, sourceFilter) {
  if (sourceFilter === "all") return true;
  if (sourceFilter === "sms") return entry.source === "sms" || Boolean(entry.sms_matched);
  if (sourceFilter === "screenshot") return entry.source === "screenshot";
  if (sourceFilter === "import") return Boolean(entry.import_id);
  return !entry.import_id && entry.source !== "sms" && entry.source !== "screenshot";
}
export function matchesQuickFilter(entry, quick) {
  if (quick === "all") return true;
  if (quick === "uncategorized") {
    return ["free", "fixed", "goal", "refund"].includes(entry.kind) && !entry.category;
  }
  if (quick === "needs_review") {
    return Boolean(entry.category_needs_review);
  }
  if (quick === "expenses") return ["free", "fixed", "goal"].includes(entry.kind);
  if (quick === "income") return entry.kind === "income";
  if (quick === "receipt") return (entry.receipt?.lines?.length || 0) > 0;
  if (quick === "sms") return entry.source === "sms" || Boolean(entry.sms_matched);
  return true;
}
export function filterEntries(
  entries,
  { quickFilter, kindFilter, accountFilter, sourceFilter, catFilter, search, accountMap, tr },
) {
  const q = search.trim().toLowerCase();
  return entries.filter((e) => {
    if (!matchesQuickFilter(e, quickFilter)) return false;
    if (kindFilter !== "all" && e.kind !== kindFilter) return false;
    if (accountFilter !== "all" && e.account !== accountFilter && e.to_account !== accountFilter)
      return false;
    if (!matchesSourceFilter(e, sourceFilter)) return false;
    if (catFilter !== "all") {
      if (catFilter === "__none__") {
        if (e.category) return false;
      } else if (
        e.category !== catFilter &&
        !String(e.category || "").startsWith(`${catFilter} › `)
      ) {
        return false;
      }
    }
    if (q) {
      const hay = [
        e.note,
        tr(e.note),
        e.merchant,
        tr(e.merchant),
        e.category,
        tr(e.category),
        accountMap[e.account],
        tr(accountMap[e.account]),
        ...(e.shares || []).map((s) => `${s.name} ${s.person}`),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

export function summarizeEntries(filtered) {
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
