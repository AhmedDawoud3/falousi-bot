import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { CategoryRulesPanel } from "../components/CategoryRulesPanel.jsx";
import { CategoryAnalyticsGrid } from "../components/CategoryVisualizations.jsx";
import { IconCheck, IconPlus, IconSearch, IconTrash } from "../components/Icons.jsx";
import {
  Badge,
  Button,
  CategoryPath,
  EmptyState,
  ErrorBlock,
  Field,
  Input,
  MoneyValue,
  PageHeader,
  Panel,
  PanelHeader,
  ProgressBar,
  Segmented,
  Select,
  Sheet,
  SkeletonRows,
  UnderlineTabs,
} from "../components/ui.jsx";
import { api, onDataChanged } from "../lib/api.js";
import { catLabel, catPathLabel, useLanguage } from "../lib/i18n.jsx";
import { egp, fromEgpInput, kindTone } from "../lib/money.js";

const EditEntrySheet = lazy(() =>
  import("../components/EntrySheet.jsx").then((m) => ({ default: m.EditEntrySheet })),
);

function UndoActionButton({ runId, onDone }) {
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

export function CategoriesScreen() {
  const { lang, t, tr } = useLanguage();
  const [tab, setTab] = useState("analytics");
  const [categories, setCategories] = useState([]);
  const [analytics, setAnalytics] = useState(null);
  const [reviewData, setReviewData] = useState({ entries: [], proposals: [], categories: [] });
  const [homeData, setHomeData] = useState({ accounts: [], people: [], goals: [], merchants: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // Analytics filters
  const [range, setRange] = useState("month");
  const [month, setMonth] = useState("");
  const [baseline, setBaseline] = useState("prev");
  const [basis, setBasis] = useState("mine");

  // Rebuild modal
  const [rebuildOpen, setRebuildOpen] = useState(false);
  const [rebuildMonth, setRebuildMonth] = useState("all");
  const [includeOwner, setIncludeOwner] = useState(false);
  const [rebuildPreview, setRebuildPreview] = useState(null);

  // NL Command Bar & Tree Add/Edit
  const [command, setCommand] = useState("");
  const [commandPreview, setCommandPreview] = useState(null);
  const [newOpen, setNewOpen] = useState(false);
  const [newNameEn, setNewNameEn] = useState("");
  const [newNameAr, setNewNameAr] = useState("");
  const [newParentId, setNewParentId] = useState("");
  const [newLimit, setNewLimit] = useState("");
  const [newPinned, setNewPinned] = useState(false);
  const [editingNode, setEditingNode] = useState(null);
  const [editForm, setEditForm] = useState({ name_en: "", name_ar: "", parent_id: "", limit: "", pinned: false, description: "" });

  // Review candidate map & rule toggle
  const [reviewChoices, setReviewChoices] = useState({});
  const [reviewSaveRule, setReviewSaveRule] = useState({});

  // Entry drilldown sheet
  const [drillTarget, setDrillTarget] = useState(null);
  const [drillEntries, setDrillEntries] = useState([]);
  const [drillLoading, setDrillLoading] = useState(false);
  const [editingEntry, setEditingEntry] = useState(null);

  const [lastUndo, setLastUndo] = useState("");

  const loadAll = useCallback(async () => {
    try {
      setError("");
      const qs = new URLSearchParams({ range, baseline, basis });
      if (month && range === "month") qs.set("month", month);
      const [catRes, anaRes, revRes, hRes] = await Promise.all([
        api("categories"),
        api(`categories/analytics?${qs.toString()}`),
        api("categories/review"),
        api("home").catch(() => ({})),
      ]);
      setCategories(catRes?.categories || []);
      setAnalytics(anaRes || null);
      setReviewData(revRes || { entries: [], proposals: [], categories: [] });
      setHomeData({
        accounts: hRes?.accounts || [],
        people: hRes?.people || [],
        goals: hRes?.goals || [],
        merchants: hRes?.merchants || [],
      });
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [range, month, baseline, basis, t.loadFailed]);

  useEffect(() => {
    loadAll();
    return onDataChanged(loadAll);
  }, [loadAll]);

  function notifyUndo(msg, runId) {
    setLastUndo(runId || "");
    toast.success(
      <span className="flex items-center">
        <span>{msg}</span>
        {runId && <UndoActionButton runId={runId} onDone={loadAll} />}
      </span>,
    );
  }

  async function openDrill(target) {
    if (!target) return;
    setDrillTarget(target);
    setDrillLoading(true);
    try {
      const qs = new URLSearchParams();
      if (month && range === "month") qs.set("month", month);
      else qs.set("month", "all");
      if (target.id && target.id !== "__uncategorized__" && !String(target.id).startsWith("legacy:")) {
        qs.set("category_id", target.id);
      } else if (target.canonical || target.label) {
        qs.set("category", target.canonical || target.label);
      }
      const res = await api(`entries?${qs.toString()}`);
      setDrillEntries(res?.entries || []);
    } catch {
      toast.error(t.loadFailed);
    } finally {
      setDrillLoading(false);
    }
  }

  async function handleRebuild(dryRun) {
    setBusy(true);
    try {
      const res = await api("categories/rebuild", {
        method: "POST",
        body: { month: rebuildMonth || "all", dry_run: dryRun, include_owner: includeOwner },
      });
      if (dryRun) {
        setRebuildPreview(res);
      } else {
        setRebuildOpen(false);
        setRebuildPreview(null);
        await loadAll();
        notifyUndo(t.categorizedCount(res?.count || 0), res?.undo?.run_id);
      }
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function handleCommandPreview(e) {
    e.preventDefault();
    if (!command.trim()) return;
    setBusy(true);
    try {
      const res = await api("categories/command/preview", {
        method: "POST",
        body: { instruction: command.trim() },
      });
      setCommandPreview(res);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function handleCommandApply() {
    if (!commandPreview?.operations?.length) return;
    setBusy(true);
    try {
      const res = await api("categories/command/apply", {
        method: "POST",
        body: { operations: commandPreview.operations },
      });
      setCommand("");
      setCommandPreview(null);
      await loadAll();
      notifyUndo(t.saved, res?.undo?.run_id);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateCategory(e) {
    e.preventDefault();
    if (!newNameEn.trim() && !newNameAr.trim()) return;
    setBusy(true);
    try {
      await api("categories", {
        method: "POST",
        body: {
          parent_id: newParentId,
          name_en: newNameEn.trim() || newNameAr.trim(),
          name_ar: newNameAr.trim() || newNameEn.trim(),
          limit: newLimit ? Number(newLimit) || null : null,
          pinned: newPinned,
        },
      });
      setNewOpen(false);
      setNewNameEn("");
      setNewNameAr("");
      setNewParentId("");
      setNewLimit("");
      setNewPinned(false);
      await loadAll();
      toast.success(t.saved);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  function startEditNode(node) {
    setEditingNode(node);
    setEditForm({
      name_en: node.name_en || node.name || "",
      name_ar: node.name_ar || node.name || "",
      parent_id: node.parent_id || "",
      limit: fromEgpInput(node.limit_pt),
      pinned: Boolean(node.pinned),
      description: node.description || "",
    });
  }

  async function saveEditNode(e) {
    e.preventDefault();
    if (!editingNode) return;
    setBusy(true);
    try {
      const res = await api(`categories/${encodeURIComponent(editingNode.id || editingNode.key)}`, {
        method: "PATCH",
        body: {
          name_en: editForm.name_en.trim(),
          name_ar: editForm.name_ar.trim(),
          parent_id: editForm.parent_id,
          pinned: editForm.pinned,
          description: editForm.description,
          limit: editForm.limit === "" ? null : Number(editForm.limit) || 0,
        },
      });
      setEditingNode(null);
      await loadAll();
      notifyUndo(t.saved, res?.undo?.run_id);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function quickPinOrPromote(node, patch) {
    setBusy(true);
    try {
      const res = await api(`categories/${encodeURIComponent(node.id || node.key)}`, { method: "PATCH", body: patch });
      await loadAll();
      notifyUndo(t.saved, res?.undo?.run_id);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function deleteNode(node) {
    setBusy(true);
    try {
      const res = await api("categories/delete", { method: "POST", body: { path: node.canonical || node.id } });
      await loadAll();
      notifyUndo(t.categoriesUi.deleted(res?.entries || 0), res?.undo?.run_id);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function resolveReviewEntry(entry) {
    const cid = reviewChoices[entry.id] || categories[0]?.id || "";
    if (!cid) return;
    setBusy(true);
    try {
      const payload = { category_id: cid };
      if (reviewSaveRule[entry.id]) {
        payload.save_rule = true;
        payload.match_type = entry.merchant ? "merchant" : "keyword";
        payload.pattern = entry.merchant || entry.note || "";
        payload.scope = "exact";
      }
      const res = await api(`categories/review/${encodeURIComponent(entry.id)}/resolve`, { method: "POST", body: payload });
      await loadAll();
      notifyUndo(t.saved, res?.undo?.run_id);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function handleProposal(id, action) {
    setBusy(true);
    try {
      const res = await api(`proposals/${encodeURIComponent(id)}/${action}`, { method: "POST" });
      await loadAll();
      notifyUndo(t.saved, res?.undo?.run_id);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  const reviewCount = (reviewData.entries?.length || 0) + (reviewData.proposals?.length || 0);
  const categoryNames = useMemo(() => categories.map((c) => c.canonical || c.name).filter(Boolean), [categories]);
  const monthsList = analytics?.months || [];

  return (
    <div className="space-y-5">
      <PageHeader
        title={t.nav.categories}
        subtitle={t.navDesc.categories}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {lastUndo && (
              <Button
                size="sm"
                variant="ghost"
                onClick={async () => {
                  await api(`undo/${encodeURIComponent(lastUndo)}`, { method: "POST" });
                  setLastUndo("");
                  await loadAll();
                  toast.success(t.undone);
                }}
              >
                {t.undo}
              </Button>
            )}
            <Button size="sm" variant="secondary" onClick={() => { setRebuildPreview(null); setRebuildOpen(true); }}>
              {t.categoriesUi.rebuildBtn}
            </Button>
            <Button size="sm" variant="primary" onClick={() => setNewOpen(true)}>
              <IconPlus className="w-4 h-4" />
              <span>{t.categoriesUi.addCategory}</span>
            </Button>
          </div>
        }
      />

      <UnderlineTabs
        value={tab}
        onChange={setTab}
        items={[
          { value: "analytics", label: t.categoriesUi.tabs.analytics },
          { value: "tree", label: `${t.categoriesUi.tabs.tree} (${categories.length})` },
          { value: "rules", label: t.categoriesUi.tabs.rules },
          { value: "review", label: `${t.categoriesUi.tabs.review}${reviewCount ? ` (${reviewCount})` : ""}` },
        ]}
      />

      {error && <ErrorBlock message={error} onRetry={loadAll} />}
      {loading && <SkeletonRows rows={5} />}

      {!loading && tab === "analytics" && (
        <div className="space-y-4">
          <Panel padding="p-3.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <Select compact value={range} onChange={(e) => setRange(e.target.value)} className="w-36">
                {["month", "last_month", "30d", "90d", "ytd", "12m", "all"].map((r) => (
                  <option key={r} value={r}>
                    {t.chartsUi.ranges[r] || r}
                  </option>
                ))}
              </Select>
              {range === "month" && monthsList.length > 0 && (
                <Select compact value={month || analytics?.month || ""} onChange={(e) => setMonth(e.target.value)} className="w-32 num">
                  {monthsList.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </Select>
              )}
              <Select compact value={baseline} onChange={(e) => setBaseline(e.target.value)} className="w-44">
                <option value="prev">{t.categoriesUi.baselines.prev}</option>
                <option value="3m">{t.categoriesUi.baselines["3m"]}</option>
                <option value="6m">{t.categoriesUi.baselines["6m"]}</option>
              </Select>
              <Segmented
                value={basis}
                onChange={setBasis}
                items={[
                  { value: "mine", label: t.chartsUi.basis.mine },
                  { value: "gross", label: t.chartsUi.basis.gross },
                ]}
              />
            </div>
          </Panel>

          <CategoryAnalyticsGrid
            analytics={analytics}
            baseline={baseline}
            onBaselineChange={setBaseline}
            onSelectCategory={openDrill}
          />
        </div>
      )}

      {!loading && tab === "tree" && (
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
                  <div className="font-semibold text-ink">{commandPreview.summary || t.categoriesUi.commandPreviewTitle}</div>
                  <Badge tone="brand">{t.categoriesUi.affectedCount(commandPreview.affected_entries || 0)}</Badge>
                </div>
                {(commandPreview.warnings || []).map((w, idx) => (
                  <div key={idx} className="text-negative">{w}</div>
                ))}
                {(commandPreview.before_after || []).slice(0, 6).map((b) => (
                  <div key={b.id} className="flex items-center justify-between gap-2 text-muted bg-ground px-2.5 py-1.5 rounded">
                    <span>{b.before || "—"}</span>
                    <span>→</span>
                    <span className="font-medium text-brand">{b.after}</span>
                  </div>
                ))}
                <div className="flex items-center gap-2">
                  <Button size="sm" variant="primary" disabled={busy || !commandPreview.operations?.length} onClick={handleCommandApply}>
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
                const limit = cat.limit_pt || 0;
                const used = cat.total_pt || 0;
                const over = limit > 0 && used > limit;
                const pct = limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 0;
                return (
                  <div
                    key={cat.id || cat.key}
                    className="p-3.5 space-y-2"
                    style={{ paddingInlineStart: `${14 + Math.max(0, (cat.depth || 1) - 1) * 20}px` }}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => openDrill(cat)}
                        className="flex items-center gap-2 min-w-0 text-start hover:text-brand"
                      >
                        <span className={`text-sm ${(cat.depth || 1) > 1 ? "text-muted font-medium" : "font-semibold text-ink"}`}>
                          {catLabel(cat, lang)}
                        </span>
                        {cat.pinned && <Badge tone="brand">{t.categoriesUi.pinnedLabel}</Badge>}
                        <span className="text-[11px] text-faint num">({cat.count || 0})</span>
                      </button>

                      <div className="flex flex-wrap items-center gap-1.5">
                        <MoneyValue pt={used} className={`text-sm font-semibold me-2 ${over ? "text-negative" : "text-ink"}`} />
                        {limit > 0 && <span className="text-xs text-faint num me-2">/ {egp(limit)} ({pct}%)</span>}
                        <Button size="xs" variant="ghost" disabled={busy} onClick={() => quickPinOrPromote(cat, { pinned: !cat.pinned })}>
                          {cat.pinned ? t.categoriesUi.unpin : t.categoriesUi.pin}
                        </Button>
                        {cat.parent_id && (
                          <Button size="xs" variant="ghost" disabled={busy} onClick={() => quickPinOrPromote(cat, { parent_id: "" })}>
                            {t.categoriesUi.promote}
                          </Button>
                        )}
                        <Button size="xs" variant="secondary" onClick={() => startEditNode(cat)}>
                          {t.categoriesUi.edit}
                        </Button>
                        <Button size="xs" variant="ghost" disabled={busy} onClick={() => deleteNode(cat)}>
                          <IconTrash className="w-3.5 h-3.5" />
                        </Button>
                      </div>
                    </div>
                    {limit > 0 && <ProgressBar value={used} max={limit} tone={over ? "negative" : pct >= 80 ? "warning" : "brand"} />}
                  </div>
                );
              })
            )}
          </Panel>
        </div>
      )}

      {!loading && tab === "rules" && <CategoryRulesPanel categories={categories} showGuardrails />}

      {!loading && tab === "review" && (
        <div className="space-y-4">
          <Panel>
            <PanelHeader title={t.categoriesUi.reviewUi.title} subtitle={`${reviewData.entries?.length || 0}`} />
            {(reviewData.entries || []).length === 0 ? (
              <EmptyState message={t.categoriesUi.reviewUi.emptyEntries} />
            ) : (
              <div className="divide-y divide-rule">
                {reviewData.entries.map((entry) => (
                  <div key={entry.id} className="py-3 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={kindTone(entry.kind)}>{t.kinds[entry.kind] || entry.kind}</Badge>
                        <span className="font-medium text-ink">{entry.merchant || entry.note || entry.id}</span>
                        <MoneyValue pt={entry.my_share_pt} className="font-semibold text-ink" />
                        <Badge tone="warning">
                          {t.categoriesUi.reviewUi.confidence}: {Math.round((entry.category_confidence || 0) * 100)}%
                        </Badge>
                      </div>
                      {entry.category_reason && <div className="text-xs text-muted">{entry.category_reason}</div>}
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <Select
                        compact
                        value={reviewChoices[entry.id] ?? entry.category_id ?? ""}
                        onChange={(e) => setReviewChoices((m) => ({ ...m, [entry.id]: e.target.value }))}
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
                          onChange={(e) => setReviewSaveRule((m) => ({ ...m, [entry.id]: e.target.checked }))}
                        />
                        <span>{t.categoriesUi.reviewUi.saveAsRule}</span>
                      </label>
                      <Button size="xs" variant="primary" disabled={busy} onClick={() => resolveReviewEntry(entry)}>
                        {t.categoriesUi.reviewUi.resolveBtn}
                      </Button>
                    </div>
                  </div>
                ))}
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
                        {p.type === "cat_split" ? t.categoriesUi.reviewUi.splitProposal : t.categoriesUi.reviewUi.ruleSuggestion}
                      </Badge>
                      <div className="text-sm text-ink mt-1">{p.reason}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      <Button size="xs" variant="primary" disabled={busy} onClick={() => handleProposal(p.id, "accept")}>
                        {t.categoriesUi.accept}
                      </Button>
                      <Button size="xs" variant="ghost" disabled={busy} onClick={() => handleProposal(p.id, "reject")}>
                        {t.categoriesUi.dismiss}
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            </Panel>
          )}
        </div>
      )}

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
            <Input type="number" step="0.01" value={newLimit} onChange={(e) => setNewLimit(e.target.value)} className="num" />
          </Field>
          <label className="inline-flex items-center gap-2 text-xs text-muted cursor-pointer">
            <input type="checkbox" checked={newPinned} onChange={(e) => setNewPinned(e.target.checked)} />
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
      <Sheet open={Boolean(editingNode)} onClose={() => setEditingNode(null)} title={editingNode ? catPathLabel(editingNode, lang) : ""}>
        {editingNode && (
          <form onSubmit={saveEditNode} className="space-y-3">
            <Field label={t.categoriesUi.nameEn}>
              <Input value={editForm.name_en} onChange={(e) => setEditForm((f) => ({ ...f, name_en: e.target.value }))} />
            </Field>
            <Field label={t.categoriesUi.nameAr}>
              <Input value={editForm.name_ar} onChange={(e) => setEditForm((f) => ({ ...f, name_ar: e.target.value }))} />
            </Field>
            <Field label={t.categoriesUi.parentCat}>
              <Select value={editForm.parent_id} onChange={(e) => setEditForm((f) => ({ ...f, parent_id: e.target.value }))}>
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
              <Input type="number" step="0.01" value={editForm.limit} onChange={(e) => setEditForm((f) => ({ ...f, limit: e.target.value }))} className="num" />
            </Field>
            <Field label={t.categoriesUi.description}>
              <Input value={editForm.description} onChange={(e) => setEditForm((f) => ({ ...f, description: e.target.value }))} />
            </Field>
            <label className="inline-flex items-center gap-2 text-xs text-muted cursor-pointer">
              <input type="checkbox" checked={editForm.pinned} onChange={(e) => setEditForm((f) => ({ ...f, pinned: e.target.checked }))} />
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
      <Sheet open={rebuildOpen} onClose={() => setRebuildOpen(false)} title={t.categoriesUi.rebuildTitle} size="lg">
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
                <input type="checkbox" checked={includeOwner} onChange={(e) => setIncludeOwner(e.target.checked)} />
                <span>{t.categoriesUi.includeOwner}</span>
              </label>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => handleRebuild(true)}>
              {t.categoriesUi.dryRunBtn}
            </Button>
            {rebuildPreview && (
              <Button size="sm" variant="primary" disabled={busy || !rebuildPreview.count} onClick={() => handleRebuild(false)}>
                {t.categoriesUi.applyRebuildBtn} ({rebuildPreview.count})
              </Button>
            )}
          </div>

          {rebuildPreview && (
            <div className="space-y-2 text-xs border-t border-rule pt-3">
              <div className="font-semibold text-ink">
                {t.categoriesUi.rebuildPreviewSummary(rebuildPreview.count || 0, rebuildPreview.total || 0)}
              </div>
              <div className="max-h-64 overflow-y-auto divide-y divide-rule">
                {(rebuildPreview.results || []).slice(0, 40).map((r) => (
                  <div key={r.row_key} className="py-1.5 flex items-center justify-between gap-2">
                    <span className="text-muted truncate">{r.note || r.row_key}</span>
                    <div className="flex items-center gap-2 shrink-0">
                      {r.needs_review ? (
                        <Badge tone="warning">{t.entriesUi.quick.needsReview}</Badge>
                      ) : (
                        <span className="font-medium text-brand">{lang === "en" ? r.category_en || r.category : r.category}</span>
                      )}
                      <span className="text-faint num">{Math.round((r.confidence || 0) * 100)}%</span>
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
        title={drillTarget ? catPathLabel(drillTarget, lang) : ""}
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
                  <div className="font-medium text-ink truncate">{entry.merchant || entry.note || entry.id}</div>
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

      <Suspense fallback={null}>
        <EditEntrySheet
          entry={editingEntry}
          accounts={homeData.accounts}
          categories={categoryNames}
          merchants={homeData.merchants}
          people={homeData.people}
          goals={homeData.goals}
          onClose={() => setEditingEntry(null)}
          onSaved={async () => {
            setEditingEntry(null);
            await loadAll();
            if (drillTarget) openDrill(drillTarget);
          }}
        />
      </Suspense>
    </div>
  );
}
