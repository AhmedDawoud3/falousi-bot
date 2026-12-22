import { toast } from "sonner";
import { api } from "@/api/api";
import { useLanguage } from "@/i18n";
import { IconPlus } from "@/ui/Icons";
import { Button, PageHeader, Panel, Segmented, Select, UnderlineTabs } from "@/ui/ui";

export type CategoryTabId = "analytics" | "tree" | "merchants" | "rules" | "review";

export interface CategoriesAnalyticsSummary {
  month?: string;
  months?: string[];
  [key: string]: unknown;
}

export interface CategoriesHeaderProps {
  lastUndo: string;
  setLastUndo: (id: string) => void;
  loadAll: () => Promise<void> | void;
  setRebuildPreview: (val: null) => void;
  setRebuildOpen: (open: boolean) => void;
  setNewOpen: (open: boolean) => void;
  tab: CategoryTabId;
  setTab: (tab: CategoryTabId) => void;
  categoriesCount: number;
  reviewCount: number;
}

export function CategoriesHeader({
  lastUndo,
  setLastUndo,
  loadAll,
  setRebuildPreview,
  setRebuildOpen,
  setNewOpen,
  tab,
  setTab,
  categoriesCount,
  reviewCount,
}: CategoriesHeaderProps) {
  const { t } = useLanguage();
  return (
    <>
      <PageHeader
        title={t.nav.categories}
        subtitle={t.navDesc.categories}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {lastUndo && (
              <Button
                size="sm"
                variant="ghost"
                onClick={async () => {
                  await api(`undo/${encodeURIComponent(lastUndo)}`, { method: "POST" });
                  setLastUndo("");
                  await loadAll();
                  toast.success(t.undone);
                }}
              >
                {t.undo}
              </Button>
            )}
            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                setRebuildPreview(null);
                setRebuildOpen(true);
              }}
            >
              {t.categoriesUi.rebuildBtn}
            </Button>
            <Button size="sm" variant="primary" onClick={() => setNewOpen(true)}>
              <IconPlus className="w-4 h-4" />
              <span>{t.categoriesUi.addCategory}</span>
            </Button>
          </div>
        }
      />

      <UnderlineTabs
        value={tab}
        onChange={setTab}
        items={[
          { value: "analytics", label: t.categoriesUi.tabs.analytics },
          { value: "tree", label: `${t.categoriesUi.tabs.tree} (${categoriesCount})` },
          { value: "merchants", label: t.categoriesUi.tabs.merchants },
          { value: "rules", label: t.categoriesUi.tabs.rules },
          {
            value: "review",
            label: `${t.categoriesUi.tabs.review}${reviewCount ? ` (${reviewCount})` : ""}`,
          },
        ]}
      />
    </>
  );
}

export interface AnalyticsFilterBarProps {
  range: string;
  setRange: (val: string) => void;
  month: string;
  setMonth: (val: string) => void;
  monthsList: string[];
  analytics: CategoriesAnalyticsSummary | null;
  baseline: string;
  setBaseline: (val: string) => void;
  basis: string;
  setBasis: (val: string) => void;
}

export function AnalyticsFilterBar({
  range,
  setRange,
  month,
  setMonth,
  monthsList,
  analytics,
  baseline,
  setBaseline,
  basis,
  setBasis,
}: AnalyticsFilterBarProps) {
  const { t } = useLanguage();
  return (
    <Panel padding="p-3.5">
      <div className="flex flex-wrap items-center gap-2.5">
        <Select compact value={range} onChange={(e) => setRange(e.target.value)} className="w-36">
          {["month", "last_month", "30d", "90d", "ytd", "12m", "all"].map((r) => (
            <option key={r} value={r}>
              {t.chartsUi.ranges[r] || r}
            </option>
          ))}
        </Select>
        {range === "month" && monthsList.length > 0 && (
          <Select
            compact
            value={month || analytics?.month || ""}
            onChange={(e) => setMonth(e.target.value)}
            className="w-32 num"
          >
            {monthsList.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </Select>
        )}
        <Select
          compact
          value={baseline}
          onChange={(e) => setBaseline(e.target.value)}
          className="w-44"
        >
          <option value="prev">{t.categoriesUi.baselines.prev}</option>
          <option value="3m">{t.categoriesUi.baselines["3m"]}</option>
          <option value="6m">{t.categoriesUi.baselines["6m"]}</option>
        </Select>
        <Segmented
          value={basis}
          onChange={setBasis}
          items={[
            { value: "mine", label: t.chartsUi.basis.mine },
            { value: "gross", label: t.chartsUi.basis.gross },
          ]}
        />
      </div>
    </Panel>
  );
}
