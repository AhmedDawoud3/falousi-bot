/**
 * Deterministic preview/stress datasets for UI testing (?data=demo | ?data=worst | ?data=empty).
 * Every object shape intentionally matches the exact backend JSON schema from falousi/webapi.py and falousi/agent.py.
 */

export { getDataMode, setDataMode } from "./dataMode.js";

import { EMPTY, STATE } from "./fixturesAlt.js";

const WEEKDAY_ORDER = ["sat", "sun", "mon", "tue", "wed", "thu", "fri"];

// biome-ignore lint/suspicious/noExplicitAny: mock API fixture dataset mirroring backend JSON shapes
type AnyRec = Record<string, any>;

function buildMockDashboard(dataset: AnyRec, path: string): AnyRec {
  const q = new URLSearchParams(path.split("?")[1] || "");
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

  const valOf = (e: AnyRec): number =>
    basis === "gross" ? e.amount_pt || e.my_share_pt || 0 : (e.my_share_pt ?? e.amount_pt ?? 0);
  const periodFiltered = entries.filter((e: AnyRec) => {
    if (account && e.account !== account) return false;
    if (range === "custom" && fromParam && toParam && (e.date < fromParam || e.date > toParam))
      return false;
    return true;
  });
  const spendRows = periodFiltered.filter((e: AnyRec) => {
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
  const baseDays: AnyRec[] = base.on_track?.days || [];
  let running = 0;
  const points = baseDays.map((d: AnyRec, idx: number) => {
    const prevUsed = idx > 0 ? baseDays[idx - 1].used_pt : 0;
    const rawSpent = Math.max(0, (d.used_pt || 0) - prevUsed);
    const spent_pt =
      entries.length > 0 &&
      spendRows.length !== entries.filter((x: AnyRec) => x.kind === "free").length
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
    .sort((a, b) =>
      sort === "count" ? b.count - a.count || b.total_pt - a.total_pt : b.total_pt - a.total_pt,
    )
    .slice(0, limit);
  const top_notes =
    computedNotes.length > 0 ? computedNotes : (base.top_notes || []).slice(0, limit);
  const top_items = top_notes.map((n: AnyRec) => ({
    key: n.note,
    name: n.note,
    total_pt: n.total_pt,
    count: n.count,
  }));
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
    .sort((a, b) =>
      sort === "count" ? b.count - a.count || b.total_pt - a.total_pt : b.total_pt - a.total_pt,
    )
    .slice(0, limit);

  const by_account = accounts.map((acc: AnyRec) => {
    const spend_pt = spendRows
      .filter((e: AnyRec) => e.account === acc.id)
      .reduce((s: number, e: AnyRec) => s + valOf(e), 0);
    const income_pt = entries
      .filter((e: AnyRec) => e.account === acc.id && e.kind === "income")
      .reduce((s: number, e: AnyRec) => s + e.amount_pt, 0);
    const count = spendRows.filter((e: AnyRec) => e.account === acc.id).length;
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

  const wdTotals = new Map(
    WEEKDAY_ORDER.map((k) => [k, { day: k, total_pt: 0, avg_pt: 0, count: 0, occurrences: 3 }]),
  );
  for (const e of spendRows) {
    const dt = new Date(`${e.date}T12:00:00Z`);
    const jsDay = dt.getUTCDay(); // 0=Sun..6=Sat
    const key = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"][jsDay] || "sat";
    const row = wdTotals.get(key);
    if (!row) continue;
    row.total_pt += valOf(e);
    row.count += 1;
    row.avg_pt = Math.round(row.total_pt / row.occurrences);
  }
  const by_weekday = WEEKDAY_ORDER.map((d) => wdTotals.get(d));

  const spendPt =
    spendRows.reduce((s: number, e: AnyRec) => s + valOf(e), 0) ||
    (spendRows.length === 0 && entries.length === 0 ? 0 : base.used_pt || 0);
  const freePt =
    periodFiltered
      .filter((e: AnyRec) => e.kind === "free")
      .reduce((s: number, e: AnyRec) => s + valOf(e), 0) ||
    base.used_pt ||
    0;
  const fixedPt =
    periodFiltered
      .filter((e: AnyRec) => e.kind === "fixed")
      .reduce((s: number, e: AnyRec) => s + valOf(e), 0) ||
    base.fixed_pt ||
    0;
  const goalPt =
    periodFiltered
      .filter((e: AnyRec) => e.kind === "goal")
      .reduce((s: number, e: AnyRec) => s + valOf(e), 0) ||
    base.goal_pt ||
    0;
  const incomePt =
    periodFiltered
      .filter((e: AnyRec) => e.kind === "income")
      .reduce((s: number, e: AnyRec) => s + e.amount_pt, 0) ||
    base.income_pt ||
    0;
  const outflowPt = freePt + fixedPt + goalPt;
  const netSavedPt = incomePt - outflowPt;
  const days = Math.max(1, baseDays.length || 18);

  const rawCats = (base.categories || []).map((c: AnyRec) => ({
    ...c,
    count: c.count || 3,
    children: (c.children || []).map((ch: AnyRec) => ({ ...ch, count: ch.count || 2 })),
  }));
  const categories = category
    ? rawCats.filter(
        (c: AnyRec) =>
          c.key === category || c.category === category || category.startsWith(`${c.key} ›`),
      )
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
    series: {
      granularity: range === "all" || range === "12m" ? "month" : range === "90d" ? "week" : "day",
      points,
    },
    by_account,
    by_weekday,
    filter_options: { accounts, categories: categoriesList },
    prefs: dataset.dashboardPrefs || null,
  };
}

export function mockApiResponse(
  mode: string,
  path: string,
  options: { method?: string; body?: unknown } = {},
): AnyRec {
  const dataset = (STATE as AnyRec)[mode] || STATE.demo;
  const clean = path.split("?")[0];
  const method = (options.method || "GET").toUpperCase();
  const body = (options.body || {}) as AnyRec;

  if (method !== "GET") {
    if (clean === "me/sms-token" && method === "POST") {
      return {
        token: "fls_sms_demo_token_1234567890",
        hint: "fls_sms_demo…7890",
        header: "X-SMS-Secret",
        endpoint: "/api/inbound/sms",
      };
    }
    if (clean === "me/sms-token" && method === "DELETE") {
      return { ok: true };
    }
    if (clean === "friends/request" && method === "POST") {
      return { ok: true, proposal_id: "prop-fr-demo" };
    }
    if (clean.startsWith("friends/requests/") && method === "POST") {
      return { ok: true };
    }
    if (clean.startsWith("friends/") && method === "DELETE") {
      return { ok: true };
    }
    if (clean.startsWith("people/") && clean.endsWith("/link") && method === "POST") {
      return { ok: true };
    }
    if (clean === "reset" && method === "POST") {
      (STATE as AnyRec)[mode] = structuredClone(EMPTY);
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
      dataset.home.recent = dataset.home.recent.filter((e: AnyRec) => e.id !== id);
      return { ok: true, removed: 1 };
    }
    if (clean === "message" && method === "POST") {
      const text = String(body.text || "").trim();
      const isEn = body.lang === "en";
      if (["أيوه", "yes", "لأ", "no"].includes(text.toLowerCase())) {
        const yes = text === "أيوه" || text.toLowerCase() === "yes";
        dataset.home.pending = "";
        return {
          reply: isEn
            ? yes
              ? "Confirmed and saved."
              : "Cancelled."
            : yes
              ? "تم التأكيد والحفظ."
              : "تم الإلغاء.",
        };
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

  if (clean === "auth/status") {
    return {
      authenticated: true,
      clerk_publishable_key: "",
      bot_username: "falousi_bot",
      user: {
        id: "owner",
        email: "owner@example.com",
        handle: "ahmed",
        display_name: "Ahmed",
        role: "super_admin",
        status: "active",
        needs_onboarding: false,
        telegram_linked: true,
        sms_key_configured: true,
        sms_key_hint: "fls_sms_demo…7890",
        ai_cap_usd: null,
        ai_used_usd: 1.42,
      },
    };
  }
  if (clean === "me") {
    return {
      id: "owner",
      email: "owner@example.com",
      handle: "ahmed",
      display_name: "Ahmed",
      role: "super_admin",
      status: "active",
      needs_onboarding: false,
      telegram_linked: true,
      sms_key_configured: true,
      sms_key_hint: "fls_sms_demo…7890",
      ai_cap_usd: null,
      ai_used_usd: 1.42,
    };
  }
  if (clean === "admin/users") {
    return {
      global_ai_used_usd: 1.85,
      global_ai_cap_usd: 75,
      users: [
        {
          id: "owner",
          email: "owner@example.com",
          handle: "ahmed",
          display_name: "Ahmed",
          role: "super_admin",
          status: "active",
          telegram_linked: true,
          ai_cap_usd: null,
          ai_used_usd: 1.42,
        },
        {
          id: "usr_demo1",
          email: "sara@example.com",
          handle: "sara",
          display_name: "Sara",
          role: "user",
          status: "active",
          telegram_linked: true,
          ai_cap_usd: 5,
          ai_used_usd: 0.43,
        },
      ],
    };
  }
  const mockFriends =
    mode === "empty"
      ? []
      : [
          {
            user_id: "owner",
            friend_id: "usr_demo1",
            handle: "sara",
            display_name: "سارة علي",
            people_key: "ساره",
          },
          {
            user_id: "owner",
            friend_id: "usr_demo2",
            handle: "omar_h",
            display_name: "عمر حسن",
            people_key: "",
          },
        ];
  if (clean === "home") return { ...dataset.home, friends: mockFriends };
  if (clean === "entries") return { month: "2026-11", entries: dataset.home.recent };
  if (clean === "planner") return dataset.planner;
  if (clean === "dashboard") return buildMockDashboard(dataset, path);
  if (clean === "backup") return { mode, exported_at: new Date().toISOString(), data: dataset };
  if (clean === "investments") return dataset.investments;
  if (clean === "people") return { ...dataset.people, friends: mockFriends };
  if (clean === "friends") return { friends: mockFriends, incoming: [], outgoing: [] };
  if (clean === "inbox") return dataset.inbox;
  if (clean === "settings") return dataset.settings;
  if (clean === "learned") return dataset.learned;
  if (clean === "imports") return { imports: [] };
  if (clean === "traces") return dataset.traces;
  if (clean === "traces/stats") return dataset.tracesStats;
  if (clean === "evalcases") return { cases: [] };
  if (clean === "threads") {
    return {
      quick: "quick",
      threads:
        mode === "empty"
          ? []
          : [
              { id: "quick", title: "" },
              { id: "t1", title: "خطة صيانة العربية" },
            ],
    };
  }
  if (clean === "chat") {
    return mode === "empty"
      ? { thread: "quick", title: "", messages: [] }
      : {
          thread: "quick",
          title: "",
          messages: [
            {
              id: "m1",
              role: "user",
              text: "دفعت 350 غدا امبارح",
              source: "telegram",
              proposals: [],
            },
            {
              id: "m2",
              role: "assistant",
              text: "سجلت 350 ج.م غدا امبارح في حسابك.",
              source: "telegram",
              run_id: "r1",
              changes: 1,
              undone: false,
              proposals: [],
            },
          ],
        };
  }
  return {};
}
