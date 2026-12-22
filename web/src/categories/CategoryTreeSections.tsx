import type { Dispatch, FormEvent, SetStateAction } from "react";
import { openTrace } from "@/api/api";
import { useCurrentUser } from "@/auth/AuthContext";
import { catLabel, catPathLabel, useLanguage } from "@/i18n";
import type { CategoryNode, Entry, Proposal } from "@/types/domain";
import { IconCheck, IconSearch, IconTrash } from "@/ui/Icons";
import { egp, kindTone } from "@/ui/money";
import {
  Badge,
  Button,
  EmptyState,
  Input,
  MoneyValue,
  Panel,
  PanelHeader,
  ProgressBar,
  Select,
} from "@/ui/ui";

export interface CommandPreviewBeforeAfter {
  id: string;
  before?: string;
  after?: string;
}

export interface CommandPreview {
  summary?: string;
  affected_entries?: number;
  warnings?: string[];
  before_after?: CommandPreviewBeforeAfter[];
  operations?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

export interface ReviewEntry extends Entry {
  category_confidence?: number;
  category_reason?: string;
  enrich_trace?: string;
  trace?: string;
}

export interface ReviewProposal extends Proposal {
  reason?: string;
  trace?: string;
}

export interface ReviewData {
  entries: ReviewEntry[];
  proposals: ReviewProposal[];
  categories?: CategoryNode[];
}

export interface CategoryTreeSectionProps {
  command: string;
  setCommand: (val: string) => void;
  busy: boolean;
  commandPreview: CommandPreview | null;
  setCommandPreview: (preview: CommandPreview | null) => void;
  handleCommandPreview: (e: FormEvent<HTMLFormElement>) => void | Promise<void>;
  handleCommandApply: () => void | Promise<void>;
  categories: CategoryNode[];
  openDrill: (cat: CategoryNode) => void;
  quickPinOrPromote: (cat: CategoryNode, patch: Record<string, unknown>) => void | Promise<void>;
  startEditNode: (cat: CategoryNode) => void;
  deleteNode: (cat: CategoryNode) => void | Promise<void>;
}

export function CategoryTreeSection({
  command,
  setCommand,
  busy,
  commandPreview,
  setCommandPreview,
  handleCommandPreview,
  handleCommandApply,
  categories,
  openDrill,
  quickPinOrPromote,
  startEditNode,
  deleteNode,
}: CategoryTreeSectionProps) {
  const { lang, t } = useLanguage();
  return (
    <div className="space-y-4">
      <Panel>
        <PanelHeader title={t.categoriesUi.aiTidy} />
        <form onSubmit={handleCommandPreview} className="flex flex-col sm:flex-row gap-2">
          <Input
            value={command}
            onChange={(e) => setCommand(e.target.value)}
            placeholder={t.categoriesUi.commandPlaceholder}
            className="flex-1"
          />
          <Button type="submit" size="sm" variant="primary" disabled={busy || !command.trim()}>
            <IconSearch className="w-4 h-4" />
            <span>{t.categoriesUi.previewCommand}</span>
          </Button>
        </form>

        {commandPreview && (
          <div className="mt-4 pt-3 border-t border-rule space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-semibold text-ink">
                {commandPreview.summary || t.categoriesUi.commandPreviewTitle}
              </div>
              <Badge tone="brand">
                {t.categoriesUi.affectedCount(commandPreview.affected_entries || 0)}
              </Badge>
            </div>
            {(commandPreview.warnings || []).map((w, idx) => (
              <div key={idx} className="text-negative">
                {w}
              </div>
            ))}
            {(commandPreview.before_after || []).slice(0, 6).map((b) => (
              <div
                key={b.id}
                className="flex items-center justify-between gap-2 text-muted bg-ground px-2.5 py-1.5 rounded"
              >
                <span>{b.before || "—"}</span>
                <span className="inline-block rtl:rotate-180" aria-hidden="true">
                  →
                </span>
                <span className="font-medium text-brand">{b.after}</span>
              </div>
            ))}
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                variant="primary"
                disabled={busy || !commandPreview.operations?.length}
                onClick={handleCommandApply}
              >
                <IconCheck className="w-4 h-4" />
                <span>{t.categoriesUi.applyCommand}</span>
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setCommandPreview(null)}>
                {t.cancel}
              </Button>
            </div>
          </div>
        )}
      </Panel>

      <Panel padding="p-0" className="divide-y divide-rule">
        {categories.length === 0 ? (
          <div className="p-6">
            <EmptyState message={t.categoriesUi.empty} />
          </div>
        ) : (
          categories.map((cat) => {
            const limit = Number(cat.limit_pt) || 0;
            const used = Number(cat.total_pt) || 0;
            const over = limit > 0 && used > limit;
            const pct = limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 0;
            const depth = Number(cat.depth) || 1;
            const pinned = Boolean(cat.pinned);
            const rowKey = String(cat.id || cat.key || "");
            return (
              <div
                key={rowKey}
                className="p-3.5 space-y-2"
                style={{ paddingInlineStart: `${14 + Math.max(0, depth - 1) * 20}px` }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => openDrill(cat)}
                    className="flex items-center gap-2 min-w-0 text-start hover:text-brand"
                  >
                    <span
                      className={`text-sm ${depth > 1 ? "text-muted font-medium" : "font-semibold text-ink"}`}
                    >
                      {catLabel(cat, lang)}
                    </span>
                    {pinned && <Badge tone="brand">{t.categoriesUi.pinnedLabel}</Badge>}
                    <span className="text-xs text-faint num">({cat.count || 0})</span>
                  </button>

                  <div className="flex flex-wrap items-center gap-1.5">
                    <MoneyValue
                      pt={used}
                      className={`text-sm font-semibold me-2 ${over ? "text-negative" : "text-ink"}`}
                    />
                    {limit > 0 && (
                      <span className="text-xs text-faint num me-2">
                        / {egp(limit)} ({pct}%)
                      </span>
                    )}
                    <Button
                      size="xs"
                      variant="ghost"
                      disabled={busy}
                      onClick={() => quickPinOrPromote(cat, { pinned: !pinned })}
                    >
                      {pinned ? t.categoriesUi.unpin : t.categoriesUi.pin}
                    </Button>
                    {cat.parent_id && (
                      <Button
                        size="xs"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => quickPinOrPromote(cat, { parent_id: "" })}
                      >
                        {t.categoriesUi.promote}
                      </Button>
                    )}
                    <Button size="xs" variant="secondary" onClick={() => startEditNode(cat)}>
                      {t.categoriesUi.edit}
                    </Button>
                    <Button
                      size="xs"
                      variant="ghost"
                      disabled={busy}
                      onClick={() => deleteNode(cat)}
                    >
                      <IconTrash className="w-3.5 h-3.5" />
                    </Button>
                  </div>
                </div>
                {limit > 0 && (
                  <ProgressBar
                    value={used}
                    max={limit}
                    tone={over ? "negative" : pct >= 80 ? "warning" : "brand"}
                  />
                )}
              </div>
            );
          })
        )}
      </Panel>
    </div>
  );
}

export interface CategoryReviewSectionProps {
  reviewData: ReviewData;
  categories: CategoryNode[];
  reviewChoices: Record<string, string>;
  setReviewChoices: Dispatch<SetStateAction<Record<string, string>>>;
  reviewSaveRule: Record<string, boolean>;
  setReviewSaveRule: Dispatch<SetStateAction<Record<string, boolean>>>;
  busy: boolean;
  resolveReviewEntry: (entry: ReviewEntry) => void | Promise<void>;
  handleProposal: (id: string, action: "accept" | "reject") => void | Promise<void>;
}

export function CategoryReviewSection({
  reviewData,
  categories,
  reviewChoices,
  setReviewChoices,
  reviewSaveRule,
  setReviewSaveRule,
  busy,
  resolveReviewEntry,
  handleProposal,
}: CategoryReviewSectionProps) {
  const { lang, t } = useLanguage();
  const { currentUser } = useCurrentUser();
  const isSuperAdmin = !currentUser || currentUser.role === "super_admin";
  return (
    <div className="space-y-4">
      <Panel>
        <PanelHeader
          title={t.categoriesUi.reviewUi.title}
          subtitle={`${reviewData.entries?.length || 0}`}
        />
        {(reviewData.entries || []).length === 0 ? (
          <EmptyState message={t.categoriesUi.reviewUi.emptyEntries} />
        ) : (
          <div className="divide-y divide-rule">
            {reviewData.entries.map((entry) => {
              const traceId = entry.enrich_trace || entry.trace;
              return (
                <div
                  key={entry.id}
                  className="py-3 flex flex-col lg:flex-row lg:items-center justify-between gap-3"
                >
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={kindTone(entry.kind)}>
                        {t.kinds[entry.kind || ""] || entry.kind}
                      </Badge>
                      <span className="font-medium text-ink">
                        {entry.merchant || entry.note || entry.id}
                      </span>
                      <MoneyValue pt={entry.my_share_pt} className="font-semibold text-ink" />
                      <Badge tone="warning">
                        {t.categoriesUi.reviewUi.confidence}:{" "}
                        {Math.round((entry.category_confidence || 0) * 100)}%
                      </Badge>
                    </div>
                    {entry.category_reason && (
                      <div className="text-xs text-muted">{entry.category_reason}</div>
                    )}
                    {isSuperAdmin && traceId && (
                      <button
                        type="button"
                        onClick={() => openTrace(traceId)}
                        className="text-xs text-brand hover:underline font-medium"
                      >
                        {t.tracesUi.open}{" "}
                        <span className="inline-block rtl:rotate-180" aria-hidden="true">
                          ↗
                        </span>
                      </button>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <Select
                      compact
                      value={reviewChoices[entry.id] ?? entry.category_id ?? ""}
                      onChange={(e) =>
                        setReviewChoices((m) => ({ ...m, [entry.id]: e.target.value }))
                      }
                      className="w-48"
                    >
                      {categories.map((c) => (
                        <option key={c.id} value={c.id}>
                          {catPathLabel(c, lang)}
                        </option>
                      ))}
                    </Select>
                    <label className="inline-flex items-center gap-1 text-xs text-muted cursor-pointer">
                      <input
                        type="checkbox"
                        checked={Boolean(reviewSaveRule[entry.id])}
                        onChange={(e) =>
                          setReviewSaveRule((m) => ({ ...m, [entry.id]: e.target.checked }))
                        }
                      />
                      <span>{t.categoriesUi.reviewUi.saveAsRule}</span>
                    </label>
                    <Button
                      size="xs"
                      variant="primary"
                      disabled={busy}
                      onClick={() => resolveReviewEntry(entry)}
                    >
                      {t.categoriesUi.reviewUi.resolveBtn}
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Panel>

      {(reviewData.proposals || []).length > 0 && (
        <Panel>
          <PanelHeader title={t.categoriesUi.proposals} />
          <div className="divide-y divide-rule text-xs">
            {reviewData.proposals.map((p) => (
              <div key={p.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                <div className="space-y-0.5 min-w-0">
                  <Badge tone="brand">
                    {p.type === "cat_split"
                      ? t.categoriesUi.reviewUi.splitProposal
                      : t.categoriesUi.reviewUi.ruleSuggestion}
                  </Badge>
                  <div className="text-sm text-ink mt-1">{p.reason}</div>
                  {isSuperAdmin && p.trace && (
                    <button
                      type="button"
                      onClick={() => openTrace(p.trace || "")}
                      className="text-xs text-brand hover:underline font-medium mt-0.5"
                    >
                      {t.tracesUi.open}{" "}
                      <span className="inline-block rtl:rotate-180" aria-hidden="true">
                        ↗
                      </span>
                    </button>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    size="xs"
                    variant="primary"
                    disabled={busy}
                    onClick={() => handleProposal(p.id, "accept")}
                  >
                    {t.categoriesUi.accept}
                  </Button>
                  <Button
                    size="xs"
                    variant="ghost"
                    disabled={busy}
                    onClick={() => handleProposal(p.id, "reject")}
                  >
                    {t.categoriesUi.dismiss}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </Panel>
      )}
    </div>
  );
}
