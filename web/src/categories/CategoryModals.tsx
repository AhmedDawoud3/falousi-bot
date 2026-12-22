import type { Dispatch, FormEvent, SetStateAction } from "react";
import { toast } from "sonner";
import { api } from "@/api/api";
import { catPathLabel, useLanguage } from "@/i18n";
import type { CategoryNode, Entry } from "@/types/domain";
import {
  Badge,
  Button,
  CategoryPath,
  EmptyState,
  Field,
  Input,
  MoneyValue,
  Select,
  Sheet,
  SkeletonRows,
} from "@/ui/ui";

export interface CategoryEditForm {
  name_en: string;
  name_ar: string;
  parent_id: string;
  limit: string;
  pinned: boolean;
  description: string;
}

export interface RebuildPreviewResultItem {
  row_key: string;
  note?: string;
  needs_review?: boolean;
  category?: string;
  category_en?: string;
  confidence?: number;
}

export interface RebuildPreviewData {
  count?: number;
  total?: number;
  results?: RebuildPreviewResultItem[];
  undo?: { run_id?: string };
}

export interface CategoryDrillTarget extends Partial<CategoryNode> {
  id?: string;
  key?: string;
  canonical?: string;
  canonical_en?: string;
  label?: string;
}

export interface UndoActionButtonProps {
  runId?: string;
  onDone?: () => void | Promise<void>;
}

export function UndoActionButton({ runId, onDone }: UndoActionButtonProps) {
  const { t } = useLanguage();
  if (!runId) return null;
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await api(`undo/${encodeURIComponent(runId)}`, { method: "POST" });
          toast.success(t.undone);
          onDone?.();
        } catch {
          toast.error(t.chatUi.failed);
        }
      }}
      className="text-xs font-medium text-brand underline ms-2"
    >
      {t.undo}
    </button>
  );
}

export interface CategoryModalsProps {
  newOpen: boolean;
  setNewOpen: (open: boolean) => void;
  handleCreateCategory: (e: FormEvent<HTMLFormElement>) => void | Promise<void>;
  newNameEn: string;
  setNewNameEn: (val: string) => void;
  newNameAr: string;
  setNewNameAr: (val: string) => void;
  newParentId: string;
  setNewParentId: (val: string) => void;
  newLimit: string;
  setNewLimit: (val: string) => void;
  newPinned: boolean;
  setNewPinned: (val: boolean) => void;
  busy: boolean;
  categories: CategoryNode[];
  editingNode: CategoryNode | null;
  setEditingNode: (node: CategoryNode | null) => void;
  editForm: CategoryEditForm;
  setEditForm: Dispatch<SetStateAction<CategoryEditForm>>;
  saveEditNode: (e: FormEvent<HTMLFormElement>) => void | Promise<void>;
  rebuildOpen: boolean;
  setRebuildOpen: (open: boolean) => void;
  rebuildMonth: string;
  setRebuildMonth: (val: string) => void;
  monthsList: string[];
  includeOwner: boolean;
  setIncludeOwner: (val: boolean) => void;
  handleRebuild: (dryRun: boolean) => void | Promise<void>;
  rebuildPreview: RebuildPreviewData | null;
  drillTarget: CategoryDrillTarget | null;
  setDrillTarget: (target: CategoryDrillTarget | null) => void;
  drillLoading: boolean;
  drillEntries: Entry[];
  setEditingEntry: (entry: Entry | null) => void;
}

export function CategoryModals({
  newOpen,
  setNewOpen,
  handleCreateCategory,
  newNameEn,
  setNewNameEn,
  newNameAr,
  setNewNameAr,
  newParentId,
  setNewParentId,
  newLimit,
  setNewLimit,
  newPinned,
  setNewPinned,
  busy,
  categories,
  editingNode,
  setEditingNode,
  editForm,
  setEditForm,
  saveEditNode,
  rebuildOpen,
  setRebuildOpen,
  rebuildMonth,
  setRebuildMonth,
  monthsList,
  includeOwner,
  setIncludeOwner,
  handleRebuild,
  rebuildPreview,
  drillTarget,
  setDrillTarget,
  drillLoading,
  drillEntries,
  setEditingEntry,
}: CategoryModalsProps) {
  const { lang, t, tr } = useLanguage();
  return (
    <>
      {/* Create category sheet */}
      <Sheet open={newOpen} onClose={() => setNewOpen(false)} title={t.categoriesUi.addCategory}>
        <form onSubmit={handleCreateCategory} className="space-y-3">
          <Field label={t.categoriesUi.nameEn}>
            <Input value={newNameEn} onChange={(e) => setNewNameEn(e.target.value)} required />
          </Field>
          <Field label={t.categoriesUi.nameAr}>
            <Input value={newNameAr} onChange={(e) => setNewNameAr(e.target.value)} required />
          </Field>
          <Field label={t.categoriesUi.parentCat}>
            <Select value={newParentId} onChange={(e) => setNewParentId(e.target.value)}>
              <option value="">{t.categoriesUi.rootOption}</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {catPathLabel(c, lang)}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t.categoriesUi.limitLabel}>
            <Input
              type="number"
              step="0.01"
              value={newLimit}
              onChange={(e) => setNewLimit(e.target.value)}
              className="num"
            />
          </Field>
          <label className="inline-flex items-center gap-2 text-xs text-muted cursor-pointer">
            <input
              type="checkbox"
              checked={newPinned}
              onChange={(e) => setNewPinned(e.target.checked)}
            />
            <span>{t.categoriesUi.pinnedLabel}</span>
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" size="sm" variant="ghost" onClick={() => setNewOpen(false)}>
              {t.cancel}
            </Button>
            <Button type="submit" size="sm" variant="primary" disabled={busy}>
              {t.save}
            </Button>
          </div>
        </form>
      </Sheet>

      {/* Edit category node sheet */}
      <Sheet
        open={Boolean(editingNode)}
        onClose={() => setEditingNode(null)}
        title={editingNode ? catPathLabel(editingNode, lang) : ""}
      >
        {editingNode && (
          <form onSubmit={saveEditNode} className="space-y-3">
            <Field label={t.categoriesUi.nameEn}>
              <Input
                value={editForm.name_en}
                onChange={(e) => setEditForm((f) => ({ ...f, name_en: e.target.value }))}
              />
            </Field>
            <Field label={t.categoriesUi.nameAr}>
              <Input
                value={editForm.name_ar}
                onChange={(e) => setEditForm((f) => ({ ...f, name_ar: e.target.value }))}
              />
            </Field>
            <Field label={t.categoriesUi.parentCat}>
              <Select
                value={editForm.parent_id}
                onChange={(e) => setEditForm((f) => ({ ...f, parent_id: e.target.value }))}
              >
                <option value="">{t.categoriesUi.rootOption}</option>
                {categories
                  .filter((c) => c.id !== editingNode.id)
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {catPathLabel(c, lang)}
                    </option>
                  ))}
              </Select>
            </Field>
            <Field label={t.categoriesUi.limitLabel}>
              <Input
                type="number"
                step="0.01"
                value={editForm.limit}
                onChange={(e) => setEditForm((f) => ({ ...f, limit: e.target.value }))}
                className="num"
              />
            </Field>
            <Field label={t.categoriesUi.description}>
              <Input
                value={editForm.description}
                onChange={(e) => setEditForm((f) => ({ ...f, description: e.target.value }))}
              />
            </Field>
            <label className="inline-flex items-center gap-2 text-xs text-muted cursor-pointer">
              <input
                type="checkbox"
                checked={editForm.pinned}
                onChange={(e) => setEditForm((f) => ({ ...f, pinned: e.target.checked }))}
              />
              <span>{t.categoriesUi.pinnedLabel}</span>
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" size="sm" variant="ghost" onClick={() => setEditingNode(null)}>
                {t.cancel}
              </Button>
              <Button type="submit" size="sm" variant="primary" disabled={busy}>
                {t.save}
              </Button>
            </div>
          </form>
        )}
      </Sheet>

      {/* Rebuild with LangGraph modal */}
      <Sheet
        open={rebuildOpen}
        onClose={() => setRebuildOpen(false)}
        title={t.categoriesUi.rebuildTitle}
        size="lg"
      >
        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label={t.categoriesUi.rebuildMonth}>
              <Select value={rebuildMonth} onChange={(e) => setRebuildMonth(e.target.value)}>
                <option value="all">{t.categoriesUi.rebuildAllMonths}</option>
                {monthsList.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </Select>
            </Field>
            <div className="flex items-end pb-2">
              <label className="inline-flex items-center gap-2 text-xs text-muted cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeOwner}
                  onChange={(e) => setIncludeOwner(e.target.checked)}
                />
                <span>{t.categoriesUi.includeOwner}</span>
              </label>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              disabled={busy}
              onClick={() => handleRebuild(true)}
            >
              {t.categoriesUi.dryRunBtn}
            </Button>
            {rebuildPreview && (
              <Button
                size="sm"
                variant="primary"
                disabled={busy || !rebuildPreview.count}
                onClick={() => handleRebuild(false)}
              >
                {t.categoriesUi.applyRebuildBtn} ({rebuildPreview.count})
              </Button>
            )}
          </div>

          {rebuildPreview && (
            <div className="space-y-2 text-xs border-t border-rule pt-3">
              <div className="font-semibold text-ink">
                {t.categoriesUi.rebuildPreviewSummary(
                  rebuildPreview.count || 0,
                  rebuildPreview.total || 0,
                )}
              </div>
              <div className="max-h-64 overflow-y-auto divide-y divide-rule">
                {(rebuildPreview.results || []).slice(0, 40).map((r) => (
                  <div key={r.row_key} className="py-1.5 flex items-center justify-between gap-2">
                    <span className="text-muted truncate">{r.note || r.row_key}</span>
                    <div className="flex items-center gap-2 shrink-0">
                      {r.needs_review ? (
                        <Badge tone="warning">{t.entriesUi.quick.needsReview}</Badge>
                      ) : (
                        <span className="font-medium text-brand">
                          {lang === "en" ? r.category_en || r.category : r.category}
                        </span>
                      )}
                      <span className="text-faint num">
                        {Math.round((r.confidence || 0) * 100)}%
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </Sheet>

      {/* Drilldown entries sheet */}
      <Sheet
        open={Boolean(drillTarget)}
        onClose={() => setDrillTarget(null)}
        title={drillTarget ? catPathLabel(drillTarget as CategoryNode, lang) : ""}
        size="lg"
      >
        {drillLoading ? (
          <SkeletonRows rows={4} />
        ) : drillEntries.length === 0 ? (
          <EmptyState message={t.chartsUi.drillEmpty} />
        ) : (
          <div className="divide-y divide-rule text-xs">
            {drillEntries.map((entry) => (
              <button
                key={entry.id}
                type="button"
                onClick={() => setEditingEntry(entry)}
                className="w-full py-2.5 text-start flex items-center justify-between gap-3 hover:bg-raised/60 px-2 rounded"
              >
                <div className="min-w-0 space-y-0.5">
                  <div className="font-medium text-ink truncate">
                    {entry.merchant || entry.note || entry.id}
                  </div>
                  <div className="text-faint flex items-center gap-2">
                    <span className="num">{entry.date}</span>
                    {entry.category && <CategoryPath value={entry.category} translate={tr} />}
                  </div>
                </div>
                <MoneyValue pt={entry.my_share_pt} className="font-semibold text-ink shrink-0" />
              </button>
            ))}
          </div>
        )}
      </Sheet>
    </>
  );
}
