import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { api, onDataChanged } from "../api/api.js";
import { useLanguage } from "../i18n/index.jsx";
import { fromEgpInput } from "../ui/money.js";
import { ErrorBlock, SkeletonRows } from "../ui/ui.jsx";
import { CategoryRulesPanel } from "./CategoryRulesPanel.jsx";
import { CategoryAnalyticsGrid } from "./CategoryVisualizations.jsx";

const EditEntrySheet = lazy(() =>
  import("../entries/EntrySheet.jsx").then((m) => ({ default: m.EditEntrySheet })),
);

import { AnalyticsFilterBar, CategoriesHeader } from "./CategoriesHeader.jsx";
import { CategoryModals, UndoActionButton } from "./CategoryModals.jsx";
import { CategoryReviewSection, CategoryTreeSection } from "./CategoryTreeSections.jsx";
import { MerchantsPanel } from "./MerchantsPanel.jsx";

export function CategoriesScreen() {
  const { t } = useLanguage();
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
      const res = await api(`categories/${encodeURIComponent(node.id || node.key)}`, {
        method: "PATCH",
        body: patch,
      });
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
      const res = await api("categories/delete", {
        method: "POST",
        body: { path: node.canonical || node.id },
      });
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
      const res = await api(`categories/review/${encodeURIComponent(entry.id)}/resolve`, {
        method: "POST",
        body: payload,
      });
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
      )}

      {!loading && tab === "merchants" && (
        <MerchantsPanel categories={categories} onDrillMerchant={openMerchantDrill} />
      )}

      {!loading && tab === "rules" && <CategoryRulesPanel categories={categories} showGuardrails />}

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
