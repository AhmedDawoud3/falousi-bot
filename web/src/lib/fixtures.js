/**
 * Deterministic preview/stress datasets for UI testing (?data=demo | ?data=worst | ?data=empty).
 * Every object shape intentionally matches the exact backend JSON schema from falousi/webapi.py and falousi/agent.py.
 */

export function getDataMode() {
  if (typeof window === "undefined") return null;
  const param = new URLSearchParams(window.location.search).get("data");
  if (param === "live") return null;
  if (param === "demo" || param === "worst" || param === "empty") return param;
  const saved = sessionStorage.getItem("falousi.dataMode");
  if (saved === "demo" || saved === "worst" || saved === "empty") return saved;
  return null;
}

export function setDataMode(mode) {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (!mode || mode === "live") {
    url.searchParams.delete("data");
    sessionStorage.removeItem("falousi.dataMode");
  } else {
    url.searchParams.set("data", mode);
    sessionStorage.setItem("falousi.dataMode", mode);
  }
  window.history.replaceState({}, "", url.toString());
  window.dispatchEvent(new CustomEvent("falousi:data-changed"));
}

const DEMO_ENTRIES = [
  { id: "tx-01", date: "2026-11-18", logged: "2026-11-18 21:14", amount_pt: 54000, my_share_pt: 27000, kind: "free", category: "أكل وشرب › عشاء", note: "عشاء مشترك في المعادي", account: "cib", to_account: "", source: "voice", import_id: "", estimated: false, trace: "trc-voice-01", shares: [{ person: "أحمد", name: "أحمد طارق", pt: 27000 }] },
  { id: "tx-02", date: "2026-11-18", logged: "2026-11-18 09:32", amount_pt: 14500, my_share_pt: 14500, kind: "free", category: "أكل وشرب › قهوة", note: "سبانيش لاتيه وكرواسون", account: "instapay", to_account: "", source: "text", import_id: "", estimated: false, trace: "trc-text-02", shares: [] },
  { id: "tx-03", date: "2026-11-17", logged: "2026-11-17 18:05", amount_pt: 24000, my_share_pt: 24000, kind: "free", category: "مواصلات", note: "أوبر للتجمع الخامس", account: "instapay", to_account: "", source: "text", import_id: "", estimated: false, trace: "trc-text-03", shares: [] },
  { id: "tx-04", date: "2026-11-16", logged: "2026-11-16 14:40", amount_pt: 112000, my_share_pt: 112000, kind: "free", category: "تسوق", note: "مستلزمات مكتب وإلكترونيات", account: "cib", to_account: "", source: "web", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-05", date: "2026-11-15", logged: "2026-11-15 11:20", amount_pt: 9500, my_share_pt: 9500, kind: "free", category: "أكل وشرب › قهوة", note: "قهوة مختصة V60", account: "cash", to_account: "", source: "voice", import_id: "", estimated: false, trace: "trc-voice-05", shares: [] },
  { id: "tx-06", date: "2026-11-14", logged: "2026-11-14 15:10", amount_pt: 85000, my_share_pt: 42500, kind: "free", category: "أكل وشرب", note: "برنش الجمعة في الزمالك", account: "cib", to_account: "", source: "voice", import_id: "", estimated: false, trace: "", shares: [{ person: "سارة", name: "سارة محمود", pt: 42500 }] },
  { id: "tx-07", date: "2026-11-13", logged: "2026-11-13 20:05", amount_pt: 68000, my_share_pt: 68000, kind: "free", category: "صحة", note: "صيدلية وفيتامينات شهرية", account: "cib", to_account: "", source: "text", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-08", date: "2026-11-12", logged: "2026-11-12 08:45", amount_pt: 19500, my_share_pt: 19500, kind: "free", category: "مواصلات", note: "أوبر وسط البلد", account: "instapay", to_account: "", source: "text", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-09", date: "2026-11-11", logged: "2026-11-11 19:12", amount_pt: 44000, my_share_pt: 44000, kind: "free", category: "أكل وشرب", note: "طلبات سوبرماركت للبيت", account: "cib", to_account: "", source: "web", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-10", date: "2026-11-10", logged: "2026-11-10 08:15", amount_pt: 12000, my_share_pt: 12000, kind: "free", category: "أكل وشرب › قهوة", note: "فلات وايت الصبح", account: "cash", to_account: "", source: "text", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-11", date: "2026-11-09", logged: "2026-11-09 17:30", amount_pt: 32000, my_share_pt: 32000, kind: "free", category: "مواصلات", note: "تموين بنزين 95", account: "cib", to_account: "", source: "voice", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-12", date: "2026-11-08", logged: "2026-11-08 16:00", amount_pt: 78000, my_share_pt: 78000, kind: "free", category: "تسوق", note: "كتب ومراجع علم بيانات", account: "cib", to_account: "", source: "web", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-13", date: "2026-11-07", logged: "2026-11-07 12:00", amount_pt: 850000, my_share_pt: 850000, kind: "fixed", category: "", note: "إيجار وصيانة الشهر", account: "cib", to_account: "", source: "web", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-14", date: "2026-11-06", logged: "2026-11-06 16:40", amount_pt: 62000, my_share_pt: 62000, kind: "free", category: "أكل وشرب", note: "غداء الجمعة مع العائلة", account: "cib", to_account: "", source: "voice", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-15", date: "2026-11-05", logged: "2026-11-05 10:00", amount_pt: 500000, my_share_pt: 500000, kind: "goal", category: "", note: "تحويل لصندوق الطوارئ", account: "cib", to_account: "", source: "web", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-16", date: "2026-11-04", logged: "2026-11-04 09:05", amount_pt: 11000, my_share_pt: 11000, kind: "free", category: "أكل وشرب › قهوة", note: "إسبريسو دبل", account: "cash", to_account: "", source: "text", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-17", date: "2026-11-03", logged: "2026-11-03 19:20", amount_pt: 58000, my_share_pt: 58000, kind: "free", category: "بيت وفواتير", note: "شحن عداد كهرباء وإنترنت فايبر", account: "instapay", to_account: "", source: "text", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-18", date: "2026-11-02", logged: "2026-11-02 20:10", amount_pt: 95000, my_share_pt: 95000, kind: "free", category: "تسوق", note: "ملابس خريفية", account: "cib", to_account: "", source: "web", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-19", date: "2026-11-01", logged: "2026-11-01 09:50", amount_pt: 36500, my_share_pt: 36500, kind: "free", category: "أكل وشرب", note: "فطور وقهوة أول الشهر", account: "instapay", to_account: "", source: "text", import_id: "", estimated: false, trace: "", shares: [] },
  { id: "tx-20", date: "2026-11-01", logged: "2026-11-01 08:00", amount_pt: 5500000, my_share_pt: 5500000, kind: "income", category: "", note: "راتب ومكافأة الربع", account: "cib", to_account: "", source: "web", import_id: "", estimated: false, trace: "", shares: [] },
];

const DEMO_ACCOUNTS = [
  { id: "cib", name: "بنك CIB", type: "bank", opening_balance_pt: 2500000, balance_pt: 4285000, is_default: true, archived: false },
  { id: "instapay", name: "إنستا باي / محفظة", type: "wallet", opening_balance_pt: 500000, balance_pt: 640000, is_default: false, archived: false },
  { id: "cash", name: "كاش", type: "cash", opening_balance_pt: 200000, balance_pt: 185000, is_default: false, archived: false },
];

const DEMO = {
  home: {
    mode: "monthly",
    pool_start: "",
    unsplit_pt: 0,
    unsplit_count: 0,
    month: "2026-11",
    budget_pt: 1800000,
    used_pt: 645500,
    remaining_pt: 1154500,
    count: 20,
    guidance: {
      days_left: 12,
      safe_per_day_pt: 96208,
      projected_pt: 1075833,
      run_out_date: null,
    },
    pending: "",
    reads_screenshots: true,
    insight: "سرعة الحرق اليومي (358.6 ج.م/يوم) أقل من السقف اليومي المتاح، ومعظم المصاريف مركزة في الأكل والشرب والتسوق.",
    accounts: DEMO_ACCOUNTS,
    categories: ["أكل وشرب", "أكل وشرب › قهوة", "أكل وشرب › عشاء", "مواصلات", "بيت وفواتير", "تسوق", "صحة"],
    people: [
      { key: "أحمد", name: "أحمد طارق" },
      { key: "سارة", name: "سارة محمود" },
      { key: "كريم", name: "كريم حسن" },
    ],
    recent: DEMO_ENTRIES,
  },
  planner: {
    month: "2026-11",
    budget_mode: "monthly",
    monthly_saving_pt: 2300000,
    money: {
      cash_pt: 5110000,
      people_pt: 165000,
      investments_pt: 14850000,
      total_pt: 20125000,
    },
    plan: {
      income_pt: 5500000,
      free_pt: 1800000,
      fixed_pt: 1400000,
      invest_pt: 1300000,
      safety_pt: 200000,
      goal_allocations: { "g-1": 600000, "g-2": 200000 },
    },
    goals: [
      { id: "g-1", name: "صندوق الطوارئ (6 شهور)", price_pt: 18000000, priority: 1, status: "active", bought_txn_id: "", saved_pt: 12600000, left_pt: 5400000, ready: false, ready_month: "2027-08", monthly_pt: 600000 },
      { id: "g-2", name: "سفرية الصيف - دهب وأوروبا", price_pt: 6500000, priority: 2, status: "active", bought_txn_id: "", saved_pt: 2800000, left_pt: 3700000, ready: false, ready_month: "2027-11", monthly_pt: 200000 },
    ],
    paths: [
      {
        id: "p-1",
        name: "استمرار الراتب حتى 2027-06 مع تفرغ 6 شهور",
        income_end_date: "2027-06-30",
        monthly_cost_pt: 3200000,
        upfront_cost_pt: 1500000,
        months: 6,
        notes: "تفرغ لبناء مشروع جانبي بعد 7 رواتب",
        salaries_left: 7,
        needed_pt: 20700000,
        normal: { available_pt: 36225000, left_after_path_pt: 15525000, left_after_goals_pt: 6425000, runway_months: 11.3 },
        investments_down: { available_pt: 33255000, left_after_path_pt: 12555000, left_after_goals_pt: 3455000, runway_months: 10.4 },
      },
      {
        id: "p-2",
        name: "الانتقال فوراً خلال شهر",
        income_end_date: "2026-12-31",
        monthly_cost_pt: 3200000,
        upfront_cost_pt: 1500000,
        months: 6,
        notes: "الاعتماد على المدخرات الحالية والذهب",
        salaries_left: 1,
        needed_pt: 20700000,
        normal: { available_pt: 22425000, left_after_path_pt: 1725000, left_after_goals_pt: -7375000, runway_months: 7.0 },
        investments_down: { available_pt: 19455000, left_after_path_pt: -1245000, left_after_goals_pt: -10345000, runway_months: 6.1 },
      },
    ],
    unsplit: [],
    splits: [],
  },
  dashboard: {
    month: "2026-11",
    months: ["2026-11", "2026-10", "2026-09", "2026-08", "2026-07", "2026-06", "2026-05", "2026-04"],
    budget_pt: 1800000,
    used_pt: 645500,
    remaining_pt: 1154500,
    fixed_pt: 850000,
    goal_pt: 500000,
    income_pt: 5500000,
    money: { cash_pt: 5110000, people_pt: 165000, investments_pt: 14850000, total_pt: 20125000 },
    net_worth: [
      { month: "2026-04", cash_pt: 3250000, people_pt: 60000, investments_pt: 8600000, total_pt: 11910000 },
      { month: "2026-05", cash_pt: 3520000, people_pt: 75000, investments_pt: 9400000, total_pt: 12995000 },
      { month: "2026-06", cash_pt: 3800000, people_pt: 80000, investments_pt: 10200000, total_pt: 14080000 },
      { month: "2026-07", cash_pt: 4100000, people_pt: 120000, investments_pt: 11100000, total_pt: 15320000 },
      { month: "2026-08", cash_pt: 4350000, people_pt: 95000, investments_pt: 12050000, total_pt: 16495000 },
      { month: "2026-09", cash_pt: 4600000, people_pt: 140000, investments_pt: 13100000, total_pt: 17840000 },
      { month: "2026-10", cash_pt: 4890000, people_pt: 110000, investments_pt: 13950000, total_pt: 18950000 },
      { month: "2026-11", cash_pt: 5110000, people_pt: 165000, investments_pt: 14850000, total_pt: 20125000 },
    ],
    on_track: {
      days: [
        { day: 1, used_pt: 36500, pace_pt: 60000 },
        { day: 2, used_pt: 131500, pace_pt: 120000 },
        { day: 3, used_pt: 189500, pace_pt: 180000 },
        { day: 4, used_pt: 200500, pace_pt: 240000 },
        { day: 5, used_pt: 200500, pace_pt: 300000 },
        { day: 6, used_pt: 262500, pace_pt: 360000 },
        { day: 7, used_pt: 262500, pace_pt: 420000 },
        { day: 8, used_pt: 340500, pace_pt: 480000 },
        { day: 9, used_pt: 372500, pace_pt: 540000 },
        { day: 10, used_pt: 384500, pace_pt: 600000 },
        { day: 11, used_pt: 428500, pace_pt: 660000 },
        { day: 12, used_pt: 448000, pace_pt: 720000 },
        { day: 13, used_pt: 516000, pace_pt: 780000 },
        { day: 14, used_pt: 558500, pace_pt: 840000 },
        { day: 15, used_pt: 568000, pace_pt: 900000 },
        { day: 16, used_pt: 604000, pace_pt: 960000 },
        { day: 17, used_pt: 618500, pace_pt: 1020000 },
        { day: 18, used_pt: 645500, pace_pt: 1080000 },
      ],
    },
    history: [
      { month: "2026-04", used_pt: 1580000, fixed_pt: 1300000, goal_pt: 750000, income_pt: 5000000, budget_pt: 1650000 },
      { month: "2026-05", used_pt: 1690000, fixed_pt: 1320000, goal_pt: 780000, income_pt: 5000000, budget_pt: 1650000 },
      { month: "2026-06", used_pt: 1620000, fixed_pt: 1350000, goal_pt: 800000, income_pt: 5200000, budget_pt: 1700000 },
      { month: "2026-07", used_pt: 1790000, fixed_pt: 1350000, goal_pt: 850000, income_pt: 5200000, budget_pt: 1700000 },
      { month: "2026-08", used_pt: 1540000, fixed_pt: 1400000, goal_pt: 950000, income_pt: 5500000, budget_pt: 1800000 },
      { month: "2026-09", used_pt: 1680000, fixed_pt: 1400000, goal_pt: 1000000, income_pt: 5500000, budget_pt: 1800000 },
      { month: "2026-10", used_pt: 1710000, fixed_pt: 1400000, goal_pt: 1000000, income_pt: 5500000, budget_pt: 1800000 },
      { month: "2026-11", used_pt: 645500, fixed_pt: 850000, goal_pt: 500000, income_pt: 5500000, budget_pt: 1800000 },
    ],
    categories: [
      {
        key: "أكل وشرب",
        name: "أكل وشرب",
        category: "أكل وشرب",
        total_pt: 259000,
        limit_pt: 600000,
        children: [
          { key: "أكل وشرب › قهوة", name: "قهوة", category: "أكل وشرب › قهوة", total_pt: 47000, limit_pt: 180000, children: [] },
          { key: "أكل وشرب › عشاء", name: "عشاء", category: "أكل وشرب › عشاء", total_pt: 27000, limit_pt: 0, children: [] },
        ],
      },
      { key: "تسوق", name: "تسوق", category: "تسوق", total_pt: 285000, limit_pt: 400000, children: [] },
      { key: "مواصلات", name: "مواصلات", category: "مواصلات", total_pt: 75500, limit_pt: 350000, children: [] },
      { key: "صحة", name: "صحة", category: "صحة", total_pt: 68000, limit_pt: 250000, children: [] },
      { key: "بيت وفواتير", name: "بيت وفواتير", category: "بيت وفواتير", total_pt: 58000, limit_pt: 200000, children: [] },
    ],
    top_notes: [
      { note: "غداء وعشاء خارجي", total_pt: 212000, count: 6 },
      { note: "تسوق ومستلزمات", total_pt: 285000, count: 3 },
      { note: "أوبر ومواصلات", total_pt: 75500, count: 9 },
      { note: "قهوة الصبح", total_pt: 47000, count: 11 },
      { note: "صيدلية وصحة", total_pt: 68000, count: 2 },
      { note: "فواتير وشحن", total_pt: 58000, count: 4 },
    ],
  },
  investments: {
    total_pt: 14850000,
    account_values: [{ account: "thndr", value_pt: 14850000 }],
    holdings: [
      { ticker: "COMI", asset_class: "stock", quantity: 600, cost_pt: 4680000, value_pt: 5460000, unrealized_pt: 780000, realized_pt: 420000 },
      { ticker: "AZG-GOLD", asset_class: "gold", quantity: 12.5, cost_pt: 4100000, value_pt: 4890000, unrealized_pt: 790000, realized_pt: 0 },
      { ticker: "CI-MMF", asset_class: "fund", quantity: 1500, cost_pt: 2830000, value_pt: 3100000, unrealized_pt: 270000, realized_pt: 500000 },
      { ticker: "FWRY", asset_class: "stock", quantity: 1800, cost_pt: 1400000, value_pt: 1400000, unrealized_pt: 0, realized_pt: 0 },
    ],
    trades: [
      { id: "tr-1", trade_date: "2026-11-08", ticker: "COMI", asset_class: "stock", side: "buy", quantity: 100, price_pt: 8950, fees_pt: 1500, source: "web" },
      { id: "tr-2", trade_date: "2026-11-02", ticker: "AZG-GOLD", asset_class: "gold", side: "buy", quantity: 2.5, price_pt: 385000, fees_pt: 2000, source: "email" },
      { id: "tr-3", trade_date: "2026-10-24", ticker: "CI-MMF", asset_class: "fund", side: "buy", quantity: 150, price_pt: 20000, fees_pt: 0, source: "web" },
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
        type: "goal",
        reason: "بناءً على طلبك لمتابعة تحديث اللابتوب، أقترح إضافته كهدف رسمي في الخطة.",
        payload: { name: "تحديث اللابتوب", price_pt: 5500000, priority: 2 },
      },
    ],
    runs: [
      { id: "run-1", trigger: "daily_digest", status: "ok", summary: "مراجعة مصاريف أمس وتحديث ملاحظة الإيقاع اليومي.", created_utc: "2026-11-18T19:00:00Z", trace: "trc-run-1", changes: 0, undone: false },
      { id: "run-2", trigger: "email_thndr", status: "ok", summary: "قراءة فاتورة شراء 100 سهم COMI من بريد ثاندر وتسجيلها.", created_utc: "2026-11-08T13:15:00Z", trace: "trc-run-2", changes: 1, undone: false },
    ],
    notes: [
      { id: "n-1", text: "الراتب بينزل يوم 27 من كل شهر في حساب CIB." },
      { id: "n-2", text: "يفضل إبقاء مصاريف القهوة تحت 1,800 ج.م شهرياً." },
    ],
    followups: [
      { id: "f-1", date: "2026-11-22", hour: 9, task: "مراجعة استرداد 500 ج.م من المتجر" },
    ],
    insight: "إيقاع الصرف منضبط هذا الشهر، والرصيد الاحتياطي جاهز لتحويش الأهداف.",
    usage: { usd: 4.85, cap: 75.0, over: false },
  },
  settings: {
    budget_pt: 1800000,
    budget_mode: "monthly",
    pool_start: "",
    accounts: DEMO_ACCOUNTS,
    categories: [
      { key: "أكل وشرب", canonical: "أكل وشرب", name: "أكل وشرب", parent: "", depth: 1, limit_pt: 600000 },
      { key: "أكل وشرب › قهوة", canonical: "أكل وشرب › قهوة", name: "قهوة", parent: "أكل وشرب", depth: 2, limit_pt: 180000 },
      { key: "أكل وشرب › عشاء", canonical: "أكل وشرب › عشاء", name: "عشاء", parent: "أكل وشرب", depth: 2, limit_pt: 0 },
      { key: "مواصلات", canonical: "مواصلات", name: "مواصلات", parent: "", depth: 1, limit_pt: 350000 },
      { key: "تسوق", canonical: "تسوق", name: "تسوق", parent: "", depth: 1, limit_pt: 400000 },
      { key: "صحة", canonical: "صحة", name: "صحة", parent: "", depth: 1, limit_pt: 250000 },
      { key: "بيت وفواتير", canonical: "بيت وفواتير", name: "بيت وفواتير", parent: "", depth: 1, limit_pt: 200000 },
    ],
    profile: "الراتب ينزل يوم 27 في CIB؛ توازن الاستثمار بين أسهم قيادية وذهب وصندوق نقدي.",
  },
  learned: {
    lessons: [
      { key: "l-1", was: "مشتريات", note: "سبانيش لاتيه", category: "أكل وشرب › قهوة", kind: "free", count: 3 },
    ],
    notes: [
      { id: "n-1", text: "الراتب بينزل يوم 27 من كل شهر في حساب CIB." },
    ],
  },
  traces: {
    traces: [
      { id: "trc-voice-01", source: "web", label: "voice", status: "ok", summary: "عشاء مشترك في المعادي 540", ms: 1640, usd: 0.0021, flags: [], created_utc: "2026-11-18T19:14:00Z" },
      { id: "trc-text-02", source: "telegram", label: "expense", status: "ok", summary: "145 سبانيش لاتيه", ms: 490, usd: 0.0004, flags: [], created_utc: "2026-11-18T07:32:00Z" },
    ],
    next: "",
  },
  tracesStats: {
    days: ["2026-11-12", "2026-11-13", "2026-11-14", "2026-11-15", "2026-11-16", "2026-11-17", "2026-11-18"],
    month_usd: 4.85,
    cap_usd: 75.0,
    volume: [
      { day: "2026-11-12", telegram: 3, web: 2, email: 0, job: 1, outsider: 0 },
      { day: "2026-11-13", telegram: 4, web: 1, email: 0, job: 1, outsider: 0 },
      { day: "2026-11-14", telegram: 2, web: 3, email: 0, job: 1, outsider: 0 },
      { day: "2026-11-15", telegram: 1, web: 2, email: 0, job: 1, outsider: 0 },
      { day: "2026-11-16", telegram: 2, web: 4, email: 1, job: 1, outsider: 0 },
      { day: "2026-11-17", telegram: 5, web: 1, email: 0, job: 1, outsider: 0 },
      { day: "2026-11-18", telegram: 3, web: 3, email: 0, job: 1, outsider: 0 },
    ],
    cost: [
      { day: "2026-11-12", total: 0.12, parse: 0.03, agent: 0.07, speech_to_text: 0.01, translate: 0.01, other: 0 },
      { day: "2026-11-13", total: 0.14, parse: 0.04, agent: 0.08, speech_to_text: 0.01, translate: 0.01, other: 0 },
      { day: "2026-11-14", total: 0.11, parse: 0.02, agent: 0.07, speech_to_text: 0.02, translate: 0, other: 0 },
      { day: "2026-11-15", total: 0.09, parse: 0.02, agent: 0.06, speech_to_text: 0.01, translate: 0, other: 0 },
      { day: "2026-11-16", total: 0.21, parse: 0.05, agent: 0.13, speech_to_text: 0.02, translate: 0.01, other: 0 },
      { day: "2026-11-17", total: 0.15, parse: 0.04, agent: 0.09, speech_to_text: 0.02, translate: 0, other: 0 },
      { day: "2026-11-18", total: 0.18, parse: 0.03, agent: 0.12, speech_to_text: 0.02, translate: 0.01, other: 0 },
    ],
    quality: [
      { day: "2026-11-12", traces: 6, errors: 0, unknown: 0, corrected: 0, bad: 0 },
      { day: "2026-11-13", traces: 6, errors: 0, unknown: 0, corrected: 1, bad: 0 },
      { day: "2026-11-14", traces: 6, errors: 0, unknown: 1, corrected: 0, bad: 0 },
      { day: "2026-11-15", traces: 4, errors: 0, unknown: 0, corrected: 0, bad: 0 },
      { day: "2026-11-16", traces: 8, errors: 0, unknown: 0, corrected: 0, bad: 0 },
      { day: "2026-11-17", traces: 7, errors: 0, unknown: 0, corrected: 0, bad: 0 },
      { day: "2026-11-18", traces: 7, errors: 0, unknown: 0, corrected: 0, bad: 0 },
    ],
    speed: [
      { step: "request · telegram", count: 20, p50: 780, p95: 1920 },
      { step: "request · web", count: 16, p50: 940, p95: 2410 },
      { step: "parse", count: 28, p50: 420, p95: 880 },
      { step: "agent", count: 8, p50: 1420, p95: 3650 },
    ],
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
      run_out_date: "2026-11-23",
    },
    pending: "سمعت 12,450.75 ج.م عزومة عشاء كبيرة ومشتريات للبيت مع أحمد طارق وسارة محمود وكريم حسن، صح؟",
    insight: "تنبيه: تجاوزت ميزانية المصاريف الحرة بمقدار 4,450.50 ج.م قبل نهاية الشهر بـ 4 أيام.",
    recent: [
      {
        id: "w-1",
        date: "2026-11-26",
        logged: "2026-11-26 23:45",
        amount_pt: 985425,
        my_share_pt: 345425,
        kind: "free",
        category: "أكل وشرب › مناسبات عائلية",
        note: "عزومة عشاء كبيرة جداً في الزمالك مع صحاب الشغل والأسرة شاملة الخدمة والضريبة والحلويات",
        account: "cib",
        to_account: "",
        source: "voice",
        import_id: "",
        estimated: true,
        trace: "trc-voice-01",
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
    mode: "monthly",
    pool_start: "",
    unsplit_pt: 0,
    unsplit_count: 0,
    month: "2026-11",
    budget_pt: 1500000,
    used_pt: 0,
    remaining_pt: 1500000,
    count: 0,
    guidance: { days_left: 30, safe_per_day_pt: 50000, projected_pt: 0, run_out_date: null },
    pending: "",
    reads_screenshots: true,
    insight: "",
    accounts: [
      { id: "cash", name: "فلوس", type: "cash", opening_balance_pt: 0, balance_pt: 0, is_default: true, archived: false },
      { id: "thndr", name: "ثاندر", type: "investment", opening_balance_pt: 0, balance_pt: 0, is_default: false, archived: false },
    ],
    categories: ["أكل وشرب", "مواصلات"],
    people: [],
    recent: [],
  },
  planner: {
    month: "2026-11",
    budget_mode: "monthly",
    monthly_saving_pt: 0,
    money: { cash_pt: 0, people_pt: 0, investments_pt: 0, total_pt: 0 },
    plan: { income_pt: 0, free_pt: 0, fixed_pt: 0, invest_pt: 0, safety_pt: 0, goal_allocations: {} },
    goals: [],
    paths: [],
    unsplit: [],
    splits: [],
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
    money: { cash_pt: 0, people_pt: 0, investments_pt: 0, total_pt: 0 },
    net_worth: [],
    on_track: { days: [] },
    history: [],
    categories: [],
    top_notes: [],
  },
  investments: { total_pt: 0, account_values: [], holdings: [], trades: [] },
  people: { people: [] },
  inbox: { proposals: [], runs: [], notes: [], followups: [], insight: "", usage: { usd: 0, cap: 75.0, over: false } },
  settings: {
    budget_pt: 1500000,
    budget_mode: "monthly",
    pool_start: "",
    accounts: [
      { id: "cash", name: "فلوس", type: "cash", opening_balance_pt: 0, balance_pt: 0, is_default: true, archived: false },
      { id: "thndr", name: "ثاندر", type: "investment", opening_balance_pt: 0, balance_pt: 0, is_default: false, archived: false },
    ],
    categories: [],
    profile: "",
  },
  learned: { lessons: [], notes: [] },
  traces: { traces: [], next: "" },
  tracesStats: { days: [], month_usd: 0, cap_usd: 75.0, volume: [], cost: [], quality: [], speed: [] },
};

const STATE = {
  demo: structuredClone(DEMO),
  worst: structuredClone(WORST),
  empty: structuredClone(EMPTY),
};

const WEEKDAY_ORDER = ["sat", "sun", "mon", "tue", "wed", "thu", "fri"];

function buildMockDashboard(dataset, path) {
  const q = new URLSearchParams((path.split("?")[1] || ""));
  const base = dataset.dashboard || EMPTY.dashboard;
  const entries = dataset.home?.recent || [];
  const accounts = dataset.settings?.accounts || dataset.home?.accounts || [];
  const categoriesList = dataset.home?.categories || [];

  const range = q.get("range") || "month";
  const win = Number(q.get("window") || 12);
  const kinds = (q.get("kinds") || "free").split(",").filter(Boolean);
  const account = q.get("account") || "";
  const category = q.get("category") || "";
  const basis = q.get("basis") || "mine";
  const limit = Number(q.get("limit") || 8);
  const sort = q.get("sort") || "amount";
  const fromParam = q.get("from") || "";
  const toParam = q.get("to") || "";

  const valOf = (e) => (basis === "gross" ? e.amount_pt || e.my_share_pt || 0 : e.my_share_pt ?? e.amount_pt ?? 0);
  const periodFiltered = entries.filter((e) => {
    if (account && e.account !== account) return false;
    if (range === "custom" && fromParam && toParam && (e.date < fromParam || e.date > toParam)) return false;
    return true;
  });
  const spendRows = periodFiltered.filter((e) => {
    if (!kinds.includes(e.kind)) return false;
    if (category && !(e.category || "").startsWith(category)) return false;
    return true;
  });

  const histRaw = base.history || [];
  const nwRaw = base.net_worth || [];
  const history = histRaw.slice(-Math.min(win, histRaw.length || 1));
  const net_worth = nwRaw.slice(-Math.min(win, nwRaw.length || 1));

  // Build daily/interval series from base on_track + filtered entries
  const dayTotals = new Map();
  for (const e of spendRows) {
    const day = Number(String(e.date).slice(8, 10)) || 1;
    dayTotals.set(day, (dayTotals.get(day) || 0) + valOf(e));
  }
  const baseDays = base.on_track?.days || [];
  let running = 0;
  const points = baseDays.map((d, idx) => {
    const prevUsed = idx > 0 ? baseDays[idx - 1].used_pt : 0;
    const rawSpent = Math.max(0, (d.used_pt || 0) - prevUsed);
    const spent_pt = entries.length > 0 && spendRows.length !== entries.filter((x) => x.kind === "free").length
      ? dayTotals.get(d.day) || 0
      : rawSpent;
    running += spent_pt;
    const prevSpent = Math.round(spent_pt * 1.12);
    return {
      date: `2026-11-${String(d.day).padStart(2, "0")}`,
      label: String(d.day),
      spent_pt,
      cumulative_pt: running,
      pace_pt: range === "month" ? d.pace_pt : null,
      prev_spent_pt: prevSpent,
      prev_cumulative_pt: Math.round(running * 1.09),
    };
  });

  const noteMap = new Map();
  for (const e of spendRows) {
    const k = e.note || e.category || "-";
    const cur = noteMap.get(k) || { note: k, total_pt: 0, count: 0 };
    cur.total_pt += valOf(e);
    cur.count += 1;
    noteMap.set(k, cur);
  }
  const computedNotes = Array.from(noteMap.values())
    .sort((a, b) => (sort === "count" ? b.count - a.count || b.total_pt - a.total_pt : b.total_pt - a.total_pt))
    .slice(0, limit);
  const top_notes = computedNotes.length > 0 ? computedNotes : (base.top_notes || []).slice(0, limit);
  const top_items = top_notes.map((n) => ({ key: n.note, name: n.note, total_pt: n.total_pt, count: n.count }));
  const merchantMap = new Map();
  for (const e of spendRows) {
    const m = e.receipt?.merchant || e.merchant;
    if (!m) continue;
    const cur = merchantMap.get(m) || { key: m, name: m, total_pt: 0, count: 0 };
    cur.total_pt += valOf(e);
    cur.count += 1;
    merchantMap.set(m, cur);
  }
  const top_merchants = Array.from(merchantMap.values())
    .sort((a, b) => (sort === "count" ? b.count - a.count || b.total_pt - a.total_pt : b.total_pt - a.total_pt))
    .slice(0, limit);

  const by_account = accounts.map((acc) => {
    const spend_pt = spendRows.filter((e) => e.account === acc.id).reduce((s, e) => s + valOf(e), 0);
    const income_pt = entries.filter((e) => e.account === acc.id && e.kind === "income").reduce((s, e) => s + e.amount_pt, 0);
    const count = spendRows.filter((e) => e.account === acc.id).length;
    return {
      id: acc.id,
      name: acc.name,
      type: acc.type,
      archived: Boolean(acc.archived),
      balance_pt: acc.balance_pt ?? acc.opening_balance_pt ?? 0,
      spend_pt,
      income_pt,
      count,
    };
  });

  const wdTotals = new Map(WEEKDAY_ORDER.map((k) => [k, { day: k, total_pt: 0, avg_pt: 0, count: 0, occurrences: 3 }]));
  for (const e of spendRows) {
    const dt = new Date(`${e.date}T12:00:00Z`);
    const jsDay = dt.getUTCDay(); // 0=Sun..6=Sat
    const key = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"][jsDay] || "sat";
    const row = wdTotals.get(key);
    row.total_pt += valOf(e);
    row.count += 1;
    row.avg_pt = Math.round(row.total_pt / row.occurrences);
  }
  const by_weekday = WEEKDAY_ORDER.map((d) => wdTotals.get(d));

  const spendPt = spendRows.reduce((s, e) => s + valOf(e), 0) || (spendRows.length === 0 && entries.length === 0 ? 0 : base.used_pt || 0);
  const freePt = periodFiltered.filter((e) => e.kind === "free").reduce((s, e) => s + valOf(e), 0) || base.used_pt || 0;
  const fixedPt = periodFiltered.filter((e) => e.kind === "fixed").reduce((s, e) => s + valOf(e), 0) || base.fixed_pt || 0;
  const goalPt = periodFiltered.filter((e) => e.kind === "goal").reduce((s, e) => s + valOf(e), 0) || base.goal_pt || 0;
  const incomePt = periodFiltered.filter((e) => e.kind === "income").reduce((s, e) => s + e.amount_pt, 0) || base.income_pt || 0;
  const outflowPt = freePt + fixedPt + goalPt;
  const netSavedPt = incomePt - outflowPt;
  const days = Math.max(1, baseDays.length || 18);

  const rawCats = (base.categories || []).map((c) => ({
    ...c,
    count: c.count || 3,
    children: (c.children || []).map((ch) => ({ ...ch, count: ch.count || 2 })),
  }));
  const categories = category
    ? rawCats.filter((c) => c.key === category || c.category === category || category.startsWith(`${c.key} ›`))
    : rawCats;

  return {
    ...base,
    history,
    net_worth,
    top_notes,
    top_items,
    top_merchants,
    categories,
    period: {
      range,
      from: fromParam || "2026-11-01",
      to: toParam || "2026-11-18",
      days,
      anchor_month: base.month || "2026-11",
    },
    summary: {
      spend_pt: spendPt,
      free_pt: freePt,
      fixed_pt: fixedPt,
      goal_pt: goalPt,
      income_pt: incomePt,
      outflow_pt: outflowPt,
      net_saved_pt: netSavedPt,
      savings_rate_pct: incomePt > 0 ? Math.round((netSavedPt / incomePt) * 1000) / 10 : null,
      daily_avg_pt: Math.round(spendPt / days),
      entry_count: spendRows.length,
      days,
      prev: {
        spend_pt: Math.round(spendPt * 1.12),
        income_pt: incomePt,
        spend_delta_pct: spendPt > 0 ? -10.7 : null,
        income_delta_pct: 0,
      },
    },
    series: { granularity: range === "all" || range === "12m" ? "month" : range === "90d" ? "week" : "day", points },
    by_account,
    by_weekday,
    filter_options: { accounts, categories: categoriesList },
    prefs: dataset.dashboardPrefs || null,
  };
}

export function mockApiResponse(mode, path, options = {}) {
  const dataset = STATE[mode] || STATE.demo;
  const clean = path.split("?")[0];
  const method = (options.method || "GET").toUpperCase();
  const body = options.body || {};

  if (method !== "GET") {
    if (clean === "reset" && method === "POST") {
      STATE[mode] = structuredClone(EMPTY);
      return { ok: true };
    }
    if (clean === "dashboard/prefs" && method === "PUT") {
      dataset.dashboardPrefs = body;
      return { ok: true, prefs: body };
    }
    if (clean === "entries" && method === "POST") {
      const pt = Math.round((Number(body.amount) || 0) * 100);
      const entry = {
        id: `tx-${Date.now()}`,
        date: body.date || "2026-11-18",
        logged: `${body.date || "2026-11-18"} 12:00`,
        amount_pt: pt,
        my_share_pt: pt,
        kind: body.kind || "free",
        category: body.category || "",
        note: body.note || "",
        account: body.account || "cib",
        to_account: body.to_account || "",
        source: "web",
        import_id: "",
        estimated: false,
        trace: "",
        shares: [],
      };
      dataset.home.recent = [entry, ...dataset.home.recent];
      if (entry.kind === "free") {
        dataset.home.used_pt += pt;
        dataset.home.remaining_pt -= pt;
      }
      return { ok: true, remaining_pt: dataset.home.remaining_pt };
    }
    if (clean.startsWith("entries/") && method === "DELETE") {
      const id = clean.split("/")[1];
      dataset.home.recent = dataset.home.recent.filter((e) => e.id !== id);
      return { ok: true, removed: 1 };
    }
    if (clean === "message" && method === "POST") {
      const text = String(body.text || "").trim();
      const isEn = body.lang === "en";
      if (["أيوه", "yes", "لأ", "no"].includes(text.toLowerCase())) {
        const yes = text === "أيوه" || text.toLowerCase() === "yes";
        dataset.home.pending = "";
        return { reply: isEn ? (yes ? "Confirmed and saved." : "Cancelled.") : yes ? "تم التأكيد والحفظ." : "تم الإلغاء." };
      }
      const m = text.match(/(\d+(?:\.\d+)?)/);
      if (m) {
        const pt = Math.round(Number(m[1]) * 100);
        const note = text.replace(m[0], "").trim() || (isEn ? "Quick expense" : "مصروف سريع");
        dataset.home.recent = [
          {
            id: `tx-${Date.now()}`,
            date: "2026-11-18",
            logged: "2026-11-18 12:00",
            amount_pt: pt,
            my_share_pt: pt,
            kind: "free",
            category: "أكل وشرب",
            note,
            account: "cib",
            to_account: "",
            source: "text",
            import_id: "",
            estimated: false,
            trace: "",
            shares: [],
          },
          ...dataset.home.recent,
        ];
        dataset.home.used_pt += pt;
        dataset.home.remaining_pt -= pt;
        dataset.home.count += 1;
        return {
          reply: isEn
            ? `Logged ${m[1]} EGP (${note}). ${(dataset.home.remaining_pt / 100).toLocaleString("en-US")} EGP left.`
            : `تمام، اتسجل ${m[1]} ج.م (${note}). فاضل ${(dataset.home.remaining_pt / 100).toLocaleString("en-US")} ج.م.`,
        };
      }
      return { reply: isEn ? `Logged: ${text}` : `تم: ${text}` };
    }
    return { ok: true, reply: "تم الحفظ." };
  }

  if (clean === "home") return dataset.home;
  if (clean === "entries") return { month: "2026-11", entries: dataset.home.recent };
  if (clean === "planner") return dataset.planner;
  if (clean === "dashboard") return buildMockDashboard(dataset, path);
  if (clean === "backup") return { mode, exported_at: new Date().toISOString(), data: dataset };
  if (clean === "investments") return dataset.investments;
  if (clean === "people") return dataset.people;
  if (clean === "inbox") return dataset.inbox;
  if (clean === "settings") return dataset.settings;
  if (clean === "learned") return dataset.learned;
  if (clean === "imports") return { imports: [] };
  if (clean === "traces") return dataset.traces;
  if (clean === "traces/stats") return dataset.tracesStats;
  if (clean === "evalcases") return { cases: [] };
  if (clean === "threads") {
    return { quick: "quick", threads: mode === "empty" ? [] : [{ id: "quick", title: "" }, { id: "t1", title: "خطة صيانة العربية" }] };
  }
  if (clean === "chat") {
    return mode === "empty"
      ? { thread: "quick", title: "", messages: [] }
      : {
          thread: "quick",
          title: "",
          messages: [
            { id: "m1", role: "user", text: "دفعت 350 غدا امبارح", source: "telegram", proposals: [] },
            { id: "m2", role: "assistant", text: "سجلت 350 ج.م غدا امبارح في حسابك.", source: "telegram", run_id: "r1", changes: 1, undone: false, proposals: [] },
          ],
        };
  }
  return {};
}
