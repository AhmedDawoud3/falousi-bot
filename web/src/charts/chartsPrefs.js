const STORAGE_KEY = "falousi.charts.prefs";

export const ALL_KPIS = ["netWorth", "periodSpend", "fixed", "goals", "savingsRate", "dailyAvg"];
export const ALL_WIDGETS = [
  "pace",
  "net_worth",
  "cashflow",
  "categories",
  "accounts",
  "weekday",
  "top_notes",
];

export function defaultChartPrefs() {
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

export const ANALYTICS_PRESETS = {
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

export function mergeChartPrefs(saved) {
  const base = defaultChartPrefs();
  if (!saved || typeof saved !== "object") return base;
  const f = saved.filters || {};
  const kinds = Array.isArray(f.kinds)
    ? f.kinds.filter((k) => ["free", "fixed", "goal"].includes(k))
    : base.filters.kinds;

  const seenWidgets = new Set();
  const widgets = [];
  if (Array.isArray(saved.widgets)) {
    for (const item of saved.widgets) {
      if (item && ALL_WIDGETS.includes(item.id) && !seenWidgets.has(item.id)) {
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

  const kpis = Array.isArray(saved.kpis)
    ? saved.kpis.filter((id) => ALL_KPIS.includes(id))
    : base.kpis;

  return {
    version: 1,
    activePreset: typeof saved.activePreset === "string" ? saved.activePreset : base.activePreset,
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
      ...(saved.chartModes && typeof saved.chartModes === "object" ? saved.chartModes : {}),
    },
    widgets,
  };
}

export function applyPreset(currentPrefs, presetKey) {
  const preset = ANALYTICS_PRESETS[presetKey];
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

export function loadLocalChartPrefs() {
  if (typeof localStorage === "undefined") return null;
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? mergeChartPrefs(JSON.parse(raw)) : null;
  } catch {
    return null;
  }
}

export function saveLocalChartPrefs(prefs) {
  if (typeof localStorage === "undefined") return;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
  } catch {
    // ignore storage quota
  }
}
