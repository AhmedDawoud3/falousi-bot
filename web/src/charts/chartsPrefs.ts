const STORAGE_KEY = "falousi.charts.prefs";

export type KpiId = "netWorth" | "periodSpend" | "fixed" | "goals" | "savingsRate" | "dailyAvg";
export type WidgetId =
  | "pace"
  | "net_worth"
  | "cashflow"
  | "categories"
  | "accounts"
  | "weekday"
  | "top_notes";
export type WidgetSpan = "half" | "full";
export type FilterRange = "month" | "last_month" | "30d" | "90d" | "ytd" | "12m" | "all" | "custom";
export type FilterKind = "free" | "fixed" | "goal";
export type SpendBasis = "mine" | "gross";
export type PresetKey = "overview" | "pace" | "deep" | "wealth";

export interface ChartFilters {
  range: FilterRange | string;
  month: string;
  from: string;
  to: string;
  window: number;
  kinds: FilterKind[];
  account: string;
  category: string;
  basis: SpendBasis;
  comparePrev: boolean;
}

export interface ChartModes {
  paceMode: "cumulative" | "daily" | string;
  showPaceLine: boolean;
  netWorthMode: "area" | "line" | "delta" | string;
  cashflowMode: "stacked" | "grouped" | string;
  showIncomeNet: boolean;
  catView: "treemap" | "bars" | "variance" | "trend" | "table" | "donut" | string;
  catLimit: number;
  catSort: "amount" | "count" | string;
  accMode: "spend" | "balance" | string;
  weekdayMode: "total" | "avg" | string;
  notesTab: "items" | "merchants" | string;
  notesLimit: number;
  notesSort: "amount" | "count" | string;
  [key: string]: unknown;
}

export interface WidgetConfig {
  id: WidgetId;
  visible: boolean;
  span: WidgetSpan;
}

export interface ChartPrefs {
  version: number;
  activePreset: PresetKey | "custom" | string;
  filters: ChartFilters;
  kpis: KpiId[];
  chartModes: ChartModes;
  widgets: WidgetConfig[];
}

export interface AnalyticsPreset {
  filters: Partial<ChartFilters>;
  kpis: KpiId[];
  chartModes: Partial<ChartModes>;
  widgets: WidgetConfig[];
}

export interface DrillTarget {
  type: string;
  key: string;
  label: string;
}

export const ALL_KPIS: KpiId[] = [
  "netWorth",
  "periodSpend",
  "fixed",
  "goals",
  "savingsRate",
  "dailyAvg",
];
export const ALL_WIDGETS: WidgetId[] = [
  "pace",
  "net_worth",
  "cashflow",
  "categories",
  "accounts",
  "weekday",
  "top_notes",
];

const VALID_KINDS: ReadonlyArray<FilterKind> = ["free", "fixed", "goal"];

export function defaultChartPrefs(): ChartPrefs {
  return {
    version: 1,
    activePreset: "overview",
    filters: {
      range: "month",
      month: "",
      from: "",
      to: "",
      window: 12,
      kinds: ["free"],
      account: "",
      category: "",
      basis: "mine",
      comparePrev: false,
    },
    kpis: ["netWorth", "periodSpend", "fixed", "goals", "savingsRate"],
    chartModes: {
      paceMode: "cumulative",
      showPaceLine: true,
      netWorthMode: "area",
      cashflowMode: "stacked",
      showIncomeNet: true,
      catView: "bars",
      catLimit: 8,
      catSort: "amount",
      accMode: "spend",
      weekdayMode: "total",
      notesTab: "items",
      notesLimit: 8,
      notesSort: "amount",
    },
    widgets: [
      { id: "pace", visible: true, span: "half" },
      { id: "net_worth", visible: true, span: "half" },
      { id: "cashflow", visible: true, span: "full" },
      { id: "categories", visible: true, span: "half" },
      { id: "accounts", visible: true, span: "half" },
      { id: "weekday", visible: true, span: "half" },
      { id: "top_notes", visible: true, span: "half" },
    ],
  };
}

export const ANALYTICS_PRESETS: Record<PresetKey, AnalyticsPreset> = {
  overview: {
    filters: { range: "month", window: 12, kinds: ["free"], basis: "mine", comparePrev: false },
    kpis: ["netWorth", "periodSpend", "fixed", "goals", "savingsRate"],
    chartModes: {
      paceMode: "cumulative",
      showPaceLine: true,
      netWorthMode: "area",
      cashflowMode: "stacked",
      showIncomeNet: true,
      catView: "bars",
    },
    widgets: [
      { id: "pace", visible: true, span: "half" },
      { id: "net_worth", visible: true, span: "half" },
      { id: "cashflow", visible: true, span: "full" },
      { id: "categories", visible: true, span: "half" },
      { id: "accounts", visible: true, span: "half" },
      { id: "weekday", visible: true, span: "half" },
      { id: "top_notes", visible: true, span: "half" },
    ],
  },
  pace: {
    filters: { range: "month", window: 6, kinds: ["free"], basis: "mine", comparePrev: true },
    kpis: ["periodSpend", "dailyAvg", "fixed", "savingsRate"],
    chartModes: { paceMode: "cumulative", showPaceLine: true, catView: "bars", weekdayMode: "avg" },
    widgets: [
      { id: "pace", visible: true, span: "full" },
      { id: "categories", visible: true, span: "half" },
      { id: "weekday", visible: true, span: "half" },
      { id: "top_notes", visible: true, span: "half" },
      { id: "accounts", visible: true, span: "half" },
      { id: "cashflow", visible: false, span: "full" },
      { id: "net_worth", visible: false, span: "half" },
    ],
  },
  deep: {
    filters: {
      range: "90d",
      window: 12,
      kinds: ["free", "fixed", "goal"],
      basis: "mine",
      comparePrev: true,
    },
    kpis: ["netWorth", "periodSpend", "fixed", "goals", "savingsRate", "dailyAvg"],
    chartModes: {
      paceMode: "daily",
      showPaceLine: true,
      netWorthMode: "line",
      cashflowMode: "grouped",
      showIncomeNet: true,
      catView: "donut",
      notesLimit: 10,
    },
    widgets: [
      { id: "pace", visible: true, span: "full" },
      { id: "categories", visible: true, span: "half" },
      { id: "weekday", visible: true, span: "half" },
      { id: "cashflow", visible: true, span: "full" },
      { id: "accounts", visible: true, span: "half" },
      { id: "top_notes", visible: true, span: "half" },
      { id: "net_worth", visible: true, span: "full" },
    ],
  },
  wealth: {
    filters: {
      range: "12m",
      window: 24,
      kinds: ["free", "fixed", "goal"],
      basis: "mine",
      comparePrev: false,
    },
    kpis: ["netWorth", "savingsRate", "goals", "periodSpend"],
    chartModes: {
      netWorthMode: "area",
      cashflowMode: "stacked",
      showIncomeNet: true,
      accMode: "balance",
    },
    widgets: [
      { id: "net_worth", visible: true, span: "full" },
      { id: "cashflow", visible: true, span: "full" },
      { id: "accounts", visible: true, span: "half" },
      { id: "categories", visible: true, span: "half" },
      { id: "pace", visible: false, span: "half" },
      { id: "weekday", visible: false, span: "half" },
      { id: "top_notes", visible: false, span: "half" },
    ],
  },
};

function isKpiId(value: unknown): value is KpiId {
  return typeof value === "string" && (ALL_KPIS as string[]).includes(value);
}

function isWidgetId(value: unknown): value is WidgetId {
  return typeof value === "string" && (ALL_WIDGETS as string[]).includes(value);
}

function isFilterKind(value: unknown): value is FilterKind {
  return typeof value === "string" && (VALID_KINDS as ReadonlyArray<string>).includes(value);
}

export function mergeChartPrefs(saved: unknown): ChartPrefs {
  const base = defaultChartPrefs();
  if (!saved || typeof saved !== "object") return base;
  const record = saved as Partial<ChartPrefs> & {
    filters?: Partial<ChartFilters>;
    widgets?: Array<Partial<WidgetConfig> | null | undefined>;
  };
  const f: Partial<ChartFilters> = record.filters || {};
  const kinds = Array.isArray(f.kinds) ? f.kinds.filter(isFilterKind) : base.filters.kinds;

  const seenWidgets = new Set<WidgetId>();
  const widgets: WidgetConfig[] = [];
  if (Array.isArray(record.widgets)) {
    for (const item of record.widgets) {
      if (item && isWidgetId(item.id) && !seenWidgets.has(item.id)) {
        seenWidgets.add(item.id);
        widgets.push({
          id: item.id,
          visible: item.visible !== false,
          span: item.span === "full" ? "full" : "half",
        });
      }
    }
  }
  for (const fallback of base.widgets) {
    if (!seenWidgets.has(fallback.id)) widgets.push(fallback);
  }

  const kpis = Array.isArray(record.kpis) ? record.kpis.filter(isKpiId) : base.kpis;

  return {
    version: 1,
    activePreset: typeof record.activePreset === "string" ? record.activePreset : base.activePreset,
    filters: {
      ...base.filters,
      range: typeof f.range === "string" ? f.range : base.filters.range,
      month: typeof f.month === "string" ? f.month : "",
      from: typeof f.from === "string" ? f.from : "",
      to: typeof f.to === "string" ? f.to : "",
      window: [3, 6, 12, 24].includes(Number(f.window)) ? Number(f.window) : base.filters.window,
      kinds: kinds.length > 0 ? kinds : ["free"],
      account: typeof f.account === "string" ? f.account : "",
      category: typeof f.category === "string" ? f.category : "",
      basis: f.basis === "gross" ? "gross" : "mine",
      comparePrev: Boolean(f.comparePrev),
    },
    kpis: kpis.length > 0 ? kpis : base.kpis,
    chartModes: {
      ...base.chartModes,
      ...(record.chartModes && typeof record.chartModes === "object" ? record.chartModes : {}),
    },
    widgets,
  };
}

export function applyPreset(currentPrefs: ChartPrefs, presetKey: string): ChartPrefs {
  const preset = ANALYTICS_PRESETS[presetKey as PresetKey];
  if (!preset) return defaultChartPrefs();
  return mergeChartPrefs({
    version: 1,
    activePreset: presetKey,
    filters: {
      ...currentPrefs.filters,
      ...preset.filters,
      month: currentPrefs.filters.month,
      account: "",
      category: "",
    },
    kpis: preset.kpis,
    chartModes: { ...defaultChartPrefs().chartModes, ...preset.chartModes },
    widgets: preset.widgets,
  });
}

export function loadLocalChartPrefs(): ChartPrefs | null {
  if (typeof localStorage === "undefined") return null;
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? mergeChartPrefs(JSON.parse(raw)) : null;
  } catch {
    return null;
  }
}

export function saveLocalChartPrefs(prefs: ChartPrefs): void {
  if (typeof localStorage === "undefined") return;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
  } catch {
    // ignore storage quota
  }
}
