import { Suspense, useState } from "react";
import { openTrace } from "../api/api.js";
import { useCurrentUser } from "../auth/AuthContext.jsx";
import { merchantName } from "../categories/merchantLabel.js";
import { useLanguage } from "../i18n/index.jsx";
import { IconCheck, IconTrash } from "../ui/Icons.jsx";
import { egp, entryTime, kindTone } from "../ui/money.js";
import { Badge, CategoryPath, MoneyValue, Panel } from "../ui/ui.jsx";
import { entryCategorySlices } from "./entryCategories.js";

function entryAttribution(entry) {
  const isRule =
    entry.memory_source === "rule" ||
    entry.category_source === "rule" ||
    Boolean(entry.memory_rule_id);
  const hasSuggested = Boolean(
    entry.memory_reason ||
      entry.category_reason ||
      ["ai", "llm", "memory"].includes(entry.category_source),
  );
  if (!isRule && !hasSuggested) return null;
  const reasons = [entry.memory_reason, entry.category_reason]
    .filter(Boolean)
    .filter((v, i, a) => a.indexOf(v) === i);
  const fields = Array.isArray(entry.memory_fields)
    ? entry.memory_fields
    : entry.memory_fields && typeof entry.memory_fields === "object"
      ? Object.keys(entry.memory_fields)
      : [];
  return { isRule, reasons, fields, traceId: entry.enrich_trace || entry.trace || "" };
}

function WhyPopover({ info, isSuperAdmin, t, onClose }) {
  return (
    <div
      onClick={(ev) => ev.stopPropagation()}
      onKeyDown={(ev) => ev.stopPropagation()}
      className="mt-2 rounded-control border border-border bg-ground px-3 py-2 text-xs space-y-1.5"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold text-ink">
          {info.isRule ? t.rememberedBadge : t.suggestedBadge} · {t.why}
        </span>
        <button type="button" onClick={onClose} className="text-faint hover:text-ink">
          ×
        </button>
      </div>
      {info.reasons.map((r) => (
        <p key={r} className="text-muted leading-snug">
          <bdi>{r}</bdi>
        </p>
      ))}
      {info.fields.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {info.fields.map((f) => (
            <span
              key={f}
              className="px-1.5 py-0.5 rounded border border-border bg-surface text-[10px] text-muted"
            >
              {f}
            </span>
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3 pt-0.5">
        <a href="#categories" className="text-brand hover:underline font-medium">
          {t.rememberUi.manageRules}
        </a>
        {isSuperAdmin && info.traceId && (
          <button
            type="button"
            onClick={() => openTrace(info.traceId)}
            className="text-brand hover:underline font-medium"
          >
            {t.tracesUi.open} ↗
          </button>
        )}
      </div>
    </div>
  );
}

export function EntriesList({
  groupedDays,
  dayTotals,
  hasFilters,
  selectMode,
  selectedSet,
  expandedIds,
  catEditId,
  confirmDeleteId,
  accountMap,
  allCategoryChoices,
  enrichedIds,
  toggleSelected,
  setExpandedIds,
  setCatEditId,
  setConfirmDeleteId,
  setEditFocus,
  setEditingEntry,
  quickDelete,
  saveInlineCategory,
  saveInlineSplit,
  suggestInlineCategory,
  InlineReceiptPreview,
  InlineCategoryPopover,
}) {
  const { lang, t, tr } = useLanguage();
  const { currentUser } = useCurrentUser();
  const isSuperAdmin = !currentUser || currentUser.role === "super_admin";
  const [whyId, setWhyId] = useState("");
  return (
    <div className="space-y-4">
      {groupedDays.map((group) => {
        const apiDay = dayTotals[group.date];
        return (
          <Panel key={group.date} padding="p-0">
            <div className="sticky top-0 z-10 bg-surface/95 backdrop-blur border-b border-rule px-4 py-2.5 flex items-center justify-between gap-2 rounded-t-panel">
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold text-ink num" dir="ltr">
                  {group.date || "—"}
                </span>
                <span className="text-[11px] text-faint num">({group.items.length})</span>
              </div>
              {!hasFilters && apiDay && (
                <div className="text-xs text-muted flex items-center gap-1.5">
                  <span>{t.dayFreeTotal}:</span>
                  <MoneyValue pt={apiDay.free_pt || 0} className="font-semibold text-ink" />
                </div>
              )}
            </div>

            <div className="divide-y divide-rule">
              {group.items.map((entry) => {
                const isInflow =
                  entry.kind === "income" ||
                  entry.kind === "from_person" ||
                  entry.kind === "refund";
                const myPt = entry.my_share_pt ?? entry.amount_pt;
                const timeStr = entryTime(entry);
                const receiptCount = entry.receipt?.lines?.length || 0;
                const hasMerchant = Boolean(
                  entry.merchant || entry.merchant_name_en || entry.merchant_name_ar,
                );
                const merchant = hasMerchant
                  ? merchantName(
                      {
                        name_en: entry.merchant_name_en,
                        name_ar: entry.merchant_name_ar,
                        name: entry.merchant,
                      },
                      lang,
                    )
                  : "";
                const note = entry.note ? tr(entry.note) : "";
                const primaryLabel = note || merchant || t.kinds[entry.kind] || entry.kind;
                const showMerchantBadge =
                  merchant &&
                  note &&
                  merchant.toLowerCase() !== note.toLowerCase() &&
                  (entry.merchant || "").toLowerCase() !== note.toLowerCase();
                const accountLabel = tr(accountMap[entry.account] || entry.account || "");
                const toLabel = entry.to_account
                  ? ` → ${tr(accountMap[entry.to_account] || entry.to_account)}`
                  : "";
                const canCategorize = ["free", "fixed", "goal", "refund"].includes(entry.kind);
                const catInfo = canCategorize
                  ? entryCategorySlices(entry)
                  : { slices: [], hasSplit: false, hasUncategorized: false };
                const isChecked = selectedSet.has(entry.id);
                const isExpanded = Boolean(expandedIds[entry.id]);
                const isEditingCat = catEditId === entry.id;
                const isConfirmDel = confirmDeleteId === entry.id;
                const attr = entryAttribution(entry);
                const isWhyOpen = whyId === entry.id && Boolean(attr);

                return (
                  <div key={entry.id} className="px-4 py-3 hover:bg-raised/40 transition-colors">
                    <div
                      role="button"
                      tabIndex={0}
                      onClick={() => {
                        if (selectMode) {
                          toggleSelected(entry.id);
                        } else {
                          setConfirmDeleteId("");
                          setEditFocus("");
                          setEditingEntry(entry);
                        }
                      }}
                      onKeyDown={(ev) => {
                        if (ev.key === "Enter" || ev.key === " ") {
                          ev.preventDefault();
                          if (selectMode) {
                            toggleSelected(entry.id);
                          } else {
                            setConfirmDeleteId("");
                            setEditFocus("");
                            setEditingEntry(entry);
                          }
                        }
                      }}
                      className="w-full text-start flex items-start justify-between gap-3 cursor-pointer"
                    >
                      {selectMode && (
                        <input
                          type="checkbox"
                          checked={isChecked}
                          onChange={() => toggleSelected(entry.id)}
                          onClick={(ev) => ev.stopPropagation()}
                          className="mt-1 w-4 h-4 accent-brand shrink-0"
                        />
                      )}

                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          {timeStr && (
                            <span className="text-xs text-faint num shrink-0" dir="ltr">
                              {timeStr}
                            </span>
                          )}
                          <span className="text-sm font-medium text-ink truncate">
                            {primaryLabel}
                          </span>
                          {showMerchantBadge && (
                            <Badge tone="neutral">
                              <bdi>{merchant}</bdi>
                            </Badge>
                          )}
                          {entry.kind !== "free" && (
                            <Badge tone={kindTone(entry.kind)}>
                              {t.kinds[entry.kind] || entry.kind}
                            </Badge>
                          )}
                          {entry.source === "sms" && <Badge tone="brand">{t.bankSmsBadge}</Badge>}
                          {entry.sms_matched && <Badge tone="positive">{t.matchedBadge}</Badge>}
                          {(entry.reimbursed_by || entry.reimbursed_of) && (
                            <Badge tone="positive">{t.reimbursedBadge}</Badge>
                          )}
                          {entry.shares?.length > 0 && <Badge tone="neutral">{t.splitBadge}</Badge>}
                          {receiptCount > 0 && (
                            <button
                              type="button"
                              onClick={(ev) => {
                                ev.stopPropagation();
                                setExpandedIds((prev) => ({
                                  ...prev,
                                  [entry.id]: !prev[entry.id],
                                }));
                              }}
                              className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium border border-border bg-ground hover:border-brand text-muted hover:text-brand"
                            >
                              {t.itemsCount(receiptCount)}
                            </button>
                          )}
                        </div>

                        <div className="text-xs text-faint flex flex-wrap items-center gap-x-2 gap-y-1">
                          {catInfo.hasSplit ? (
                            <button
                              type="button"
                              onClick={(ev) => {
                                ev.stopPropagation();
                                if (!canCategorize) return;
                                setCatEditId((cur) => (cur === entry.id ? "" : entry.id));
                              }}
                              className="inline-flex flex-wrap items-center gap-1 text-start"
                            >
                              {catInfo.slices.slice(0, 2).map((s) => (
                                <span
                                  key={s.category}
                                  className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full border border-border bg-ground hover:border-brand text-[11px] text-ink"
                                >
                                  <CategoryPath value={s.category} translate={tr} />
                                  <span className="num text-faint" dir="ltr">
                                    {egp(s.pt)}
                                  </span>
                                </span>
                              ))}
                              {catInfo.slices.length > 2 && (
                                <Badge tone="neutral">+{catInfo.slices.length - 2}</Badge>
                              )}
                              {catInfo.hasUncategorized && (
                                <span className="inline-flex items-center px-1.5 py-0.5 rounded-full text-[11px] border border-dashed border-brand/50 text-brand">
                                  {t.uncategorized}
                                </span>
                              )}
                            </button>
                          ) : entry.category || catInfo.slices[0]?.category ? (
                            <button
                              type="button"
                              onClick={(ev) => {
                                ev.stopPropagation();
                                if (!canCategorize) return;
                                setCatEditId((cur) => (cur === entry.id ? "" : entry.id));
                              }}
                              className="hover:text-brand text-start"
                            >
                              <CategoryPath
                                value={entry.category || catInfo.slices[0]?.category}
                                translate={tr}
                                className={enrichedIds[entry.id] ? "fade-in" : ""}
                              />
                            </button>
                          ) : (
                            canCategorize && (
                              <button
                                type="button"
                                onClick={(ev) => {
                                  ev.stopPropagation();
                                  setCatEditId((cur) => (cur === entry.id ? "" : entry.id));
                                }}
                                className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium border border-dashed border-brand/50 text-brand hover:bg-brand/10"
                              >
                                {t.uncategorized}
                              </button>
                            )
                          )}
                          {entry.category_needs_review && (
                            <Badge tone="warning">
                              {t.entriesUi.quick.needsReview}
                              {entry.category_confidence
                                ? ` ${Math.round(entry.category_confidence * 100)}%`
                                : ""}
                            </Badge>
                          )}
                          {attr && (
                            <button
                              type="button"
                              onClick={(ev) => {
                                ev.stopPropagation();
                                setWhyId((cur) => (cur === entry.id ? "" : entry.id));
                              }}
                              className={`inline-flex items-center px-1.5 py-0.5 rounded-full text-[11px] font-medium border transition-colors ${
                                attr.isRule
                                  ? "border-brand/35 bg-brand-soft text-brand-ink"
                                  : "border-border bg-ground text-muted hover:text-ink"
                              }`}
                            >
                              {attr.isRule ? t.rememberedBadge : t.suggestedBadge}
                            </button>
                          )}
                          {accountLabel && (
                            <span>
                              {entry.category || canCategorize ? "· " : ""}
                              {accountLabel}
                              {toLabel}
                            </span>
                          )}
                          {entry.shares?.length > 0 && (
                            <span>
                              · {entry.shares.map((s) => tr(s.name || s.person)).join(" · ")}
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="flex items-start gap-2 shrink-0">
                        <div className="text-end">
                          <div
                            className={`num text-sm font-semibold ${
                              isInflow ? "text-positive" : "text-ink"
                            }`}
                            dir="ltr"
                          >
                            {isInflow ? `+${egp(myPt)}` : egp(myPt)}
                          </div>
                          {myPt !== entry.amount_pt && (
                            <div className="text-[11px] text-faint num" dir="ltr">
                              / {egp(entry.amount_pt)}
                            </div>
                          )}
                        </div>

                        {!selectMode && (
                          <button
                            type="button"
                            aria-label={isConfirmDel ? t.confirmDelete : t.delete}
                            title={isConfirmDel ? t.entriesUi.confirmQuickDelete : t.delete}
                            onClick={(ev) => {
                              ev.stopPropagation();
                              quickDelete(entry);
                            }}
                            className={`h-7 px-1.5 inline-flex items-center justify-center rounded-control transition-colors ${
                              isConfirmDel
                                ? "bg-negative text-white text-[11px] font-medium"
                                : "text-faint hover:text-negative hover:bg-raised"
                            }`}
                          >
                            {isConfirmDel ? (
                              <IconCheck className="w-3.5 h-3.5" />
                            ) : (
                              <IconTrash className="w-3.5 h-3.5" />
                            )}
                          </button>
                        )}
                      </div>
                    </div>

                    {isWhyOpen && (
                      <WhyPopover
                        info={attr}
                        isSuperAdmin={isSuperAdmin}
                        t={t}
                        onClose={() => setWhyId("")}
                      />
                    )}

                    {isExpanded && entry.receipt && (
                      <Suspense fallback={null}>
                        <InlineReceiptPreview receipt={entry.receipt} tr={tr} t={t} />
                      </Suspense>
                    )}

                    {isEditingCat && (
                      <Suspense fallback={null}>
                        <InlineCategoryPopover
                          entry={entry}
                          categories={allCategoryChoices}
                          tr={tr}
                          t={t}
                          onPick={(cat) => saveInlineCategory(entry, cat)}
                          onSaveSplit={(fallbackCat, rec) =>
                            saveInlineSplit(entry, fallbackCat, rec)
                          }
                          onSuggest={() => suggestInlineCategory(entry)}
                          onClose={() => setCatEditId("")}
                        />
                      </Suspense>
                    )}
                  </div>
                );
              })}
            </div>
          </Panel>
        );
      })}
    </div>
  );
}
