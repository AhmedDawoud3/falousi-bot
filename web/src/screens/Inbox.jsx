import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { useLanguage } from "../i18n.jsx";
import { api, openTrace } from "../lib.js";
import { ProposalDetails } from "./Chat.jsx";
import {
  Badge,
  Button,
  EmptyState,
  Panel,
  Section,
  Skeleton,
} from "../ui.jsx";

export function Inbox({ onProposalsCount }) {
  const { t, tr } = useLanguage();
  const [data, setData] = useState(null);

  const load = useCallback(() => {
    api("inbox")
      .then((res) => {
        setData(res);
        onProposalsCount?.((res.proposals || []).length);
      })
      .catch(() => {});
  }, [onProposalsCount]);

  useEffect(() => {
    load();
    const handler = () => load();
    window.addEventListener("falousi:data-changed", handler);
    return () => window.removeEventListener("falousi:data-changed", handler);
  }, [load]);

  if (!data) {
    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-6"><Panel><Skeleton rows={4} /></Panel></div>
        <div className="lg:col-span-6"><Panel><Skeleton rows={4} /></Panel></div>
      </div>
    );
  }

  async function decide(id, action) {
    try {
      await api(`proposals/${id}/${action}`, { method: "POST" });
      toast.success(t.saved);
      load();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  async function undo(id) {
    try {
      await api(`runs/${id}/undo`, { method: "POST" });
      toast.success(t.undone);
      load();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  const proposals = data.proposals || [];
  const runs = data.runs || [];
  const notes = data.notes || [];
  const checkIns = data.followups || [];

  async function cancelCheckIn(id) {
    try {
      await api(`followups/${id}`, { method: "DELETE" });
      toast.success(t.checkInCancelled);
      load();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }
  const usage = data.usage;
  const usagePct = usage?.cap_usd
    ? Math.min(100, Math.round(((usage.spent_usd || 0) / usage.cap_usd) * 100))
    : 0;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      {/* Left column: Open Proposals + Agent Memory Notes */}
      <div className="lg:col-span-6 space-y-4">
        <Section
          title={t.proposals}
          description={t.proposalsDesc}
          action={
            proposals.length > 0 && (
              <Badge tone="brand" className="num">
                {proposals.length}
              </Badge>
            )
          }
        >
          {proposals.length === 0 ? (
            <EmptyState message={t.noProposals} />
          ) : (
            <div className="space-y-3">
              {proposals.map((proposal) => (
                <div
                  key={proposal.id}
                  className="p-3.5 rounded-md bg-raised border border-rule space-y-2.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <Badge tone="brand">{t.chatUi.types[proposal.type] || proposal.type}</Badge>
                  </div>
                  <p className="text-[13px] font-medium text-ink leading-relaxed">
                    {tr(proposal.reason)}
                  </p>
                  {proposal.payload && Object.keys(proposal.payload).length > 0 && (
                    <ProposalDetails type={proposal.type} payload={proposal.payload} />
                  )}
                  <div className="flex items-center gap-2 pt-1">
                    <Button size="sm" variant="brand" onClick={() => decide(proposal.id, "approve")}>
                      {t.approve}
                    </Button>
                    <Button size="sm" variant="secondary" onClick={() => decide(proposal.id, "reject")}>
                      {t.reject}
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section title={t.checkIns} description={t.checkInsDesc}>
          {checkIns.length === 0 ? (
            <EmptyState message={t.noCheckIns} />
          ) : (
            <div className="divide-y divide-rule">
              {checkIns.map((item) => (
                <div key={item.id} className="py-2.5 first:pt-0 last:pb-0 flex items-start justify-between gap-3 text-xs">
                  <Badge tone="neutral" className="num shrink-0">
                    {item.date} {String(item.hour).padStart(2, "0")}:00
                  </Badge>
                  <span className="text-ink flex-1">{tr(item.task)}</span>
                  <Button variant="ghost" size="xs" onClick={() => cancelCheckIn(item.id)}>
                    {t.cancel}
                  </Button>
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section title={t.agentNotes}>
          {notes.length === 0 ? (
            <EmptyState message={t.noNotes} />
          ) : (
            <div className="divide-y divide-rule">
              {notes.map((note) => (
                <div key={note.key} className="py-2.5 first:pt-0 last:pb-0 flex items-start justify-between gap-3 text-xs">
                  <Badge tone="neutral" className="num">
                    {note.key}
                  </Badge>
                  <span className="text-ink flex-1 text-end">{tr(note.text)}</span>
                </div>
              ))}
            </div>
          )}
        </Section>
      </div>

      {/* Right column: Reversible Activity Log + Monthly AI Spend Meter */}
      <div className="lg:col-span-6 space-y-4">
        <Section title={t.agentRuns} description={t.agentRunsDesc}>
          {runs.length === 0 ? (
            <EmptyState message={t.noRuns} />
          ) : (
            <div className="divide-y divide-rule">
              {runs.map((run) => (
                <div
                  key={run.id}
                  className="py-3 first:pt-0 last:pb-0 flex items-start justify-between gap-3"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex items-center gap-2">
                      <Badge tone="neutral" className="num">
                        {run.trigger}
                      </Badge>
                      {run.undone && <Badge tone="wait">{t.undone}</Badge>}
                    </div>
                    <p className="text-xs text-ink leading-relaxed">{tr(run.summary)}</p>
                  </div>
                  {run.trace && (
                    <Button variant="ghost" size="xs" onClick={() => openTrace(run.trace)}>
                      {t.tracesUi.open}
                    </Button>
                  )}
                  {run.can_undo && !run.undone && (
                    <Button variant="secondary" size="xs" onClick={() => undo(run.id)}>
                      {t.undo}
                    </Button>
                  )}
                </div>
              ))}
            </div>
          )}
        </Section>

        {usage && (
          <Section title={t.aiUsage}>
            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs num">
                <span className="text-muted">{usage.month}</span>
                <span className="font-semibold text-ink" dir="ltr">
                  ${Number(usage.spent_usd || 0).toFixed(2)} / ${Number(usage.cap_usd || 75).toFixed(2)}
                </span>
              </div>
              <div className="h-2 rounded-full bg-raised border border-rule overflow-hidden">
                <div
                  className="h-full bg-brand transition-[width]"
                  style={{ width: `${usagePct}%` }}
                />
              </div>
            </div>
          </Section>
        )}
      </div>
    </div>
  );
}
