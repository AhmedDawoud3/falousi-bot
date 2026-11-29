function linePt(ln) {
  if (ln?.pt != null) return Math.round(Number(ln.pt) || 0);
  if (ln?.unit_pt != null) {
    const qty = Number(ln.qty) > 0 ? Number(ln.qty) : 1;
    return Math.round(Number(ln.unit_pt) * qty);
  }
  return 0;
}

function receiptTotalPt(rec) {
  if (!rec) return 0;
  const linesSum = (rec.lines || []).reduce((sum, ln) => sum + linePt(ln), 0);
  const extras =
    (Number(rec.vat_pt) || 0) +
    (Number(rec.service_pt) || 0) +
    (Number(rec.delivery_pt) || 0) -
    (Number(rec.discount_pt) || 0);
  return Math.max(0, linesSum + extras);
}

function proportionalAllocate(items, targetPt) {
  const csum = items.reduce((s, x) => s + x.weight, 0);
  if (csum <= 0 || targetPt <= 0) return [];
  let used = 0;
  const last = items.length - 1;
  const out = [];
  for (let i = 0; i < items.length; i += 1) {
    const { category, weight } = items[i];
    const sv =
      i === last
        ? Math.max(0, targetPt - used)
        : Math.min(targetPt - used, Math.round((targetPt * weight) / csum));
    used += sv;
    if (sv > 0) out.push({ category, pt: sv });
  }
  return out;
}

export function entryCategorySlices(entry) {
  const fallback = String(entry?.category || "").trim();
  const absTarget = Math.abs(entry?.my_share_pt ?? entry?.amount_pt ?? 0);
  const gross = Math.abs(entry?.amount_pt || entry?.my_share_pt || 0);
  const rec = entry?.receipt || null;
  const lines = Array.isArray(rec?.lines) ? rec.lines : [];
  const priced = [];
  let hasLineCat = false;
  for (const ln of lines) {
    const pt = linePt(ln);
    if (pt <= 0) continue;
    const cat = String(ln?.category || "").trim();
    if (cat) hasLineCat = true;
    priced.push({ category: cat || fallback, weight: pt });
  }
  if (!hasLineCat) {
    return {
      slices: fallback ? [{ category: fallback, pt: absTarget, isRemainder: false }] : [],
      hasSplit: false,
      hasUncategorized: !fallback,
    };
  }
  const recGross = receiptTotalPt(rec);
  let itemizedTarget = absTarget;
  if (!(gross > 0 && recGross >= gross)) {
    const itemizedGross = gross > 0 ? Math.min(gross, recGross) : recGross;
    const scaled =
      gross > 0 && absTarget !== gross
        ? Math.round((itemizedGross * absTarget) / gross)
        : itemizedGross;
    itemizedTarget = Math.min(absTarget, scaled);
  }
  const allocated = proportionalAllocate(priced, itemizedTarget);
  const remainder = absTarget - allocated.reduce((s, x) => s + x.pt, 0);
  const merged = new Map();
  let hasUncategorized = false;
  for (const item of allocated) {
    if (!item.category) hasUncategorized = true;
    const prev = merged.get(item.category) || {
      category: item.category,
      pt: 0,
      isRemainder: false,
    };
    prev.pt += item.pt;
    merged.set(item.category, prev);
  }
  if (remainder > 0) {
    if (!fallback) hasUncategorized = true;
    const prev = merged.get(fallback) || {
      category: fallback,
      pt: 0,
      isRemainder: true,
    };
    prev.pt += remainder;
    merged.set(fallback, prev);
  }
  const slices = Array.from(merged.values())
    .filter((s) => s.category)
    .sort((a, b) => Number(a.isRemainder) - Number(b.isRemainder) || b.pt - a.pt);
  return {
    slices,
    hasSplit: slices.length > 1 || (slices.length === 1 && hasUncategorized),
    hasUncategorized,
  };
}
