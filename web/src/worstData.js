// Dev/stress-test data fixture sets for ?data=demo | ?data=worst | ?data=empty (break-ui skill).
// Defaults to "demo" on localhost/127.0.0.1 unless ?data=live is specified.

export function getDataMode() {
  if (typeof window === "undefined") return null;
  const param = new URLSearchParams(window.location.search).get("data");
  if (param === "live") return null;
  if (param === "demo" || param === "worst" || param === "empty") return param;
  const saved = sessionStorage.getItem("falousi.dataMode");
  if (saved === "demo" || saved === "worst" || saved === "empty") return saved;
  if (
    window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1"
  ) {
    return "demo";
  }
  return null;
}

export function setDataMode(mode) {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (!mode || mode === "live") {
    url.searchParams.set("data", "live");
    sessionStorage.removeItem("falousi.dataMode");
  } else {
    url.searchParams.set("data", mode);
    sessionStorage.setItem("falousi.dataMode", mode);
  }
  window.history.replaceState({}, "", url.toString());
  window.dispatchEvent(new CustomEvent("falousi:data-changed"));
}

const DEMO_ENTRIES = [
  { id: "tx-1", date: "2026-11-18", amount_pt: 54000, my_share_pt: 27000, kind: "free", category: "أكل وشرب", note: "عشاء مشترك في المعادي", account: "cib", to_account: "", source: "voice", estimated: false, shares: [{ person: "أحمد", name: "أحمد طارق", pt: 27000 }] },
  { id: "tx-2", date: "2026-11-18", amount_pt: 14500, my_share_pt: 14500, kind: "free", category: "قهوة", note: "سبانيش لاتيه وكرواسون", account: "instapay", to_account: "", source: "text", estimated: false, shares: [] },
  { id: "tx-3", date: "2026-11-17", amount_pt: 24000, my_share_pt: 24000, kind: "free", category: "مواصلات", note: "أوبر للتجمع الخامس", account: "instapay", to_account: "", source: "text", estimated: false, shares: [] },
  { id: "tx-4", date: "2026-11-16", amount_pt: 112000, my_share_pt: 112000, kind: "free", category: "تسوق", note: "مستلزمات مكتب وإلكترونيات", account: "cib", to_account: "", source: "web", estimated: false, shares: [] },
  { id: "tx-5", date: "2026-11-15", amount_pt: 9500, my_share_pt: 9500, kind: "free", category: "قهوة", note: "قهوة مختصة V60", account: "cash", to_account: "", source: "voice", estimated: false, shares: [] },
  { id: "tx-6", date: "2026-11-14", amount_pt: 85000, my_share_pt: 42500, kind: "free", category: "أكل وشرب", note: "برنش الجمعة في الزمالك", account: "cib", to_account: "", source: "voice", estimated: false, shares: [{ person: "سارة", name: "سارة محمود", pt: 42500 }] },
  { id: "tx-7", date: "2026-11-13", amount_pt: 68000, my_share_pt: 68000, kind: "free", category: "صحة", note: "صيدلية وفيتامينات شهرية", account: "cib", to_account: "", source: "text", estimated: false, shares: [] },
  { id: "tx-8", date: "2026-11-12", amount_pt: 19500, my_share_pt: 19500, kind: "free", category: "مواصلات", note: "أوبر وسط البلد", account: "instapay", to_account: "", source: "text", estimated: false, shares: [] },
  { id: "tx-9", date: "2026-11-11", amount_pt: 44000, my_share_pt: 44000, kind: "free", category: "أكل وشرب", note: "طلبات سوبرماركت للبيت", account: "cib", to_account: "", source: "web", estimated: false, shares: [] },
  { id: "tx-10", date: "2026-11-10", amount_pt: 12000, my_share_pt: 12000, kind: "free", category: "قهوة", note: "فلات وايت الصبح", account: "cash", to_account: "", source: "text", estimated: false, shares: [] },
  { id: "tx-11", date: "2026-11-09", amount_pt: 32000, my_share_pt: 32000, kind: "free", category: "مواصلات", note: "تموين بنزين 95", account: "cib", to_account: "", source: "voice", estimated: false, shares: [] },
  { id: "tx-12", date: "2026-11-08", amount_pt: 78000, my_share_pt: 78000, kind: "free", category: "تسوق", note: "كتب ومراجع علم بيانات", account: "cib", to_account: "", source: "web", estimated: false, shares: [] },
  { id: "tx-13", date: "2026-11-07", amount_pt: 850000, my_share_pt: 850000, kind: "fixed", category: "بيت وفواتير", note: "إيجار وصيانة الشهر", account: "cib", to_account: "", source: "web", estimated: false, shares: [] },
  { id: "tx-14", date: "2026-11-06", amount_pt: 62000, my_share_pt: 62000, kind: "free", category: "أكل وشرب", note: "غداء الجمعة مع العائلة", account: "cib", to_account: "", source: "voice", estimated: false, shares: [] },
  { id: "tx-15", date: "2026-11-05", amount_pt: 500000, my_share_pt: 500000, kind: "goal", category: "", note: "تحويل لصندوق الطوارئ", account: "cib", to_account: "", source: "web", estimated: false, shares: [] },
  { id: "tx-16", date: "2026-11-04", amount_pt: 11000, my_share_pt: 11000, kind: "free", category: "قهوة", note: "إسبريسو دبل", account: "cash", to_account: "", source: "text", estimated: false, shares: [] },
  { id: "tx-17", date: "2026-11-03", amount_pt: 58000, my_share_pt: 58000, kind: "free", category: "بيت وفواتير", note: "شحن عداد كهرباء وإنترنت فايبر", account: "instapay", to_account: "", source: "text", estimated: false, shares: [] },
  { id: "tx-18", date: "2026-11-02", amount_pt: 95000, my_share_pt: 95000, kind: "free", category: "تسوق", note: "ملابس خريفية", account: "cib", to_account: "", source: "web", estimated: false, shares: [] },
  { id: "tx-19", date: "2026-11-01", amount_pt: 36500, my_share_pt: 36500, kind: "free", category: "أكل وشرب", note: "فطور وقهوة أول الشهر", account: "instapay", to_account: "", source: "text", estimated: false, shares: [] },
  { id: "tx-20", date: "2026-11-01", amount_pt: 5500000, my_share_pt: 5500000, kind: "income", category: "", note: "راتب ومكافأة الربع", account: "cib", to_account: "", source: "web", estimated: false, shares: [] },
];

const DEMO = {
  home: {
    month: "2026-11",
    budget_pt: 1800000,
    used_pt: 745000,
    remaining_pt: 1055000,
    count: 24,
    guidance: {
      days_left: 12,
      safe_per_day_pt: 87916,
      projected_pt: 1241600,
      status: "ok",
    },
    pending: "",
    reads_screenshots: true,
    insight: "سرعة الحرق اليومي (413.8 ج.م/يوم) أقل بـ 31% من السقف اليومي المتاح؛ معامل الاختلاف اليومي مستقر عند CV = 0.64 مع تركز 38% من الإنفاق يومي الخميس والجمعة.",
    accounts: [
      { key: "cib", name: "بنك CIB", opening_pt: 2500000, balance_pt: 4285000, is_default: true },
      { key: "instapay", name: "إنستا باي / محفظة", opening_pt: 500000, balance_pt: 640000, is_default: false },
      { key: "cash", name: "كاش", opening_pt: 200000, balance_pt: 185000, is_default: false },
    ],
    categories: ["أكل وشرب", "مواصلات", "قهوة", "بيت وفواتير", "تسوق", "صحة"],
    people: [
      { key: "أحمد", name: "أحمد طارق" },
      { key: "سارة", name: "سارة محمود" },
      { key: "كريم", name: "كريم حسن" },
    ],
    recent: DEMO_ENTRIES,
  },
  planner: {
    month: "2026-11",
    plan: {
      income_pt: 5500000,
      free_pt: 1800000,
      fixed_pt: 1400000,
      goals_pt: 1000000,
      investments_pt: 1300000,
      unassigned_pt: 0,
    },
    goals: [
      {
        id: "g-1",
        name: "صندوق الطوارئ (6 شهور)",
        target_pt: 18000000,
        saved_pt: 12600000,
        remaining_pt: 5400000,
        target_date: "2027-05-01",
        months_left: 6,
        monthly_needed_pt: 900000,
      },
      {
        id: "g-2",
        name: "سفرية الصيف - دهب وأوروبا",
        target_pt: 6500000,
        saved_pt: 2800000,
        remaining_pt: 3700000,
        target_date: "2027-07-01",
        months_left: 8,
        monthly_needed_pt: 462500,
      },
    ],
    paths: [
      {
        id: "p-1",
        name: "محفظة الأسهم وصناديق الدخل (ثاندر)",
        monthly_pt: 1300000,
        annual_return_pct: 22,
        normal_1y_pt: 19840000,
        normal_3y_pt: 78450000,
        careful_1y_pt: 15872000,
        careful_3y_pt: 62760000,
      },
      {
        id: "p-2",
        name: "سبيكة ذهب عيار 24 + صندوق نقدي",
        monthly_pt: 750000,
        annual_return_pct: 18,
        normal_1y_pt: 10620000,
        normal_3y_pt: 39480000,
        careful_1y_pt: 8496000,
        careful_3y_pt: 31584000,
      },
    ],
  },
  dashboard: {
    month: "2026-11",
    months: ["2026-11", "2026-10", "2026-09", "2026-08", "2026-07", "2026-06", "2026-05", "2026-04"],
    budget_pt: 1800000,
    used_pt: 745000,
    remaining_pt: 1055000,
    fixed_pt: 850000,
    goal_pt: 500000,
    income_pt: 5500000,
    net_worth: {
      cash_pt: 5110000,
      people_pt: 165000,
      investments_pt: 14850000,
      total_pt: 20125000,
    },
    net_worth_history: [
      { month: "2026-04", cash_pt: 3250000, people_pt: 60000, investments_pt: 8600000, total_pt: 11910000 },
      { month: "2026-05", cash_pt: 3520000, people_pt: 75000, investments_pt: 9400000, total_pt: 12995000 },
      { month: "2026-06", cash_pt: 3800000, people_pt: 80000, investments_pt: 10200000, total_pt: 14080000 },
      { month: "2026-07", cash_pt: 4100000, people_pt: 120000, investments_pt: 11100000, total_pt: 15320000 },
      { month: "2026-08", cash_pt: 4350000, people_pt: 95000, investments_pt: 12050000, total_pt: 16495000 },
      { month: "2026-09", cash_pt: 4600000, people_pt: 140000, investments_pt: 13100000, total_pt: 17840000 },
      { month: "2026-10", cash_pt: 4890000, people_pt: 110000, investments_pt: 13950000, total_pt: 18950000 },
      { month: "2026-11", cash_pt: 5110000, people_pt: 165000, investments_pt: 14850000, total_pt: 20125000 },
    ],
    on_track: [
      { day: 1, date: "2026-11-01", actual_pt: 36500, budget_pt: 60000 },
      { day: 2, date: "2026-11-02", actual_pt: 131500, budget_pt: 120000 },
      { day: 3, date: "2026-11-03", actual_pt: 189500, budget_pt: 180000 },
      { day: 4, date: "2026-11-04", actual_pt: 200500, budget_pt: 240000 },
      { day: 5, date: "2026-11-05", actual_pt: 200500, budget_pt: 300000 },
      { day: 6, date: "2026-11-06", actual_pt: 262500, budget_pt: 360000 },
      { day: 7, date: "2026-11-07", actual_pt: 262500, budget_pt: 420000 },
      { day: 8, date: "2026-11-08", actual_pt: 340500, budget_pt: 480000 },
      { day: 9, date: "2026-11-09", actual_pt: 372500, budget_pt: 540000 },
      { day: 10, date: "2026-11-10", actual_pt: 384500, budget_pt: 600000 },
      { day: 11, date: "2026-11-11", actual_pt: 428500, budget_pt: 660000 },
      { day: 12, date: "2026-11-12", actual_pt: 448000, budget_pt: 720000 },
      { day: 13, date: "2026-11-13", actual_pt: 516000, budget_pt: 780000 },
      { day: 14, date: "2026-11-14", actual_pt: 558500, budget_pt: 840000 },
      { day: 15, date: "2026-11-15", actual_pt: 568000, budget_pt: 900000 },
      { day: 16, date: "2026-11-16", actual_pt: 680000, budget_pt: 960000 },
      { day: 17, date: "2026-11-17", actual_pt: 704000, budget_pt: 1020000 },
      { day: 18, date: "2026-11-18", actual_pt: 745500, budget_pt: 1080000 },
    ],
    month_history: [
      { month: "2026-04", free_pt: 1580000, fixed_pt: 1300000, goal_pt: 750000, income_pt: 5000000, budget_pt: 1650000 },
      { month: "2026-05", free_pt: 1690000, fixed_pt: 1320000, goal_pt: 780000, income_pt: 5000000, budget_pt: 1650000 },
      { month: "2026-06", free_pt: 1620000, fixed_pt: 1350000, goal_pt: 800000, income_pt: 5200000, budget_pt: 1700000 },
      { month: "2026-07", free_pt: 1790000, fixed_pt: 1350000, goal_pt: 850000, income_pt: 5200000, budget_pt: 1700000 },
      { month: "2026-08", free_pt: 1540000, fixed_pt: 1400000, goal_pt: 950000, income_pt: 5500000, budget_pt: 1800000 },
      { month: "2026-09", free_pt: 1680000, fixed_pt: 1400000, goal_pt: 1000000, income_pt: 5500000, budget_pt: 1800000 },
      { month: "2026-10", free_pt: 1710000, fixed_pt: 1400000, goal_pt: 1000000, income_pt: 5500000, budget_pt: 1800000 },
      { month: "2026-11", free_pt: 745000, fixed_pt: 850000, goal_pt: 500000, income_pt: 5500000, budget_pt: 1800000 },
    ],
    categories: [
      { category: "تسوق", used_pt: 285000, limit_pt: 400000 },
      { category: "أكل وشرب", used_pt: 212000, limit_pt: 600000 },
      { category: "مواصلات", used_pt: 75500, limit_pt: 350000 },
      { category: "صحة", used_pt: 68000, limit_pt: 250000 },
      { category: "بيت وفواتير", used_pt: 58000, limit_pt: 200000 },
      { category: "قهوة", used_pt: 47000, limit_pt: 180000 },
    ],
    top_notes: [
      { note: "غداء وعشاء خارجي", pt: 212000, count: 6 },
      { note: "تسوق ومستلزمات", pt: 285000, count: 3 },
      { note: "أوبر ومواصلات", pt: 75500, count: 9 },
      { note: "قهوة الصبح", pt: 47000, count: 11 },
      { note: "صيدلية وصحة", pt: 68000, count: 2 },
      { note: "فواتير وشحن", pt: 58000, count: 4 },
    ],
  },
  investments: {
    portfolio_value_pt: 14850000,
    realized_gain_pt: 920000,
    unrealized_gain_pt: 1840000,
    holdings: [
      {
        ticker: "COMI",
        asset_class: "stock",
        quantity: 600,
        cost_basis_pt: 4680000,
        current_value_pt: 5460000,
        unrealized_gain_pt: 780000,
        realized_gain_pt: 420000,
      },
      {
        ticker: "AZG-GOLD",
        asset_class: "gold",
        quantity: 12.5,
        cost_basis_pt: 4100000,
        current_value_pt: 4890000,
        unrealized_gain_pt: 790000,
        realized_gain_pt: 0,
      },
      {
        ticker: "CI-MMF",
        asset_class: "fund",
        quantity: 1500,
        cost_basis_pt: 2830000,
        current_value_pt: 3100000,
        unrealized_gain_pt: 270000,
        realized_gain_pt: 500000,
      },
      {
        ticker: "FWRY",
        asset_class: "stock",
        quantity: 1800,
        cost_basis_pt: 1400000,
        current_value_pt: 1400000,
        unrealized_gain_pt: 0,
        realized_gain_pt: 0,
      },
    ],
    trades: [
      { id: "tr-1", date: "2026-11-08", ticker: "COMI", asset_class: "stock", side: "buy", quantity: 100, price_pt: 8950, fees_pt: 1500 },
      { id: "tr-2", date: "2026-11-02", ticker: "AZG-GOLD", asset_class: "gold", side: "buy", quantity: 2.5, price_pt: 385000, fees_pt: 2000 },
      { id: "tr-3", date: "2026-10-24", ticker: "CI-MMF", asset_class: "fund", side: "dividend", quantity: 0, price_pt: 125000, fees_pt: 0 },
    ],
  },
  people: {
    people: [
      { key: "أحمد", name: "أحمد طارق", balance_pt: 240000 },
      { key: "سارة", name: "سارة محمود", balance_pt: -75000 },
      { key: "كريم", name: "كريم حسن", balance_pt: 0 },
    ],
  },
  inbox: {
    proposals: [
      {
        id: "prop-1",
        type: "category_limit",
        reason: "صرف القهوة زاد 18% آخر شهرين؛ نقترح رفع السقف من 1,800 إلى 2,000 ج.م أو تفعيل تنبيه عند 1,500 ج.م.",
        payload: { category: "قهوة", limit_egp: 2000 },
      },
    ],
    runs: [
      {
        id: "run-1",
        trigger: "daily_digest",
        summary: "مراجعة مصاريف أمس وتحديث ملاحظة الإيقاع اليومي على الصفحة الرئيسية.",
        undone: false,
        can_undo: true,
      },
      {
        id: "run-2",
        trigger: "email_thndr",
        summary: "قراءة فاتورة شراء 100 سهم COMI من بريد ثاندر وتسجيلها في المحفظة.",
        undone: false,
        can_undo: true,
      },
    ],
    notes: [
      { key: "payday", text: "الراتب بينزل يوم 27 من كل شهر في حساب CIB." },
      { key: "coffee", text: "يفضل إبقاء مصاريف القهوة تحت 1,800 ج.م شهرياً." },
    ],
    usage: { month: "2026-11", spent_usd: 4.85, cap_usd: 75.0 },
  },
  settings: {
    budget_pt: 1800000,
    accounts: [
      { key: "cib", name: "بنك CIB", opening_pt: 2500000, balance_pt: 4285000, is_default: true },
      { key: "instapay", name: "إنستا باي / محفظة", opening_pt: 500000, balance_pt: 640000, is_default: false },
      { key: "cash", name: "كاش", opening_pt: 200000, balance_pt: 185000, is_default: false },
    ],
    categories: [
      { key: "أكل وشرب", name: "أكل وشرب", monthly_limit_pt: 600000 },
      { key: "مواصلات", name: "مواصلات", monthly_limit_pt: 350000 },
      { key: "قهوة", name: "قهوة", monthly_limit_pt: 180000 },
      { key: "تسوق", name: "تسوق", monthly_limit_pt: 400000 },
      { key: "بيت وفواتير", name: "بيت وفواتير", monthly_limit_pt: 0 },
    ],
    profile: {
      income_note: "راتب شهري ثابت + مكافأة ربع سنوية",
      payday: 27,
      risk_note: "متوازن يميل للنمو (أسهم قيادية + دهب + صناديق نقدية)",
      focus_note: "إقفال صندوق الطوارئ قبل مايو 2027",
    },
  },
};

const WORST = {
  ...DEMO,
  home: {
    ...DEMO.home,
    budget_pt: 1500000,
    used_pt: 1945050,
    remaining_pt: -445050,
    count: 142,
    guidance: {
      days_left: 4,
      safe_per_day_pt: 0,
      projected_pt: 2380000,
      status: "over",
    },
    pending: "سمعت 12,450.75 ج.م عزومة عشاء كبيرة ومشتريات للبيت مع أحمد طارق وسارة محمود وكريم حسن، صح؟",
    insight:
      "تنبيه: تجاوزت ميزانية المصاريف الحرة بمقدار 4,450.50 ج.م قبل نهاية الشهر بـ 4 أيام بسبب بند التسوق والعزومات المشتركة.",
    recent: [
      {
        id: "w-1",
        date: "2026-11-26",
        amount_pt: 985425,
        my_share_pt: 345425,
        kind: "free",
        category: "أكل وشرب ومناسبات عائلية",
        note: "عزومة عشاء كبيرة جداً في الزمالك مع صحاب الشغل والأسرة شاملة الخدمة والضريبة والحلويات",
        account: "cib",
        to_account: "",
        source: "voice",
        estimated: true,
        shares: [
          { person: "أحمد", name: "أحمد طارق عبد الرحمن", pt: 220000 },
          { person: "سارة", name: "سارة محمود الشافعي", pt: 220000 },
          { person: "كريم", name: "كريم حسن المنشاوي", pt: 200000 },
        ],
      },
      ...DEMO.home.recent,
    ],
  },
};

const EMPTY = {
  home: {
    month: "2026-11",
    budget_pt: 1500000,
    used_pt: 0,
    remaining_pt: 1500000,
    count: 0,
    guidance: { days_left: 30, safe_per_day_pt: 50000, projected_pt: 0, status: "ok" },
    pending: "",
    reads_screenshots: true,
    insight: "",
    accounts: [{ key: "cash", name: "كاش", opening_pt: 0, balance_pt: 0, is_default: true }],
    categories: ["أكل وشرب", "مواصلات"],
    people: [],
    recent: [],
  },
  planner: {
    month: "2026-11",
    plan: { income_pt: 0, free_pt: 0, fixed_pt: 0, goals_pt: 0, investments_pt: 0, unassigned_pt: 0 },
    goals: [],
    paths: [],
  },
  dashboard: {
    month: "2026-11",
    months: ["2026-11"],
    budget_pt: 1500000,
    used_pt: 0,
    remaining_pt: 1500000,
    fixed_pt: 0,
    goal_pt: 0,
    income_pt: 0,
    net_worth: { cash_pt: 0, people_pt: 0, investments_pt: 0, total_pt: 0 },
    net_worth_history: [],
    on_track: [],
    month_history: [],
    categories: [],
    top_notes: [],
  },
  investments: {
    portfolio_value_pt: 0,
    realized_gain_pt: 0,
    unrealized_gain_pt: 0,
    holdings: [],
    trades: [],
  },
  people: { people: [] },
  inbox: {
    proposals: [],
    runs: [],
    notes: [],
    usage: { month: "2026-11", spent_usd: 0, cap_usd: 75.0 },
  },
  settings: {
    budget_pt: 1500000,
    accounts: [{ key: "cash", name: "كاش", opening_pt: 0, balance_pt: 0, is_default: true }],
    categories: [],
    profile: { income_note: "", payday: "", risk_note: "", focus_note: "" },
  },
};

const STATE = {
  demo: structuredClone(DEMO),
  worst: structuredClone(WORST),
  empty: structuredClone(EMPTY),
};

export function mockApiResponse(mode, path, options = {}) {
  const dataset = STATE[mode] || STATE.demo;
  const clean = path.split("?")[0];
  const method = (options.method || "GET").toUpperCase();
  const body = options.body || {};

  if (method !== "GET") {
    if (clean === "entries" && method === "POST") {
      const pt = Math.round((Number(body.amount) || 0) * 100);
      const entry = {
        id: `tx-${Date.now()}`,
        date: body.date || "2026-11-18",
        amount_pt: pt,
        my_share_pt: pt,
        kind: body.kind || "free",
        category: body.category || "",
        note: body.note || "",
        account: body.account || "cib",
        to_account: body.to_account || "",
        source: "web",
        estimated: Boolean(body.estimated),
        shares: [],
      };
      dataset.home.recent = [entry, ...dataset.home.recent];
      if (entry.kind === "free") {
        dataset.home.used_pt += pt;
        dataset.home.remaining_pt -= pt;
      }
      return { ok: true };
    }
    if (clean.startsWith("entries/") && method === "DELETE") {
      const id = clean.split("/")[1];
      dataset.home.recent = dataset.home.recent.filter((e) => e.id !== id);
      return { removed: 1 };
    }
    if (clean === "translate" && method === "POST") {
      const texts = Array.isArray(body.texts) ? body.texts : [];
      const translations = {};
      for (const txt of texts) {
        if (typeof txt === "string" && txt.trim()) {
          translations[txt.trim()] = txt.trim();
        }
      }
      return { translations };
    }
    if (clean === "message" && method === "POST") {
      const text = String(body.text || "").trim();
      const isEn = body.lang === "en" || (/^[A-Za-z0-9\s.,?!'"$-]+$/.test(text) && /[A-Za-z]/.test(text));
      const low = text.toLowerCase();
      if (text === "أيوه" || low === "yes" || text === "لأ" || low === "no") {
        const confirmed = text === "أيوه" || low === "yes";
        dataset.home.pending = "";
        if (isEn) {
          return { reply: confirmed ? "Confirmed and saved." : "Cancelled." };
        }
        return { reply: confirmed ? "تم التأكيد والحفظ." : "تم الإلغاء." };
      }
      const m = text.match(/(\d+(?:\.\d+)?)/);
      if (m) {
        const amount = Number(m[1]);
        const pt = Math.round(amount * 100);
        const note = text.replace(m[0], "").replace(/\b(egp|le|ج\.?م?|جنيه)\b/gi, "").trim() || (isEn ? "Quick expense" : "مصروف سريع");
        const lowerNote = note.toLowerCase();
        let category = "تسوق";
        if (/coffee|latte|espresso|cafe|قهوة|شاي/.test(lowerNote)) category = "قهوة";
        else if (/uber|taxi|gas|fuel|bus|مواصلات|أوبر|بنزين/.test(lowerNote)) category = "مواصلات";
        else if (/lunch|dinner|breakfast|food|grocery|أكل|غداء|عشاء|فطور|سوبرماركت/.test(lowerNote)) category = "أكل وشرب";
        else if (/pharmacy|medicine|doctor|صحة|صيدلية|دواء/.test(lowerNote)) category = "صحة";
        else if (/rent|bill|internet|electric|إيجار|فاتورة|كهرباء|إنترنت/.test(lowerNote)) category = "بيت وفواتير";
        const entry = {
          id: `tx-${Date.now()}`,
          date: "2026-11-18",
          amount_pt: pt,
          my_share_pt: pt,
          kind: "free",
          category,
          note,
          account: "cib",
          to_account: "",
          source: "text",
          estimated: false,
          shares: [],
        };
        dataset.home.recent = [entry, ...dataset.home.recent];
        dataset.home.used_pt += pt;
        dataset.home.remaining_pt -= pt;
        dataset.home.count += 1;
        if (isEn) {
          return {
            reply: `Saved ${amount.toLocaleString("en-US")} EGP on "${note}".\n${(dataset.home.remaining_pt / 100).toLocaleString("en-US")} EGP left of ${(dataset.home.budget_pt / 100).toLocaleString("en-US")} EGP.`,
          };
        }
        return {
          reply: `تمام. ${amount.toLocaleString("en-US")} ج على «${note}».\nفاضل ${(dataset.home.remaining_pt / 100).toLocaleString("en-US")} ج من ${(dataset.home.budget_pt / 100).toLocaleString("en-US")} ج.`,
        };
      }
      return {
        reply: isEn ? `Logged: ${text}` : `تم تسجيل: ${text}`,
      };
    }
    return { ok: true, reply: "تم الحفظ." };
  }

  if (clean === "home") return dataset.home;
  if (clean === "entries") {
    return {
      month: "2026-11",
      entries: dataset.home.recent,
    };
  }
  if (clean === "planner") return dataset.planner;
  if (clean === "dashboard") return dataset.dashboard;
  if (clean === "investments") return dataset.investments;
  if (clean === "people") return dataset.people;
  if (clean === "inbox") {
    return {
      ...dataset.inbox,
      followups: mode === "empty" ? [] : [{ id: "f1", date: "2026-11-14", hour: 9, task: "Check whether the 500 refund from the shop was logged" }],
    };
  }
  if (clean === "threads" && method === "GET") {
    return { quick: "quick", threads: mode === "empty" ? [] : [{ id: "quick", title: "" }, { id: "t1", title: "خطة صيانة العربية" }] };
  }
  if (clean === "threads" && method === "POST") return { id: "t2" };
  if (clean === "chat" && mode !== "empty") {
    return {
      thread: "quick",
      title: "",
      messages: [
        { id: "m1", role: "user", text: "دفعت 350 غدا امبارح", source: "telegram", proposals: [] },
        { id: "m2", role: "assistant", text: "سجلت 350 ج غدا امبارح.", source: "telegram", run_id: "r1", changes: 1, undone: false, proposals: [] },
      ],
    };
  }
  if (clean === "settings") return dataset.settings;
  return {};
}
