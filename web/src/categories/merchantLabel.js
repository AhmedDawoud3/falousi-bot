/**
 * Picks bilingual display labels for merchant records without calling tr().
 */

function pickText(...values) {
  for (const val of values) {
    if (typeof val === "string") {
      const trimmed = val.trim();
      if (trimmed) return trimmed;
    }
  }
  return "";
}

export function merchantName(item, lang = "ar") {
  if (item == null) return "";
  if (typeof item === "string") return item.trim();
  const en = pickText(item.name_en);
  const ar = pickText(item.name_ar);
  const fallback = pickText(item.name, item.label, item.key);
  return lang === "en" ? en || fallback || ar : ar || fallback || en;
}

export function merchantSecondary(item, lang = "ar") {
  if (!item || typeof item === "string") return "";
  const primary = merchantName(item, lang);
  const other = lang === "en" ? pickText(item.name_ar) : pickText(item.name_en);
  if (!other || other.toLowerCase() === primary.toLowerCase()) return "";
  return other;
}
