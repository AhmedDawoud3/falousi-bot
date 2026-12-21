import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { api, onDataChanged } from "../api/api.js";
import { useLanguage } from "../i18n/index.jsx";
import { IconEntries, IconSearch, IconSliders } from "../ui/Icons.jsx";
import {
  Badge,
  Button,
  EmptyState,
  ErrorBlock,
  Input,
  MoneyValue,
  Panel,
  Select,
  SkeletonRows,
} from "../ui/ui.jsx";
import { MerchantEditSheet } from "./MerchantEditSheet.jsx";
import { MerchantMergeModal } from "./MerchantMergeModal.jsx";
import { merchantName, merchantSecondary } from "./merchantLabel.js";

const merchantId = (m) => m?.id || m?.key || "";
const ruleTone = (mode) =>
  mode === "fixed" ? "positive" : mode === "mixed" || mode === "variable" ? "brand" : "neutral";

function matchesQuery(m, query) {
  if (!query) return true;
  const parts = [m.name, m.name_en, m.name_ar, m.store_type, m.category, ...(m.aliases || [])];
  return parts.filter(Boolean).join(" ").toLowerCase().includes(query);
}

function sortMerchants(list, sortBy) {
  const copy = [...list];
  if (sortBy === "count") return copy.sort((a, b) => (b.count || 0) - (a.count || 0));
  if (sortBy === "recent") {
    return copy.sort((a, b) => String(b.last_date || "").localeCompare(String(a.last_date || "")));
  }
  return copy.sort((a, b) => (b.total_pt || 0) - (a.total_pt || 0));
}

function MerchantRow({ merchant, checked, lang, t, onToggle, onEdit, onDrill }) {
  const primary = merchantName(merchant, lang);
  const secondary = merchantSecondary(merchant, lang);
  const aliases = Array.isArray(merchant.aliases) ? merchant.aliases.filter(Boolean) : [];
  const extra = Math.max(0, aliases.length - 4);
  const mode = merchant.rule_mode || "auto";
  const onKey = (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onEdit();
    }
  };
  return (
    <div className="px-4 py-3 hover:bg-raised/40 transition-colors flex items-start gap-3">
      <input
        type="checkbox"
        checked={checked}
        onChange={onToggle}
        onClick={(e) => e.stopPropagation()}
        aria-label={primary}
        className="mt-1 w-4 h-4 accent-brand shrink-0 cursor-pointer"
      />
      <div
        role="button"
        tabIndex={0}
        onClick={onEdit}
        onKeyDown={onKey}
        className="min-w-0 flex-1 flex flex-wrap items-start justify-between gap-3 cursor-pointer"
      >
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-sm font-semibold text-ink">
              <bdi>{primary}</bdi>
            </span>
            {secondary && (
              <span className="text-xs text-muted">
                <bdi>{secondary}</bdi>
              </span>
            )}
            {merchant.store_type && (
              <Badge tone="neutral">
                <bdi>{merchant.store_type}</bdi>
              </Badge>
            )}
            <Badge tone={ruleTone(mode)}>{t.merchantRulesUi.modes[mode] || mode}</Badge>
          </div>
          {aliases.length > 0 && (
            <div className="flex flex-wrap items-center gap-1">
              {aliases.slice(0, 4).map((a) => (
                <span key={a} className="px-1.5 py-0.5 rounded bg-raised text-[11px] text-muted">
                  <bdi>{a}</bdi>
                </span>
              ))}
              {extra > 0 && <span className="text-[11px] text-faint num">+{extra}</span>}
            </div>
          )}
          <div className="text-xs text-faint flex flex-wrap items-center gap-x-2">
            <span className="num">{t.merchantsUi.visits(merchant.count || 0)}</span>
            {merchant.last_date && (
              <span className="num" dir="ltr">
                · {merchant.last_date}
              </span>
            )}
            {merchant.category && (
              <span>
                · <bdi>{merchant.category}</bdi>
              </span>
            )}
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <MoneyValue pt={merchant.total_pt || 0} className="text-sm font-semibold text-ink" />
          <Button
            size="xs"
            variant="ghost"
            onClick={(e) => {
              e.stopPropagation();
              onDrill();
            }}
            title={t.merchantsUi.viewEntries}
            aria-label={t.merchantsUi.viewEntries}
          >
            <IconEntries className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">{t.merchantsUi.viewEntries}</span>
          </Button>
        </div>
      </div>
    </div>
  );
}

export function MerchantsPanel({ categories, onDrillMerchant }) {
  const { lang, t } = useLanguage();
  const [merchants, setMerchants] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState("spend");
  const [selectedIds, setSelectedIds] = useState([]);
  const [editing, setEditing] = useState(null);
  const [mergeModal, setMergeModal] = useState(null);
  const [scanning, setScanning] = useState(false);
  const ui = t.merchantsUi;

  const load = useCallback(async () => {
    try {
      setError("");
      const res = await api("merchants");
      setMerchants(res?.merchants || []);
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [t.loadFailed]);

  useEffect(() => {
    load();
    return onDataChanged(load);
  }, [load]);

  const notifyUndo = useCallback(
    (msg, runId) => {
      const undo = async () => {
        try {
          await api(`runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
          toast.success(t.undone);
          await load();
        } catch {
          toast.error(t.chatUi.failed);
        }
      };
      toast.success(msg, {
        duration: runId ? 5500 : 2500,
        action: runId ? { label: t.undo, onClick: undo } : undefined,
      });
    },
    [load, t.chatUi.failed, t.undo, t.undone],
  );

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return sortMerchants(
      merchants.filter((m) => matchesQuery(m, q)),
      sortBy,
    );
  }, [merchants, search, sortBy]);
  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds]);
  const selectedMerchants = useMemo(
    () => merchants.filter((m) => selectedSet.has(merchantId(m))),
    [merchants, selectedSet],
  );
  const toggleSelected = (id) =>
    setSelectedIds((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  async function scanDuplicates() {
    setScanning(true);
    try {
      const res = await api("merchants/duplicates", { method: "POST" });
      setMergeModal({ mode: "clusters", clusters: res?.clusters || [] });
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setScanning(false);
    }
  }

  async function handleMerged({ close, clearSelection } = {}) {
    if (clearSelection) setSelectedIds([]);
    if (close) setMergeModal(null);
    await load();
  }

  return (
    <div className="space-y-4">
      <Panel padding="p-3.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative flex-1 min-w-[200px]">
            <IconSearch className="w-4 h-4 text-faint pointer-events-none absolute top-1/2 -translate-y-1/2 start-2.5" />
            <Input
              compact
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={ui.searchPlaceholder}
              className="ps-8"
            />
          </div>
          <Select
            compact
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            aria-label={ui.sortLabel}
            className="w-36"
          >
            <option value="spend">{ui.sort.spend}</option>
            <option value="count">{ui.sort.count}</option>
            <option value="recent">{ui.sort.recent}</option>
          </Select>
          <Button
            size="sm"
            variant="secondary"
            disabled={scanning || loading}
            onClick={scanDuplicates}
          >
            <IconSliders className="w-3.5 h-3.5" />
            <span>{scanning ? ui.scanning : ui.scanMerge}</span>
          </Button>
        </div>
        {selectedMerchants.length >= 2 && (
          <div className="mt-3 pt-3 border-t border-rule flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-medium text-ink num">
              {ui.selectedCount(selectedMerchants.length)}
            </span>
            <div className="flex items-center gap-2">
              <Button size="xs" variant="ghost" onClick={() => setSelectedIds([])}>
                {ui.clearSelection}
              </Button>
              <Button size="xs" variant="primary" onClick={() => setMergeModal({ mode: "manual" })}>
                {ui.mergeSelected}
              </Button>
            </div>
          </div>
        )}
      </Panel>

      {error && <ErrorBlock message={error} onRetry={load} />}
      {loading && <SkeletonRows rows={5} />}
      {!loading && !merchants.length && <EmptyState message={ui.empty} />}
      {!loading && merchants.length > 0 && !visible.length && <EmptyState message={ui.noMatches} />}
      {!loading && visible.length > 0 && (
        <Panel padding="p-0">
          <div className="px-4 py-2 border-b border-rule text-[11px] text-faint num">
            {ui.statsSummary(visible.length)}
          </div>
          <div className="divide-y divide-rule">
            {visible.map((m) => (
              <MerchantRow
                key={merchantId(m)}
                merchant={m}
                checked={selectedSet.has(merchantId(m))}
                lang={lang}
                t={t}
                onToggle={() => toggleSelected(merchantId(m))}
                onEdit={() => setEditing(m)}
                onDrill={() => onDrillMerchant?.(m)}
              />
            ))}
          </div>
        </Panel>
      )}
      <MerchantEditSheet
        merchant={editing}
        categories={categories}
        onClose={() => setEditing(null)}
        onDone={load}
        onNotifyUndo={notifyUndo}
      />
      <MerchantMergeModal
        modal={mergeModal}
        merchants={merchants}
        selectedMerchants={selectedMerchants}
        onClose={() => setMergeModal(null)}
        onMerged={handleMerged}
        onNotifyUndo={notifyUndo}
      />
    </div>
  );
}
