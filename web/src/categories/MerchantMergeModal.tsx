import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { api } from "@/api/api";
import { useLanguage } from "@/i18n";
import type { Dict, Language } from "@/types/domain";
import { IconCheck } from "@/ui/Icons";
import { Sheet } from "@/ui/Overlays";
import { Badge, Button, EmptyState, MoneyValue } from "@/ui/ui";
import type { MerchantRecord } from "./MerchantEditSheet";
import { merchantName, merchantSecondary } from "./merchantLabel";

export type MerchantRef = string | MerchantRecord;

export interface MergeCluster {
  target: MerchantRef;
  sources?: MerchantRef[];
  name_en?: string;
  name_ar?: string;
  confidence?: number;
  affected_entries?: number;
  reason?: string;
}

export type MergeModalState =
  | { mode: "clusters"; clusters?: MergeCluster[] }
  | { mode: "manual" }
  | null;

interface MergeResponse {
  merged?: number;
  updated_entries?: number;
  undo?: { run_id?: string };
}

const idOf = (ref?: MerchantRef | null): string =>
  typeof ref === "string" ? ref : ref?.id || ref?.key || "";
const sourcesFor = (list: MerchantRef[] | undefined, target: string): string[] =>
  (list || []).map(idOf).filter((id) => id && id !== target);
const postMerge = (sourceIds: string[], targetId: string) =>
  api<MergeResponse>("merchants/merge", {
    method: "POST",
    body: { source_ids: sourceIds, target_id: targetId },
  });

function resolveMerchant(
  ref: MerchantRef,
  merchantMap: Map<string, MerchantRecord>,
  overlay: MergeCluster | null = null,
): MerchantRecord {
  const id = idOf(ref);
  const found: MerchantRecord = merchantMap.get(id) || { id, key: id, name: id };
  const base = typeof ref === "object" && ref ? { ...found, ...ref } : found;
  if (!overlay) return base;
  return {
    ...base,
    name_en: overlay.name_en || base.name_en,
    name_ar: overlay.name_ar || base.name_ar,
  };
}

function confidencePct(value: number | undefined): number | null {
  const num = Number(value);
  if (!Number.isFinite(num) || num <= 0) return null;
  return num <= 1 ? Math.round(num * 100) : Math.round(num);
}

function ClusterCard({
  cluster,
  merchantMap,
  lang,
  ui,
  busy,
  onMerge,
}: {
  cluster: MergeCluster;
  merchantMap: Map<string, MerchantRecord>;
  lang: Language;
  ui: Dict;
  busy: boolean;
  onMerge: () => void;
}) {
  const target = resolveMerchant(cluster.target, merchantMap, cluster);
  const sources = (cluster.sources || []).map((s) => resolveMerchant(s, merchantMap));
  const secondary = merchantSecondary(target, lang);
  const pct = confidencePct(cluster.confidence);
  return (
    <div className="rounded-panel border border-border bg-ground/60 p-3.5 space-y-2">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge tone="positive">{ui.targetLabel}</Badge>
            <span className="text-sm font-semibold text-ink">
              <bdi>{merchantName(target, lang)}</bdi>
            </span>
            {secondary && (
              <span className="text-xs text-muted">
                <bdi>{secondary}</bdi>
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="text-faint">{ui.sourcesLabel}:</span>
            {sources.map((src) => (
              <Badge key={idOf(src)} tone="warning">
                <bdi>{merchantName(src, lang)}</bdi>
              </Badge>
            ))}
          </div>
        </div>
        <Button size="xs" variant="primary" disabled={busy || !sources.length} onClick={onMerge}>
          <IconCheck className="w-3.5 h-3.5" />
          <span>{ui.mergeOne}</span>
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        {pct != null && <Badge tone="brand">{ui.confidence(pct)}</Badge>}
        {(cluster.affected_entries || 0) > 0 && (
          <span className="num">{ui.affectedEntries(cluster.affected_entries)}</span>
        )}
        {cluster.reason && <span className="text-faint">{cluster.reason}</span>}
      </div>
    </div>
  );
}

function ManualMergeBody({
  items,
  targetId,
  onPickTarget,
  lang,
  ui,
}: {
  items: MerchantRecord[];
  targetId: string;
  onPickTarget: (id: string) => void;
  lang: Language;
  ui: Dict;
}) {
  return (
    <div className="space-y-3">
      <div className="text-xs text-muted">{ui.pickTarget}</div>
      <div className="divide-y divide-rule rounded-panel border border-border overflow-hidden">
        {items.map((item) => {
          const id = idOf(item);
          const cls = id === targetId ? "bg-brand-soft/40" : "bg-surface hover:bg-raised/60";
          const secondary = merchantSecondary(item, lang);
          return (
            <label
              key={id}
              className={`flex items-center justify-between gap-3 px-3.5 py-2.5 cursor-pointer ${cls}`}
            >
              <div className="flex items-center gap-2.5 min-w-0">
                <input
                  type="radio"
                  name="merchant-merge-target"
                  checked={id === targetId}
                  onChange={() => onPickTarget(id)}
                  className="accent-brand shrink-0"
                />
                <div className="min-w-0">
                  <div className="text-sm font-medium text-ink truncate">
                    <bdi>{merchantName(item, lang)}</bdi>
                  </div>
                  {secondary && (
                    <div className="text-xs text-faint truncate">
                      <bdi>{secondary}</bdi>
                    </div>
                  )}
                </div>
              </div>
              <div className="text-end shrink-0 text-xs">
                <MoneyValue pt={item.total_pt || 0} className="font-semibold text-ink" />
                <div className="text-faint num">{ui.visits(item.count || 0)}</div>
              </div>
            </label>
          );
        })}
      </div>
      <p className="text-xs text-faint">{ui.willMergeInto(Math.max(0, items.length - 1))}</p>
    </div>
  );
}

export interface MerchantMergeModalProps {
  modal: MergeModalState;
  merchants?: MerchantRecord[];
  selectedMerchants?: MerchantRecord[];
  onClose?: () => void;
  onMerged?: (opts?: { close?: boolean; clearSelection?: boolean }) => Promise<void> | void;
  onNotifyUndo?: (msg: string, runId?: string) => void;
}

export function MerchantMergeModal({
  modal,
  merchants,
  selectedMerchants,
  onClose,
  onMerged,
  onNotifyUndo,
}: MerchantMergeModalProps) {
  const { lang, t } = useLanguage();
  const [clusters, setClusters] = useState<MergeCluster[]>([]);
  const [targetId, setTargetId] = useState("");
  const [busy, setBusy] = useState(false);
  const ui = t.merchantsUi;
  const merchantMap = useMemo(
    () => new Map((merchants || []).map((m) => [idOf(m), m])),
    [merchants],
  );

  useEffect(() => {
    if (!modal) return;
    if (modal.mode === "clusters") setClusters(modal.clusters || []);
    else {
      const sorted = [...(selectedMerchants || [])].sort(
        (a, b) => (b.count || 0) - (a.count || 0) || (b.total_pt || 0) - (a.total_pt || 0),
      );
      setTargetId(idOf(sorted[0]));
    }
  }, [modal, selectedMerchants]);

  async function runBusy(fn: () => Promise<void>) {
    setBusy(true);
    try {
      await fn();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  const mergeOne = (cluster: MergeCluster, idx: number) =>
    runBusy(async () => {
      const target = idOf(cluster.target);
      const sourceIds = sourcesFor(cluster.sources, target);
      if (!target || !sourceIds.length) return;
      const res = await postMerge(sourceIds, target);
      const next = clusters.filter((_, i) => i !== idx);
      setClusters(next);
      const msg = ui.mergedToast(res?.merged ?? sourceIds.length, res?.updated_entries ?? 0);
      onNotifyUndo?.(msg, res?.undo?.run_id);
      await onMerged?.({ close: next.length === 0 });
    });

  const mergeAll = () =>
    runBusy(async () => {
      let done = 0;
      let lastRunId = "";
      for (const c of clusters) {
        const target = idOf(c.target);
        const sourceIds = sourcesFor(c.sources, target);
        if (!target || !sourceIds.length) continue;
        const res = await postMerge(sourceIds, target);
        done += 1;
        lastRunId = res?.undo?.run_id || lastRunId;
      }
      onNotifyUndo?.(ui.mergedAllToast(done), lastRunId);
      setClusters([]);
      await onMerged?.({ close: true });
    });

  const mergeManual = () =>
    runBusy(async () => {
      const sourceIds = sourcesFor(selectedMerchants, targetId);
      if (!targetId || !sourceIds.length) return;
      const res = await postMerge(sourceIds, targetId);
      const msg = ui.mergedToast(res?.merged ?? sourceIds.length, res?.updated_entries ?? 0);
      onNotifyUndo?.(msg, res?.undo?.run_id);
      await onMerged?.({ close: true, clearSelection: true });
    });

  const isManual = modal?.mode === "manual";
  const footer =
    isManual || clusters.length > 1 ? (
      <div className="flex items-center justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onClose}>
          {isManual ? t.cancel : t.close}
        </Button>
        <Button
          size="sm"
          variant="primary"
          disabled={busy || (isManual && !targetId)}
          onClick={isManual ? mergeManual : mergeAll}
        >
          {isManual ? ui.mergeOne : ui.mergeAll(clusters.length)}
        </Button>
      </div>
    ) : null;

  return (
    <Sheet
      open={Boolean(modal)}
      onClose={onClose}
      title={isManual ? ui.manualMergeTitle : ui.mergeTitle}
      subtitle={isManual ? undefined : ui.mergeSubtitle}
      size="lg"
      footer={footer}
    >
      {isManual ? (
        <ManualMergeBody
          items={selectedMerchants || []}
          targetId={targetId}
          onPickTarget={setTargetId}
          lang={lang}
          ui={ui}
        />
      ) : clusters.length === 0 ? (
        <EmptyState message={ui.noDuplicates} />
      ) : (
        <div className="space-y-3">
          {clusters.map((cluster, idx) => (
            <ClusterCard
              key={`${idOf(cluster.target)}-${idx}`}
              cluster={cluster}
              merchantMap={merchantMap}
              lang={lang}
              ui={ui}
              busy={busy}
              onMerge={() => mergeOne(cluster, idx)}
            />
          ))}
        </div>
      )}
    </Sheet>
  );
}
