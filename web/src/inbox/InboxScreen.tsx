import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { api, onDataChanged, openTrace } from "@/api/api";
import { useLanguage } from "@/i18n";
import type { Proposal } from "@/types/domain";
import { IconTrash } from "@/ui/Icons";
import {
  Badge,
  Button,
  EmptyState,
  ErrorBlock,
  PageHeader,
  Panel,
  PanelHeader,
  ProgressBar,
  ProposalDetails,
  SkeletonRows,
} from "@/ui/ui";

interface InboxProposal extends Proposal {
  reason?: string;
}

interface InboxFollowup {
  id: string;
  task?: string;
  date?: string;
  hour?: number;
}

interface InboxNote {
  id: string;
  text?: string;
}

interface InboxRun {
  id: string;
  trigger?: string;
  undone?: boolean;
  trace?: string;
  summary?: string;
  changes?: number;
}

interface InboxResponse {
  usage?: {
    usd?: number;
    cap?: number;
    over?: boolean;
  };
  insight?: string;
  proposals?: InboxProposal[];
  followups?: InboxFollowup[];
  notes?: InboxNote[];
  runs?: InboxRun[];
}

export function InboxScreen() {
  const { t, tr } = useLanguage();
  const [data, setData] = useState<InboxResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      const res = await api<InboxResponse>("inbox");
      setData(res);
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

  async function actProposal(id: string, action: "approve" | "reject") {
    setBusyId(id);
    try {
      await api(`proposals/${encodeURIComponent(id)}/${action}`, { method: "POST" });
      load();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusyId("");
    }
  }

  async function undoRun(id: string) {
    setBusyId(id);
    try {
      await api(`runs/${encodeURIComponent(id)}/undo`, { method: "POST" });
      load();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusyId("");
    }
  }

  async function cancelFollowup(id: string) {
    setBusyId(id);
    try {
      await api(`followups/${encodeURIComponent(id)}`, { method: "DELETE" });
      load();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusyId("");
    }
  }

  async function deleteNote(id: string) {
    setBusyId(id);
    try {
      await api(`notes/${encodeURIComponent(id)}`, { method: "DELETE" });
      load();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusyId("");
    }
  }

  if (loading && !data) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.inbox} />
        <Panel>
          <SkeletonRows rows={5} />
        </Panel>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.inbox} />
        <ErrorBlock message={error} onRetry={load} />
      </div>
    );
  }

  const inbox: InboxResponse = data || {};
  const usage = inbox.usage || {};
  const proposals = inbox.proposals || [];
  const followups = inbox.followups || [];
  const notes = inbox.notes || [];
  const runs = inbox.runs || [];

  const usdSpent = Number(usage.usd || 0);
  const usdCap = Number(usage.cap || 75);

  return (
    <div className="space-y-5">
      <PageHeader title={t.nav.inbox} subtitle={t.navDesc.inbox} />

      {/* Monthly AI Budget Meter & Insight */}
      <Panel>
        <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
          <span className="text-sm font-medium text-ink">{t.aiUsage}</span>
          <span className="num text-sm font-semibold text-ink" dir="ltr">
            ${usdSpent.toFixed(2)} / ${usdCap.toFixed(0)}
          </span>
        </div>
        <ProgressBar
          value={usdSpent}
          max={Math.max(1, usdCap)}
          tone={usage.over ? "negative" : usdSpent / usdCap > 0.85 ? "warning" : "brand"}
        />
        {inbox.insight && (
          <div className="mt-3.5 pt-3 border-t border-rule text-sm">
            <span className="text-brand font-medium me-2">{t.insight}:</span>
            <span className="text-muted">{tr(inbox.insight)}</span>
          </div>
        )}
      </Panel>

      {/* Open Proposals */}
      <Panel>
        <PanelHeader title={t.proposals} subtitle={t.proposalsDesc} />
        {proposals.length > 0 ? (
          <div className="space-y-3">
            {proposals.map((prop) => (
              <div
                key={prop.id}
                className="border border-border rounded-panel p-4 space-y-3 bg-ground/40"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Badge tone="brand">{t.chatUi.types[prop.type] || prop.type}</Badge>
                  <div className="flex items-center gap-2">
                    <Button
                      size="xs"
                      variant="ghost"
                      disabled={busyId === prop.id}
                      onClick={() => actProposal(prop.id, "reject")}
                    >
                      {t.reject}
                    </Button>
                    <Button
                      size="xs"
                      variant="primary"
                      disabled={busyId === prop.id}
                      onClick={() => actProposal(prop.id, "approve")}
                    >
                      {t.approve}
                    </Button>
                  </div>
                </div>
                {prop.reason && <p className="text-sm text-ink">{tr(prop.reason)}</p>}
                <ProposalDetails proposal={prop} />
              </div>
            ))}
          </div>
        ) : (
          <EmptyState message={t.noProposals} />
        )}
      </Panel>

      {/* Followups & Agent Notes */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
        <Panel>
          <PanelHeader title={t.checkIns} subtitle={t.checkInsDesc} />
          {followups.length > 0 ? (
            <div className="divide-y divide-rule">
              {followups.map((item) => (
                <div key={item.id} className="py-2.5 flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-sm text-ink">{tr(item.task)}</p>
                    <div className="text-xs text-faint num mt-0.5" dir="ltr">
                      {item.date} · {String(item.hour ?? 9).padStart(2, "0")}:00
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={busyId === item.id}
                    onClick={() => cancelFollowup(item.id)}
                    aria-label={t.cancel}
                    className="p-1.5 text-faint hover:text-negative pressable shrink-0"
                  >
                    <IconTrash />
                  </button>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState message={t.noCheckIns} />
          )}
        </Panel>

        <Panel>
          <PanelHeader title={t.learnedNotes} />
          {notes.length > 0 ? (
            <div className="divide-y divide-rule">
              {notes.map((n) => (
                <div key={n.id} className="py-2.5 flex items-start justify-between gap-3">
                  <p className="text-sm text-ink">{tr(n.text)}</p>
                  <button
                    type="button"
                    disabled={busyId === n.id}
                    onClick={() => deleteNote(n.id)}
                    aria-label={t.forget}
                    className="text-xs text-faint hover:text-negative shrink-0"
                  >
                    {t.forget}
                  </button>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState message={t.noNotes} />
          )}
        </Panel>
      </div>

      {/* Reversible Agent Run Log */}
      <Panel>
        <PanelHeader title={t.agentRuns} subtitle={t.agentRunsDesc} />
        {runs.length > 0 ? (
          <div className="divide-y divide-rule">
            {runs.map((run) => (
              <div key={run.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs text-faint">{run.trigger}</span>
                    {run.undone && <Badge tone="neutral">{t.undone}</Badge>}
                    {run.trace && (
                      <button
                        type="button"
                        onClick={() => run.trace && openTrace(run.trace)}
                        className="text-xs text-brand hover:underline"
                      >
                        {t.tracesUi.open}{" "}
                        <span className="inline-block rtl:rotate-180" aria-hidden="true">
                          ↗
                        </span>
                      </button>
                    )}
                  </div>
                  <p className="text-sm text-ink">{tr(run.summary)}</p>
                </div>
                {!run.undone && (run.changes || 0) > 0 && (
                  <Button
                    size="xs"
                    variant="secondary"
                    disabled={busyId === run.id}
                    onClick={() => undoRun(run.id)}
                  >
                    {t.undo}
                  </Button>
                )}
              </div>
            ))}
          </div>
        ) : (
          <EmptyState message={t.noRuns} />
        )}
      </Panel>
    </div>
  );
}
