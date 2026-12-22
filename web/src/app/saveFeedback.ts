import { toast } from "sonner";
import { api, emitEntryEnriched, emitEntryRemoved, emitEntrySaved } from "@/api/api";
import { getDataMode } from "@/api/dataMode";
import type { Dict, Entry } from "@/types/domain";
import { egp } from "@/ui/money";

export interface SavedResponse {
  entry?: Entry;
  understood?: Record<string, unknown>;
  undo?: { run_id?: string };
}

/**
 * Emit an immediate UI list prepend, optionally show an undoable save toast ("Saved: 400 – Delta"),
 * and poll GET /api/entries/:id at ~2s and ~6s until background category enrichment lands.
 */
export function announceSavedEntry(
  res: SavedResponse | null | undefined,
  t: Dict,
  tr: (v: unknown) => string,
  { showToast = true }: { showToast?: boolean } = {},
): void {
  const entry = res?.entry;
  if (!entry?.id) return;
  emitEntrySaved(entry);

  const amountText = egp(entry.amount_pt ?? 0);
  const rawLabel = (res?.understood?.merchant as string) || entry.merchant || entry.note || "";
  const label = rawLabel ? tr(rawLabel) : "";
  const message = t.savedToast(amountText, label);
  const runId = res?.undo?.run_id;

  const isRule =
    res?.understood?.memory_source === "rule" ||
    res?.understood?.category_source === "rule" ||
    entry.memory_source === "rule" ||
    entry.category_source === "rule";
  const ruleReason = String(
    res?.understood?.memory_reason ||
      res?.understood?.category_reason ||
      entry.memory_reason ||
      entry.category_reason ||
      "",
  );

  if (showToast) {
    toast.success(message, {
      duration: runId ? 4500 : 2500,
      description: isRule
        ? ruleReason
          ? `${t.rememberedBadge} · ${ruleReason}`
          : t.rememberedBadge
        : undefined,
      action: runId
        ? {
            label: t.undo,
            onClick: async () => {
              try {
                await api(`runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
                emitEntryRemoved(entry.id);
              } catch {
                toast.error(t.chatUi?.failed || t.retry);
              }
            },
          }
        : undefined,
    });
  }

  if (!getDataMode() && !entry.category && entry.kind === "free") {
    let done = false;
    const pollOnce = async () => {
      if (done) return;
      try {
        const got = await api<{ entry?: Entry }>(`entries/${encodeURIComponent(entry.id)}`);
        if (got?.entry?.category) {
          done = true;
          emitEntryEnriched(got.entry);
        }
      } catch {
        // Transient fetch errors are covered by the next poll or reload.
      }
    };
    if (typeof window !== "undefined") {
      window.setTimeout(pollOnce, 2000);
      window.setTimeout(pollOnce, 6000);
    }
  }
}
