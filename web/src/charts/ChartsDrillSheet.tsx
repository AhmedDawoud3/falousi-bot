import { EditEntrySheet } from "@/entries/EntrySheet";
import { useLanguage } from "@/i18n";
import type { Account, Entry, Goal, PersonItem } from "@/types/domain";
import { entryWhen } from "@/ui/money";
import { CategoryPath, EmptyState, ErrorBlock, MoneyValue, Sheet, SkeletonRows } from "@/ui/ui";

export interface ChartsDrillState {
  type: string;
  key: string;
  label: string;
  loading: boolean;
  entries: Entry[];
  error: string;
}

export interface ChartsDrillSheetProps {
  drill: ChartsDrillState | null;
  onCloseDrill: () => void;
  onRetryDrill: () => void;
  accountsList: Account[];
  categoriesList: string[];
  data?: {
    top_merchants?: Array<{ name?: string; [key: string]: unknown }>;
    filter_options?: { people?: PersonItem[]; [key: string]: unknown };
    goals?: Goal[];
    [key: string]: unknown;
  } | null;
  editingEntry: Entry | null;
  setEditingEntry: (entry: Entry | null) => void;
}

export function ChartsDrillSheet({
  drill,
  onCloseDrill,
  onRetryDrill,
  accountsList,
  categoriesList,
  data,
  editingEntry,
  setEditingEntry,
}: ChartsDrillSheetProps) {
  const { t, tr } = useLanguage();
  return (
    <>
      <Sheet
        open={Boolean(drill)}
        onClose={() => onCloseDrill()}
        title={drill?.label || ""}
        subtitle={drill && !drill.loading ? t.chartsUi.drillCount(drill.entries.length) : ""}
        size="md"
      >
        {drill?.loading ? (
          <SkeletonRows rows={4} />
        ) : drill?.error ? (
          <ErrorBlock message={drill.error} onRetry={() => onRetryDrill()} />
        ) : (drill?.entries || []).length > 0 ? (
          <div className="divide-y divide-rule -mx-1">
            {(drill?.entries || []).map((entry) => {
              const myPt = entry.my_share_pt ?? entry.amount_pt;
              const accountName =
                accountsList.find((a) => a.id === entry.account)?.name || entry.account || "";
              return (
                <button
                  key={entry.id}
                  type="button"
                  onClick={() => setEditingEntry(entry)}
                  className="w-full px-2 py-3 text-start flex items-start justify-between gap-3 rounded-control hover:bg-raised/60 pressable cursor-pointer"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="text-sm font-medium text-ink truncate">
                      {entry.note
                        ? tr(entry.note)
                        : entry.merchant
                          ? tr(entry.merchant)
                          : t.kinds[entry.kind || ""] || entry.kind}
                    </div>
                    <div className="text-xs text-faint flex flex-wrap items-center gap-x-2">
                      <span>{entryWhen(entry)}</span>
                      {entry.category && (
                        <>
                          <span>·</span>
                          <CategoryPath value={entry.category} translate={tr} />
                        </>
                      )}
                      {accountName && (
                        <>
                          <span>·</span>
                          <span>{tr(accountName)}</span>
                        </>
                      )}
                    </div>
                  </div>
                  <MoneyValue pt={myPt} className="text-sm font-semibold text-ink shrink-0" />
                </button>
              );
            })}
          </div>
        ) : (
          <EmptyState message={t.chartsUi.drillEmpty} />
        )}
      </Sheet>

      <EditEntrySheet
        entry={editingEntry}
        accounts={accountsList}
        categories={categoriesList}
        merchants={(data?.top_merchants || []).map((m) => String(m.name || "")).filter(Boolean)}
        people={data?.filter_options?.people || []}
        goals={data?.goals || []}
        onClose={() => setEditingEntry(null)}
      />
    </>
  );
}
