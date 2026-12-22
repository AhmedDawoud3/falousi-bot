import clsx from "clsx";
import { useLanguage } from "@/i18n";
import { IconArrowDown, IconArrowUp, IconCheck, IconRotateCcw } from "@/ui/Icons";
import { Button, Sheet } from "@/ui/ui";
import {
  ALL_KPIS,
  ANALYTICS_PRESETS,
  type ChartPrefs,
  type KpiId,
  type WidgetConfig,
  type WidgetId,
} from "./chartsPrefs";
import { ModePills } from "./WidgetControls";

export interface AnalyticsCustomizeSheetProps {
  open: boolean;
  onClose: () => void;
  prefs: ChartPrefs;
  onApplyPreset: (presetKey: string) => void;
  onUpdatePrefs: (next: ChartPrefs) => void;
  onReset: () => void;
}

export function AnalyticsCustomizeSheet({
  open,
  onClose,
  prefs,
  onApplyPreset,
  onUpdatePrefs,
  onReset,
}: AnalyticsCustomizeSheetProps) {
  const { t } = useLanguage();

  function toggleKpi(kpiId: KpiId) {
    const has = prefs.kpis.includes(kpiId);
    if (has && prefs.kpis.length <= 1) return;
    const next = has ? prefs.kpis.filter((k) => k !== kpiId) : [...prefs.kpis, kpiId];
    onUpdatePrefs({ ...prefs, activePreset: "custom", kpis: next });
  }

  function updateWidget(id: WidgetId, patch: Partial<WidgetConfig>) {
    const next = prefs.widgets.map((w) => (w.id === id ? { ...w, ...patch } : w));
    onUpdatePrefs({ ...prefs, activePreset: "custom", widgets: next });
  }

  function moveWidget(idx: number, dir: number) {
    const nextIdx = idx + dir;
    if (nextIdx < 0 || nextIdx >= prefs.widgets.length) return;
    const copy = [...prefs.widgets];
    const [item] = copy.splice(idx, 1);
    copy.splice(nextIdx, 0, item);
    onUpdatePrefs({ ...prefs, activePreset: "custom", widgets: copy });
  }

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={t.chartsUi.customizeTitle}
      subtitle={t.chartsUi.customizeDesc}
      size="lg"
      footer={
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Button variant="ghost" size="sm" onClick={onReset}>
            <IconRotateCcw className="w-3.5 h-3.5" />
            <span>{t.chartsUi.resetDefault}</span>
          </Button>
          <Button variant="primary" size="sm" onClick={onClose}>
            <IconCheck className="w-3.5 h-3.5" />
            <span>{t.save}</span>
          </Button>
        </div>
      }
    >
      <div className="space-y-6">
        <div className="space-y-2.5">
          <div className="text-xs font-medium text-muted">{t.chartsUi.presetsLabel}</div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {Object.keys(ANALYTICS_PRESETS).map((key) => {
              const active = prefs.activePreset === key;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => onApplyPreset(key)}
                  className={clsx(
                    "px-3 py-2.5 rounded-control border text-xs font-medium text-start transition-colors pressable cursor-pointer",
                    active
                      ? "bg-brand-soft text-brand-ink border-brand/40"
                      : "bg-raised/60 text-ink border-border hover:bg-raised",
                  )}
                >
                  {t.chartsUi.presets[key]}
                </button>
              );
            })}
          </div>
        </div>

        <div className="space-y-2.5 pt-4 border-t border-rule">
          <div className="text-xs font-medium text-muted">{t.chartsUi.kpisTitle}</div>
          <div className="flex flex-wrap gap-2">
            {ALL_KPIS.map((id) => {
              const active = prefs.kpis.includes(id);
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => toggleKpi(id)}
                  className={clsx(
                    "inline-flex items-center gap-1.5 h-8 px-3 rounded-control border text-xs font-medium transition-colors pressable cursor-pointer",
                    active
                      ? "bg-brand-soft text-brand-ink border-brand/35"
                      : "bg-surface text-muted border-border hover:text-ink",
                  )}
                >
                  {active && <IconCheck className="w-3.5 h-3.5" />}
                  <span>{t.chartsUi.kpis[id]}</span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="space-y-2.5 pt-4 border-t border-rule">
          <div className="text-xs font-medium text-muted">{t.chartsUi.widgetsTitle}</div>
          <div className="divide-y divide-rule border border-border rounded-control bg-ground/40">
            {prefs.widgets.map((w, idx) => (
              <div
                key={w.id}
                className="px-3 py-2.5 flex flex-wrap items-center justify-between gap-2.5"
              >
                <label className="flex items-center gap-2.5 text-sm text-ink cursor-pointer min-w-0 flex-1">
                  <input
                    type="checkbox"
                    checked={w.visible}
                    onChange={(e) => updateWidget(w.id, { visible: e.target.checked })}
                    className="w-4 h-4 accent-[var(--brand)] rounded cursor-pointer"
                  />
                  <span
                    className={clsx(
                      "truncate font-medium",
                      !w.visible && "text-faint line-through",
                    )}
                  >
                    {t.chartsUi.widgets[w.id]}
                  </span>
                </label>

                <div className="flex items-center gap-1.5 shrink-0">
                  <ModePills
                    value={w.span}
                    onChange={(span) => updateWidget(w.id, { span })}
                    items={[
                      { value: "half", label: t.chartsUi.halfWidth },
                      { value: "full", label: t.chartsUi.fullWidth },
                    ]}
                  />
                  <button
                    type="button"
                    disabled={idx === 0}
                    onClick={() => moveWidget(idx, -1)}
                    aria-label={t.chartsUi.moveUp}
                    className="w-7 h-7 inline-flex items-center justify-center rounded-control border border-border bg-surface text-muted hover:text-ink disabled:opacity-35 pressable cursor-pointer"
                  >
                    <IconArrowUp />
                  </button>
                  <button
                    type="button"
                    disabled={idx === prefs.widgets.length - 1}
                    onClick={() => moveWidget(idx, 1)}
                    aria-label={t.chartsUi.moveDown}
                    className="w-7 h-7 inline-flex items-center justify-center rounded-control border border-border bg-surface text-muted hover:text-ink disabled:opacity-35 pressable cursor-pointer"
                  >
                    <IconArrowDown />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </Sheet>
  );
}
