import { toast } from "sonner";
import { api, emitEntryEnriched, emitEntryRemoved, emitEntrySaved } from "../api/api.js";
import { getDataMode } from "../api/dataMode.js";
import { egp } from "../ui/money.js";

/**
 * Emit an immediate UI list prepend, optionally show an undoable save toast ("Saved: 400 – Delta"),
 * and poll GET /api/entries/:id at ~2s and ~6s until background category enrichment lands.
 */
export function announceSavedEntry(res, t, tr, { showToast = true } = {}) {
  const entry = res?.entry;
  if (!entry?.id) return;
  emitEntrySaved(entry);

  const amountText = egp(entry.amount_pt ?? 0);
  const rawLabel = res?.understood?.merchant || entry.merchant || entry.note || "";
  const label = rawLabel ? tr(rawLabel) : "";
  const message = t.savedToast(amountText, label);
  const runId = res?.undo?.run_id;

  if (showToast) {
    toast.success(message, {
      duration: runId ? 4500 : 2500,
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
        const got = await api(`entries/${encodeURIComponent(entry.id)}`);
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
