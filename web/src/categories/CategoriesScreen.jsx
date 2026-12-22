import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { api, dataChangedMatches, getCached, onDataChanged } from "../api/api.js";
import { useLanguage } from "../i18n/index.jsx";
import { IconCheck } from "../ui/Icons.jsx";
import { fromEgpInput } from "../ui/money.js";
import { Button, ErrorBlock, Panel, PanelHeader, Segmented, SkeletonRows } from "../ui/ui.jsx";
import { CategoryRulesPanel } from "./CategoryRulesPanel.jsx";
import { CategoryAnalyticsGrid } from "./CategoryVisualizations.jsx";
import { MemoryRulesPanel } from "./MemoryRulesPanel.jsx";
import { MerchantEditSheet } from "./MerchantEditSheet.jsx";

const EditEntrySheet = lazy(() =>
  import("../entries/EntrySheet.jsx").then((m) => ({ default: m.EditEntrySheet })),
);
const CategoryTreeGraph = lazy(() =>
  import("./CategoryTreeGraph.jsx").then((m) => ({ default: m.CategoryTreeGraph })),
);
const RoutingGraphView = lazy(() =>
  import("./RoutingGraphView.jsx").then((m) => ({ default: m.RoutingGraphView })),
);

import { AnalyticsFilterBar, CategoriesHeader } from "./CategoriesHeader.jsx";
import { CategoryModals, UndoActionButton } from "./CategoryModals.jsx";
import { CategoryReviewSection, CategoryTreeSection } from "./CategoryTreeSections.jsx";
import { MerchantsPanel } from "./MerchantsPanel.jsx";

export function CategoriesScreen() {
  const { t, tr } = useLanguage();
  const initialCats = getCached("categories")?.data || null;
  const initialReview = getCached("categories/review")?.data || null;
  const initialHome = getCached("home")?.data || null;
  const [tab, setTab] = useState("analytics");
  const [treeView, setTreeView] = useState("list");
  const [rulesView, setRulesView] = useState("list");
  const [rulesData, setRulesData] = useState(() => ({
    merchants: getCached("merchants")?.data?.merchants || [],
    memories: getCached("memories")?.data?.memories || [],
    catrules: getCached("catrules")?.data?.rules || [],
    lessons: getCached("learned")?.data?.lessons || [],
  }));
  const [editMemoryRule, setEditMemoryRule] = useState(null);
  const [editingMerchant, setEditingMerchant] = useState(null);
  const [categories, setCategories] = useState(() => initialCats?.categories || []);
  const [analytics, setAnalytics] = useState(null);
  const [reviewData, setReviewData] = useState(
    () => initialReview || { entries: [], proposals: [], categories: [] },
  );
  const [homeData, setHomeData] = useState(() => ({
    accounts: initialHome?.accounts || [],
    people: initialHome?.people || [],
    goals: initialHome?.goals || [],
    merchants: initialHome?.merchants || [],
  }));
  const [loading, setLoading] = useState(() => !initialCats);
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
  const [editForm, setEditForm] = useState({
    name_en: "",
    name_ar: "",
    parent_id: "",
    limit: "",
    pinned: false,
    description: "",
  });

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
    return onDataChanged((e) => {
      if (
        dataChangedMatches(e, [
          "categories",
          "catrules",
          "entries",
          "home",
          "merchants",
          "memories",
          "settings",
          "inbox",
          "restore",
        ])
      ) {
        loadAll();
      }
    });
  }, [loadAll]);

  const loadRulesData = useCallback(async () => {
    const [mRes, memRes, crRes, lRes] = await Promise.all([
      api("merchants").catch(() => ({})),
      api("memories").catch(() => ({})),
      api("catrules").catch(() => ({})),
      api("learned").catch(() => ({})),
    ]);
    setRulesData({
      merchants: mRes?.merchants || [],
      memories: memRes?.memories || [],
      catrules: crRes?.rules || [],
      lessons: lRes?.lessons || [],
    });
  }, []);

  useEffect(() => {
    if (tab !== "rules") return undefined;
    loadRulesData();
    return onDataChanged((e) => {
      if (
        dataChangedMatches(e, [
          "merchants",
          "memories",
          "catrules",
          "learned",
          "categories",
          "restore",
        ])
      ) {
        loadRulesData();
      }
    });
  }, [tab, loadRulesData]);

  async function forgetLesson(key) {
    setBusy(true);
    try {
      await api(`lessons/${encodeURIComponent(key)}`, { method: "DELETE" });
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  function handleGraphRuleSelect(rule) {
    setRulesView("list");
    if (rule && !rule.match_type) setEditMemoryRule(rule);
  }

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
      if (
        target.id &&
        target.id !== "__uncategorized__" &&
        !String(target.id).startsWith("legacy:")
      ) {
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

  async function openMerchantDrill(m) {
    const merchantId = m?.id || m?.key;
    if (!merchantId) return;
    setDrillTarget({
      id: merchantId,
      name: m.name,
      name_en: m.name_en,
      name_ar: m.name_ar,
      canonical_en: m.name_en || m.name || merchantId,
      canonical: m.name_ar || m.name || merchantId,
    });
    setDrillLoading(true);
    try {
      const qs = new URLSearchParams({ month: "all", merchant: merchantId });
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
      const res = await api(`categories/${encodeURIComponent(node.id || node.key)}`, {
        method: "PATCH",
        body: patch,
      });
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
      const res = await api("categories/delete", {
        method: "POST",
        body: { path: node.canonical || node.id },
      });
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
      const res = await api(`categories/review/${encodeURIComponent(entry.id)}/resolve`, {
        method: "POST",
        body: payload,
      });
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
      notifyUndo(t.saved, res?.undo?.run_id);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  const reviewCount = (reviewData.entries?.length || 0) + (reviewData.proposals?.length || 0);
  const categoryNames = useMemo(
    () => categories.map((c) => c.canonical || c.name).filter(Boolean),
    [categories],
  );
  const monthsList = analytics?.months || [];

  return (
    <div className="space-y-5">
      <CategoriesHeader
        lastUndo={lastUndo}
        setLastUndo={setLastUndo}
        loadAll={loadAll}
        setRebuildPreview={setRebuildPreview}
        setRebuildOpen={setRebuildOpen}
        setNewOpen={setNewOpen}
        tab={tab}
        setTab={setTab}
        categoriesCount={categories.length}
        reviewCount={reviewCount}
      />

      {error && <ErrorBlock message={error} onRetry={loadAll} />}
      {loading && <SkeletonRows rows={5} />}

      {!loading && tab === "analytics" && (
        <div className="space-y-4">
          <AnalyticsFilterBar
            range={range}
            setRange={setRange}
            month={month}
            setMonth={setMonth}
            monthsList={monthsList}
            analytics={analytics}
            baseline={baseline}
            setBaseline={setBaseline}
            basis={basis}
            setBasis={setBasis}
          />

          <CategoryAnalyticsGrid
            analytics={analytics}
            baseline={baseline}
            onBaselineChange={setBaseline}
            onSelectCategory={openDrill}
          />
        </div>
      )}

      {!loading && tab === "tree" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Segmented
              value={treeView}
              onChange={setTreeView}
              items={[
                { value: "list", label: t.memoryRulesUi.viewList },
                { value: "graph", label: t.memoryRulesUi.viewGraph },
              ]}
            />
            {treeView === "graph" && commandPreview && (
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="text-muted">
                  {commandPreview.summary || t.memoryRulesUi.commandPreviewActive}
                </span>
                <Button
                  size="xs"
                  variant="primary"
                  disabled={busy || !commandPreview.operations?.length}
                  onClick={handleCommandApply}
                >
                  <IconCheck className="w-3.5 h-3.5" />
                  <span>{t.categoriesUi.applyCommand}</span>
                </Button>
                <Button size="xs" variant="ghost" onClick={() => setCommandPreview(null)}>
                  {t.cancel}
                </Button>
              </div>
            )}
          </div>
          {treeView === "list" ? (
            <CategoryTreeSection
              command={command}
              setCommand={setCommand}
              busy={busy}
              commandPreview={commandPreview}
              setCommandPreview={setCommandPreview}
              handleCommandPreview={handleCommandPreview}
              handleCommandApply={handleCommandApply}
              categories={categories}
              openDrill={openDrill}
              quickPinOrPromote={quickPinOrPromote}
              startEditNode={startEditNode}
              deleteNode={deleteNode}
            />
          ) : (
            <Suspense fallback={<SkeletonRows rows={4} />}>
              <CategoryTreeGraph
                tree={categories}
                commandPreview={commandPreview}
                onSelectCategory={startEditNode}
              />
            </Suspense>
          )}
        </div>
      )}

      {!loading && tab === "merchants" && (
        <MerchantsPanel categories={categories} onDrillMerchant={openMerchantDrill} />
      )}

      {!loading && tab === "rules" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-2">
            <Segmented
              value={rulesView}
              onChange={setRulesView}
              items={[
                { value: "list", label: t.memoryRulesUi.viewList },
                { value: "graph", label: t.memoryRulesUi.viewGraph },
              ]}
            />
          </div>
          {rulesView === "graph" ? (
            <Suspense fallback={<SkeletonRows rows={4} />}>
              <RoutingGraphView
                merchants={rulesData.merchants}
                memories={rulesData.memories}
                catrules={rulesData.catrules}
                categories={categories}
                onSelectMerchant={setEditingMerchant}
                onSelectRule={handleGraphRuleSelect}
                onSelectCategory={startEditNode}
              />
            </Suspense>
          ) : (
            <div className="space-y-4">
              <MemoryRulesPanel
                categories={categories}
                merchants={rulesData.merchants}
                accounts={homeData.accounts}
                memories={rulesData.memories}
                onChanged={loadRulesData}
                editRule={editMemoryRule}
                onEditRuleCleared={() => setEditMemoryRule(null)}
              />
              <CategoryRulesPanel categories={categories} showGuardrails />
              <Panel>
                <PanelHeader
                  title={t.memoryRulesUi.lessonsTitle}
                  subtitle={`${rulesData.lessons.length}`}
                />
                {rulesData.lessons.length > 0 ? (
                  <div className="divide-y divide-rule text-xs">
                    {rulesData.lessons.map((les) => (
                      <div key={les.key} className="py-2 flex items-center justify-between gap-3">
                        <div className="min-w-0">
                          <span className="font-medium text-ink">
                            <bdi>{tr(les.note || les.was)}</bdi>
                          </span>
                          <span
                            className="text-faint mx-1.5 inline-block rtl:rotate-180"
                            aria-hidden="true"
                          >
                            →
                          </span>
                          <span className="text-brand">
                            <bdi>{tr(les.category || les.kind)}</bdi>
                          </span>
                          <span className="text-faint ms-2 num">
                            ({les.count} {t.learnedTimes})
                          </span>
                        </div>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => forgetLesson(les.key)}
                          className="text-faint hover:text-negative shrink-0"
                        >
                          {t.forget}
                        </button>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-faint">{t.learnedEmpty}</p>
                )}
              </Panel>
            </div>
          )}
        </div>
      )}

      {!loading && tab === "review" && (
        <CategoryReviewSection
          reviewData={reviewData}
          categories={categories}
          reviewChoices={reviewChoices}
          setReviewChoices={setReviewChoices}
          reviewSaveRule={reviewSaveRule}
          setReviewSaveRule={setReviewSaveRule}
          busy={busy}
          resolveReviewEntry={resolveReviewEntry}
          handleProposal={handleProposal}
        />
      )}

      <CategoryModals
        newOpen={newOpen}
        setNewOpen={setNewOpen}
        handleCreateCategory={handleCreateCategory}
        newNameEn={newNameEn}
        setNewNameEn={setNewNameEn}
        newNameAr={newNameAr}
        setNewNameAr={setNewNameAr}
        newParentId={newParentId}
        setNewParentId={setNewParentId}
        newLimit={newLimit}
        setNewLimit={setNewLimit}
        newPinned={newPinned}
        setNewPinned={setNewPinned}
        busy={busy}
        categories={categories}
        editingNode={editingNode}
        setEditingNode={setEditingNode}
        editForm={editForm}
        setEditForm={setEditForm}
        saveEditNode={saveEditNode}
        rebuildOpen={rebuildOpen}
        setRebuildOpen={setRebuildOpen}
        rebuildMonth={rebuildMonth}
        setRebuildMonth={setRebuildMonth}
        monthsList={monthsList}
        includeOwner={includeOwner}
        setIncludeOwner={setIncludeOwner}
        handleRebuild={handleRebuild}
        rebuildPreview={rebuildPreview}
        drillTarget={drillTarget}
        setDrillTarget={setDrillTarget}
        drillLoading={drillLoading}
        drillEntries={drillEntries}
        setEditingEntry={setEditingEntry}
      />

      <MerchantEditSheet
        merchant={editingMerchant}
        categories={categories}
        onClose={() => setEditingMerchant(null)}
        onDone={loadRulesData}
        onNotifyUndo={notifyUndo}
      />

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
            if (drillTarget) openDrill(drillTarget);
          }}
        />
      </Suspense>
    </div>
  );
}
