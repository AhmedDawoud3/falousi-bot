// The screens were drawn against the sample data in worstData.js. The real API names some fields differently;
// these functions rename real responses into the screens' shape. Renames and regrouping only: every money figure
// still comes from the backend.

const accounts = (list = []) =>
  list.map((a) => ({ ...a, key: a.id, opening_pt: a.opening_balance_pt }));

// Dashboard categories are a tree: top level first, each node with its children.
const categoryNode = (c) => ({ ...c, used_pt: c.total_pt, children: (c.children || []).map(categoryNode) });

const ADAPT = {
  home: (d) => ({
    ...d,
    accounts: accounts(d.accounts),
    guidance: d.guidance && { ...d.guidance, status: d.guidance.run_out_date ? "over" : "ok" },
  }),

  dashboard: (d) => ({
    ...d,
    on_track: (d.on_track?.days || []).map((day) => ({
      day: day.day,
      date: `${d.month}-${String(day.day).padStart(2, "0")}`,
      actual_pt: day.used_pt,
      budget_pt: day.pace_pt,
    })),
    month_history: (d.history || []).map((m) => ({ ...m, free_pt: m.used_pt })),
    net_worth: d.money || {},
    net_worth_history: d.net_worth || [],
    categories: (d.categories || []).map(categoryNode),
    top_notes: (d.top_notes || []).map((n) => ({ ...n, pt: n.total_pt })),
  }),

  planner: (d) => ({
    ...d,
    goals: (d.goals || []).map((g) => ({ ...g, target_pt: g.price_pt, monthly_needed_pt: g.monthly_pt })),
  }),

  inbox: (d) => ({
    ...d,
    runs: (d.runs || []).map((r) => ({ ...r, can_undo: r.changes > 0 })),
    notes: (d.notes || []).map((n) => ({ ...n, key: n.id })),
    usage: d.usage && { month: new Date().toISOString().slice(0, 7),spent_usd: d.usage.usd, cap_usd: d.usage.cap },
  }),

  settings: (d) => ({
    ...d,
    accounts: accounts(d.accounts),
    categories: (d.categories || []).map((c) => ({ ...c, name: c.name || c.canonical, monthly_limit_pt: c.limit_pt })),
  }),

  investments: (d) => ({
    ...d,
    portfolio_value_pt: d.total_pt,
    holdings: (d.holdings || []).map((h) => ({
      ...h,
      cost_basis_pt: h.cost_pt,
      current_value_pt: h.value_pt,
      unrealized_gain_pt: h.unrealized_pt,
      realized_gain_pt: h.realized_pt,
    })),
    trades: (d.trades || []).map((tr) => ({ ...tr, date: tr.trade_date })),
  }),
};

export function adapt(path, data) {
  const fix = ADAPT[path.split("?")[0]];
  return fix && data ? fix(data) : data;
}
