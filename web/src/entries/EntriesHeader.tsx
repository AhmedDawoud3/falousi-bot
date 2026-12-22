import { toast } from "sonner";
import { api } from "@/api/api";
import { useLanguage } from "@/i18n";
import type { TabId } from "@/types/domain";
import { IconDownload, IconImport, IconPlus } from "@/ui/Icons";
import { egp, formatNumber } from "@/ui/money";
import { Button, DividedStrip, PageHeader } from "@/ui/ui";
import type { EntrySummary } from "./entryFilters";

export interface EntriesHeaderProps {
  filteredCount: number;
  uncategorizedCount: number;
  categorizing: boolean;
  setCategorizing: (val: boolean) => void;
  month: string;
  showUndoToast: (label: string, runId?: string) => void;
  onNavigate: (tab: TabId) => void;
  onOpenNewEntry: () => void;
  summary: EntrySummary;
}

export function EntriesHeader({
  filteredCount,
  uncategorizedCount,
  categorizing,
  setCategorizing,
  month,
  showUndoToast,
  onNavigate,
  onOpenNewEntry,
  summary,
}: EntriesHeaderProps) {
  const { t } = useLanguage();
  return (
    <>
      <PageHeader
        title={t.nav.entries}
        subtitle={t.navDesc.entries}
        meta={t.filteredCount(filteredCount)}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {uncategorizedCount > 0 && (
              <Button
                size="sm"
                variant="secondary"
                disabled={categorizing}
                onClick={async () => {
                  setCategorizing(true);
                  try {
                    const res = await api<{ count?: number; undo?: { run_id?: string } }>(
                      "entries/categorize",
                      {
                        method: "POST",
                        body: { month: month || "all" },
                      },
                    );
                    if ((res?.count ?? 0) > 0) {
                      showUndoToast(t.categorizedCount(res.count), res?.undo?.run_id);
                    } else {
                      toast.message(t.categorizeNone);
                    }
                  } catch {
                    toast.error(t.chatUi.failed);
                  } finally {
                    setCategorizing(false);
                  }
                }}
              >
                <span>{t.categorizeCount(uncategorizedCount)}</span>
              </Button>
            )}
            <Button size="sm" variant="secondary" onClick={() => onNavigate("import")}>
              <IconImport className="w-4 h-4" />
              <span>{t.importUi.open}</span>
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                window.location.href = `/api/export?month=${encodeURIComponent(month || "all")}`;
              }}
            >
              <IconDownload className="w-4 h-4" />
              <span>{t.exportCsv}</span>
            </Button>
            <Button
              size="sm"
              variant="primary"
              onClick={onOpenNewEntry}
              className="hidden lg:inline-flex"
            >
              <IconPlus className="w-4 h-4" />
              <span>{t.addEntry}</span>
            </Button>
          </div>
        }
      />

      <DividedStrip
        items={[
          {
            label: t.entriesUi.spentLabel,
            value: egp(summary.spentPt),
            unit: t.egp,
            tone: summary.spentPt > 0 ? "negative" : "muted",
          },
          {
            label: t.entriesUi.incomeLabel,
            value: egp(summary.incomePt),
            unit: t.egp,
            tone: summary.incomePt > 0 ? "positive" : "muted",
          },
          {
            label: t.entriesUi.freeLabel,
            value: egp(summary.freePt),
            unit: t.egp,
            tone: summary.freePt < 0 ? "negative" : summary.freePt > 0 ? "positive" : "muted",
          },
          { label: t.entriesUi.countLabel, value: formatNumber(summary.count), tone: "muted" },
        ]}
      />
    </>
  );
}
